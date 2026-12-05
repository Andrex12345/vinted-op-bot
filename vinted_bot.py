
"""
Vinted -> Telegram: tute Nike vintage e tute Nike delle squadre di calcio.
Solo completi giacca + pantalone da uomo adulto.
Filtrate tramite Google Gemini.

Env:
TELEGRAM_TOKEN
TELEGRAM_CHAT_ID
GEMINI_API_KEY

Opzionali:
GEMINI_MODEL
LOOP=1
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
GEMINI_MODEL = os.environ.get(
    "GEMINI_MODEL",
    "gemini-3.5-flash-lite"
)

WWW = "https://www.vinted.it"
API = "https://api.vinted.it/svc-catalogue/items"
SEEN_FILE = "seen.json"

LOOP_SECONDS = 600
ALERT_EVERY = 6 * 3600


# ---------------------------------------------------------------
# IMPOSTAZIONI
# ---------------------------------------------------------------

MAX_PRICE = 35
MIN_PRICE = 4

SIZES = []

HOT_MARGIN = 25
MIN_MARGIN = 0

DROP_WORN = True

MAX_PER_RUN = 20
MAX_AI_PER_RUN = 20

REQUIRE_BRAND = "nike"

PRICE_NOTES = (
    "Tute Nike vintage in nylon, acetato e poliestere: "
    "rivendita indicativa 45-55 EUR. "
    "Nike Windrunner e completi sportivi: 45-50 EUR. "
    "Nike Tech Fleece completo: 60 EUR. "
    "Nike TN completo: 60 EUR. "
    "Tute Nike da calcio: 45-55 EUR."
)


# ---------------------------------------------------------------
# RICERCHE VINTED
# ---------------------------------------------------------------

SEARCHES = [

    # NIKE VINTAGE

    {
        "name": "Nike vintage",
        "query": "tuta nike vintage",
        "resale": 47
    },
    {
        "name": "Nike anni 90",
        "query": "tuta nike anni 90",
        "resale": 50
    },
    {
        "name": "Nike anni 2000",
        "query": "tuta nike anni 2000",
        "resale": 50
    },
    {
        "name": "Nike retro tracksuit",
        "query": "nike retro tracksuit",
        "resale": 47
    },
    {
        "name": "Nike vintage tracksuit",
        "query": "nike vintage tracksuit",
        "resale": 50
    },
    {
        "name": "Nike woven",
        "query": "nike woven tracksuit",
        "resale": 47
    },
    {
        "name": "Nike nylon",
        "query": "nike nylon tracksuit",
        "resale": 47
    },
    {
        "name": "Nike polyester",
        "query": "nike polyester tracksuit",
        "resale": 47
    },
    {
        "name": "Nike color block",
        "query": "nike color block tracksuit",
        "resale": 50
    },
    {
        "name": "Nike Windrunner",
        "query": "nike windrunner tracksuit",
        "resale": 47
    },
    {
        "name": "Nike acetato",
        "query": "tuta nike acetato",
        "resale": 47
    },
    {
        "name": "Nike completo",
        "query": "completo nike",
        "resale": 47
    },
    {
        "name": "Nike Tech Fleece",
        "query": "nike tech fleece completo",
        "resale": 60
    },
    {
        "name": "Nike TN",
        "query": "tuta nike tn",
        "resale": 60
    },
    {
        "name": "Nike tracksuit set",
        "query": "nike tracksuit set",
        "resale": 47
    },
    {
        "name": "Nike jogging",
        "query": "nike jogging completo",
        "resale": 47
    },
    {
        "name": "Nike set 2 pezzi",
        "query": "nike set 2 pezzi",
        "resale": 47
    },

    # TUTE NIKE DELLE SQUADRE DI CALCIO

    {
        "name": "Barcellona Nike",
        "query": "tuta nike barcellona",
        "resale": 55
    },
    {
        "name": "Barcelona Nike",
        "query": "barcelona nike tracksuit",
        "resale": 55
    },
    {
        "name": "Inter Nike",
        "query": "tuta nike inter",
        "resale": 55
    },
    {
        "name": "PSG Nike",
        "query": "tuta nike psg",
        "resale": 55
    },
    {
        "name": "Chelsea Nike",
        "query": "tuta nike chelsea",
        "resale": 55
    },
    {
        "name": "Tottenham Nike",
        "query": "tuta nike tottenham",
        "resale": 55
    },
    {
        "name": "Atletico Madrid Nike",
        "query": "tuta nike atletico madrid",
        "resale": 55
    },
    {
        "name": "Galatasaray Nike",
        "query": "tuta nike galatasaray",
        "resale": 55
    },
    {
        "name": "Nike football tracksuit",
        "query": "nike football tracksuit",
        "resale": 55
    },
    {
        "name": "Nike football training",
        "query": "nike football training tracksuit",
        "resale": 55
    },
    {
        "name": "Nike team tracksuit",
        "query": "nike team tracksuit",
        "resale": 55
    },
]


# ---------------------------------------------------------------
# PREFILTRO GRATUITO
# ---------------------------------------------------------------

EXCLUDE = [

    # Bambini e ragazzi
    "bambino", "bambina", "bambini",
    "kids", "kid", "junior",
    "ragazzo", "ragazza", "baby", "neonato",
    "enfant", "garcon", "garçon",

    # Scarpe
    "scarpe", "scarpa", "sneaker", "sneakers",
    "air max", "shoes", "scarpini", "ciabatte",

    # Accessori
    "borsa", "zaino", "marsupio", "cappello",
    "berretto", "calze", "calzini", "guanti",

    # Altri capi
    "costume", "reggiseno", "leggings",
    "t-shirt", "maglietta",

    # Contraffazioni dichiarate
    "replica", "copia", "tarocc", "fake",
]


WOMEN_EXCLUDE = [
    "donna", "donne",
    "femminile",
    "femme",
    "women", "woman", "womens",
    "ladies",
    "girl", "girls",
    "female",
    "damen",
    "ragazza", "ragazze",
    "signora",
]


# ---------------------------------------------------------------
# CONNESSIONE
# ---------------------------------------------------------------

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0 Safari/537.36"
)

QUOTA = "QUOTA"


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

    s.headers.update({
        "User-Agent": UA,
        "Accept-Language": "it-IT,it;q=0.9"
    })

    s.get(WWW + "/", timeout=20)

    return s


def api_headers(session):

    h = {
        "Accept": "application/json, text/plain, */*",
        "Origin": WWW,
        "Referer": WWW + "/"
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
        "price_to": MAX_PRICE,
        "price_from": MIN_PRICE,
        "order": "newest_first",
        "per_page": 30,
        "page": 1
    }

    for attempt in range(2):

        r = session.get(
            API,
            params=params,
            headers=api_headers(session),
            timeout=20
        )

        if r.status_code in (401, 403) and attempt == 0:

            session = new_session()
            continue

        break

    r.raise_for_status()

    data = r.json()

    items = (
        data.get("items")
        or data.get("catalog_items")
        or []
    )

    if not items:

        print(
            f"[{search['name']}] nessun annuncio. "
            f"Chiavi: {list(data.keys())}"
        )

    return session, items


def item_url(item):

    url = item.get("url") or f"/items/{item['id']}"

    if url.startswith("http"):
        return url

    return WWW + url


def item_photo(item):

    ph = item.get("photo")

    if isinstance(ph, dict) and ph.get("url"):
        return ph["url"]

    phs = item.get("photos")

    if isinstance(phs, list) and phs:

        if isinstance(phs[0], dict):
            return phs[0].get("url")

    return None


# ---------------------------------------------------------------
# PREFILTRO
# ---------------------------------------------------------------

def has_word(text, term):

    return re.search(
        r"(?<!\w)" + re.escape(term) + r"(?!\w)",
        text
    ) is not None


def passes_prefilter(item):

    title = (item.get("title") or "").lower()

    category = " ".join(
        str(item.get(k) or "")
        for k in [
            "catalog_path",
            "catalog_title",
            "catalog_item",
            "category",
            "gender"
        ]
    ).lower()

    text = title + " " + category

    price = parse_price(item.get("price"))

    if price is None:
        return False

    if price > MAX_PRICE or price < MIN_PRICE:
        return False

    if any(has_word(text, w) for w in EXCLUDE):
        return False

    if any(has_word(text, w) for w in WOMEN_EXCLUDE):
        return False

    # Se Vinted dichiara un marchio diverso da Nike,
    # l'annuncio viene escluso.
    brand = (item.get("brand_title") or "").lower()

    if REQUIRE_BRAND and brand:

        if REQUIRE_BRAND not in brand:
            return False

    # Controllo taglia
    if SIZES:

        size = (item.get("size_title") or "").upper()

        if not any(
            sz.upper() == size or sz.upper() in size.split("/")
            for sz in SIZES
        ):
            return False

    return True


# ---------------------------------------------------------------
# GEMINI
# ---------------------------------------------------------------

def ai_evaluate(item, s, price):

    """
    Restituisce:
    - Dict con valutazione
    - QUOTA se limite Gemini raggiunto
    - None in caso di errore
    """

    parts = []

    prompt = (
        "Sei un esperto di abbigliamento sportivo Nike "
        "e completi vintage su Vinted Italia.\n"

        "Devi analizzare attentamente la fotografia "
        "e i dati dell'annuncio.\n\n"

        f"Titolo: {item.get('title', '')}\n"
        f"Prezzo: {price:.2f} EUR\n"
        f"Taglia: {item.get('size_title') or 'n/d'}\n"
        f"Marca dichiarata da Vinted: "
        f"{item.get('brand_title') or 'non disponibile'}\n"
        f"Ricerca effettuata: {s['name']}\n"

        f"Prezzi medi di rivendita: {PRICE_NOTES}\n\n"

        "Rispondi SOLO con un JSON valido con questi campi:\n"

        '- "ok": true oppure false.\n'

        '- "genere": "uomo", "donna", "bambino" oppure "incerto".\n'

        '- "marca_verificata": "nike", "altro" oppure "incerta".\n'

        '- "motivo_scarto": motivo dello scarto, massimo 5 parole.\n'

        '- "tipo": "Tech Fleece", "TN", "Windrunner", '
        '"poliestere", "tuta calcio", "felpa/cotone" oppure "altro".\n'

        '- "condizioni": "ottime", "buone", "usurate" oppure "n/d".\n'

        '- "resale": numero, stima prudente in EUR.\n'

        '- "score": intero da 1 a 10.\n'

        '- "motivo": commento breve, massimo 12 parole.\n\n'

        "REGOLE OBBLIGATORIE:\n"

        "1. Devono essere presenti sia la giacca sia i pantaloni.\n"

        "2. I due pezzi devono appartenere allo stesso completo.\n"

        "3. I due pezzi devono essere venduti insieme nello stesso annuncio.\n"

        "4. Deve essere abbigliamento maschile per uomo adulto.\n"

        "5. Scarta qualsiasi articolo femminile.\n"

        "6. Scarta qualsiasi articolo bambino, ragazzo o junior.\n"

        "7. Scarta felpe, pantaloni e giacche venduti singolarmente.\n"

        "8. Scarta completi non sportivi.\n"

        "9. Se non riesci a capire con certezza se sono presenti "
        "entrambi i pezzi o se il genere è maschile adulto, "
        "imposta ok=false.\n"

        "10. Non considerare un completo valido solo perché "
        "il titolo contiene le parole 'tuta Nike'.\n"

        "11. Non inventare la presenza di un pezzo che non si vede.\n"

        "12. Se la fotografia mostra soltanto una felpa o "
        "soltanto un pantalone, ok deve essere false.\n"

        "13. Se non è possibile verificare che giacca e pantalone "
        "siano venduti insieme, ok deve essere false.\n"

        "14. Accetta anche tute Nike vintage degli anni 90 e 2000, "
        "in nylon, acetato e poliestere.\n"

        "15. Accetta modelli Nike con strisce, bordini, inserti "
        "colorati, design retrò e stile Windrunner.\n"

        "16. Accetta anche tute da allenamento di squadre di calcio, "
        "come Barcellona, Inter, PSG, Chelsea, Tottenham, "
        "Atletico Madrid, Galatasaray e altre squadre.\n"

        "17. Anche le tute delle squadre di calcio devono essere "
        "esclusivamente Nike.\n"

        "18. Il logo della squadra NON dimostra che il marchio "
        "sia Nike.\n"

        "19. Verifica il marchio Nike attraverso lo Swoosh, "
        "l'etichetta, il titolo o i dati dell'annuncio.\n"

        "20. Se il marchio non è verificabile, "
        "imposta marca_verificata='incerta' e ok=false.\n"

        "21. Scarta Adidas, Puma, Kappa, Macron e qualsiasi "
        "altro marchio diverso da Nike.\n"

        "22. Non confondere il logo della squadra con il logo Nike.\n"

        "23. Non dichiarare autentico un articolo soltanto "
        "perché presenta un logo Nike.\n"

        "24. Imposta ok=true soltanto se tutte le condizioni "
        "sono rispettate e marca_verificata='nike'."
    )

    parts.append({
        "text": prompt
    })

    # Scarica la fotografia
    photo = item_photo(item)

    if photo:

        try:

            pr = requests.get(
                photo,
                timeout=20,
                headers={"User-Agent": UA}
            )

            if pr.ok and len(pr.content) < 4_000_000:

                mime = pr.headers.get(
                    "content-type",
                    "image/jpeg"
                ).split(";")[0]

                if mime not in (
                    "image/jpeg",
                    "image/png",
                    "image/webp",
                    "image/heic",
                    "image/heif"
                ):
                    mime = "image/jpeg"

                parts.append({
                    "inline_data": {
                        "mime_type": mime,
                        "data": base64.b64encode(
                            pr.content
                        ).decode()
                    }
                })

        except Exception as e:

            print(f"Foto non scaricata: {e}")

    body = {
        "contents": [{
            "parts": parts
        }],
        "generationConfig": {
            "responseMimeType": "application/json",
            "temperature": 0.2
        }
    }

    url = (
        "https://generativelanguage.googleapis.com/v1beta/"
        f"models/{GEMINI_MODEL}:generateContent"
    )

    try:

        r = requests.post(
            url,
            json=body,
            timeout=40,
            headers={
                "x-goog-api-key": GEMINI_KEY,
                "Content-Type": "application/json"
            }
        )

        if r.status_code == 429:

            print(f"Gemini 429: {r.text[:200]}")

            return QUOTA

        if not r.ok:

            print(
                f"Gemini errore {r.status_code}: "
                f"{r.text[:200]}"
            )

            return None

        response = r.json()

        text = (
            response["candidates"][0]
            ["content"]["parts"][0]["text"]
        )

        text = re.sub(
            r"^```(?:json)?|```$",
            "",
            text.strip(),
            flags=re.M
        ).strip()

        data = json.loads(text)

        if isinstance(data, list) and data:
            data = data[0]

        if not isinstance(data, dict):
            return None

        genere = str(
            data.get("genere", "incerto")
        ).lower().strip()

        marca = str(
            data.get("marca_verificata", "incerta")
        ).lower().strip()

        # Accettazione esclusivamente esplicita:
        # uomo adulto, marchio Nike e completo valido.
        return {
            "ok": (
                data.get("ok") is True
                and genere == "uomo"
                and marca == "nike"
            ),

            "genere": genere,

            "marca": marca,

            "scarto": str(
                data.get("motivo_scarto", "")
            )[:80],

            "tipo": str(
                data.get("tipo", "n/d")
            ),

            "condizioni": str(
                data.get("condizioni", "n/d")
            ),

            "resale": parse_price(
                data.get("resale")
            ),

            "score": int(
                data.get("score", 0) or 0
            ),

            "motivo": str(
                data.get("motivo", "")
            )[:120],
        }

    except Exception as e:

        print(f"Gemini risposta non valida: {e}")

        return None


# ---------------------------------------------------------------
# TELEGRAM
# ---------------------------------------------------------------

def tg(method, **data):

    return requests.post(
        f"https://api.telegram.org/bot{TOKEN}/{method}",
        data=data,
        timeout=20
    )


def notify(item, s, price, ai):

    resale = ai.get("resale") or s["resale"]

    margin = resale - price

    hot = "🔥 " if margin >= HOT_MARGIN else ""

    lines = [

        f"{hot}<b>{html.escape(item.get('title', ''))}</b>",

        f"💶 Prezzo: {price:.2f} €",

        f"📈 Margine: ~{margin:.0f} € "
        f"(rivendita ~{resale:.0f} €"
        + (", stima AI)" if ai.get("resale") else ")"),

        f"📏 Taglia: "
        f"{html.escape(str(item.get('size_title') or 'n/d'))}",

        f"🏷️ Marca: Nike",

        f"🤖 {html.escape(ai['tipo'])}, "
        f"condizioni {html.escape(ai['condizioni'])}, "
        f"voto {ai['score']}/10",

        f"💬 {html.escape(ai['motivo'])}"
        if ai["motivo"] else "",

        f"🔎 Ricerca: {s['name']}",

        item_url(item)
    ]

    caption = "\n".join(
        line for line in lines if line
    )[:1000]

    photo = item_photo(item)

    if photo:

        r = tg(
            "sendPhoto",
            chat_id=CHAT_ID,
            photo=photo,
            caption=caption,
            parse_mode="HTML"
        )

        if r.ok:
            return

    tg(
        "sendMessage",
        chat_id=CHAT_ID,
        text=caption,
        parse_mode="HTML"
    )


# ---------------------------------------------------------------
# STATO ANNUNCI
# ---------------------------------------------------------------

def load_state():

    base = {
        "seen": [],
        "seeded": False,
        "last_alert": 0,
        "last_quota_alert": 0
    }

    if os.path.exists(SEEN_FILE):

        with open(SEEN_FILE) as f:

            data = json.load(f)

        if isinstance(data, list):

            base["seen"] = data

            return base

        base.update(data)

    return base


def save_state(state):

    state["seen"] = sorted(
        set(state["seen"])
    )[-5000:]

    with open(SEEN_FILE, "w") as f:

        json.dump(state, f)


# ---------------------------------------------------------------
# MAIN
# ---------------------------------------------------------------

def run_once():

    state = load_state()

    seen = set(state["seen"])
    seeded = state["seeded"]

    session = new_session()

    ok_searches = 0
    errors = []

    new_ids = set()
    candidates = {}

    # Esegue tutte le ricerche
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

            if (
                seeded
                and iid not in candidates
                and passes_prefilter(it)
            ):

                candidates[iid] = (
                    it,
                    s,
                    parse_price(it.get("price"))
                )

        time.sleep(3)

    sent = 0
    ai_calls = 0
    discarded = 0

    deferred = set()

    quota_hit = False

    # Ordina gli annunci per margine potenziale
    ranked = sorted(
        candidates.items(),
        key=lambda kv: (
            kv[1][1]["resale"] - kv[1][2]
        ),
        reverse=True
    )

    for iid, (it, s, price) in ranked:

        if (
            sent >= MAX_PER_RUN
            or quota_hit
            or ai_calls >= MAX_AI_PER_RUN
        ):

            deferred.add(iid)

            continue

        # Gemini obbligatorio
        if not GEMINI_KEY:

            print(
                "Gemini non configurato: "
                "annuncio rimandato"
            )

            deferred.add(iid)

            continue

        ai = ai_evaluate(it, s, price)

        ai_calls += 1

        # Limite Gemini raggiunto
        if ai == QUOTA:

            quota_hit = True

            deferred.add(iid)

            continue

        # Errore Gemini
        if ai is None:

            print(
                f"Valutazione AI fallita: "
                f"{it.get('title')}"
            )

            deferred.add(iid)

            continue

        time.sleep(5)

        # Esclusione annunci non validi
        if not ai["ok"]:

            print(
                f"Scartato dall'AI: "
                f"{it.get('title')} "
                f"({ai['scarto']}) "
                f"Genere: {ai['genere']} "
                f"Marca: {ai['marca']}"
            )

            discarded += 1

            continue

        # Esclusione condizioni usurate
        if (
            DROP_WORN
            and ai["condizioni"].lower().startswith("usur")
        ):

            print(
                f"Scartato (usurato): "
                f"{it.get('title')}"
            )

            discarded += 1

            continue

        # Controllo margine
        if (
            ai["resale"]
            and ai["resale"] - price < MIN_MARGIN
        ):

            print(
                f"Scartato (margine basso): "
                f"{it.get('title')}"
            )

            discarded += 1

            continue

        # Invio Telegram
        notify(it, s, price, ai)

        sent += 1

    # Prima attivazione
    if ok_searches and not seeded:

        state["seeded"] = True

        tg(
            "sendMessage",
            chat_id=CHAT_ID,
            text=(
                "✅ Bot Vinted attivo.\n"
                "Da ora cerco tute Nike vintage "
                "e completi Nike delle squadre di calcio.\n"
                "Solo giacca + pantalone da uomo adulto."
            )
        )

    now = time.time()

    # Avviso limite Gemini
    if (
        quota_hit
        and now - state["last_quota_alert"] > ALERT_EVERY
    ):

        tg(
            "sendMessage",
            chat_id=CHAT_ID,
            text=(
                "⏳ Limite Gemini raggiunto: "
                "gli annunci non valutati restano "
                "da riprovare nei prossimi giri."
            )
        )

        state["last_quota_alert"] = now

    # Avviso errori Vinted
    if (
        not ok_searches
        and errors
        and now - state["last_alert"] > ALERT_EVERY
    ):

        tg(
            "sendMessage",
            chat_id=CHAT_ID,
            text=(
                "⚠️ Il bot Vinted non riesce a leggere "
                "le ricerche.\n" + errors[0][:300]
            )
        )

        state["last_alert"] = now

    # Gli annunci rimandati non vengono segnati come visti
    state["seen"] = list(
        seen | (new_ids - deferred)
    )

    save_state(state)

    print(
        f"Fatto. "
        f"Ricerche ok: {ok_searches}/{len(SEARCHES)}. "
        f"Candidati: {len(candidates)}. "
        f"Chiamate AI: {ai_calls}. "
        f"Scartati: {discarded}. "
        f"Notifiche: {sent}. "
        f"In coda: {len(deferred)}"
    )


# ---------------------------------------------------------------
# AVVIO
# ---------------------------------------------------------------

if __name__ == "__main__":

    if not TOKEN or not CHAT_ID:

        raise SystemExit(
            "Imposta TELEGRAM_TOKEN e TELEGRAM_CHAT_ID"
        )

    if os.environ.get("LOOP") == "1":

        while True:

            run_once()

            time.sleep(LOOP_SECONDS)

    else:

        run_once()
