"""Agente ELO Rating
Legge i risultati dai database Notion degli agenti (badminton, judo, lotta, scherma, squash,
tennistavolo, vela, tennis ATP e WTA…), calcola i dati
e rigenera index.html (l'app ELO Rating) a partire da template.html,
più previsioni.html (l'app ELO Previsioni) da template_previsioni.html.

Uso:  python agente_elo.py           -> aggiornamento completo (serve NOTION_TOKEN)
      python agente_elo.py --prova   -> legge Notion ma NON scrive index.html
"""
import csv, datetime, html.parser, json, os, re, sys, time, urllib.request, urllib.error
import collections, difflib, itertools, unicodedata

# ATTENZIONE: questo file alimenta anche l'app Results (cartella risultati/).
# Quando lo modifichi parti SEMPRE dalla versione su GitHub e non togliere le parti marcate "Results".
try:   # app Results (risultati/): usa le stesse righe lette qui, nessuna lettura in più
    import risultati
except Exception as e:  # pragma: no cover
    print(f"Modulo risultati.py non disponibile ({e}): l'app Results non verrà aggiornata.")
    risultati = None

try:
    from zoneinfo import ZoneInfo
    ROMA = ZoneInfo("Europe/Rome")
except Exception:  # pragma: no cover
    ROMA = None

NOTION_TOKEN = os.environ.get("NOTION_TOKEN", "").strip()
NOTION_VERSION = "2022-06-28"
PROVA = "--prova" in sys.argv

# ID dei database Notion (dalla pagina "⚙️ Agenti")
DB = {
    "badminton":    "4b3d72bd6b48466395954d0f6ca06308",
    "judo":         "410f48c9aad9807dbf98dbe62d1098ff",
    "wrestling":    "40ef48c9aad980cd99cddb408b9511c1",
    "scherma":      "bad38844495d474ea78c1ae2e8ef8c87",
    "squash":       "40ef48c9aad980dba869dddc0c5ed879",
    "tennistavolo": "41df48c9aad9819f90e9fed635bcf84a",
    "vela":         "41bf48c9aad98176aeb3d4c671fd9089",
    "shooting":     "425f48c9aad981e68f6efec177da0173",
    "taekwondo":    "426f48c9aad9818c9dc6d6a5908e9938",
    "climbing":     "429f48c9aad981718482e8e0be44abd2",
    "pentathlon":   "42bf48c9aad981fea45dd79973e6aad4",
    "equestrian":   "42ff48c9aad981a5ab64e84473821dd4",
    "bmx":          "430f48c9aad981518948e025219212eb",
    "canoe":        "431f48c9aad9814d8ebdde155bcfc8dd",
    "weightlifting": "430f48c9aad981aca762e44bb3ca8c8e",
    "archery":      "42af48c9aad981d397fff87ba2cf51f3",
    "beachvolley":  "436f48c9aad981a4a3bde58868a7b657",
    "surfing":      "436f48c9aad981b3b268e19f794e574c",
    "mtb":          "437f48c9aad981cbb644db9e06d5eca7",
    "track":        "437f48c9aad9815eba66dd9cb821f464",
    "triathlon":    "437f48c9aad98191bb62fca629b279f2",
    "trampoline":   "438f48c9aad98107a30ccaaee203293d",
    "road":         "439f48c9aad98121be00fe3f47541ac7",
    "rowing":       "43df48c9aad98189b3cee5263fe4ab03",
    "diving":       "43ff48c9aad98183b720d57cd2dd73e7",
    "gymnastics":   "43ff48c9aad981fd9864eb9a9e04a221",
    "skateboarding": "443f48c9aad981c4b54eca42a882ff01",
    "bmxfreestyle": "444f48c9aad9813fb120dead4f60f6be",
    "canoesprint":  "444f48c9aad9814f85a0ff3ea852dff7",
    "tennis_atp":   "438f48c9aad981cf96f1fa74d55b3e9a",   # ATP e WTA insieme formano lo sport "tennis"
    "tennis_wta":   "438f48c9aad9810b8740dd498722b99a",
}

# Pugilato: nessun agente risultati, si usano i database "Risultati A" e "Risultati B" di OlympicHUB
DB_BOXING = ["2caf48c9aad980bd88e2f102b48ea20a", "2cbf48c9aad98045aaf2d209eaa8f250"]

# Results: database "Athletes 2" (OlympicHUB) per le date di nascita
DB_ATHLETES2 = "439f48c9aad98117b41ad14f9c07765a"

# Results: database "Agente Boxing" (l'ELO del pugilato usa boxing_incontri.csv)
DB_AGENTE_BOXING = "42af48c9aad981339f8ff04aa41068e3"

# Results: agenti letti solo per l'app Results (finché non entrano nell'ELO, cioè nel dizionario DB qui sopra)
DB_SOLO_RESULTS = {
    "rhythmic": "441f48c9aad9812f9fc0ddbcefdefd62",   # Agente Gym Rhythmic
}

# ---------------------------------------------------------------- Notion

def notion_get(path):
    req = urllib.request.Request(f"https://api.notion.com/v1/{path}", headers={
        "Authorization": f"Bearer {NOTION_TOKEN}", "Notion-Version": NOTION_VERSION})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def notion_query(db_id, filtro=None):
    """Tutte le righe di un database Notion (100 per volta), con un filtro facoltativo."""
    url = f"https://api.notion.com/v1/databases/{db_id}/query"
    rows, cursor, tentativi = [], None, 0
    while True:
        body = {"page_size": 100}
        if filtro:
            body["filter"] = filtro
        if cursor:
            body["start_cursor"] = cursor
        req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST", headers={
            "Authorization": f"Bearer {NOTION_TOKEN}", "Notion-Version": NOTION_VERSION,
            "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                data = json.load(r)
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 504) and tentativi < 6:
                tentativi += 1
                time.sleep(2 * tentativi)
                continue
            msg = e.read().decode(errors="replace")[:300]
            raise SystemExit(f"Errore Notion {e.code} sul database {db_id}: {msg}\n"
                             "Controlla che la connessione 'Agente ELO' sia collegata alla pagina Agenti.")
        tentativi = 0
        rows += data.get("results", [])
        if not data.get("has_more"):
            return rows
        cursor = data.get("next_cursor")
        time.sleep(0.35)  # Notion: massimo ~3 richieste al secondo


def notion_page(page_id, cache={}):
    """Una singola pagina Notion (usata per i nomi degli atleti del pugilato)."""
    if page_id in cache:
        return cache[page_id]
    req = urllib.request.Request(f"https://api.notion.com/v1/pages/{page_id}", headers={
        "Authorization": f"Bearer {NOTION_TOKEN}", "Notion-Version": NOTION_VERSION})
    for tentativo in range(6):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                cache[page_id] = json.load(r)
                time.sleep(0.35)
                return cache[page_id]
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 504):
                time.sleep(2 * (tentativo + 1))
                continue
            cache[page_id] = None
            return None
    cache[page_id] = None
    return None


def rel_ids(page, name):
    p = page.get("properties", {}).get(name) or {}
    return [x.get("id", "") for x in p.get("relation") or []]


def page_title(page):
    for p in (page or {}).get("properties", {}).values():
        if p.get("type") == "title":
            return "".join(x.get("plain_text", "") for x in p.get("title") or [])
    return ""


def val(page, name):
    """Valore di una proprietà come testo."""
    p = page.get("properties", {}).get(name)
    if not p:
        return ""
    t = p.get("type")
    v = p.get(t)
    if t in ("title", "rich_text"):
        return "".join(x.get("plain_text", "") for x in v or [])
    if t in ("select", "status"):
        return (v or {}).get("name", "")
    if t == "multi_select":
        return ", ".join(x.get("name", "") for x in v or [])
    if t == "number":
        if v is None:
            return ""
        return str(int(v)) if float(v).is_integer() else str(v)
    if t == "date":
        return ((v or {}).get("start") or "")[:10]
    if t in ("url", "email", "phone_number"):
        return v or ""
    if t == "formula":
        f = v or {}
        x = f.get(f.get("type"))
        return "" if x is None else str(x)
    return ""


def righe_incontri(sport, pages):
    """Converte le pagine Notion nei 14 campi usati dal calcolo:
    data, torneo, livello, gender, gruppo, turno, vincitore, p1, noc1, id1, p2, noc2, id2, score"""
    out = []
    for pg in pages:
        g = lambda n: val(pg, n)
        if sport == "judo":
            r = [g("Data"), g("Torneo"), g("Tipo Torneo"), g("Gender"), g("Categoria"), g("Turno"), g("Winner"),
                 g("Player 1"), g("NOC 1"), g("ID IJF 1"), g("Player 2"), g("NOC 2"), g("ID IJF 2"), g("Score")]
        elif sport == "badminton":
            r = [g("Data"), g("Torneo"), g("Categoria"), g("Gender"), g("Disciplina"), g("Turno"), "",
                 g("Player 1"), g("NOC 1"), g("ID BWF 1"), g("Player 2"), g("NOC 2"), g("ID BWF 2"), g("Score")]
        elif sport == "scherma":
            if g("Gara") == "Squadre":   # prove a squadre: conta la nazione
                r = [g("Data"), g("Torneo"), g("Livello"), g("Gender"), g("Arma") + " Team", g("Turno"), "",
                     g("NOC 1"), g("NOC 1"), "T-" + g("NOC 1"), g("NOC 2"), g("NOC 2"), "T-" + g("NOC 2"), g("Score")]
            elif g("Gara") == "Individuale":
                r = [g("Data"), g("Torneo"), g("Livello"), g("Gender"), g("Arma"), g("Turno"), "",
                     g("Player 1"), g("NOC 1"), g("ID FIE 1"), g("Player 2"), g("NOC 2"), g("ID FIE 2"), g("Score")]
            else:
                continue
        elif sport == "wrestling":
            r = [g("Data"), g("Torneo"), g("Tipo Torneo"), g("Gender"), f'{g("Stile")} {g("Categoria")}', g("Turno"),
                 g("Vincitore"), g("Player 1"), g("NOC 1"), g("ID UWW 1"), g("Player 2"), g("NOC 2"), g("ID UWW 2"),
                 g("Score")]
        elif sport == "tennistavolo":  # il vincitore è sempre Player 1
            r = [g("Data"), g("Torneo"), g("Categoria"), g("Gender"), g("Disciplina"), g("Turno"), g("Player 1"),
                 g("Player 1"), g("NOC 1"), g("ID ITTF 1"), g("Player 2"), g("NOC 2"), g("ID ITTF 2"), g("Score")]
        elif sport == "squash":
            r = [g("Data"), g("Torneo"), "", g("Gender"), g("Gender"), g("Turno"), "",
                 g("Player 1"), g("NOC 1"), "", g("Player 2"), g("NOC 2"), "", g("Score")]
        elif sport == "vela":
            r = [g("Data fine") or g("Data inizio"), g("Evento"), g("Tipo Evento"), g("Classe"), g("Barca"),
                 g("Timoniere"), g("Prodiere"), g("NOC"), g("ID WS 1"), g("ID WS 2"), g("Posizione"),
                 g("Barche in classifica"), g("Punti netti"), g("Note")]
        elif sport == "taekwondo":  # vincitore sempre Player 1; ID WT presente solo in parte -> riconosco dal nome
            r = [g("Data"), g("Torneo"), g("Livello"), g("Gender"), g("Categoria"), g("Turno"), g("Player 1"),
                 g("Player 1"), g("NOC 1"), "", g("Player 2"), g("NOC 2"), "", f'{g("Decisione")} {g("Score")}'.strip()]
        elif sport == "climbing":
            r = [g("Data"), g("Torneo"), g("Livello"), g("Gender"), g("Disciplina"), g("Turno"), g("Player"),
                 g("NOC"), g("ID WC"), g("Piazzamento"), g("Posizione turno"), "", "", ""]
        elif sport == "canoe":
            r = [g("Data"), g("Torneo"), g("Livello"), g("Gender"), g("Specialità"), g("Turno"), g("Atleta"),
                 g("NOC"), g("ID ICF"), g("Piazzamento finale"), g("Stato"), "", "", ""]
        elif sport == "bmx":
            r = [g("Data"), g("Torneo"), g("Livello"), g("Gender"), "", "", g("Corridore"),
                 g("NOC"), g("Data di nascita"), g("Posizione"), g("Stato"), "", "", ""]
        elif sport == "weightlifting":
            r = [g("Data"), g("Torneo"), g("Livello"), g("Gender"), g("Categoria"), g("Fascia"), g("Atleta"),
                 g("NOC"), "", g("Posizione"), g("Totale"), "", "", ""]
        elif sport == "equestrian":
            r = [g("Data"), g("Torneo"), g("Livello"), g("Disciplina"), g("Tipo"), g("Prova"), g("Cavaliere"),
                 g("NOC"), g("ID FEI"), g("Posizione"), g("Stato"), g("Cavallo"), "", ""]
        elif sport == "pentathlon":
            r = [g("Data"), g("Torneo"), g("Livello"), g("Gender"), g("Fase"), g("Gruppo"), g("Player"),
                 g("NOC"), g("ID UIPM"), g("Posizione"), g("Totale"), "", "", ""]
        elif sport == "archery":  # vincitore sempre Player 1; squadre riconosciute dalla nazione
            dec = g("Decisione")
            if dec in ("DNS", "DNF", "DSQ", "DQB") or not SCORE_PAIR.search(g("Score")):
                continue
            team = g("Tipo") != "Individuale"
            id1 = "NOC-" + g("NOC 1") if team else g("ID WA 1")
            id2 = "NOC-" + g("NOC 2") if team else g("ID WA 2")
            sc = g("Score") + (" (S.O.)" if dec == "Shoot-off" else "")
            r = [g("Data"), g("Torneo"), g("Livello"), g("Gender"), g("Categoria"), g("Turno"), g("Player 1"),
                 g("Player 1"), g("NOC 1"), id1, g("Player 2"), g("NOC 2"), id2, sc]
        elif sport == "beachvolley":  # una riga per incontro, coppia vincitrice = Coppia 1
            if g("Esito") not in ("", "Normale"):
                continue
            id1 = "/".join(x.strip() for x in g("ID VIS 1").split(",") if x.strip())
            id2 = "/".join(x.strip() for x in g("ID VIS 2").split(",") if x.strip())
            r = [g("Data"), g("Torneo"), g("Livello"), g("Gender"), g("Gender"), g("Turno"), g("Coppia 1"),
                 g("Coppia 1"), g("NOC 1"), id1, g("Coppia 2"), g("NOC 2"), id2, g("Score")]
        elif sport == "surfing":  # una riga per surfista e per heat: le heat diventano incontri a coppie più sotto
            if g("Stato") or not g("Posizione"):
                continue
            # niente ID WSL: nelle righe ISA manca, e lo stesso surfista va riconosciuto dal nome in WSL e ISA
            r = [g("Data"), g("Torneo"), g("Livello"), g("Gender"), g("Turno"), g("Heat"), g("Surfista"),
                 g("NOC"), "", g("Posizione"), g("Punteggio"), g("Ordine turno"), "", ""]
        elif sport == "mtb":
            r = [g("Data"), g("Torneo"), g("Livello"), g("Gender"), "", "", g("Corridore"),
                 g("NOC"), g("ID UCI"), g("Posizione"), g("Stato"), "", "", ""]
        elif sport == "track":
            r = [g("Data"), g("Torneo"), g("Livello"), g("Gender"), g("Specialità"), "", g("Corridore"),
                 g("NOC"), g("ID UCI"), g("Posizione"), g("Stato"), "", "", ""]
        elif sport == "diving":
            r = [g("Data"), g("Torneo"), g("Livello"), g("Gender"), g("Specialità"), "", g("Atleta"),
                 g("NOC"), "", g("Posizione"), g("Stato"), "", "", ""]
        elif sport == "gymnastics":
            if g("Fascia") == "Junior" or g("Livello") == "Mondiali Juniores":
                continue
            r = [g("Data"), g("Torneo"), g("Livello"), g("Gender"), g("Specialità"), "", g("Ginnasta"),
                 g("NOC"), g("ID FIG"), g("Posizione"), "", "", "", ""]
        elif sport == "bmxfreestyle":   # Park Elite: una riga per corridore e per gara
            r = [g("Data"), g("Torneo"), g("Livello"), g("Gender"), "Park", "", g("Corridore"),
                 g("NOC"), g("ID UCI"), g("Posizione"), g("Stato"), "", "", ""]
        elif sport == "canoesprint":    # una riga per equipaggio e per turno, come il canottaggio
            r = [g("Data"), g("Torneo"), g("Livello"), g("Gender"), g("Specialità"), g("Equipaggio"), "",
                 g("NOC"), g("ID ICF"), g("Piazzamento finale"), g("Stato"), g("Turno"), "", ""]
        elif sport == "rowing":
            r = [g("Data"), g("Torneo"), g("Livello"), g("Gender"), g("Specialità"), g("Equipaggio"), g("Barca"),
                 g("NOC"), g("ID WR"), g("Piazzamento finale"), g("Stato"), g("Turno"), "", ""]
        elif sport == "road":
            r = [g("Data"), g("Torneo"), g("Livello"), g("Gender"), g("Specialità"), g("Tappa"), g("Corridore"),
                 g("NOC"), g("ID UCI"), g("Posizione"), g("Stato"), "", "", ""]
        elif sport == "skateboarding":   # una riga per skater e per gara (Park/Street); con la posizione vale anche se poi DNS
            r = [g("Data"), g("Torneo"), g("Livello"), g("Gender"), g("Specialità"), "", g("Skater"),
                 g("NOC"), "", g("Posizione"), "" if g("Posizione") else g("Stato"), "", "", ""]
        elif sport == "trampoline":
            r = [g("Data"), g("Torneo"), g("Livello"), g("Gender"), "", "", g("Ginnasta"),
                 g("NOC"), g("ID FIG"), g("Posizione"), "", "", "", ""]
        elif sport in ("tennis_atp", "tennis_wta"):  # vincitore sempre Player 1; ogni incontro va nel totale e nella sua superficie
            if g("Esito") in ("Walkover", "Interrotto"):
                continue
            tour = "ATP" if sport == "tennis_atp" else "WTA"
            ida = "ID ATP" if tour == "ATP" else "ID TML"
            base = [g("Data"), g("Torneo"), g("Livello"), tour, tour, g("Turno"), g("Player 1"),
                    g("Player 1"), g("NOC 1"), g(ida + " 1"), g("Player 2"), g("NOC 2"), g(ida + " 2"),
                    (g("Set") or g("Score")) + (" rit." if g("Esito") == "Ritiro" else "")]
            out.append(base)
            sup = {"Cemento": "Hard", "Terra battuta": "Clay", "Erba": "Grass"}.get(g("Superficie"))
            if not sup:
                continue
            r = list(base)
            r[4] = f"{tour} {sup}"
        elif sport == "triathlon":
            r = [g("Data"), g("Torneo"), g("Livello"), g("Gender"), g("Disciplina"), g("Distanza"), g("Atleta"),
                 g("NOC"), g("Codice WT"), g("Posizione"), g("Stato"), "", "", ""]
        elif sport == "shooting":
            r = [g("Data"), g("Torneo"), g("Livello"), g("Gender"), g("Disciplina"), g("Fase"), g("Nome"),
                 g("Membri"), g("NOC"), g("ID ISSF"), g("Pos"), g("Punteggio"), g("Note"), g("ID ISSF membri")]
        else:
            continue
        out.append(r)
    return out

# ---------------------------------------------------------------- calcolo dati

def heat_a_incontri(rows):
    """Surf: ogni heat (2-4 surfisti) diventa una serie di incontri a coppie: chi si classifica meglio "batte"
    chi arriva dietro. Ogni coppia pesa 1/(surfisti-1), così una heat vale per ciascuno quanto un incontro.
    Le coppie sono in ordine tale che l'ultima sia 1° contro 2° (serve a riconoscere il vincitore della finale)."""
    heats, out = {}, []
    for f in rows:
        heats.setdefault((f[0], f[1], f[3], f[4], f[5]), []).append(f)
    for (dt, torneo, gender, turno, heat), H in heats.items():
        H = [f for f in H if f[9]]
        n = len(H)
        if n < 2 or n > 4:   # le "Night Session" con decine di surfisti non sono heat vere
            continue
        try:
            ordine = float(H[0][11]) * 100 + float(heat or 0)
        except ValueError:
            ordine = 0
        H.sort(key=lambda f: float(f[9]))
        coppie = [(a, b) for i, a in enumerate(H) for b in H[i + 1:] if float(a[9]) < float(b[9])]
        coppie.sort(key=lambda c: (-float(c[0][9]), -float(c[1][9])))
        for a, b in coppie:
            sc = f"{a[10]}–{b[10]}" if a[10] and b[10] else ""
            out.append([dt, torneo, a[2], gender, gender, turno, a[6], a[6], a[7], a[8], b[6], b[7], b[8],
                        sc, round(1 / (n - 1), 4), ordine])
    return out


OGGI = datetime.date.today().isoformat()


def con_anno(nome, data):
    """Aggiunge l'anno al nome del torneo se manca (es. "Zagreb Open" -> "Zagreb Open 2026"),
    così le edizioni di anni diversi restano tornei distinti."""
    nome = nome.strip()
    if not nome or re.search(r"(19|20)\d\d", nome) or len(data) < 4:
        return nome
    return f"{nome} {data[:4]}"


ROUND_ORDER = {
    "Round 1": 1, "Round of 128": 1, "Round of 64": 2, "Round of 32": 3, "Round of 16": 4,
    "Quarter Final": 5, "Quarter-Final": 5, "Repechage": 6, "Semi Final": 7, "Semi-Final": 7,
    "Bronze": 8, "Final": 9, "Group Stage": 1, "Qualifying Group": 0, "Qualifying Round 1": 0,
    "Qualifying Round 2": 0, "Qualifying Round 3": 0, "Qualifying Round 4": 0, "Qualification Elimination Round": 0,
    "Preliminare da 256": 0, "Preliminare da 128": 1, "Preliminare da 64": 1, "Tabellone da 128": 1.5,
    "Tabellone da 64": 2, "Tabellone da 32": 3, "Tabellone da 16": 4, "Quarti di finale": 5, "Semifinale": 7,
    "Finale 3° posto": 8, "Finale": 9, "Qualif.": 1, "A | Round 1": 1, "B | Round 1": 1, "A | Round 2": 2,
    "B | Round 2": 2, "A | Round 3": 3, "B | Round 3": 3, "Round 2": 2, "Round 3": 3, "Round 4": 4, "Round 5": 5,
    "Preliminaries": 2, "Semi": 7, "Quarter": 5, "1/16 Final": 2, "1/8 Final": 3, "1/4 Final": 5, "1/2 Final": 7, "Final 3-5": 8, "Final 3-4": 8, "Final 1-2": 9,
    "Qualificazione turno 1": 0, "Qualificazione turno 2": 0.3, "Lucky loser": 0, "Tabellone da 12": 3, "Tabellone da 18": 3,
    "Tabellone da 24": 3, "Qualificazione turno 3": 0.6, "Girone": 5, "Turno unico": 5,
}

SCORE_PAIR = re.compile(r"(\d+)\s*-\s*(\d+)")
WALKOVER = re.compile(r"\b(w/?o|walkover|walk over|forfeit|fusen|kiken|non present|dns|vfo|wdr)\b", re.I)


def winner_side(f):
    w, p1, p2, score = f[6].strip(), f[7].strip(), f[10].strip(), f[13].strip()
    if WALKOVER.search(score):
        return None
    if w:
        if w == p1:
            return 1
        if w == p2:
            return 2
    m = SCORE_PAIR.search(score)
    if m:
        a, b = int(m.group(1)), int(m.group(2))
        if a > b:
            return 1
        if b > a:
            return 2
    return None


def pool_label(sport, f):
    gender, pool = f[3].strip(), f[4].strip()
    if sport == "scherma":
        return f"{pool} {'M' if gender == 'Men' else 'F'}"
    if sport == "judo":
        return f"{'M' if gender == 'Men' else 'F'} {pool}"
    if sport == "squash":
        return "Men" if gender == "Men" else "Women"
    return pool


def entity_key(name, id_):
    id_ = id_.strip()
    if id_:
        return "id:" + "/".join(sorted(p.strip() for p in id_.split("/") if p.strip()))
    return "nm:" + name.strip().upper()


def build_incontri(sport, rows):
    pools, tourns, rounds, ents = {}, {}, {}, {}
    pool_l, tourn_l, round_l, ent_list, matches, seen, skipped = [], [], [], [], [], set(), 0
    ordini = []

    def idx(d, k, lst):
        if k not in d:
            d[k] = len(d)
            lst.append(k)
        return d[k]

    for f in rows:
        if len(f) not in (14, 15, 16) or not f[0]:
            skipped += 1
            continue
        side = winner_side(f)
        if side is None:
            skipped += 1
            continue
        dedup = (f[0], f[1], f[4], f[5], f[9], f[12], f[7], f[10])
        if dedup in seen:
            skipped += 1
            continue
        seen.add(dedup)
        k1, k2 = entity_key(f[7], f[9]), entity_key(f[10], f[12])
        if k1 == k2:
            skipped += 1
            continue
        for k, nm, noc in ((k1, f[7], f[8]), (k2, f[10], f[11])):
            if k not in ents:
                ents[k] = len(ent_list)
                ent_list.append([nm.strip(), noc.strip()])
            else:
                old = ent_list[ents[k]]
                ent_list[ents[k]] = [nm.strip() or old[0], noc.strip() or old[1]]
        w, l = (ents[k1], ents[k2]) if side == 1 else (ents[k2], ents[k1])
        lvl = f[2].strip()
        if sport == "squash":
            n = f[1].lower()
            lvl = "Mondiali" if "world championships" in n else "Tour Finals" if "tour finals" in n else "PSA World Tour"
        p = idx(pools, pool_label(sport, f), pool_l)
        t = idx(tourns, (con_anno(f[1], f[0]), lvl), tourn_l)
        r = idx(rounds, f[5].strip(), round_l)
        dt = min(f[0][:10], OGGI)   # una data nel futuro (es. fine della finestra di gara) diventa oggi
        m = [dt, p, t, r, w, l, f[13].strip()]
        if len(f) >= 15 and f[14] != 1:
            m.append(f[14])   # peso dell'incontro (surf: coppia all'interno di una heat)
        matches.append(m)
        ordini.append(f[15] if len(f) == 16 else None)
    rr = [ROUND_ORDER.get(x, 5) for x in round_l]
    # ordine: data, poi turno (per il surf l'ordine vero di turno e heat dentro ogni gara)
    chiavi = [(m[0], o if o is not None else rr[m[3]] * 100, i) for i, (m, o) in enumerate(zip(matches, ordini))]
    matches = [matches[k[2]] for k in sorted(chiavi)]
    print(f"  {sport}: {len(matches)} incontri, {len(ent_list)} atleti, scartati {skipped}")
    return {"pools": pool_l, "tournaments": [list(t) for t in tourn_l], "rounds": round_l,
            "athletes": ent_list, "matches": matches, "skipped": skipped}


_VELA_TR = str.maketrans({"ø": "o", "Ø": "O", "ł": "l", "Ł": "L", "æ": "ae", "Æ": "AE", "ß": "ss", "đ": "d",
                          "Đ": "D", "ı": "i", "œ": "oe", "Œ": "OE", "þ": "th", "ð": "d"})


def _vela_tok(name):
    """Nome -> insieme di parole confrontabili: senza accenti, maiuscole, ordine e trattini; ö/oe, ü/ue, ä/ae uguali.
    I caratteri rovinati dalla codifica (ï¿½) diventano '?' (jolly)."""
    n = name.replace("ï¿½", "?").replace("\ufffd", "?").translate(_VELA_TR)
    n = unicodedata.normalize("NFKD", n).encode("ascii", "ignore").decode().upper()
    n = n.replace("OE", "O").replace("UE", "U").replace("AE", "A")
    return tuple(sorted(t for t in re.split(r"[^A-Z?]+", n) if t and t != "DR"))


def _vela_unioni():
    """Righe 'vela: Nome = Altro nome' di unioni.txt (le stesse dell'app Results)."""
    out = []
    try:
        for r in open("unioni.txt", encoding="utf-8"):
            m = re.match(r"\s*vela\s*:\s*(.+?)\s*=\s*(.+?)\s*$", r, re.I)
            if m and not r.lstrip().startswith("#"):
                out.append((_vela_tok(m.group(1)), _vela_tok(m.group(2))))
    except FileNotFoundError:
        pass
    return out


def _vela_unisci(nomi):
    """nomi: {(noc, parole): {classi}} -> {(noc, parole): chiave comune}. Stessa nazione e stessa classe:
    1) nomi uguali a meno di accenti/maiuscole/ordine; 2) caratteri rovinati (jolly) con un solo nome compatibile;
    3) un nome contenuto in un altro più lungo (secondo nome o secondo cognome in più), se i nomi lunghi
       candidati sono tra loro compatibili (es. 'Maxime JONKER' = 'Maxime VAN DE WERKEN - JONKER')."""
    import difflib
    padre = {k: k for k in nomi}

    def trova(k):
        while padre[k] != k:
            padre[k] = padre[padre[k]]
            k = padre[k]
        return k

    def unisci(a, b):
        a, b = trova(a), trova(b)
        if a != b:
            padre[max(a, b)] = min(a, b)
    per_noc = collections.defaultdict(list)
    for k in nomi:
        per_noc[k[0]].append(k)
    for noc, ks in per_noc.items():
        for a in ks:
            ta = a[1]
            if "?" in "".join(ta):                                   # jolly
                rx = [re.compile("^" + t.replace("?", "[A-Z]{0,2}") + "$") for t in ta]
                cand = [b for b in ks if b != a and len(b[1]) == len(ta) and "?" not in "".join(b[1])
                        and all(any(r.match(t) for t in b[1]) for r in rx) and nomi[a] & nomi[b]]
                if len(cand) == 1:
                    unisci(a, cand[0])
                continue
            if len(ta) < 2:
                continue
            cand = [b for b in ks if len(b[1]) > len(ta) and set(ta) <= set(b[1]) and nomi[a] & nomi[b]
                    and "?" not in "".join(b[1])
                    and not (set(b[1]) - set(ta)) & {"JR", "SR", "JUNIOR", "SENIOR", "II", "III"}]   # padre e figlio

            def compat(x, y):
                dx, dy = set(x[1]) - set(y[1]), set(y[1]) - set(x[1])
                if not dx or not dy:
                    return True
                return len(dx) == len(dy) == 1 and difflib.SequenceMatcher(None, dx.pop(), dy.pop()).ratio() >= .6
            if cand and all(compat(x, y) for i, x in enumerate(cand) for y in cand[i + 1:]):
                for b in cand:
                    unisci(a, b)
    for x, y in _vela_unioni():                                   # unioni a mano (unioni.txt)
        kx = [k for k in nomi if k[1] == x]
        ky = [k for k in nomi if k[1] == y]
        for a in kx:
            for b in ky:
                unisci(a, b)
    return {k: trova(k) for k in nomi}


def build_vela(rows):
    pools, tourns, ents, ent_list, pool_l, tourn_l, events, skipped = {}, {}, {}, [], [], [], {}, 0
    buone, nomi, grafie = [], collections.defaultdict(set), collections.defaultdict(collections.Counter)
    for f in rows:
        if len(f) != 14 or not f[0] or not f[10] or "mai partita" in f[13].lower():
            skipped += 1
            continue
        name = " ".join(f[4].split()) or " / ".join(x for x in (f[5].strip(), f[6].strip()) if x)
        kk = (f[7].strip(), _vela_tok(name))
        nomi[kk].add(f[3])
        grafie[kk][name] += 1
        buone.append((f, kk))
    mappa = _vela_unisci(nomi)
    tot = collections.defaultdict(collections.Counter)
    for kk, c in grafie.items():
        tot[mappa[kk]].update(c)

    def bello(c):                                                # grafia da mostrare: niente caratteri rovinati,
        return max(c, key=lambda n: ("ï¿½" not in n and "\ufffd" not in n, c[n],   # la più usata, con accenti
                                     any(ord(ch) > 127 for ch in n), any(ch.islower() for ch in n)))
    print(f"  vela: {len(grafie)} grafie di nomi -> {len(tot)} barche dopo le unioni")
    for f, kk in buone:
        k = mappa[kk]
        if k not in ents:
            ents[k] = len(ent_list)
            ent_list.append([bello(tot[k]), f[7].strip()])
        if f[3] not in pools:
            pools[f[3]] = len(pool_l)
            pool_l.append(f[3])
        tk = (f[1].strip(), f[2].strip())
        if tk not in tourns:
            tourns[tk] = len(tourn_l)
            tourn_l.append(list(tk))
        ev = events.setdefault((f[0][:10], pools[f[3]], tourns[tk]), {})
        if ents[k] in ev:
            skipped += 1
            continue
        ev[ents[k]] = int(float(f[10]))
    evl = [[d, p, t, sorted(([a, pos] for a, pos in res.items()), key=lambda x: x[1])]
           for (d, p, t), res in sorted(events.items()) if len(res) >= 2]
    print(f"  vela: {len(evl)} regate, {len(ent_list)} barche, scartati {skipped}")
    return {"pools": pool_l, "tournaments": tourn_l, "rounds": [], "athletes": ent_list,
            "matches": [], "events": evl, "skipped": skipped}

def build_shooting(rows):
    """Classifica finale di ogni gara ISSF: prima i finalisti (ordine della finale),
    poi gli altri nell'ordine della qualificazione. Campi: 0 data, 1 torneo, 2 livello, 3 gender,
    4 disciplina, 5 fase, 6 nome, 7 membri, 8 noc, 9 id, 10 pos, 11 punteggio, 12 note, 13 id membri"""
    G = {"Men": "M", "Women": "F", "Mixed": "X"}
    comps, skipped = {}, 0
    for f in rows:
        if len(f) != 14 or not f[0] or not f[10]:
            skipped += 1
            continue
        team = f[3] == "Mixed"
        name = (" / ".join(sorted(x.strip() for x in f[7].split("/"))) if team and f[7] else f[6]).strip()
        if not name:
            skipped += 1
            continue
        c = comps.setdefault((f[1].strip(), f[3], f[4].strip()), {"date": f[0][:10], "lvl": f[2].strip(), "q": {}, "f": {}})
        c["date"] = max(c["date"], f[0][:10])
        (c["f"] if f[5] == "Finale" else c["q"])[name.upper()] = (int(float(f[10])), name, f[8].strip())
    pools, tourns, ents, ent_list, pool_l, tourn_l, evl = {}, {}, {}, [], [], [], []
    for (torneo, gender, disc), c in sorted(comps.items(), key=lambda x: x[1]["date"]):
        order = sorted(c["f"].items(), key=lambda x: x[1][0])
        order += sorted(((k, v) for k, v in c["q"].items() if k not in c["f"]), key=lambda x: x[1][0])
        if len(order) < 2:
            continue
        pk = f"{G.get(gender, gender)} · {disc}"
        if pk not in pools:
            pools[pk] = len(pool_l)
            pool_l.append(pk)
        tk = (torneo, c["lvl"])
        if tk not in tourns:
            tourns[tk] = len(tourn_l)
            tourn_l.append(list(tk))
        res = []
        for pos, (k, (_, name, noc)) in enumerate(order, 1):
            if k not in ents:
                ents[k] = len(ent_list)
                ent_list.append([name, noc])
            res.append([ents[k], pos])
        evl.append([c["date"], pools[pk], tourns[tk], res])
    print(f"  shooting: {len(evl)} gare, {len(ent_list)} tiratori/squadre, scartati {skipped}")
    return {"pools": pool_l, "tournaments": tourn_l, "rounds": [], "athletes": ent_list,
            "matches": [], "events": evl, "skipped": skipped}

BOX_POS = {"1": 1, "2": 2, "3": 3, "SF": 3, "QF": 5, "R16": 9, "R32": 17, "R64": 33}
# Categorie di peso del pugilato (World Boxing): servono a riconoscere le righe del pugilato dalla Disciplina
BOX_KG = {"Men's": {"50", "55", "60", "65", "70", "75", "80", "85", "90", "+90"},
          "Women's": {"48", "51", "54", "57", "60", "65", "70", "75", "80", "+80"}}
NON_BOXE = ("iwf", "ewf", "🏋", "weight", "judo", "tae", "🥋", "🙅", "wtt", "aquatics", "fencing", "open")


def is_box_disc(d):
    m = re.fullmatch(r"(Men's|Women's) (\+?\d+)kg", (d or "").strip())
    return bool(m) and m.group(2) in BOX_KG[m.group(1)]


def boxing_level(ev):
    e = ev.lower()
    if "worldcup" in e or "world cup" in e:
        return "Finale di Coppa del Mondo" if "final" in e else "Coppa del Mondo"
    if "wb" in e or "iba" in e:
        return "Mondiali"
    if "🇪🇺" in ev or any(x in e for x in ("asian", "euro", "afric", "panam", "pan-am", "ocean")):
        return "Campionati continentali"
    if any(x in e for x in ("games", "meg", "ag20", "cwg")):
        return "Giochi continentali"
    return "Altri tornei"


def boxing_filter(db_id):
    """Chiede a Notion solo le righe con una categoria di peso del pugilato (colonna Disciplina)."""
    try:
        props = notion_get(f"databases/{db_id}").get("properties", {})
    except Exception as e:
        print(f"  pugilato: schema non leggibile per {db_id} ({e})")
        return None
    pr = props.get("Disciplina") or {}
    if pr.get("type") != "select":
        return None
    cond = [{"property": "Disciplina", "select": {"equals": o["name"]}}
            for o in pr["select"].get("options", []) if is_box_disc(o["name"])]
    if not cond:
        return None
    return {"or": cond[:100]} if len(cond) > 1 else cond[0]


def righe_boxing():
    """Righe pugilato da Risultati A e B: data, evento, livello, disciplina, atleta, noc, posizione."""
    pages = []
    for db in DB_BOXING:
        filtro = boxing_filter(db)
        if filtro:
            pages += notion_query(db, filtro)
    rows, best = [], {}
    for pg in pages:
        sport, ev, disc = val(pg, "Sport"), val(pg, "Evento"), val(pg, "Disciplina")
        if sport not in ("", "Boxing") or not is_box_disc(disc) or not ev:
            continue
        if sport != "Boxing" and any(x in ev.lower() for x in NON_BOXE):
            continue
        if val(pg, "CAT") in ("Youth", "Junior", "U23"):
            continue
        res = val(pg, "Result").strip().upper()
        pos = BOX_POS.get(res) or (int(res) if res.isdigit() and int(res) in (5, 9, 17, 33) else None)
        ids = rel_ids(pg, "Athlete")
        anno, mese = val(pg, "Anno"), val(pg, "Mese")
        if not pos or not ids or not anno:
            continue
        data = f"{anno}-{int(mese):02d}-15" if mese else f"{anno}-07-01"
        k = (ev, disc, ids[0])
        if k not in best or pos < best[k][-1]:
            best[k] = [data, ev, boxing_level(ev), disc, ids[0], pos]
    for data, ev, lvl, disc, aid, pos in best.values():
        ap = notion_page(aid)
        name = val(ap, "Cognome e Nome") if ap else ""
        name = name or page_title(ap) or aid
        noc = re.sub(r"[^A-Z]", "", val(ap, "NOC") if ap else "")[-3:]
        rows.append([data, ev, lvl, disc, name.strip(), noc, pos])
    return rows


def build_boxing(rows):
    pools, tourns, ents, ent_list, pool_l, tourn_l, events = {}, {}, {}, [], [], [], {}
    for data, ev, lvl, disc, name, noc, pos in rows:
        k = name.upper()
        if k not in ents:
            ents[k] = len(ent_list)
            ent_list.append([name, noc])
        elif noc:
            ent_list[ents[k]][1] = noc
        if disc not in pools:
            pools[disc] = len(pool_l)
            pool_l.append(disc)
        if (ev, lvl) not in tourns:
            tourns[(ev, lvl)] = len(tourn_l)
            tourn_l.append([ev, lvl])
        events.setdefault((data, pools[disc], tourns[(ev, lvl)]), {})[ents[k]] = pos
    evl = [[d, p, t, sorted(([a, pos] for a, pos in res.items()), key=lambda x: x[1])]
           for (d, p, t), res in sorted(events.items()) if len(res) >= 2]
    print(f"  pugilato: {len(evl)} tornei/categorie, {len(ent_list)} pugili")
    return {"pools": pool_l, "tournaments": tourn_l, "rounds": [], "athletes": ent_list,
            "matches": [], "events": evl, "skipped": 0}

def build_climbing(rows):
    """Una gara = torneo + sesso + disciplina; classifica = piazzamento finale di ogni atleta.
    Campi: 0 data, 1 torneo, 2 livello, 3 gender, 4 disciplina, 5 turno, 6 nome, 7 noc, 8 id, 9 piazzamento"""
    comps, skipped = {}, 0
    for f in rows:
        if not f[0] or not f[9] or not (f[8] or f[6]):
            skipped += 1
            continue
        c = comps.setdefault((f[1].strip(), f[3], f[4]), {"date": f[0][:10], "lvl": f[2].strip(), "res": {}})
        c["date"] = max(c["date"], f[0][:10])
        k = f[8] or f[6].upper()
        pos = int(float(f[9]))
        if k not in c["res"] or pos < c["res"][k][0]:
            c["res"][k] = (pos, f[6].strip(), f[7].strip())
    pools, tourns, ents, ent_list, pool_l, tourn_l, evl = {}, {}, {}, [], [], [], []
    for (torneo, gender, disc), c in sorted(comps.items(), key=lambda x: x[1]["date"]):
        if len(c["res"]) < 2:
            continue
        pk = f"{gender}'s {disc}"
        if pk not in pools:
            pools[pk] = len(pool_l)
            pool_l.append(pk)
        tk = (torneo, c["lvl"])
        if tk not in tourns:
            tourns[tk] = len(tourn_l)
            tourn_l.append(list(tk))
        res = []
        for k, (pos, name, noc) in sorted(c["res"].items(), key=lambda x: x[1][0]):
            if k not in ents:
                ents[k] = len(ent_list)
                ent_list.append([name, noc])
            res.append([ents[k], pos])
        evl.append([c["date"], pools[pk], tourns[tk], res])
    print(f"  climbing: {len(evl)} gare, {len(ent_list)} atleti, scartati {skipped}")
    return {"pools": pool_l, "tournaments": tourn_l, "rounds": [], "athletes": ent_list,
            "matches": [], "events": evl, "skipped": skipped}

def _tok_nome(n):
    n = unicodedata.normalize("NFKD", n).encode("ascii", "ignore").decode().upper()
    return " ".join(sorted(t for t in re.split(r"[^A-Z]+", n) if t))


def _eventi(gare, nome):
    """gare: {(data, pool, torneo, livello, etichetta): {chiave: (posizione o None, nome, noc)}}
    -> struttura 'events' come vela/tiro. Senza posizione = a pari merito dopo i classificati."""
    pools, tourns, ents, ent_list, pool_l, tourn_l, evl = {}, {}, {}, [], [], [], []
    nomi, nocs = collections.defaultdict(collections.Counter), {}
    for res in gare.values():
        for k, (_, nm, noc, *_r) in res.items():
            nomi[k][nm] += 1
            if noc:
                nocs[k] = noc
    for (data, pk, torneo, lvl, lab), res in sorted(gare.items(), key=lambda x: (x[0][0], x[0][2], x[0][1])):
        if len(res) < 2:
            continue
        placed = sorted(v[0] for v in res.values() if v[0] is not None)
        if pk not in pools:
            pools[pk] = len(pool_l)
            pool_l.append(pk)
        tk = (torneo, lvl)
        if tk not in tourns:
            tourns[tk] = len(tourn_l)
            tourn_l.append(list(tk))
        out = []
        for k, (p, _, _, *extra) in sorted(res.items(), key=lambda x: (x[1][0] is None, x[1][0] or 0)):
            if k not in ents:
                ents[k] = len(ent_list)
                ent_list.append([nomi[k].most_common(1)[0][0], nocs.get(k, "")])
            r = [ents[k], 1 + sum(1 for q in placed if q < p) if p is not None else len(placed) + 1]
            if extra and extra[0]:
                r.append(extra[0])          # weightlifting: Totale sollevato (kg)
            out.append(r)
        evl.append([data, pools[pk], tourns[tk], out, lab])
    print(f"  {nome}: {len(evl)} gare, {len(ent_list)} atleti")
    return {"pools": pool_l, "tournaments": tourn_l, "rounds": [], "athletes": ent_list,
            "matches": [], "events": evl}


def build_canoe(rows):
    """Una gara = torneo + specialità (K1, C1, Kayak Cross) + sesso; conta il piazzamento finale del torneo
    (le righe sono una per turno: per ogni atleta prendo il piazzamento finale). Senza piazzamento = escluso.
    Campi: 0 data, 1 torneo, 2 livello, 3 sesso, 4 specialità, 6 atleta, 7 noc, 8 id ICF, 9 piazzamento finale"""
    id_by_name = {}
    for f in rows:
        if f[8].strip():
            id_by_name.setdefault((f[7].strip(), _tok_nome(f[6])), f[8].strip())
    gare, data_t, scart = collections.defaultdict(dict), {}, 0
    for f in rows:
        if not f[0] or not f[6].strip() or f[9] in ("", None):
            scart += 1
            continue
        k = f[8].strip() or id_by_name.get((f[7].strip(), _tok_nome(f[6]))) or "nm:" + f[7].strip() + ":" + _tok_nome(f[6])
        tk = (f[1].strip(), f[4], f[3])
        data_t[tk] = max(data_t.get(tk, ""), f[0][:10])
        p = int(float(f[9]))
        old = gare[(tk, f[2].strip())].get(k)
        if old is None or p < old[0]:
            gare[(tk, f[2].strip())][k] = (p, f[6].strip(), f[7].strip())
    pool = lambda spec, sex: f"{sex}'s {spec}" if spec != "Kayak Cross" else f"{sex}'s Kayak Cross"
    ev = {(data_t[tk], pool(tk[1], tk[2]), tk[0], lvl, ""): res for (tk, lvl), res in gare.items()}
    print(f"  canoe: righe senza piazzamento finale {scart}")
    return _eventi(ev, "canoe")


def build_bmx(rows):
    """Una gara = torneo + sesso; conta la posizione finale. DNF e retrocessi (REL) senza posizione: a pari merito
    in fondo; DNS e squalificati esclusi. Il corridore è riconosciuto da nome + data di nascita.
    Campi: 0 data, 1 torneo, 2 livello, 3 sesso, 6 corridore, 7 noc, 8 nascita, 9 pos, 10 stato"""
    gare, scart = collections.defaultdict(dict), 0
    for f in rows:
        st = f[10].strip().upper()
        if not f[0] or not f[6].strip() or st in ("DNS", "DSQ") or (not f[9] and st not in ("DNF", "REL")):
            scart += 1
            continue
        k = _tok_nome(f[6]) + "|" + f[8][:10]
        p = int(float(f[9])) if f[9] not in ("", None) else None
        gare[(f[0][:10], f[3], f[1].strip(), f[2].strip(), "")][k] = (p, f[6].strip(), f[7].strip())
    print(f"  bmx: scartati {scart}")
    return _eventi(gare, "bmx")


def build_classifica(sport, rows):
    """MTB, ciclismo su pista, triathlon: una gara = torneo + prova; conta la posizione finale.
    Senza posizione ma con DNF/LAP/REL/ABD/OVL/NC = a pari merito in fondo; DNS e squalificati esclusi.
    Le squadre (pista a squadre, staffetta mista del triathlon) sono riconosciute dal nome (es. "Italy", "Japan II").
    Campi: 0 data, 1 torneo, 2 livello, 3 sesso, 4 specialità/disciplina, 5 distanza, 6 nome, 7 noc, 8 id, 9 pos, 10 stato"""
    gare, scart = collections.defaultdict(dict), 0
    for f in rows:
        st = f[10].strip().upper()
        if (not f[0] or not f[6].strip() or st in ("DNS", "DSQ")
                or (sport != "skateboarding" and re.search(r"\b(U1\d|U2[0-3]|youth|junior)\b", f[1], re.I))   # skate: Youth Olympic Games = giochi multisport
                or (f[9] in ("", None) and st not in ("DNF", "LAP", "REL", "ABD", "OVL", "NC", "OTL"))):
            scart += 1
            continue
        lvl = f[2].strip()
        if sport == "road":
            # prove olimpiche: Road Race (gare di un giorno + classifiche generali delle corse a tappe) e Time Trial
            # (cronometro di un giorno + tappe a cronometro); le classifiche generali dei grandi giri pesano di più
            pool = f"{f[3]}'s {'Time Trial' if f[4] == 'Time Trial' else 'Road Race'}"
            if f[4] == "General Classification" and re.search(r"Tour de France|Giro d.Italia|Vuelta", f[1]):
                lvl = "Grande Giro"
        elif sport == "track":
            pool = f"{f[3]}'s {f[4]}"
        elif sport in ("diving", "skateboarding"):
            pool = f"{f[3]}'s {f[4]}"
        elif sport == "gymnastics":
            pool = {"MAG Team": "Men's Team", "WAG Team": "Women's Team"}.get(f[4], f[4])
        elif sport == "triathlon":
            pool = "Mixed Relay" if "staffetta" in f[4].lower() else f[3]
        else:
            pool = f[3]
        squadra = (sport == "track" and (f[4].startswith("Team") or f[4] == "Madison")) or pool == "Mixed Relay" \
            or (sport == "gymnastics" and pool.endswith("Team"))
        if sport == "gymnastics" and squadra:
            k, f = "T:" + f[7].strip(), f[:6] + [f[7].strip()] + f[7:]   # squadra = la nazione
        else:
            k = ("T:" + _tok_nome(f[6])) if squadra else (f[8].strip() or "nm:" + f[7].strip() + ":" + _tok_nome(f[6]))
        p = int(float(f[9])) if f[9] not in ("", None) else None
        lab = f[5] if sport == "triathlon" and f[5] and f[5] != "Standard" and pool != "Mixed Relay" else ""
        if sport == "road":
            lab = "General Classification" if f[4] == "General Classification" else f[5].strip()
        gare[(f[0][:10], pool, f[1].strip(), lvl, lab)][k] = (p, f[6].strip(), f[7].strip())
    print(f"  {sport}: scartati {scart}")
    return _eventi(gare, sport)


def build_rowing(rows, sport="rowing"):
    """Canottaggio e beach sprint: una gara = torneo + specialità; conta il piazzamento finale dell'equipaggio
    (una riga per equipaggio e per turno: si tiene il piazzamento finale e la data dell'ultimo turno).
    Singolo e Solo: l'atleta. Doppi e due senza: la coppia (nomi dei due). Quattro e otto: la nazione.
    Campi: 0 data, 1 torneo, 2 livello, 3 sesso, 4 specialità, 5 equipaggio, 6 barca, 7 noc, 8 id, 9 piazz., 10 stato"""
    crew = {}
    for f in rows:
        st = f[10].strip().upper()
        if not f[0] or not f[4] or st in ("DNS", "EXC", "WD"):
            continue
        if sport == "canoesprint":                        # canoa sprint: K1/C1 l'atleta, K2/C2 la coppia, K4 la nazione
            cod = re.search(r"\b[KC]\d\b", f[4])
            cod = cod.group(0) if cod else f[4]
        else:
            cod = re.search(r"\(([^)]+)\)", f[4])
            cod = cod.group(1) if cod else f[4]
        noc = f[7].strip()
        if re.search(r"[48]", cod):                       # quattro e otto: la nazione (seconda barca a parte)
            b = f[6].strip() or noc
            n2 = re.sub(r"^[A-Z]{3}", "", b)
            k, nome = "T:" + noc + ("" if n2 in ("", "1") else n2), noc if n2 in ("", "1") else f"{noc} {n2}"
        elif re.search(r"2", cod):                        # doppio, due senza, doppio misto: la coppia
            ids = sorted(x.strip() for x in f[8].split(",") if x.strip())
            if sport == "canoesprint":                    # ID ICF spesso incompleti: la coppia si riconosce dai nomi
                ids = []
            cogn = [" ".join(w for w in a.split() if w.isupper() and len(w) > 1) or a.strip() for a in f[5].split("/")]
            k, nome = ("P:" + "/".join(ids)) if ids else "nm:" + _tok_nome(f[5]), " / ".join(cogn)
        else:                                             # singolo e solo
            k, nome = ((f[8].strip() if sport != "canoesprint" else "") or "nm:" + noc + ":" + _tok_nome(f[5])), f[5].strip()
        try:
            pf = int(float(f[9])) if f[9] not in ("", None) else None
        except ValueError:
            pf = None
        ev = (f[1].strip(), f[4].strip())
        c = crew.setdefault(ev, {}).setdefault(k, {"dt": f[0][:10], "pf": None, "nome": nome, "noc": noc, "lvl": f[2].strip()})
        c["dt"] = max(c["dt"], f[0][:10])
        if pf is not None and (c["pf"] is None or pf < c["pf"]):
            c["pf"] = pf
    gare = collections.defaultdict(dict)
    for (torneo, spec), C in crew.items():
        dt = max(c["dt"] for c in C.values())
        lvl = next(iter(C.values()))["lvl"]
        for k, c in C.items():
            gare[(dt, spec, torneo, lvl, "")][k] = (c["pf"], c["nome"], c["noc"])
    return _eventi(gare, sport)


# categorie IWF attualmente in uso (dai Mondiali 2026): le vecchie sono ricondotte alla più vicina
WL_CAT = {"Men": [60, 65, 70, 75, 85, 95, 110], "Women": [49, 53, 57, 61, 69, 77, 86]}


def wl_categoria(cat):
    g, kg = cat.split()[0], cat.split()[-1].replace("kg", "")
    if kg.startswith("+"):
        return f"{g} +{WL_CAT[g][-1]}kg"
    x = float(kg)
    best = min(WL_CAT[g], key=lambda c: (abs(c - x), -c))   # a pari distanza, la categoria più alta
    return f"{g} {best}kg"


def build_weightlifting(rows):
    """Solo senior. Una gara = torneo + categoria; conta la posizione sul Totale; chi non chiude il Totale
    è a pari merito in fondo. Atleta riconosciuto da nome + sesso (il NOC spesso manca).
    Campi: 0 data, 1 torneo, 2 livello, 3 sesso, 4 categoria, 5 fascia, 6 atleta, 7 noc, 9 pos, 10 totale"""
    gare, scart = collections.defaultdict(dict), 0
    for f in rows:
        if not f[0] or not f[6].strip() or f[5] != "Senior" or not f[4]:
            scart += 1
            continue
        k = f[3] + "|" + _tok_nome(f[6])
        p = int(float(f[9])) if f[9] not in ("", None) else None
        cat = f[4].strip()
        nuova = wl_categoria(cat)
        lab = "" if cat == nuova else f"categoria {cat.split()[-1].replace('kg', ' kg')}"
        tot = float(f[10]) if f[10] not in ("", None) else None
        tot = int(tot) if tot and tot == int(tot) else tot
        gare[(f[0][:10], nuova, f[1].strip(), f[2].strip(), lab)][k] = (p, f[6].strip(), f[7].strip(), tot)
    print(f"  weightlifting: scartati {scart} (junior o righe incomplete)")
    return _eventi(gare, "weightlifting")


def nome_prova(disc, prova, n_prove):
    """Nome breve e leggibile della prova (es. "2ª prova", "Grand Prix Freestyle"); vuoto se il torneo ha una sola prova."""
    if n_prove < 2:
        return ""
    p = prova.lower()
    if disc == "Dressage":
        if "meggle" in p:
            return "Grand Prix Special"
        if "lindt" in p:
            return "Grand Prix Freestyle"
        if "tesch" in p:
            return "Grand Prix · Nations Cup"
        if "team" in p:
            return "Finale a squadre"
        if "freestyle" in p:
            return "Grand Prix Freestyle"
        if "special" in p:
            return "Grand Prix Special"
        if "nations cup" in p:
            return "Nations Cup"
        if "world cup" in p or "grand prix" in p or "qualifier" in p:
            return "Grand Prix"
        return re.sub(r"^\S+ · ", "", prova).split(" · ")[0][:40]
    num = next((v for k, v in (("first", "1ª"), ("second", "2ª"), ("third", "3ª")) if k in p), None)
    if num:
        extra = (" · Finale individuale" if "individual final" in p
                 else " · Finale a squadre" if "team final" in p else "")
        return f"{num} prova{extra}"
    if "nations" in p and ("cup" in p or "league" in p):
        return "Nations Cup"
    if "world cup" in p:
        return "Coppa del Mondo"
    if "grand prix" in p:
        citta = next((c for k, c in (("lugano", "Lugano"), ("rotterdam", "Rotterdam"), ("saint-tropez", "Saint-Tropez"),
                                     ("nice matin", "Saint-Tropez"), ("barcelona", "Barcellona")) if k in p), "")
        return "Grand Prix" + (f" {citta}" if citta else "")
    return re.sub(r"^\S+ · ", "", prova).split(" · ")[0][:40]


def build_equestrian(rows):
    """Una gara = torneo + disciplina + prova (individuale o a squadre). Classifica = posizione;
    eliminati/ritirati/non classificati (EL, RT, RET, NC) a pari merito dopo i classificati;
    non partiti, ritirati prima (WD) e squalificati (DSQ) esclusi.
    Campi: 0 data, 1 torneo, 2 livello, 3 disciplina, 4 tipo, 5 prova, 6 cavaliere, 7 noc, 8 id FEI, 9 pos, 10 stato"""
    CUMUL = re.compile(r"^\d+C · |Individual classification of the final competition", re.I)
    def toks(n):
        n = unicodedata.normalize("NFKD", n).encode("ascii", "ignore").decode().upper()
        return frozenset(t for t in re.split(r"[^A-Z]+", n) if t)
    # cavalieri senza ID FEI: li ricollego all'ID se lo stesso nome (in qualsiasi ordine) compare con ID
    id_by_name = {}
    for f in rows:
        if f[4] == "Individuale" and f[8].strip():
            id_by_name.setdefault((f[7].strip(), toks(f[6])), f[8].strip())
    comps, skipped = {}, 0
    for f in rows:
        if not f[0] or not f[6].strip() or CUMUL.search(f[5]):
            skipped += 1
            continue
        st = f[10].strip().upper()
        if st in ("DNS", "WD", "DSQ"):
            skipped += 1
            continue
        team = f[4] == "Squadra"
        noc = f[7].strip()
        if team:
            k, name = "T-" + noc, noc
        else:
            k = f[8].strip() or id_by_name.get((noc, toks(f[6]))) or "nm:" + noc + ":" + " ".join(sorted(toks(f[6])))
            name = f[6].strip()
        pos = int(float(f[9])) if f[9] not in ("", None) and not st else None
        if pos is None and st not in ("EL", "RT", "RET", "NC"):
            skipped += 1
            continue
        c = comps.setdefault((f[1].strip(), f[3], f[4], f[5].strip()),
                             {"date": f[0][:10], "lvl": f[2].strip(), "res": {}})
        c["date"] = max(c["date"], f[0][:10])
        old = c["res"].get(k)
        val = pos if pos is not None else 10 ** 6
        if old is None or val < old[0]:     # stesso cavaliere con due cavalli: vale il risultato migliore
            c["res"][k] = (val, name, noc)
    pools, tourns, ents, ent_list, pool_l, tourn_l, evl = {}, {}, {}, [], [], [], []
    nomi = collections.defaultdict(collections.Counter)
    for c in comps.values():
        for k, (_, name, _) in c["res"].items():
            nomi[k][name] += 1
    n_prove = collections.Counter((t, d, tp) for (t, d, tp, _) in comps)
    visti = {}
    # stesso giorno: le prove nell'ordine del loro numero (S1, S2, S3 / D01, D02…)
    ordine = lambda x: (x[1]["date"], re.sub(r"\d+", lambda m: m.group().zfill(5), x[0][3]))
    for (torneo, disc, tipo, prova), c in sorted(comps.items(), key=ordine):
        res = sorted(c["res"].items(), key=lambda x: x[1][0])
        if len(res) < 2:
            continue
        placed = [v[0] for _, v in res if v[0] < 10 ** 6]
        pk = disc + (" Team" if tipo == "Squadra" else "")
        if pk not in pools:
            pools[pk] = len(pool_l)
            pool_l.append(pk)
        tk = (torneo, c["lvl"])
        if tk not in tourns:
            tourns[tk] = len(tourn_l)
            tourn_l.append(list(tk))
        out = []
        for k, (val, name, noc) in res:
            if k not in ents:
                ents[k] = len(ent_list)
                ent_list.append([nomi[k].most_common(1)[0][0], noc])
            rank = 1 + sum(1 for p in placed if p < val) if val < 10 ** 6 else len(placed) + 1
            out.append([ents[k], rank])
        lab = nome_prova(disc, prova, n_prove[(torneo, disc, tipo)])
        gia = visti.setdefault((torneo, disc, tipo), set())
        if lab in gia and disc == "Dressage" and lab == "Grand Prix":
            lab = "Grand Prix Freestyle"          # stesso concorso: la seconda prova di Coppa del Mondo è il Freestyle
        gia.add(lab)
        evl.append([c["date"], pools[pk], tourns[tk], out, lab])
    print(f"  equestrian: {len(evl)} gare, {len(ent_list)} cavalieri/squadre, scartati {skipped}")
    return {"pools": pool_l, "tournaments": tourn_l, "rounds": [], "athletes": ent_list,
            "matches": [], "events": evl, "skipped": skipped}


def build_pentathlon(rows):
    """Una gara = torneo + sesso. Classifica: finalisti nell'ordine della finale, poi gli eliminati in
    semifinale, poi quelli eliminati in qualificazione (a pari posizione nei rispettivi gruppi = pari merito).
    Campi: 0 data, 1 torneo, 2 livello, 3 gender, 4 fase, 5 gruppo, 6 nome, 7 noc, 8 id, 9 posizione, 10 totale"""
    FASI = ("Finale", "Semifinale", "Qualificazione")
    comps, skipped = {}, 0
    for f in rows:
        if not f[0] or not f[9] or f[4] not in FASI or not (f[8] or f[6]):
            skipped += 1
            continue
        c = comps.setdefault((f[1].strip(), f[3]), {"date": f[0][:10], "lvl": f[2].strip(), "ph": {x: {} for x in FASI}})
        c["date"] = max(c["date"], f[0][:10])
        k = f[8].strip() or f[6].strip().upper()
        tot = float(f[10]) if f[10] not in ("", None) else 0.0
        c["ph"][f[4]][k] = (int(float(f[9])), -tot, f[6].strip(), f[7].strip())
    pools, tourns, ents, ent_list, pool_l, tourn_l, evl = {}, {}, {}, [], [], [], []
    for (torneo, gender), c in sorted(comps.items(), key=lambda x: x[1]["date"]):
        done, order, offset = set(), [], 0
        for ph in FASI:
            items = sorted(((k, v) for k, v in c["ph"][ph].items() if k not in done), key=lambda x: (x[1][0], x[1][1]))
            for k, v in items:
                rank = offset + 1 + sum(1 for _, w in items if w[0] < v[0])
                order.append((k, rank, v[2], v[3]))
                done.add(k)
            offset += len(items)
        if len(order) < 2:
            continue
        pk = gender
        if pk not in pools:
            pools[pk] = len(pool_l)
            pool_l.append(pk)
        tk = (torneo, c["lvl"])
        if tk not in tourns:
            tourns[tk] = len(tourn_l)
            tourn_l.append(list(tk))
        res = []
        for k, rank, name, noc in order:
            if k not in ents:
                ents[k] = len(ent_list)
                ent_list.append([name, noc])
            res.append([ents[k], rank])
        evl.append([c["date"], pools[pk], tourns[tk], res])
    print(f"  pentathlon: {len(evl)} gare, {len(ent_list)} atleti, scartati {skipped}")
    return {"pools": pool_l, "tournaments": tourn_l, "rounds": [], "athletes": ent_list,
            "matches": [], "events": evl, "skipped": skipped}

# ---------------------------------------------------------------- tennis (Tennis Abstract)

ITA_TENNIS = {"Jannik Sinner", "Lorenzo Musetti", "Flavio Cobolli", "Matteo Berrettini", "Luciano Darderi",
              "Matteo Arnaldi", "Mattia Bellucci", "Francesco Passaro", "Lorenzo Sonego", "Andrea Vavassori",
              "Federico Cina", "Andrea Guerrieri", "Luca Nardi", "Jasmine Paolini", "Elisabetta Cocciaretto",
              "Lucrezia Stefanini", "Lisa Pigato", "Lucia Bronzetti"}
TOP_TENNIS = 200


class TableParser(html.parser.HTMLParser):
    def __init__(self):
        super().__init__()
        self.rows, self.row, self.cell, self.in_cell = [], None, "", False

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self.row = []
        elif tag in ("td", "th") and self.row is not None:
            self.in_cell, self.cell = True, ""

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self.row is not None and self.in_cell:
            self.row.append(" ".join(self.cell.split()))
            self.in_cell = False
        elif tag == "tr" and self.row is not None:
            if self.row:
                self.rows.append(self.row)
            self.row = None

    def handle_data(self, data):
        if self.in_cell:
            self.cell += data


def parse_tennis_abstract(page):
    """Estrae la tabella ELO dalla pagina HTML di Tennis Abstract. Restituisce (data, righe csv)."""
    p = TableParser()
    p.feed(page)
    head = next((r for r in p.rows if any(c.lower() == "player" for c in r) and any(c.lower() == "elo" for c in r)), None)
    if not head:
        raise ValueError("tabella non trovata")
    low = [c.lower() for c in head]
    col = lambda *names: next((low.index(n) for n in names if n in low), None)
    i_rank, i_pl, i_age, i_elo = col("elo rank", "rank"), col("player"), col("age"), col("elo")
    i_h, i_c, i_g = col("helo"), col("celo"), col("gelo")
    i_pk, i_pm, i_tr = col("peak elo"), col("peak month"), col("atp rank", "wta rank")
    out = []
    for r in p.rows:
        if r is head or len(r) < len(head) or not r[i_rank].isdigit():
            continue
        g = lambda i: r[i] if i is not None and i < len(r) else ""
        out.append(";".join([g(i_rank), g(i_pl), g(i_age), g(i_elo), g(i_h), g(i_c), g(i_g), g(i_pk), g(i_pm), g(i_tr)]))
        if len(out) >= TOP_TENNIS:
            break
    if len(out) < 50:
        raise ValueError(f"solo {len(out)} righe lette")
    m = re.search(r"[Ll]ast\s+update[^0-9]{0,40}(20\d\d-\d\d-\d\d)", page) or re.search(r"(20\d\d-\d\d-\d\d)", page)
    return (m.group(1) if m else datetime.date.today().isoformat()), out


def aggiorna_tennis():
    for tour in ("atp", "wta"):
        fn = f"tennis_{tour}.csv"
        try:
            req = urllib.request.Request(f"https://tennisabstract.com/reports/{tour}_elo_ratings.html",
                                         headers={"User-Agent": "Mozilla/5.0 (agente-elo)"})
            with urllib.request.urlopen(req, timeout=60) as r:
                page = r.read().decode("utf-8", errors="replace")
            data, rows = parse_tennis_abstract(page)
            with open(fn, "w", encoding="utf-8") as f:
                f.write(f"#{data}\n" + "\n".join(rows) + "\n")
            print(f"  tennis {tour.upper()}: {len(rows)} giocatori (aggiornato {data})")
        except Exception as e:  # tengo il file precedente
            print(f"  tennis {tour.upper()}: download non riuscito ({e}); uso i dati salvati")


def build_tennis():
    pools, athletes, players, updated = ["ATP", "WTA"], [], [], {}
    num = lambda x: float(x) if x else None
    for p, tour in enumerate(("atp", "wta")):
        fn = f"tennis_{tour}.csv"
        if not os.path.exists(fn):
            continue
        for line in open(fn, encoding="utf-8"):
            line = line.strip()
            if not line:
                continue
            if line.startswith("#"):
                updated[pools[p]] = line[1:]
                continue
            f = line.split(";")
            if len(f) < 10:
                continue
            athletes.append([f[1], "ITA" if f[1] in ITA_TENNIS else ""])
            players.append([p, int(f[0]), len(athletes) - 1, num(f[2]), num(f[3]), num(f[4]), num(f[5]), num(f[6]),
                            num(f[7]), f[8], int(f[9]) if f[9].isdigit() else None])
    return {"pools": pools, "tournaments": [], "rounds": [], "athletes": athletes, "matches": [],
            "players": players, "updated": updated, "skipped": 0}

# ---------------------------------------------------------------- main

# ---------------------------------------------------------------- pugilato: doppioni di nome
def _tok(n):
    n = unicodedata.normalize("NFKD", n).encode("ascii", "ignore").decode().upper()
    return [t for t in re.split(r"[^A-Z]+", n) if t]


def correggi_nomi_boxing(rows, file="boxing_correzioni.csv"):
    """1) Applica le decisioni di boxing_correzioni.csv (noc;nome_1;nome_2;decisione):
          UNISCI = nome_1 diventa nome_2; DIVERSI = sono due persone diverse, non segnalarle più.
       2) Unisce da solo i nomi della stessa nazione fatti delle stesse parole (es. "MINAKSHI Minakshi" e "Minakshi").
       3) Restituisce l'elenco delle coppie ancora sospette, da controllare a mano."""
    unisci, diversi = {}, set()
    if os.path.exists(file):
        with open(file, encoding="utf-8-sig") as f:
            for r in csv.reader(f, delimiter=";"):
                if len(r) < 4 or r[0].strip().lower() == "noc":
                    continue
                noc, a, b, dec = (x.strip() for x in r[:4])
                if dec.upper().startswith("UNISCI") and a and b:
                    unisci[(noc, a)] = b
                elif dec.upper().startswith("DIVERS"):
                    diversi.add((noc, frozenset((a, b))))
    # ricordo chi ha vinto (rosso o blu) prima di cambiare i nomi, poi riscrivo il vincitore col nome nuovo
    lato = [1 if r[6].strip() == r[7].strip() else 2 if r[6].strip() == r[10].strip() else 0 for r in rows]
    def fix(nm, noc):
        seen = set()
        while (noc, nm) in unisci and nm not in seen:
            seen.add(nm)
            nm = unisci[(noc, nm)]
        return nm
    for r in rows:
        r[7], r[10] = fix(r[7].strip(), r[8].strip()), fix(r[10].strip(), r[11].strip())
    # stessi parole, stessa nazione -> stesso atleta
    conta = collections.Counter()
    for r in rows:
        conta[(r[7], r[8])] += 1
        conta[(r[10], r[11])] += 1
    gruppi = collections.defaultdict(list)
    for (nm, noc), n in conta.items():
        gruppi[(noc, frozenset(_tok(nm)))].append((nm, n))
    auto = {}
    for (noc, ts), L in gruppi.items():
        if len(L) < 2:
            continue
        def voto(x):
            t = _tok(x[0])
            return (len(t) == len(set(t)), x[1])   # senza parole ripetute, poi più incontri
        best = max(L, key=voto)[0]
        if len(set(_tok(best))) == 1:
            best = best.split()[0].capitalize() if best.isupper() else best.split()[0]
        for nm, _ in L:
            auto[(noc, nm)] = best
    for r in rows:
        r[7] = auto.get((r[8], r[7]), r[7])
        r[10] = auto.get((r[11], r[10]), r[10])
    for r, l in zip(rows, lato):
        if l:
            r[6] = r[7] if l == 1 else r[10]
    # coppie ancora sospette
    info = collections.defaultdict(lambda: [0, set()])
    for r in rows:
        for nm, noc in ((r[7], r[8]), (r[10], r[11])):
            info[(nm, noc)][0] += 1
            info[(nm, noc)][1].add(r[4])
    per_noc = collections.defaultdict(list)
    for (nm, noc), v in info.items():
        per_noc[noc].append((nm, v))
    sosp = []
    for noc, L in per_noc.items():
        for (a, va), (b, vb) in itertools.combinations(sorted(L), 2):
            if (noc, frozenset((a, b))) in diversi:
                continue
            ta, tb = _tok(a), _tok(b)
            sa, sb = set(ta), set(tb)
            perche = None
            r = difflib.SequenceMatcher(None, " ".join(sorted(ta)), " ".join(sorted(tb))).ratio()
            if sa <= sb or sb <= sa:
                perche = "un nome contiene l'altro"
            elif r >= 0.85:
                perche = f"nomi quasi uguali ({r:.0%})"
            else:
                comuni = {t for t in sa & sb if len(t) > 3}
                ra, rb = sa - sb, sb - sa
                simile = max(difflib.SequenceMatcher(None, x, y).ratio() for x in ra for y in rb) if ra and rb else 1
                iniz = lambda X, Y: X and all(len(x) <= 2 and any(y.startswith(x) for y in Y) for x in X)
                if iniz(ra, rb) or iniz(rb, ra):
                    simile = 1   # iniziali puntate: "Q. M." = "Quincy Mensah"
                if comuni and (va[1] & vb[1]) and simile >= 0.6:
                    perche = "una parola uguale, le altre simili, stessa categoria"
            if perche:
                if vb[0] > va[0]:
                    a, va, b, vb = b, vb, a, va
                sosp.append([noc, b, vb[0], a, va[0], " · ".join(sorted(va[1] | vb[1])), perche])
    print(f"  pugilato: {len(unisci)} correzioni dal file, {sum(1 for k,v in auto.items() if k[1]!=v)} nomi uniti da soli, "
          f"{len(sosp)} coppie sospette")
    return sorted(sosp, key=lambda x: (x[6], x[0]))


def main():
    if not NOTION_TOKEN:
        raise SystemExit("Manca NOTION_TOKEN (va inserito nei Secrets del repository).")
    ora = datetime.datetime.now(ROMA) if ROMA else datetime.datetime.now()
    out = {"generated": ora.strftime("%Y-%m-%d %H:%M"), "sports": {}}
    print("Lettura Notion…")
    tennis = []
    for sport, db in DB.items():
        pages = notion_query(db)
        print(f"  {sport}: {len(pages)} righe lette")
        if risultati:   # Results
            try:
                risultati.aggiungi(sport, pages)
            except Exception as e:
                print(f"  Results: errore nella raccolta di {sport}: {e}")
        rows = righe_incontri(sport, pages)
        if sport.startswith("tennis_"):   # ATP e WTA: si calcolano insieme più sotto
            tennis += rows
            continue
        if sport == "surfing":
            rows = heat_a_incontri(rows)
        out["sports"][sport] = (build_vela(rows) if sport == "vela" else build_shooting(rows) if sport == "shooting"
                                else build_climbing(rows) if sport == "climbing"
                                else build_pentathlon(rows) if sport == "pentathlon"
                                else build_equestrian(rows) if sport == "equestrian"
                                else build_bmx(rows) if sport == "bmx"
                                else build_canoe(rows) if sport == "canoe"
                                else build_weightlifting(rows) if sport == "weightlifting"
                                else build_classifica(sport, rows) if sport in ("mtb", "road", "track", "triathlon", "trampoline", "diving", "gymnastics", "skateboarding", "bmxfreestyle")
                                else build_rowing(rows) if sport == "rowing"
                                else build_rowing(rows, "canoesprint") if sport == "canoesprint"
                                else build_incontri(sport, rows))
    if os.path.exists("boxing_incontri.csv"):
        print("Pugilato (incontri dai PDF: boxing_incontri.csv)…")
        with open("boxing_incontri.csv", encoding="utf-8") as f:
            rows = [r for r in csv.reader(f, delimiter=";")][1:]
        rows = [r for r in rows if len(r) == 14]
        simili = correggi_nomi_boxing(rows)
        out["sports"]["boxing"] = build_incontri("boxing", rows)
        out["sports"]["boxing"]["simili"] = simili
    else:
        print("Pugilato (piazzamenti da Risultati A e B)…")
        out["sports"]["boxing"] = build_boxing(righe_boxing())
    if tennis:   # tennis dagli agenti ATP e WTA (Tennis Abstract non si usa più)
        out["sports"]["tennis"] = build_incontri("tennis", tennis)
    if risultati:   # Results
        try:
            print("App Results…")
            risultati.aggiungi("boxing", notion_query(DB_AGENTE_BOXING))
            for sp_, db_ in DB_SOLO_RESULTS.items():
                if sp_ not in DB:   # se nel frattempo è entrato nell'ELO è già stato letto
                    try:
                        pg_ = notion_query(db_)
                        print(f"  Results: {sp_}: {len(pg_)} righe lette")
                        risultati.aggiungi(sp_, pg_)
                    except BaseException as e:
                        print(f"  Results: {sp_} non letto ({str(e)[:120]})")
            try:   # date di nascita dal db "Athletes 2" (serve la connessione "Agente ELO" collegata a quel db)
                n = risultati.nascite(notion_query(DB_ATHLETES2, {"property": "DOB", "date": {"is_not_empty": True}}))
                print(f"  Results: {n} date di nascita da Athletes 2")
            except BaseException as e:
                print(f"  Results: date di nascita non lette ({str(e)[:120]}). "
                      "Collega la connessione 'Agente ELO' al database 'Athletes 2' (… > Connessioni).")
            if PROVA:
                print("  Results (prova): file non scritti.")
            else:
                print("  Results aggiornata: " + risultati.scrivi(out["generated"]))
        except BaseException as e:   # l'app ELO va aggiornata comunque
            print(f"  Results: ERRORE ({e}); l'app ELO viene aggiornata lo stesso.")
    if PROVA:
        print("Modalità prova: index.html NON modificato.")
        return
    data = json.dumps(out, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    tpl = open("template.html", encoding="utf-8").read()
    if "__DATA__" not in tpl:
        raise SystemExit("template.html non contiene __DATA__")
    with open("index.html", "w", encoding="utf-8") as f:
        f.write(tpl.replace("__DATA__", data))
    print(f"index.html aggiornato ({os.path.getsize('index.html') // 1024} KB)")
    scrivi_previsioni(tpl, data)


def scrivi_previsioni(tpl, data):
    """Genera previsioni.html (app ELO Previsioni) da template_previsioni.html,
    copiandoci il motore ELO di template.html (tra //<<CORE e //CORE>>) così i due calcoli restano identici."""
    if not os.path.exists("template_previsioni.html"):
        print("template_previsioni.html assente: previsioni.html non generato.")
        return
    i, j = tpl.find("//<<CORE"), tpl.find("//CORE>>")
    if i < 0 or j < i:
        print("ATTENZIONE: template.html senza i segni //<<CORE e //CORE>>: previsioni.html non aggiornato.")
        return
    core = tpl[i:j]
    t2 = open("template_previsioni.html", encoding="utf-8").read()
    with open("previsioni.html", "w", encoding="utf-8") as f:
        f.write(t2.replace("__ELO_CORE__", core).replace("__DATA__", data))
    print(f"previsioni.html aggiornato ({os.path.getsize('previsioni.html') // 1024} KB)")


if __name__ == "__main__":
    main()
