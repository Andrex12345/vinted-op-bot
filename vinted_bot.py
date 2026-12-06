"""
Vinted -> Telegram: tute Nike vintage e tute Nike delle squadre di calcio (giacca + pantalone, uomo).
AI_MODE: "off" (nessuna AI) | "hybrid" (AI sui migliori, gli altri subito senza verifica) | "strict" (solo AI, con coda)

Env: TELEGRAM_TOKEN, TELEGRAM_CHAT_ID, GEMINI_API_KEY (solo per hybrid/strict)
Opzionali: GEMINI_MODEL, LOOP=1
"""
import base64
import html
import json
import os
import random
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

# ---------------------------------------------------------------
# IMPOSTAZIONI
# ---------------------------------------------------------------
AI_MODE = "hybrid"       # "off" | "hybrid" | "strict"
SEED_TAG = "off-v1"      # cambiando questo valore, al giro dopo il bot azzera l'arretrato

MAX_PRICE = 35
MIN_PRICE = 4
SIZES = []               # es. ["M", "L", "XL"]. Vuota = tutte
HOT_MARGIN = 25
MIN_MARGIN = 0
DROP_WORN = True
MAX_PER_RUN = 25         # massimo notifiche per giro (gli altri passano al giro dopo)
MAX_AI_PER_RUN = 20      # chiamate AI per giro (solo hybrid/strict)
SEARCHES_PER_RUN = 10    # ricerche per giro, a rotazione (0 = tutte). Meno richieste = meno rischio di blocco
REQUIRE_BRAND = "nike"
REQUIRE_SET_WORD = True  # in off/hybrid il titolo deve indicare un completo (tuta, completo, set...)

PRICE_NOTES = (
    "Tute Nike vintage in nylon, acetato e poliestere: rivendita indicativa 45-55 EUR. "
    "Nike Windrunner e completi sportivi: 45-50 EUR. Nike Tech Fleece completo: 60 EUR. "
    "Nike TN completo: 60 EUR. Tute Nike da calcio: 45-55 EUR."
)

SEARCHES = [
    # NIKE VINTAGE
    {"name": "Nike vintage", "query": "tuta nike vintage", "resale": 47},
    {"name": "Nike anni 90", "query": "tuta nike anni 90", "resale": 50},
    {"name": "Nike anni 2000", "query": "tuta nike anni 2000", "resale": 50},
    {"name": "Nike retro tracksuit", "query": "nike retro tracksuit", "resale": 47},
    {"name": "Nike vintage tracksuit", "query": "nike vintage tracksuit", "resale": 50},
    {"name": "Nike woven", "query": "nike woven tracksuit", "resale": 47},
    {"name": "Nike nylon", "query": "nike nylon tracksuit", "resale": 47},
    {"name": "Nike polyester", "query": "nike polyester tracksuit", "resale": 47},
    {"name": "Nike color block", "query": "nike color block tracksuit", "resale": 50},
    {"name": "Nike Windrunner", "query": "nike windrunner tracksuit", "resale": 47},
    {"name": "Nike acetato", "query": "tuta nike acetato", "resale": 47},
    {"name": "Nike completo", "query": "completo nike", "resale": 47},
    {"name": "Nike Tech Fleece", "query": "nike tech fleece completo", "resale": 60},
    {"name": "Nike TN", "query": "tuta nike tn", "resale": 60},
    {"name": "Nike tracksuit set", "query": "nike tracksuit set", "resale": 47},
    {"name": "Nike jogging", "query": "nike jogging completo", "resale": 47},
    {"name": "Nike set 2 pezzi", "query": "nike set 2 pezzi", "resale": 47},
    # TUTE NIKE DELLE SQUADRE DI CALCIO
    {"name": "Barcellona Nike", "query": "tuta nike barcellona", "resale": 55},
    {"name": "Barcelona Nike", "query": "barcelona nike tracksuit", "resale": 55},
    {"name": "Inter Nike", "query": "tuta nike inter", "resale": 55},
    {"name": "PSG Nike", "query": "tuta nike psg", "resale": 55},
    {"name": "Chelsea Nike", "query": "tuta nike chelsea", "resale": 55},
    {"name": "Tottenham Nike", "query": "tuta nike tottenham", "resale": 55},
    {"name": "Atletico Madrid Nike", "query": "tuta nike atletico madrid", "resale": 55},
    {"name": "Galatasaray Nike", "query": "tuta nike galatasaray", "resale": 55},
    {"name": "Nike football tracksuit", "query": "nike football tracksuit", "resale": 55},
    {"name": "Nike football training", "query": "nike football training tracksuit", "resale": 55},
    {"name": "Nike team tracksuit", "query": "nike team tracksuit", "resale": 55},
]

EXCLUDE = [
    "bambino", "bambina", "bambini", "kids", "kid", "junior", "ragazzo", "ragazza", "baby", "neonato",
    "enfant", "garcon", "garçon",
    "scarpe", "scarpa", "sneaker", "sneakers", "air max", "shoes", "scarpini", "ciabatte",
    "borsa", "zaino", "marsupio", "cappello", "berretto", "calze", "calzini", "guanti",
    "costume", "reggiseno", "leggings", "t-shirt", "maglietta",
    "replica", "copia", "tarocc", "fake",
]
WOMEN_EXCLUDE = [
    "donna", "donne", "femminile", "femme", "women", "woman", "womens", "ladies",
    "girl", "girls", "female", "damen", "ragazze", "signora",
]
# Capi singoli dichiarati nel titolo
SINGLE_PHRASES = [
    "solo giacca", "solo giubbotto", "solo pantalone", "solo pantaloni", "solo felpa",
    "solo parte", "solo sopra", "solo sotto", "giacca sola", "pantalone solo", "pantaloni soli",
    "singolo", "singola", "senza pantaloni", "senza giacca", "senza pantalone",
]
# Parole che indicano un completo (giacca + pantalone)
SET_WORDS = [
    "completo", "completa", "completi", "tuta", "tute", "set", "tracksuit", "track suit",
    "ensemble", "intera", "intero", "2 pezzi", "due pezzi", "coordinato",
    "survetement", "survêtement", "giacca e pantaloni",
]

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")
QUOTA = "QUOTA"
REFRESH_BUDGET = [1]
MAX_BLOCKS = 3   # dopo 3 blocchi di fila (403/429) il giro si ferma


# ---------------------------------------------------------------
# VINTED
# ---------------------------------------------------------------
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
        if r.status_code in (401, 403) and attempt == 0 and REFRESH_BUDGET[0] > 0:
            REFRESH_BUDGET[0] -= 1      # al massimo una nuova sessione per giro
            session = new_session()
            continue
        break
    r.raise_for_status()
    data = r.json()
    items = data.get("items") or data.get("catalog_items") or []
    if not items:
        print(f"[{search['name']}] nessun annuncio. Chiavi: {list(data.keys())}")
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


# ---------------------------------------------------------------
# PREFILTRO
# ---------------------------------------------------------------
def has_word(text, term):
    return re.search(r"(?<!\w)" + re.escape(term) + r"(?!\w)", text) is not None


def passes_prefilter(item):
    title = (item.get("title") or "").lower()
    category = " ".join(
        str(item.get(k) or "")
        for k in ["catalog_path", "catalog_title", "catalog_item", "category", "gender"]
    ).lower()
    text = title + " " + category
    price = parse_price(item.get("price"))
    if price is None or price > MAX_PRICE or price < MIN_PRICE:
        return False
    if any(has_word(text, w) for w in EXCLUDE):
        return False
    if any(has_word(text, w) for w in WOMEN_EXCLUDE):
        return False
    if any(p in title for p in SINGLE_PHRASES):
        return False
    if AI_MODE != "strict" and REQUIRE_SET_WORD:
        if not any(has_word(title, w) for w in SET_WORDS):
            return False
    brand = (item.get("brand_title") or "").lower()
    if REQUIRE_BRAND and brand and REQUIRE_BRAND not in brand:
        return False
    if SIZES:
        size = (item.get("size_title") or "").upper()
        if not any(sz.upper() == size or sz.upper() in size.split("/") for sz in SIZES):
            return False
    return True


# ---------------------------------------------------------------
# GEMINI (solo hybrid / strict)
# ---------------------------------------------------------------
def ai_evaluate(item, s, price):
    parts = []
    prompt = (
        "Sei un esperto di abbigliamento sportivo Nike e completi vintage su Vinted Italia.\n"
        "Devi analizzare attentamente la fotografia e i dati dell'annuncio.\n\n"
        f"Titolo: {item.get('title', '')}\nPrezzo: {price:.2f} EUR\n"
        f"Taglia: {item.get('size_title') or 'n/d'}\n"
        f"Marca dichiarata da Vinted: {item.get('brand_title') or 'non disponibile'}\n"
        f"Ricerca effettuata: {s['name']}\nPrezzi medi di rivendita: {PRICE_NOTES}\n\n"
        "Rispondi SOLO con un JSON valido con questi campi:\n"
        '- "ok": true oppure false.\n'
        '- "genere": "uomo", "donna", "bambino" oppure "incerto".\n'
        '- "marca_verificata": "nike", "altro" oppure "incerta".\n'
        '- "motivo_scarto": motivo dello scarto, massimo 5 parole.\n'
        '- "tipo": "Tech Fleece", "TN", "Windrunner", "poliestere", "tuta calcio", "felpa/cotone" oppure "altro".\n'
        '- "condizioni": "ottime", "buone", "usurate" oppure "n/d".\n'
        '- "resale": numero, stima prudente in EUR.\n'
        '- "score": intero da 1 a 10.\n'
        '- "motivo": commento breve, massimo 12 parole.\n\n'
        "REGOLE OBBLIGATORIE:\n"
        "1. Devono essere presenti sia la giacca sia i pantaloni, dello stesso completo e venduti insieme.\n"
        "2. Deve essere abbigliamento maschile per uomo adulto. Scarta donna, bambino, ragazzo, junior.\n"
        "3. Scarta felpe, pantaloni e giacche venduti singolarmente e completi non sportivi.\n"
        "4. Se non riesci a capire con certezza se ci sono entrambi i pezzi o se il genere e' uomo adulto, ok=false.\n"
        "5. Non considerare valido un completo solo perche' il titolo contiene 'tuta Nike'. Non inventare pezzi che non si vedono.\n"
        "6. Accetta tute Nike vintage anni 90 e 2000 (nylon, acetato, poliestere), modelli con strisce, "
        "bordini, inserti colorati, design retro e stile Windrunner.\n"
        "7. Accetta tute da allenamento di squadre di calcio (Barcellona, Inter, PSG, Chelsea, Tottenham, "
        "Atletico Madrid, Galatasaray, ecc.) ma SOLO se Nike. Il logo della squadra non dimostra che sia Nike.\n"
        "8. Verifica il marchio Nike tramite Swoosh, etichetta, titolo o dati. Se non verificabile: "
        "marca_verificata='incerta' e ok=false. Scarta Adidas, Puma, Kappa, Macron e ogni altro marchio.\n"
        "9. Non dichiarare autentico un articolo solo perche' ha un logo Nike.\n"
        "10. ok=true soltanto se tutte le condizioni sono rispettate e marca_verificata='nike'."
    )
    parts.append({"text": prompt})
    photo = item_photo(item)
    if photo:
        try:
            pr = requests.get(photo, timeout=20, headers={"User-Agent": UA})
            if pr.ok and len(pr.content) < 4_000_000:
                mime = pr.headers.get("content-type", "image/jpeg").split(";")[0]
                if mime not in ("image/jpeg", "image/png", "image/webp", "image/heic", "image/heif"):
                    mime = "image/jpeg"
                parts.append({"inline_data": {"mime_type": mime,
                                              "data": base64.b64encode(pr.content).decode()}})
        except Exception as e:
            print(f"Foto non scaricata: {e}")
    body = {"contents": [{"parts": parts}],
            "generationConfig": {"responseMimeType": "application/json", "temperature": 0.2}}
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent"
    try:
        r = requests.post(url, json=body, timeout=40,
                          headers={"x-goog-api-key": GEMINI_KEY, "Content-Type": "application/json"})
        if r.status_code == 429:
            print(f"Gemini 429: {r.text[:200]}")
            return QUOTA
        if not r.ok:
            print(f"Gemini errore {r.status_code}: {r.text[:200]}")
            return None
        text = r.json()["candidates"][0]["content"]["parts"][0]["text"]
        text = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M).strip()
        data = json.loads(text)
        if isinstance(data, list) and data:
            data = data[0]
        if not isinstance(data, dict):
            return None
        genere = str(data.get("genere", "incerto")).lower().strip()
        marca = str(data.get("marca_verificata", "incerta")).lower().strip()
        return {
            "ok": data.get("ok") is True and genere == "uomo" and marca == "nike",
            "genere": genere, "marca": marca,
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


# ---------------------------------------------------------------
# TELEGRAM
# ---------------------------------------------------------------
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
        lines.append("🏷️ Marca: Nike (verificata AI)")
        lines.append(f"🤖 {html.escape(ai['tipo'])}, condizioni {html.escape(ai['condizioni'])}, "
                     f"voto {ai['score']}/10")
        if ai["motivo"]:
            lines.append(f"💬 {html.escape(ai['motivo'])}")
    else:
        brand = item.get("brand_title") or "n/d"
        lines.append(f"🏷️ Marca indicata: {html.escape(str(brand))}")
        lines.append("⚠️ Non verificato: controlla foto, genere e che ci siano giacca + pantalone")
    lines += [f"🔎 Ricerca: {s['name']}", item_url(item)]
    caption = "\n".join(lines)[:1000]
    photo = item_photo(item)
    if photo:
        r = tg("sendPhoto", chat_id=CHAT_ID, photo=photo, caption=caption, parse_mode="HTML")
        if r.ok:
            return
    tg("sendMessage", chat_id=CHAT_ID, text=caption, parse_mode="HTML")


# ---------------------------------------------------------------
# STATO
# ---------------------------------------------------------------
def load_state():
    base = {"seen": [], "seeded": False, "last_alert": 0, "last_quota_alert": 0, "tag": "",
            "seeded_q": [], "cursor": 0}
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


# ---------------------------------------------------------------
# MAIN
# ---------------------------------------------------------------
def pick_batch(state):
    n = len(SEARCHES)
    if not SEARCHES_PER_RUN or SEARCHES_PER_RUN >= n:
        return list(SEARCHES)
    start = state.get("cursor", 0) % n
    return [SEARCHES[(start + i) % n] for i in range(SEARCHES_PER_RUN)]


def run_once():
    state = load_state()
    seen = set(state["seen"])
    if state.get("tag") != SEED_TAG:      # tag diverso = azzera l'arretrato
        state["seeded"] = False
        state["seeded_q"] = []
    seeded_q = set(state.get("seeded_q", []))
    batch = pick_batch(state)
    session = new_session()
    ok_searches, errors = 0, []
    new_ids, candidates = set(), {}

    REFRESH_BUDGET[0] = 1
    blocks = 0
    for s in batch:
        try:
            session, items = fetch(session, s)
            blocks = 0
        except Exception as e:
            print(f"[{s['name']}] errore: {e}")
            errors.append(f"{s['name']}: {e}")
            if any(c in str(e) for c in ("403", "429")):
                blocks += 1
            if blocks >= MAX_BLOCKS:
                print("Vinted blocca le richieste: giro interrotto per non peggiorare il blocco.")
                break
            time.sleep(random.uniform(4, 8))
            continue
        ok_searches += 1
        q_seeded = s["query"] in seeded_q     # prima volta che vedo questa ricerca: memorizzo senza notificare
        for it in items:
            iid = it.get("id")
            if iid is None or iid in seen:
                continue
            new_ids.add(iid)
            if q_seeded and iid not in candidates and passes_prefilter(it):
                candidates[iid] = (it, s, parse_price(it.get("price")))
        seeded_q.add(s["query"])
        time.sleep(random.uniform(3, 6))

    sent, ai_calls, discarded = 0, 0, 0
    deferred = set()
    quota_hit = False
    ranked = sorted(candidates.items(), key=lambda kv: kv[1][1]["resale"] - kv[1][2], reverse=True)

    for iid, (it, s, price) in ranked:
        if sent >= MAX_PER_RUN:
            deferred.add(iid)
            continue
        ai = None
        use_ai = (AI_MODE != "off" and GEMINI_KEY and not quota_hit and ai_calls < MAX_AI_PER_RUN)
        if use_ai:
            res = ai_evaluate(it, s, price)
            ai_calls += 1
            time.sleep(5)
            if res == QUOTA:
                quota_hit = True
            elif isinstance(res, dict):
                ai = res
        if AI_MODE == "strict" and ai is None:
            deferred.add(iid)       # strict: senza valutazione AI non si invia, si riprova dopo
            continue
        if ai:
            if not ai["ok"]:
                print(f"Scartato dall'AI: {it.get('title')} ({ai['scarto']}) "
                      f"Genere: {ai['genere']} Marca: {ai['marca']}")
                discarded += 1
                continue
            if DROP_WORN and ai["condizioni"].lower().startswith("usur"):
                discarded += 1
                continue
            if ai["resale"] and ai["resale"] - price < MIN_MARGIN:
                discarded += 1
                continue
        notify(it, s, price, ai)
        sent += 1

    now = time.time()
    if ok_searches and not state["seeded"]:
        state["seeded"] = True
        state["tag"] = SEED_TAG
        tg("sendMessage", chat_id=CHAT_ID,
           text="✅ Bot Vinted attivo (modalità AI: %s). Da ora ricevi le tute Nike nuove." % AI_MODE)
    if quota_hit and now - state["last_quota_alert"] > ALERT_EVERY:
        tg("sendMessage", chat_id=CHAT_ID,
           text="⏳ Limite Gemini raggiunto: i prossimi annunci arrivano senza verifica AI.")
        state["last_quota_alert"] = now
    if not ok_searches and errors and now - state["last_alert"] > ALERT_EVERY:
        tg("sendMessage", chat_id=CHAT_ID,
           text="⚠️ Il bot Vinted non riesce a leggere le ricerche.\n" + errors[0][:300])
        state["last_alert"] = now
    state["seen"] = list(seen | (new_ids - deferred))
    state["seeded_q"] = sorted(seeded_q)
    if ok_searches:       # se Vinted blocca, il giro dopo riprova le stesse ricerche
        state["cursor"] = (state.get("cursor", 0) + len(batch)) % len(SEARCHES)
    save_state(state)
    print(f"Fatto. Modalita AI: {AI_MODE}. Ricerche ok: {ok_searches}/{len(batch)} (di {len(SEARCHES)} totali). "
          f"Candidati: {len(candidates)}. Chiamate AI: {ai_calls}. Scartati: {discarded}. "
          f"Notifiche: {sent}. In coda: {len(deferred)}")


if __name__ == "__main__":
    if not TOKEN or not CHAT_ID:
        raise SystemExit("Imposta TELEGRAM_TOKEN e TELEGRAM_CHAT_ID")
    if os.environ.get("LOOP") == "1":
        while True:
            run_once()
            time.sleep(LOOP_SECONDS)
    else:
        run_once()
        
