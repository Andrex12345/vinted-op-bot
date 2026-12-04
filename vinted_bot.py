"""
Vinted -> Telegram alert bot.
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
BASE = "https://www.vinted.it"
SEEN_FILE = "seen.json"
HOT_MARGIN = 25          # margine (EUR) per il segnale 🔥
LOOP_SECONDS = 600       # 10 minuti

# ---- LE TUE RICERCHE -------------------------------------------------
# sizes: lista di taglie accettate (es. ["M", "L"]). Vuota = tutte.
SEARCHES = [
    {"name": "Completo Nike", "query": "completo nike", "max_price": 20, "resale": 47, "sizes": []},
    {"name": "Tuta Nike completa", "query": "tuta nike completa", "max_price": 20, "resale": 47, "sizes": []},
    {"name": "Nike Tech", "query": "nike tech fleece", "max_price": 25, "resale": 60, "sizes": []},
    {"name": "Completo Nike TN", "query": "completo nike tn", "max_price": 25, "resale": 60, "sizes": []},
]
# Parole nel titolo che fanno scartare l'annuncio
EXCLUDE = ["bambino", "bambina", "kids", "junior", "ragazzo", "ragazza", "baby", "neonato"]
# ----------------------------------------------------------------------

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/124.0 Safari/537.36",
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "it-IT,it;q=0.9",
}


def new_session():
    s = requests.Session()
    s.headers.update(HEADERS)
    s.get(BASE + "/", timeout=20)  # ottiene i cookie di sessione
    return s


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
    r = session.get(BASE + "/api/v2/catalog/items", params=params, timeout=20)
    if r.status_code in (401, 403):
        session = new_session()
        r = session.get(BASE + "/api/v2/catalog/items", params=params, timeout=20)
    r.raise_for_status()
    return session, r.json().get("items", [])


def tg(method, **data):
    return requests.post(f"https://api.telegram.org/bot{TOKEN}/{method}", data=data, timeout=20)


def notify(item, search, price):
    margin = search["resale"] - price
    hot = "🔥 " if margin >= HOT_MARGIN else ""
    url = item.get("url") or f"{BASE}/items/{item['id']}"
    size = item.get("size_title") or "n/d"
    caption = (
        f"{hot}<b>{html.escape(item.get('title', ''))}</b>\n"
        f"💶 Prezzo: {price:.2f} €\n"
        f"📈 Margine stimato: ~{margin:.0f} € (rivendita {search['resale']} €)\n"
        f"📏 Taglia: {html.escape(size)}\n"
        f"🔎 Ricerca: {search['name']}\n"
        f"{url}"
    )
    photo = (item.get("photo") or {}).get("url")
    if photo:
        r = tg("sendPhoto", chat_id=CHAT_ID, photo=photo, caption=caption, parse_mode="HTML")
        if r.ok:
            return
    tg("sendMessage", chat_id=CHAT_ID, text=caption, parse_mode="HTML")


def load_seen():
    if os.path.exists(SEEN_FILE):
        with open(SEEN_FILE) as f:
            return set(json.load(f)), True
    return set(), False


def save_seen(seen):
    with open(SEEN_FILE, "w") as f:
        json.dump(sorted(seen)[-5000:], f)


def run_once():
    seen, existed = load_seen()
    session = new_session()
    sent = 0
    for s in SEARCHES:
        try:
            session, items = fetch(session, s)
        except Exception as e:
            print(f"[{s['name']}] errore: {e}")
            continue
        for it in items:
            iid = it["id"]
            if iid in seen:
                continue
            seen.add(iid)
            if not existed:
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
    save_seen(seen)
    if not existed:
        tg("sendMessage", chat_id=CHAT_ID, text="✅ Bot Vinted attivo. Da ora ricevi i nuovi annunci.")
    print(f"Fatto. Notifiche inviate: {sent}")


if __name__ == "__main__":
    if not TOKEN or not CHAT_ID:
        raise SystemExit("Imposta TELEGRAM_TOKEN e TELEGRAM_CHAT_ID")
    if os.environ.get("LOOP") == "1":
        while True:
            run_once()
            time.sleep(LOOP_SECONDS)
    else:
        run_once()
