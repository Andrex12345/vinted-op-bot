"""
Vinted -> Telegram: tutte le tute Nike complete appena caricate, filtrate dall'AI (Google Gemini).
Env: TELEGRAM_TOKEN, TELEGRAM_CHAT_ID, GEMINI_API_KEY
Opzionali: GEMINI_MODEL (default gemini-3.5-flash-lite), LOOP=1
"""
import base64
import html
import json
import os
import re
import time
import requests

TOKEN = os.environ.get("TELEGRAM_TOKEN", "")
CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "")
GEMINI_KEY = os.environ.get("GEMINI_API_KEY", "")
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite")

WWW = "https://www.vinted.it"
API = "https://api.vinted.it/svc-catalogue/items"
SEEN_FILE = "seen.json"
LOOP_SECONDS = 600
ALERT_EVERY = 6 * 3600

# ---- IMPOSTAZIONI ----------------------------------------------------
MAX_PRICE = 35          # prezzo massimo (EUR) degli annunci da valutare. Piu' alto = piu' lavoro per l'AI
MIN_PRICE = 4           # scarta le inserzioni civetta
SIZES = []              # taglie accettate, es. ["M", "L", "XL"]. Vuota = tutte
HOT_MARGIN = 25         # margine (EUR) per il segnale 🔥
MIN_MARGIN = 0          # scarta se il margine stimato dall'AI e' inferiore (0 = nessun limite)
DROP_WORN = True        # scarta se l'AI giudica le condizioni "usurate"
MAX_PER_RUN = 20        # massimo notifiche per esecuzione (gli altri restano in coda al giro dopo)
MAX_AI_PER_RUN = 20     # massimo chiamate AI per esecuzione
REQUIRE_BRAND = "nike"  # se Vinted indica una marca diversa, scarta ("" = disattivato)

# I tuoi prezzi medi di vendita: l'AI li usa per stimare la rivendita
PRICE_NOTES = ("Completi/tute Nike in poliestere (Windrunner, club, ecc.): rivendo a 45-50 EUR. "
               "Nike Tech Fleece completo: 60 EUR. Completo Nike TN: 60 EUR.")

SEARCHES = [
    {"name": "Tuta Nike completa", "query": "tuta nike completa", "resale": 47},
    {"name": "Completo Nike", "query": "completo nike", "resale": 47},
    {"name": "Tuta Nike", "query": "tuta nike", "resale": 47},
    {"name": "Nike Tech", "query": "nike tech fleece", "resale": 60},
    {"name": "Completo Nike TN", "query": "completo nike tn", "resale": 60},
    # altre lingue (annunci scritti in inglese/francese)
    {"name": "Nike tracksuit", "query": "nike tracksuit", "resale": 47},
    {"name": "Ensemble Nike", "query": "ensemble nike", "resale": 47},
    {"name": "Survetement Nike", "query": "survetement nike", "resale": 47},
    {"name": "Nike Windrunner", "query": "nike windrunner", "resale": 47},
    # varianti e plurali
    {"name": "Completi Nike", "query": "completi nike", "resale": 47},
    {"name": "Tute Nike", "query": "tute nike", "resale": 47},
    {"name": "Nike Tech completo", "query": "nike tech completo", "resale": 60},
    {"name": "Tuta Nike TN", "query": "tuta nike tn", "resale": 60},
    {"name": "Jogging Nike", "query": "jogging nike", "resale": 47},
    {"name": "Nike set 2 pezzi", "query": "nike set 2 pezzi", "resale": 47},
    {"name": "Tuta Nike acetato", "query": "tuta nike acetato", "resale": 47},
]

# Prefiltro leggero, gratuito: l'AI fa il resto
EXCLUDE = [
    "bambino", "bambina", "bambini", "kids", "kid", "junior", "ragazzo", "ragazza", "baby", "neonato",
    "enfant", "garcon", "garçon",
    "scarpe", "scarpa", "sneaker", "sneakers", "air max", "shoes", "scarpini", "ciabatte",
    "borsa", "zaino", "marsupio", "cappello", "berretto", "calze", "calzini", "guanti",
    "costume", "reggiseno", "leggings", "t-shirt", "maglietta",
    "replica", "copia", "tarocc", "fake",
]
# ----------------------------------------------------------------------

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")
QUOTA = "QUOTA"


# ----------------------- Vinted ---------------------------------------
def cookie(session, name):
    for c in session.cookies:
        if c.name == name and c.value:
            return c.value
    return None


def new_session():
    s = requests.Session()
    s.headers.update({"User-Agent": UA, "Accept-Language": "it-IT,it;q=0.9"})
    s.get(WWW + "/", timeout=20)
    return s


def api_headers(session):
    h = {"Accept": "application/json, text/plain, */*", "Origin": WWW, "Referer": WWW + "/"}
    token, anon = cookie(session, "access_token_web"), cookie(session, "anon_id")
    if token:
        h["Authorization"] = f"Bearer {token}"
    if anon:
        h["x-anon-id"] = anon
    return h


def parse_price(p):
    if isinstance(p, dict):
        p = p.get("amount")
    try:
        return float(str(p).replace(",", "."))
    except (TypeError, ValueError):
        return None


def fetch(session, search):
    params = {"search_text": search["query"], "price_to": MAX_PRICE, "price_from": MIN_PRICE,
              "order": "newest_first", "per_page": 30, "page": 1}
    for attempt in range(2):
        r = session.get(API, params=params, headers=api_headers(session), timeout=20)
        if r.status_code in (401, 403) and attempt == 0:
            session = new_session()
            continue
        break
    r.raise_for_status()
    data = r.json()
    items = data.get("items") or data.get("catalog_items") or []
    if not items:
        print(f"[{search['name']}] nessun annuncio nella risposta. Chiavi: {list(data.keys())}")
    return session, items


def item_url(item):
    url = item.get("url") or f"/items/{item['id']}"
    return url if url.startswith("http") else WWW + url


def item_photo(item):
    ph = item.get("photo")
    if isinstance(ph, dict) and ph.get("url"):
        return ph["url"]
    phs = item.get("photos")
    if isinstance(phs, list) and phs and isinstance(phs[0], dict):
        return phs[0].get("url")
    return None


# ----------------------- Prefiltro ------------------------------------
def has_word(text, term):
    return re.search(r"(?<!\w)" + re.escape(term) + r"(?!\w)", text) is not None


def passes_prefilter(item):
    title = (item.get("title") or "").lower()
    price = parse_price(item.get("price"))
    if price is None or price > MAX_PRICE or price < MIN_PRICE:
        return False
    if any(has_word(title, w) for w in EXCLUDE):
        return False
    brand = (item.get("brand_title") or "").lower()
    if REQUIRE_BRAND and brand and REQUIRE_BRAND not in brand:
        return False
    if SIZES:
        size = (item.get("size_title") or "").upper()
        if not any(sz.upper() == size or sz.upper() in size.split("/") for sz in SIZES):
            return False
    return True


# ----------------------- Gemini ---------------------------------------
def ai_evaluate(item, s, price):
    """Dict con la valutazione, QUOTA se il limite gratuito e' finito, None per altri errori."""
    parts = []
    prompt = (
        "Sei un esperto rivenditore di abbigliamento sportivo Nike su Vinted Italia. "
        "Valuta questo annuncio guardando la foto e i dati.\n"
        f"Titolo: {item.get('title', '')}\nPrezzo: {price:.2f} EUR\n"
        f"Taglia: {item.get('size_title') or 'n/d'}\nMarca: {item.get('brand_title') or 'n/d'}\n"
        f"Miei prezzi medi di rivendita: {PRICE_NOTES}\n\n"
        "Rispondi SOLO con un JSON con questi campi:\n"
        '- "ok": true SOLO se e\' un completo/tuta Nike (giacca E pantaloni) per adulto, in buono stato. '
        "false se: e' un capo singolo o manca un pezzo, e' taglia bambino/ragazzo, non e' Nike o sembra "
        "contraffatto, non e' una tuta/completo, oppure ci sono danni visibili (buchi, strappi, macchie, "
        "cerniera rotta, tessuto molto rovinato o sbiadito)\n"
        '- "motivo_scarto": se ok e\' false, il motivo in 5 parole, altrimenti ""\n'
        '- "tipo": "Tech Fleece", "TN", "Windrunner", "poliestere", "felpa/cotone" o "altro"\n'
        '- "condizioni": "ottime", "buone", "usurate" o "n/d"\n'
        '- "resale": numero, stima prudente in EUR del prezzo di rivendita su Vinted Italia\n'
        '- "score": intero da 1 a 10 (10 = ottimo affare)\n'
        '- "motivo": commento breve, massimo 12 parole, in italiano'
    )
    parts.append({"text": prompt})
    photo = item_photo(item)
    if photo:
        try:
            pr = requests.get(photo, timeout=20, headers={"User-Agent": UA})
            if pr.ok and len(pr.content) < 4_000_000:
                mime = pr.headers.get("content-type", "image/jpeg").split(";")[0]
                parts.append({"inline_data": {"mime_type": mime,
                                              "data": base64.b64encode(pr.content).decode()}})
        except Exception as e:
            print(f"foto non scaricata: {e}")
    body = {"contents": [{"parts": parts}],
            "generationConfig": {"responseMimeType": "application/json", "temperature": 0.2}}
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent"
    try:
        r = requests.post(url, json=body, timeout=40,
                          headers={"x-goog-api-key": GEMINI_KEY, "Content-Type": "application/json"})
        if r.status_code == 429:
            print(f"Gemini 429 (limite gratuito): {r.text[:200]}")
            return QUOTA
        if not r.ok:
            print(f"Gemini errore {r.status_code}: {r.text[:200]}")
            return None
        text = r.json()["candidates"][0]["content"]["parts"][0]["text"]
        text = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M).strip()
        data = json.loads(text)
        if isinstance(data, list) and data:
            data = data[0]
        return {
            "ok": bool(data.get("ok", True)),
            "scarto": str(data.get("motivo_scarto", ""))[:80],
            "tipo": str(data.get("tipo", "n/d")),
            "condizioni": str(data.get("condizioni", "n/d")),
            "resale": parse_price(data.get("resale")),
            "score": int(data.get("score", 0) or 0),
            "motivo": str(data.get("motivo", ""))[:120],
        }
    except Exception as e:
        print(f"Gemini risposta non valida: {e}")
        return None


# ----------------------- Telegram -------------------------------------
def tg(method, **data):
    return requests.post(f"https://api.telegram.org/bot{TOKEN}/{method}", data=data, timeout=20)


def notify(item, s, price, ai):
    resale = (ai or {}).get("resale") or s["resale"]
    margin = resale - price
    hot = "🔥 " if margin >= HOT_MARGIN else ""
    lines = [
        f"{hot}<b>{html.escape(item.get('title', ''))}</b>",
        f"💶 Prezzo: {price:.2f} €",
        f"📈 Margine: ~{margin:.0f} € (rivendita ~{resale:.0f} €"
        + (", stima AI)" if ai and ai.get("resale") else ")"),
        f"📏 Taglia: {html.escape(str(item.get('size_title') or 'n/d'))}",
    ]
    if ai:
        lines.append(f"🤖 {html.escape(ai['tipo'])}, condizioni {html.escape(ai['condizioni'])}, "
                     f"voto {ai['score']}/10")
        if ai["motivo"]:
            lines.append(f"💬 {html.escape(ai['motivo'])}")
    else:
        lines.append("🤖 AI non disponibile: controlla tu la foto")
    lines += [f"🔎 {s['name']}", item_url(item)]
    caption = "\n".join(lines)[:1000]
    photo = item_photo(item)
    if photo:
        r = tg("sendPhoto", chat_id=CHAT_ID, photo=photo, caption=caption, parse_mode="HTML")
        if r.ok:
            return
    tg("sendMessage", chat_id=CHAT_ID, text=caption, parse_mode="HTML")


# ----------------------- Stato ----------------------------------------
def load_state():
    base = {"seen": [], "seeded": False, "last_alert": 0, "last_quota_alert": 0}
    if os.path.exists(SEEN_FILE):
        with open(SEEN_FILE) as f:
            data = json.load(f)
        if isinstance(data, list):
            base["seen"] = data
            return base
        base.update(data)
    return base


def save_state(state):
    state["seen"] = sorted(set(state["seen"]))[-5000:]
    with open(SEEN_FILE, "w") as f:
        json.dump(state, f)


# ----------------------- Main -----------------------------------------
def run_once():
    state = load_state()
    seen = set(state["seen"])
    seeded = state["seeded"]
    session = new_session()
    ok_searches, errors = 0, []
    new_ids, candidates = set(), {}

    for s in SEARCHES:
        try:
            session, items = fetch(session, s)
        except Exception as e:
            print(f"[{s['name']}] errore: {e}")
            errors.append(f"{s['name']}: {e}")
            continue
        ok_searches += 1
        for it in items:
            iid = it.get("id")
            if iid is None or iid in seen:
                continue
            new_ids.add(iid)
            if seeded and iid not in candidates and passes_prefilter(it):
                candidates[iid] = (it, s, parse_price(it.get("price")))
        time.sleep(3)

    sent, ai_calls, discarded = 0, 0, 0
    deferred = set()   # annunci non valutati per limiti: si riprovano al giro dopo
    quota_hit = False
    ranked = sorted(candidates.items(), key=lambda kv: kv[1][1]["resale"] - kv[1][2], reverse=True)
    for iid, (it, s, price) in ranked:
        if sent >= MAX_PER_RUN or quota_hit or (GEMINI_KEY and ai_calls >= MAX_AI_PER_RUN):
            deferred.add(iid)
            continue
        ai = None
        if GEMINI_KEY:
            ai = ai_evaluate(it, s, price)
            ai_calls += 1
            if ai == QUOTA:
                quota_hit = True
                deferred.add(iid)
                continue
            time.sleep(5)  # rispetta il limite di richieste al minuto
        if ai:
            if not ai["ok"]:
                print(f"scartato dall'AI: {it.get('title')} ({ai['scarto']})")
                discarded += 1
                continue
            if DROP_WORN and ai["condizioni"].lower().startswith("usur"):
                print(f"scartato (usurato): {it.get('title')}")
                discarded += 1
                continue
            if ai["resale"] and ai["resale"] - price < MIN_MARGIN:
                print(f"scartato (margine basso): {it.get('title')}")
                discarded += 1
                continue
        notify(it, s, price, ai)
        sent += 1

    if ok_searches and not seeded:
        state["seeded"] = True
        tg("sendMessage", chat_id=CHAT_ID, text="✅ Bot Vinted attivo. Da ora ricevi le tute Nike complete appena caricate.")
    now = time.time()
    if quota_hit and now - state["last_quota_alert"] > ALERT_EVERY:
        tg("sendMessage", chat_id=CHAT_ID,
           text="⏳ Limite gratuito di Gemini raggiunto: gli annunci non valutati restano in coda e "
                "vengono riprovati ai prossimi giri.")
        state["last_quota_alert"] = now
    if not ok_searches and errors and now - state["last_alert"] > ALERT_EVERY:
        tg("sendMessage", chat_id=CHAT_ID,
           text="⚠️ Il bot Vinted non riesce a leggere le ricerche.\n" + errors[0][:300])
        state["last_alert"] = now
    state["seen"] = list(seen | (new_ids - deferred))
    save_state(state)
    print(f"Fatto. Ricerche ok: {ok_searches}/{len(SEARCHES)}. Candidati: {len(candidates)}. "
          f"Chiamate AI: {ai_calls}. Scartati: {discarded}. Notifiche: {sent}. In coda: {len(deferred)}")


if __name__ == "__main__":
    if not TOKEN or not CHAT_ID:
        raise SystemExit("Imposta TELEGRAM_TOKEN e TELEGRAM_CHAT_ID")
    if os.environ.get("LOOP") == "1":
        while True:
            run_once()
            time.sleep(LOOP_SECONDS)
    else:
        run_once()
      
