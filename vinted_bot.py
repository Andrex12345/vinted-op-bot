"""
Vinted -> Telegram alert bot (versione per la nuova API svc-catalogue, set 2026).
Env vars: TELEGRAM_TOKEN, TELEGRAM_CHAT_ID
Optional: LOOP=1 (gira in continuo ogni 10 minuti, per PC/Android)
"""
import json
import os
import time
import html
import requests

TOKEN = os.environ.get("TELEGRAM_TOKEN", "")
CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "")
WWW = "https://www.vinted.it"
API = "https://api.vinted.it/svc-catalogue/items"
SEEN_FILE = "seen.json"
HOT_MARGIN = 25          # margine (EUR) per il segnale 🔥
LOOP_SECONDS = 600       # 10 minuti
MAX_PER_RUN = 15         # massimo notifiche per esecuzione (anti-flood)
ALERT_EVERY = 6 * 3600   # avviso errore su Telegram al massimo ogni 6 ore

# ---- LE TUE RICERCHE -------------------------------------------------
# sizes: lista di taglie accettate (es. ["M", "L"]). Vuota = tutte.
SEARCHES = [
    {"name": "Completo Nike", "query": "completo nike", "max_price": 20, "resale": 47, "sizes": []},
    {"name": "Tuta Nike completa", "query": "tuta nike completa", "max_price": 20, "resale": 47, "sizes": []},
    {"name": "Nike Tech", "query": "nike tech fleece", "max_price": 25, "resale": 60, "sizes": []},
    {"name": "Completo Nike TN", "query": "completo nike tn", "max_price": 25, "resale": 60, "sizes": []},
]
EXCLUDE = ["bambino", "bambina", "kids", "junior", "ragazzo", "ragazza", "baby", "neonato"]
# ----------------------------------------------------------------------

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")


def cookie(session, name):
    for c in session.cookies:
        if c.name == name and c.value:
            return c.value
    return None


def new_session():
    s = requests.Session()
    s.headers.update({"User-Agent": UA, "Accept-Language": "it-IT,it;q=0.9"})
    s.get(WWW + "/", timeout=20)  # la home consegna il token anonimo nei cookie
    return s


def api_headers(session):
    h = {
        "Accept": "application/json, text/plain, */*",
        "Origin": WWW,
        "Referer": WWW + "/",
    }
    token = cookie(session, "access_token_web")
    anon = cookie(session, "anon_id")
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
    params = {
        "search_text": search["query"],
        "price_to": search["max_price"],
        "order": "newest_first",
        "per_page": 30,
        "page": 1,
    }
    params = {k: v for k, v in params.items() if v not in (None, "")}  # filtri vuoti = errore 400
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


def tg(method, **data):
    return requests.post(f"https://api.telegram.org/bot{TOKEN}/{method}", data=data, timeout=20)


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


def notify(item, search, price):
    margin = search["resale"] - price
    hot = "🔥 " if margin >= HOT_MARGIN else ""
    size = item.get("size_title") or "n/d"
    caption = (
        f"{hot}<b>{html.escape(item.get('title', ''))}</b>\n"
        f"💶 Prezzo: {price:.2f} €\n"
        f"📈 Margine stimato: ~{margin:.0f} € (rivendita {search['resale']} €)\n"
        f"📏 Taglia: {html.escape(str(size))}\n"
        f"🔎 Ricerca: {search['name']}\n"
        f"{item_url(item)}"
    )
    photo = item_photo(item)
    if photo:
        r = tg("sendPhoto", chat_id=CHAT_ID, photo=photo, caption=caption, parse_mode="HTML")
        if r.ok:
            return
    tg("sendMessage", chat_id=CHAT_ID, text=caption, parse_mode="HTML")


def load_state():
    if os.path.exists(SEEN_FILE):
        with open(SEEN_FILE) as f:
            data = json.load(f)
        if isinstance(data, list):  # vecchio formato
            return {"seen": data, "seeded": False, "last_alert": 0}
        data.setdefault("seen", [])
        data.setdefault("seeded", False)
        data.setdefault("last_alert", 0)
        return data
    return {"seen": [], "seeded": False, "last_alert": 0}


def save_state(state):
    state["seen"] = sorted(set(state["seen"]))[-5000:]
    with open(SEEN_FILE, "w") as f:
        json.dump(state, f)


def run_once():
    state = load_state()
    seen = set(state["seen"])
    seeded = state["seeded"]
    session = new_session()
    sent, ok_searches, errors = 0, 0, []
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
            seen.add(iid)
            if not seeded or sent >= MAX_PER_RUN:
                continue  # primo avvio: memorizza senza notificare
            title = (it.get("title") or "").lower()
            if any(w in title for w in EXCLUDE):
                continue
            price = parse_price(it.get("price"))
            if price is None or price > s["max_price"]:
                continue
            if s["sizes"]:
                size = (it.get("size_title") or "").upper()
                if not any(sz.upper() == size or sz.upper() in size.split("/") for sz in s["sizes"]):
                    continue
            notify(it, s, price)
            sent += 1
        time.sleep(3)

    if ok_searches and not seeded:
        state["seeded"] = True
        tg("sendMessage", chat_id=CHAT_ID, text="✅ Bot Vinted attivo. Da ora ricevi i nuovi annunci.")
    if not ok_searches and errors and time.time() - state["last_alert"] > ALERT_EVERY:
        tg("sendMessage", chat_id=CHAT_ID,
           text="⚠️ Il bot Vinted non riesce a leggere le ricerche.\n" + errors[0][:300])
        state["last_alert"] = time.time()
    state["seen"] = list(seen)
    save_state(state)
    print(f"Fatto. Ricerche ok: {ok_searches}/{len(SEARCHES)}. Notifiche inviate: {sent}")


if __name__ == "__main__":
    if not TOKEN or not CHAT_ID:
        raise SystemExit("Imposta TELEGRAM_TOKEN e TELEGRAM_CHAT_ID")
    if os.environ.get("LOOP") == "1":
        while True:
            run_once()
            time.sleep(LOOP_SECONDS)
    else:
        run_once()
