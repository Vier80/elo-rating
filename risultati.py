"""App Results – esportazione dei risultati degli agenti.

Questo modulo NON legge Notion da solo: riceve le righe che agente_elo.py ha già letto
(una sola lettura per entrambe le app) e scrive i file dell'app Results:

    risultati/data/<sport>.json   tutti i risultati di uno sport (tutte le colonne Notion)
    risultati/data/indice.json    elenco sport + indice atleti per la ricerca globale

L'app (risultati/index.html) carica questi file e permette ricerca, filtri, scheda atleta e H2H.
Se qualcosa va storto qui, l'app ELO viene aggiornata lo stesso (gli errori sono solo segnalati).
"""
import collections, datetime, json, os, re, unicodedata

CARTELLA = os.path.join("risultati", "data")

# Proprietà Notion che non contengono dati utili da mostrare
TIPI_ESCLUSI = {"relation", "rollup", "people", "files", "created_by", "last_edited_by", "button",
                "created_time", "last_edited_time", "verification"}

# ------------------------------------------------------------------ ruoli delle colonne per sport
# t = "m" incontri (vincitore/sconfitto)  |  t = "r" classifiche (posizione)
# Una stringa = una colonna; una lista = colonne unite con uno spazio; una tupla = la prima non vuota.
M = "m"
R = "r"
SPORT = {
    "archery":      dict(t=M, name="Archery", lvl="Livello", ev=["Tipo", "Categoria"], rd="Turno",
                         p=("Player 1", "Player 2"), n=("NOC 1", "NOC 2"), i=("ID WA 1", "ID WA 2"),
                         sc=["Score", "Decisione"], win="P1"),
    "badminton":    dict(t=M, name="Badminton", lvl="Categoria", ev=["Disciplina"], rd="Turno",
                         p=("Player 1", "Player 2"), n=("NOC 1", "NOC 2"), i=("ID BWF 1", "ID BWF 2"),
                         sc=["Score"], win=None),
    "beachvolley":  dict(t=M, name="Beach Volleyball", lvl="Livello", ev=[], rd="Turno",
                         p=("Coppia 1", "Coppia 2"), n=("NOC 1", "NOC 2"), i=("ID VIS 1", "ID VIS 2"),
                         sc=["Score", "Esito"], win="P1"),
    "bmx":          dict(t=R, name="BMX Race", lvl="Livello", ev=[], ph=[], a="Corridore", i="ID UCI",
                         pos="Posizione", st="Stato"),
    "bmxfreestyle": dict(t=R, name="BMX Freestyle", lvl="Livello", ev=[], ph=[], a="Corridore", i="ID UCI",
                         pos="Posizione", st="Stato"),
    "boxing":       dict(t=M, name="Boxing", lvl="Livello", ev=["Categoria"], rd="Turno",
                         p=("Player 1", "Player 2"), n=("NOC 1", "NOC 2"), i=(None, None),
                         sc=["Decisione", "Score", "Round"], win="P1",
                         lato=("Angolo vincitore", "Blu")),      # angolo rosso = scritto per primo nel tabellone
    "canoe":        dict(t=R, name="Canoe Slalom", lvl="Livello", ev=["Specialità"], ph=["Turno"], a="Atleta",
                         i="ID ICF", pos="Piazzamento finale", st="Stato"),
    "canoesprint":  dict(t=R, name="Canoe Sprint", lvl="Livello", ev=["Specialità"], ph=["Turno", "Batteria"],
                         a="Equipaggio", i="ID ICF", pos="Posizione", fin="Piazzamento finale", res="Tempo", st="Stato",
                         crew=True),
    "climbing":     dict(t=R, name="Sport Climbing", lvl="Livello", ev=["Disciplina"], ph=["Turno"], a="Player",
                         i="ID WC", pos="Posizione turno", fin="Piazzamento", heats="Dettaglio"),
    "road":         dict(t=R, name="Cycling Road", lvl="Livello", ev=["Specialità"], ph=["Tappa"], a="Corridore",
                         i="ID UCI", pos="Posizione", st="Stato", gara_fase=True),
    "track":        dict(t=R, name="Cycling Track", lvl="Livello", ev=["Specialità"], ph=[], a="Corridore",
                         i="ID UCI", pos="Posizione", st="Stato"),
    "equestrian":   dict(t=R, name="Equestrian", lvl="Livello", gen=None, ev=["Disciplina", "Tipo"], ph=["Prova"],
                         a="Cavaliere", i="ID FEI", pos="Posizione", st="Stato", extra="Cavallo", gara_fase=True),
    "rowing":       dict(t=R, name="Rowing", lvl="Livello", ev=["Specialità"], ph=["Turno", "Batteria"], a="Equipaggio",
                         i="ID WR", pos="Posizione", fin="Piazzamento finale", res="Tempo", st="Stato",
                         crew=True,                                   # equipaggio "COGNOME Nome / COGNOME Nome": ogni vogatore ha la sua scheda
                         duel=dict(n="Partenti", heat="Batteria", rd="Turno")),   # beach sprint: sfide a due -> tabellone
    "diving":       dict(t=R, name="Diving", lvl="Livello", ev=["Specialità"], ph=["Fase raggiunta"], a="Atleta",
                         pos="Posizione", res=("Finale punti", "Semifinale punti", "Preliminari punti"), st="Stato",
                         crew=True),                                  # sincro: "COGNOME Nome / COGNOME Nome"
    "gymnastics":   dict(t=R, name="Artistic Gymnastics", lvl="Livello", ev=["Specialità"], ph=["Fase raggiunta"],
                         a="Ginnasta", i="ID FIG", pos="Posizione", res=("Finale punti", "Qualificazione punti"),
                         crew=dict(a="Componenti", i="ID FIG componenti"),   # squadre: una scheda per ginnasta
                         fascia="Fascia"),                            # le gare Junior restano separate
    "rhythmic":     dict(t=R, name="Rhythmic Gymnastics", lvl="Livello", ev=["Specialità"], ph=["Fase raggiunta"],
                         a="Ginnasta", i="ID FIG", pos="Posizione", res=("Finale punti", "Qualificazione punti"),
                         crew=dict(a="Componenti", i="ID FIG componenti"),   # gruppi: una scheda per ginnasta
                         fascia="Fascia"),
    "scherma":      dict(t=M, name="Fencing", lvl="Livello", ev=["Arma", "Gara"], rd="Turno",
                         p=("Player 1", "Player 2"), n=("NOC 1", "NOC 2"), i=("ID FIE 1", "ID FIE 2"),
                         sc=["Score"], win=None),
    "judo":         dict(t=M, name="Judo", lvl="Tipo Torneo", ev=["Categoria"], rd="Turno",
                         p=("Player 1", "Player 2"), n=("NOC 1", "NOC 2"), i=("ID IJF 1", "ID IJF 2"),
                         sc=["Score"], win="Winner"),
    "pentathlon":   dict(t=R, name="Modern Pentathlon", lvl="Livello", ev=[], ph=["Fase", "Gruppo"], a="Player",
                         i="ID UIPM", pos="Posizione", res="Totale"),
    "vela":         dict(t=R, name="Sailing", date=("Data fine", "Data inizio"), tour="Evento", lvl="Tipo Evento",
                         gen=None, ev=["Classe"], ph=[], a="Timoniere", a2="Prodiere", i="ID WS 1", i2="ID WS 2",
                         pos="Posizione", res="Punti netti", extra="Barca", id_incerti=True),
    "shooting":     dict(t=R, name="Shooting", lvl="Livello", ev=["Disciplina"], ph=["Fase"], a="Nome",
                         i="ID ISSF", pos="Pos", res="Punteggio", extra="Membri"),
    "squash":       dict(t=M, name="Squash", lvl=None, ev=[], rd="Turno",
                         p=("Player 1", "Player 2"), n=("NOC 1", "NOC 2"), i=(None, None),
                         sc=["Score"], win=None),
    "surfing":      dict(t=R, name="Surfing", lvl="Livello", ev=[], ph=["Turno", "Heat"], a="Surfista",
                         i=None, pos="Posizione", res="Punteggio", st="Stato", fin=None, ordine="Ordine turno",
                         duel=dict(n="Surfisti nella heat", heat="Heat", rd="Turno")),
    "tennistavolo": dict(t=M, name="Table Tennis", lvl="Categoria", ev=["Disciplina"], rd="Turno",
                         p=("Player 1", "Player 2"), n=("NOC 1", "NOC 2"), i=("ID ITTF 1", "ID ITTF 2"),
                         sc=["Score"], win="P1"),
    "taekwondo":    dict(t=M, name="Taekwondo", lvl="Livello", ev=["Categoria"], rd="Turno",
                         p=("Player 1", "Player 2"), n=("NOC 1", "NOC 2"), i=(None, None),
                         sc=["Decisione", "Score"], win="P1",
                         lato=("Lato vincitore", "Destra")),     # sito WT: a sinistra chi sta più in alto nel tabellone
    "tennis":       dict(t=M, name="Tennis", lvl="Livello", gen="Tour", ev=["Superficie"], rd="Turno",
                         p=("Player 1", "Player 2"), n=("NOC 1", "NOC 2"),
                         i=(("ID ATP 1", "ID TML 1"), ("ID ATP 2", "ID TML 2")),
                         sc=[("Set", "Score"), "Esito"], win="P1"),
    "skateboarding": dict(t=R, name="Skateboarding", lvl="Livello", ev=["Specialità"], ph=["Fase raggiunta"], a="Skater",
                         pos="Posizione", res="Punteggio", st="Stato"),
    "trampoline":   dict(t=R, name="Trampoline", lvl="Livello", ev=[], ph=[], a="Ginnasta", i="ID FIG",
                         pos="Posizione"),
    "triathlon":    dict(t=R, name="Triathlon", lvl="Livello", ev=["Disciplina", "Distanza"], ph=[], a="Atleta",
                         i="Codice WT", pos="Posizione", st="Stato"),
    "mtb":          dict(t=R, name="Mountain Bike", lvl="Livello", ev=[], ph=[], a="Corridore", i="ID UCI",
                         pos="Posizione", st="Stato"),
    "weightlifting": dict(t=R, name="Weightlifting", lvl="Livello", ev=["Categoria"], ph=["Fascia"], a="Atleta",
                          i=None, pos="Posizione", res="Totale"),
    "wrestling":    dict(t=M, name="Wrestling", lvl="Tipo Torneo", ev=["Stile", "Categoria"], rd="Turno",
                         p=("Player 1", "Player 2"), n=("NOC 1", "NOC 2"), i=("ID UWW 1", "ID UWW 2"),
                         sc=["Score"], win="Vincitore"),
}
# colonne di risultato cercate se lo sport non ne indica una
RES_AUTO = ["Tempo", "Time", "Punteggio", "Totale", "Punti", "Score", "Risultato", "Distacco"]
TRADUZIONI_EV = {"Fioretto": "Foil", "Spada": "Épée", "Sciabola": "Sabre", "Individuale": "Individual",
                 "Squadre": "Team", "Cemento": "Hard", "Terra battuta": "Clay", "Erba": "Grass"}

_raccolta = collections.defaultdict(list)   # sport -> lista di righe {colonna: valore}
_nascite = {"id": {}, "nome_noc": {}, "nome": {}}   # date di nascita dal db Notion "Athletes 2"
_ordine_col = collections.defaultdict(list)  # sport -> colonne nell'ordine in cui compaiono


# ------------------------------------------------------------------ lettura delle pagine Notion

def _testo(p):
    """Valore di una proprietà Notion come testo (tutti i tipi utili)."""
    t = p.get("type")
    v = p.get(t)
    if t in ("title", "rich_text"):
        return "".join(x.get("plain_text", "") for x in v or []).strip()
    if t in ("select", "status"):
        return (v or {}).get("name", "")
    if t == "multi_select":
        return ", ".join(x.get("name", "") for x in v or [])
    if t == "number":
        if v is None:
            return ""
        return str(int(v)) if float(v).is_integer() else str(v)
    if t == "date":
        v = v or {}
        a, b = (v.get("start") or "")[:10], (v.get("end") or "")[:10]
        return f"{a} → {b}" if a and b and b != a else a
    if t in ("url", "email", "phone_number"):
        return v or ""
    if t == "checkbox":
        return "✓" if v else ""
    if t == "unique_id":
        v = v or {}
        return f"{v.get('prefix') or ''}{'-' if v.get('prefix') else ''}{v.get('number') or ''}"
    if t == "formula":
        f = v or {}
        x = f.get(f.get("type"))
        if isinstance(x, dict):
            return (x.get("start") or "")[:10]
        if isinstance(x, bool):
            return "✓" if x else ""
        if isinstance(x, float) and x.is_integer():
            x = int(x)
        return "" if x is None else str(x)
    return ""


def nascite(pages):
    """Date di nascita dal db "Athletes 2" (solo le righe con DOB). Indici per ID ufficiale, per nome+NOC e per nome."""
    doppi = set()
    for pg in pages:
        pr = pg.get("properties") or {}
        dob = ""
        for nome, p in pr.items():
            if p.get("type") == "date" and nome.strip().upper() == "DOB":
                dob = (_testo(p) or "")[:10]
        if not dob:
            continue
        nome = next((_testo(p) for p in pr.values() if p.get("type") == "title"), "")
        noc = re.sub(r"[^A-Z]", "", next((_testo(p) for n, p in pr.items() if n.strip().upper() == "NOC"), "").upper())[-3:]
        for n, p in pr.items():
            if n.upper().startswith("ID ") and p.get("type") in ("rich_text", "title", "number"):
                for v in re.split(r"[,/;\s]+", _testo(p)):
                    if v:
                        _nascite["id"][v] = dob
        k = " ".join(sorted(_norm(nome).split()))
        if not k:
            continue
        _nascite["nome_noc"][k + "|" + noc] = dob
        if k in _nascite["nome"] and _nascite["nome"][k] != dob:
            doppi.add(k)
        _nascite["nome"][k] = dob
    for k in doppi:            # stesso nome con date diverse: per nome solo non lo uso
        _nascite["nome"].pop(k, None)
    return len(_nascite["nome_noc"])


def _data_nascita(ids_set, nomi, noc):
    for i in ids_set:
        for v in re.split(r"[/,]", i or ""):
            if v and v in _nascite["id"]:
                return _nascite["id"][v]
    for n in nomi:
        k = " ".join(sorted(_norm(n).split()))
        if k + "|" + noc in _nascite["nome_noc"]:
            return _nascite["nome_noc"][k + "|" + noc]
    for n in nomi:
        k = " ".join(sorted(_norm(n).split()))
        if k in _nascite["nome"]:
            return _nascite["nome"][k]
    return ""


def aggiungi(sport_db, pages):
    """Da chiamare per ogni database letto da agente_elo.py (sport_db = chiave del dizionario DB)."""
    sport = "tennis" if sport_db.startswith("tennis_") else sport_db
    if sport not in SPORT:
        return
    tour = {"tennis_atp": "ATP", "tennis_wta": "WTA"}.get(sport_db)
    ordine = _ordine_col[sport]
    visti = set(ordine)
    for pg in pages:
        riga = {}
        if tour:
            riga["Tour"] = tour
        for nome, p in (pg.get("properties") or {}).items():
            if p.get("type") in TIPI_ESCLUSI:
                continue
            riga[nome] = _testo(p)
            if nome not in visti:
                visti.add(nome)
                ordine.append(nome)
        _raccolta[sport].append(riga)
    if tour and "Tour" not in visti:
        ordine.insert(0, "Tour")


# ------------------------------------------------------------------ elaborazione

def _g(riga, spec):
    if not spec:
        return ""
    if isinstance(spec, str):
        return (riga.get(spec) or "").strip()
    if isinstance(spec, tuple):
        for s in spec:
            v = _g(riga, s)
            if v:
                return v
        return ""
    return " ".join(v for v in (_g(riga, s) for s in spec) if v)


def _norm(nome):
    n = unicodedata.normalize("NFKD", nome or "")
    n = "".join(c for c in n if not unicodedata.combining(c))
    return re.sub(r"[^A-Z0-9]+", " ", n.upper()).strip()


def _con_anno(nome, data):
    nome = (nome or "").strip()
    if not nome or re.search(r"(19|20)\d\d", nome) or len(data) < 4:
        return nome
    return f"{nome} {data[:4]}"


_PAIR = re.compile(r"(\d+)\s*[-–:]\s*(\d+)")
_WO = re.compile(r"\b(w/?o|walkover|walk over|forfeit|fusen|kiken|dns|vfo|wdr)\b", re.I)


def _vincitore_da_score(score):
    """1 se ha vinto Player 1, 2 se Player 2, 0 se non si capisce. Con più set conta i set vinti."""
    if not score or _WO.search(score):
        return 0
    coppie = [(int(a), int(b)) for a, b in _PAIR.findall(score)]
    if not coppie:
        return 0
    if len(coppie) == 1:
        a, b = coppie[0]
    else:
        a = sum(1 for x, y in coppie if x > y)
        b = sum(1 for x, y in coppie if y > x)
    return 1 if a > b else 2 if b > a else 0


def _num(s):
    m = re.search(r"\d+", s or "")
    return int(m.group()) if m else None


def _rango_fase(f):
    f = (f or "").lower()
    if re.search(r"semi|1/2|half", f):
        return 2
    if re.search(r"quart|1/4", f):
        return 1.5
    if re.search(r"final", f):
        return 3
    return 1


def _rk_da_tabellone(n):
    """Tabellone da n atleti -> livello del turno (16 = ottavi = 4, 32 = 3, 64 = 2, 128 = 1)."""
    if n <= 8:
        return 5
    import math
    return max(1, 4 - (math.ceil(math.log2(n)) - 4))


def rango_turno(turno):
    """Livello del turno, per ordinare gli incontri e calcolare il piazzamento finale:
    9 finale, 8 finale 3° posto, 7 semifinale, 6 ripescaggi, 5 quarti, 4 ottavi (16), 3 (32), 2 (64), 1 (128),
    0 qualificazioni; tra 0 e 1 turni "relativi" (Round 1, 2…, gironi); -1 sconosciuto."""
    r = (turno or "").lower().strip()
    if not r:
        return -1
    if re.search(r"bronz|3rd|3°|third|terz|final\s*3", r):
        return 8
    if re.search(r"repech|ripesc", r):
        return 6
    if re.search(r"semi|1/2(?!\d)", r):
        return 7
    if re.search(r"quart|1/4(?!\d)", r):
        return 5
    m = re.search(r"1/(\d+)", r)
    if m:
        return _rk_da_tabellone(int(m.group(1)) * 2)
    if re.search(r"qualif|prelim|lucky", r):
        return 0
    if re.search(r"final|gold", r):
        return 9
    m = re.search(r"(?:round of|tabellone da|^r)\s*(\d+)", r)
    if m:
        return _rk_da_tabellone(int(m.group(1)))
    m = re.search(r"(?:round|turno)\s*(\d+)", r)
    if m:
        return min(0.9, int(m.group(1)) / 10)
    if re.search(r"group|girone|pool|unico", r):
        return 0.05
    return -1


# Speed (arrampicata): batterie a eliminazione diretta salvate nel campo "Dettaglio" di ogni atleta,
# es. "1/8 6.35 V #86798 · 1/4 14.60 V #86806 · Finale 6.12 V #86813" (V vinta, P persa, #numero della sfida)
_HEAT = re.compile(r"^\s*(1/\d+|Finale 3° posto|Finale 3|Finale|Final|Semifinale|Quarti di finale|Small final|Big final)\s+(.*?)\s+([VPWL])\s+#(\d+)\s*$", re.I)
_NOMI_HEAT = {"1/16": "Round of 32", "1/8": "Round of 16", "1/4": "Quarter-final", "1/2": "Semi-final",
              "finale": "Final", "final": "Final", "big final": "Final", "semifinale": "Semi-final",
              "quarti di finale": "Quarter-final", "finale 3° posto": "Small final", "finale 3": "Small final",
              "small final": "Small final"}


def _batterie(testo):
    out = []
    for seg in (testo or "").split("·"):
        m = _HEAT.match(seg)
        if m:
            t = m.group(1).lower()
            nome = _NOMI_HEAT.get(t, m.group(1))
            out.append((nome, m.group(2).strip(), m.group(3).upper() in ("V", "W"), m.group(4)))
    return out


class _Entita:
    def __init__(self):
        self.idx, self.lista, self.nomi, self.noc, self.n, self.ids = {}, [], [], [], [], []

    def get(self, nome, noc, id_):
        nome, noc, id_ = (nome or "").strip(), (noc or "").strip(), (id_ or "").strip()
        if not nome and not id_:
            return -1
        ids = "/".join(sorted(x.strip() for x in re.split(r"[,/]", id_) if x.strip()))
        k = ("id:" + ids) if ids else ("nm:" + _norm(nome) + "|" + noc)
        if k not in self.idx:
            self.idx[k] = len(self.lista)
            self.lista.append(k)
            self.nomi.append(collections.Counter())
            self.noc.append(collections.Counter())
            self.n.append(0)
            self.ids.append(ids)
        j = self.idx[k]
        if nome:
            self.nomi[j][nome] += 1
        if noc:
            self.noc[j][noc] += 1
        self.n[j] += 1
        return j

    def unisci(self, manuali=(), id_incerti=False):
        """Unisce gli atleti doppi (stessa persona scritta in modi diversi). Restituisce la mappa vecchio -> nuovo.
        Regole: stesso nome (senza accenti, maiuscole, trattini e ordine nome/cognome) e
        - nessuno dei due ha un ID ufficiale, oppure solo uno dei due ce l'ha  -> stessa persona;
        - ID ufficiali diversi -> persone diverse (omonimi), salvo unione manuale (unioni.txt);
        - le squadre (ID con più atleti, es. tiro con l'arco) si uniscono per nome."""
        N = len(self.lista)
        par = list(range(N))
        def f(a):
            while par[a] != a:
                par[a] = par[par[a]]
                a = par[a]
            return a
        def u(a, b):
            a, b = f(a), f(b)
            if a != b:
                par[max(a, b)] = min(a, b)
        chiave = lambda j: " ".join(sorted(_norm(self.nomi[j].most_common(1)[0][0] if self.nomi[j] else "").split())) + (
            # ID poco affidabili (vela: cambiano da regata a regata): unisco per nome + nazione
            "|" + (self.noc[j].most_common(1)[0][0] if self.noc[j] else "") if id_incerti else "")
        gruppi = collections.defaultdict(list)
        for j in range(N):
            gruppi[chiave(j)].append(j)
        for k, G in gruppi.items():
            if not k or len(G) < 2:
                continue
            con_id = [] if id_incerti else [j for j in G if self.ids[j] and "," not in self.ids[j] and "/" not in self.ids[j]]
            senza = [j for j in G if j not in con_id]
            if not con_id:
                for j in senza[1:]:
                    u(senza[0], j)
                continue
            for j in senza:
                noc = self.noc[j].most_common(1)[0][0] if self.noc[j] else ""
                stesso = [c for c in con_id if noc and self.noc[c] and self.noc[c].most_common(1)[0][0] == noc]
                if len(stesso) == 1:
                    u(stesso[0], j)
                elif len(con_id) == 1:
                    u(con_id[0], j)
        for a, b in manuali:   # unioni indicate a mano: tutti gli atleti con quei nomi
            ka, kb = " ".join(sorted(a.split())), " ".join(sorted(b.split()))
            tutti = [j for g, L in gruppi.items() if g.split("|")[0] in (ka, kb) for j in L]
            for j in tutti[1:]:
                u(tutti[0], j)
        nuovo, mappa = {}, []
        for j in range(N):
            r = f(j)
            if r not in nuovo:
                nuovo[r] = len(nuovo)
            mappa.append(nuovo[r])
        nomi = [collections.Counter() for _ in nuovo]
        nocs = [collections.Counter() for _ in nuovo]
        nn = [0] * len(nuovo)
        idsn = [set() for _ in nuovo]
        for j in range(N):
            t = mappa[j]
            nomi[t].update(self.nomi[j])
            nocs[t].update(self.noc[j])
            nn[t] += self.n[j]
            if self.ids[j]:
                idsn[t].add(self.ids[j])
        self.nomi, self.noc, self.n, self.idsn = nomi, nocs, nn, idsn
        return mappa

    def tabella(self):
        def nome(c):
            if not c:
                return ""
            # preferisco la grafia "COGNOME Nome" se c'è, altrimenti la più usata
            stile = [(n, v) for v, n in c.items() if re.match(r"^[A-ZÀ-Ý'’ -]{2,} [A-ZÀ-Ý][a-zà-ÿ]", v)]
            return max(stile)[1] if stile else c.most_common(1)[0][0]
        idsn = getattr(self, "idsn", [{i} if i else set() for i in self.ids])
        out = []
        for c, d, n, ii in zip(self.nomi, self.noc, self.n, idsn):
            noc = d.most_common(1)[0][0] if d else ""
            out.append([nome(c), noc, n, _data_nascita(ii, list(c), noc)])   # 4° campo: data di nascita
        return out


def _piazzamenti_surf(out):
    """Surf: piazzamento finale di ogni surfista in ogni gara (x[11]).
    Chi arriva all'ultimo turno prende la posizione nella heat finale; gli altri sono a pari merito
    dopo tutti quelli che sono andati più avanti (es. eliminati nei quarti = 5°, negli ottavi = 9°)."""
    gare = collections.defaultdict(lambda: collections.defaultdict(list))
    for _, x in out:
        if x[5] >= 0 and x[13] is not None:
            gare[(x[1], x[2], x[3])][x[5]].append(x)
    for g in gare.values():
        fino = {a: max(x[13] for x in L) for a, L in g.items()}
        ultimo = max(fino.values())
        for a, L in g.items():
            if fino[a] == ultimo:
                pos = min((x[7] for x in L if x[13] == ultimo and x[7] is not None), default=None)
            else:
                pos = 1 + sum(1 for b in fino.values() if b > fino[a])
            for x in L:
                x[11] = pos


_FASE_ROW = {"final a": 9, "final b": 8, "final c": 7.6, "final d": 7.4, "final e": 7.2, "final f": 7.1,
             "semifinal": 7, "semifinal a": 7, "semifinal b": 6.5, "quarterfinal": 5, "last 16": 4, "repechage": 3, "heat": 1, "time trial": 0.5,
             "preliminary race": 0}


def _piazzamenti_rowing(out):
    """Canottaggio: se il piazzamento finale manca (es. beach sprint, eliminati nei quarti) si ricava dal turno
    raggiunto: a pari merito dopo tutti gli equipaggi andati più avanti. Vale per tutte le righe dell'equipaggio."""
    gare = collections.defaultdict(lambda: collections.defaultdict(list))
    for _, x in out:
        if x[5] >= 0:
            gare[(x[1], x[2], x[3])][x[5]].append(x)
    for g in gare.values():
        fase = {}
        for a, L in g.items():
            fase[a] = max(_FASE_ROW.get(re.sub(r"\s*\d+$", "", (x[4] or "")).strip().lower(), 0) for x in L)
        for a, L in g.items():
            noti = [x[11] for x in L if x[11] is not None]
            pos = min(noti) if noti else 1 + sum(1 for b in fase.values() if b > fase[a])
            for x in L:
                x[11] = pos


def _unioni_manuali():
    """unioni.txt (facoltativo, nella cartella del repo): una riga per coppia di nomi da considerare la stessa persona,
    nel formato   sport: Nome come appare = Altro nome   (es.  taekwondo: VALERIIA Skaprovska = SKAPROVSKA Valeriia)"""
    out = collections.defaultdict(list)
    try:
        with open("unioni.txt", encoding="utf-8") as f:
            for riga in f:
                riga = riga.split("#")[0].strip()
                m = re.match(r"^([a-z_]+)\s*:\s*(.+?)\s*=\s*(.+)$", riga)
                if m:
                    sp = "tennis" if m.group(1).startswith("tennis_") else m.group(1)
                    out[sp].append((_norm(m.group(2)), _norm(m.group(3))))
    except FileNotFoundError:
        pass
    return out


def _elabora(sport, righe):
    s = SPORT[sport]
    cols = list(_ordine_col[sport])
    ent = _Entita()
    tornei, t_idx = [], {}
    res_col = s.get("res")
    if s["t"] == R and not res_col:
        res_col = next((c for c in RES_AUTO if c in cols), None)
    out = []
    visti, doppi = set(), 0
    batt = {}   # numero sfida -> lista di (atleta, tempo, vinta, turno, data, torneo, genere, evento)
    for r in righe:
        data = _g(r, s.get("date", "Data"))[:10]
        torneo = _g(r, s.get("tour", "Torneo"))
        lvl = _g(r, s.get("lvl"))
        tk = (_con_anno(torneo, data), lvl)
        if tk not in t_idx:
            t_idx[tk] = len(tornei)
            tornei.append(list(tk))
        gen = _g(r, s.get("gen", "Gender"))
        ev = " ".join(TRADUZIONI_EV.get(x, x) for x in _g(r, s["ev"]).split(" ") if x) if s["ev"] else ""
        if s.get("fascia") and _g(r, s["fascia"]) and _g(r, s["fascia"]).lower() != "senior":
            ev = (ev + " " + _g(r, s["fascia"])).strip()
        if s["t"] == M:
            p1, p2 = _g(r, s["p"][0]), _g(r, s["p"][1])
            n1, n2 = _g(r, s["n"][0]), _g(r, s["n"][1])
            if not p1 and n1:   # prove a squadre (es. scherma): la squadra è la nazione
                p1 = n1
            if not p2 and n2:
                p2 = n2
            e1 = ent.get(p1, n1, _g(r, s["i"][0]))
            e2 = ent.get(p2, n2, _g(r, s["i"][1]))
            score = _g(r, s["sc"])
            w = s.get("win")
            if w == "P1":
                vinc = 1 if e1 >= 0 else 0
            elif w:
                wv = _norm(_g(r, w))
                vinc = 1 if wv and wv == _norm(p1) else 2 if wv and wv == _norm(p2) else _vincitore_da_score(score)
            else:
                vinc = _vincitore_da_score(score)
            turno = _g(r, s.get("rd"))
            chiave = (data, t_idx[tk], gen, ev, turno, e1, e2, score)
            # numero ufficiale dell'incontro (es. IJF in "ID Univoco"): serve a disegnare il tabellone nell'ordine originale
            # x[10] = 1 se nel tabellone originale Player 2 sta sopra (es. taekwondo: vincitore a destra)
            capov = None
            if s.get("lato"):
                capov = 1 if _g(r, s["lato"][0]).lower() == s["lato"][1].lower() else None
            x = [data, t_idx[tk], gen, ev, turno, e1, e2, vinc, score, rango_turno(turno), capov]
        else:
            n = _g(r, s.get("n", "NOC"))
            altri = []
            cr = s.get("crew")
            ca, ci = (cr["a"], cr.get("i")) if isinstance(cr, dict) else (s["a"], s.get("i"))
            if cr and isinstance(cr, dict) and not _g(r, ca):
                cr = None   # riga individuale
            if cr:   # equipaggio/squadra: un'entità per componente (nomi separati da "/", ID separati da ",")
                nomi = [v.strip() for v in _g(r, ca).split("/") if v.strip()]
                idv = [v.strip() for v in re.split(r"[,;]", _g(r, ci)) if v.strip()]
                if len(idv) != len(nomi):
                    idv = [""] * len(nomi)
                mem = [ent.get(a, n, b) for a, b in zip(nomi, idv)]
                e1 = mem[0] if mem else -1
                e2 = mem[1] if len(mem) > 1 else -1
                altri = mem[2:]
            else:
                if re.match(r"(?i)\s*remaining starting order", _g(r, s["a"])):
                    continue   # riga dell'ordine di partenza finita per errore nel db (non è un atleta)
                e1 = ent.get(_g(r, s["a"]), n, _g(r, s.get("i")))
                e2 = ent.get(_g(r, s.get("a2")), n, _g(r, s.get("i2"))) if s.get("a2") else -1
            if e1 < 0 and e2 >= 0:
                e1, e2 = e2, -1
            pos_t = _g(r, s.get("pos"))
            fin = s.get("fin", s.get("pos"))
            fase = _g(r, s.get("ph"))
            st = _g(r, s.get("st"))
            res = _g(r, res_col)
            x = [data, t_idx[tk], gen, ev, fase, e1, e2, _num(pos_t), pos_t, res, st,
                 _num(_g(r, fin)) if fin else None, _g(r, s.get("extra")), _num(_g(r, s.get("ordine")))]
            if altri:
                x.append(altri)   # x[14]: gli altri componenti dell'equipaggio
            chiave = (data, t_idx[tk], gen, ev, fase, e1, e2, pos_t, res, st)
        if chiave in visti:   # riga doppia in Notion (stesso incontro/risultato scritto due volte)
            doppi += 1
            continue
        visti.add(chiave)
        du = s.get("duel")
        if du and e1 >= 0 and _num(_g(r, du["n"])) == 2:
            # surf: batterie da 2 surfisti (man-on-man) -> sfide del tabellone; vince chi è 1° nella heat
            turno = _g(r, du["rd"])
            hid = f"{turno}-{_g(r, du['heat'])}"
            batt.setdefault((t_idx[tk], gen, ev, hid), []).append(
                (e1, res, x[7] == 1, turno, data, x[13]))
        if s.get("heats") and s["t"] == R and e1 >= 0:
            for nome, tempo, vinta, hid in _batterie(r.get(s["heats"], "")):
                batt.setdefault((t_idx[tk], gen, ev, hid), []).append((e1, tempo, vinta, nome, data))
        out.append(([r.get(c, "") for c in cols], x))
    if doppi:
        print(f"  Results: {sport}: {doppi} righe doppie in Notion ignorate")
    prima = len(ent.lista)
    mappa = ent.unisci(_unioni_manuali().get(sport, []), bool(s.get("id_incerti")))
    for _, x in out:
        if x[5] >= 0:
            x[5] = mappa[x[5]]
        if x[6] >= 0:
            x[6] = mappa[x[6]]
        if len(x) > 14 and isinstance(x[14], list):
            x[14] = [mappa[e] for e in x[14]]
    for k_ in batt:
        batt[k_] = [((mappa[a[0]] if a[0] >= 0 else a[0]),) + tuple(a[1:]) for a in batt[k_]]
    if len(ent.nomi) < prima:
        print(f"  Results: {sport}: {prima - len(ent.nomi)} atleti doppi uniti")
    if sport == "surfing":
        _piazzamenti_surf(out)
    if sport in ("rowing", "canoesprint"):   # piazzamento dal turno raggiunto se manca
        _piazzamenti_rowing(out)
    # ordine: data più recente prima; nello stesso giorno e torneo dal turno più importante (finale) in giù
    if s["t"] == M:
        out.sort(key=lambda t: (t[1][0] or "", t[1][1], t[1][2], t[1][3], t[1][9]), reverse=True)
    else:
        out.sort(key=lambda t: (t[1][0] or "", t[1][1], t[1][3], t[1][2], -(t[1][7] or 9999)), reverse=True)
    tab = ent.tabella()
    # sfide ricostruite: [data, torneo, genere, evento, turno, vincitore, sconfitto, 1, "tempo – tempo", livello turno, n. sfida]
    heats = []
    for (ti, gen, ev, hid), L in batt.items():
        L = list({a[0]: a for a in L}.values())   # un atleta una volta sola per sfida
        if len(L) == 1:
            L.append((-1, "", False, L[0][3], L[0][4]))
        w = [a for a in L if a[2]] or L[:1]
        l = [a for a in L if a is not w[0]]
        a, b = w[0], l[0]
        rk = rango_turno({"Final A": "Finale", "Final B": "Finale 3° posto", "Semifinal": "1/2", "Quarterfinal": "1/4",
                          "Last 16": "1/8", "Round of 32": "1/16", "Round of 16": "1/8", "Quarter-final": "1/4", "Semi-final": "1/2",
                          "Final": "Finale", "Small final": "Finale 3° posto"}.get(a[3], a[3]))
        if rk < 0 and len(a) > 5 and a[5] is not None:   # turni senza nome standard (es. "Match 1"): ordine del turno
            rk = min(0.9, a[5] / 100)
        heats.append([a[4] or b[4], ti, gen, ev, a[3], a[0], b[0], 1 if a[0] >= 0 else 2,
                      f"{a[1]} – {b[1]}" if b[0] >= 0 else a[1], rk, hid])
    heats.sort(key=lambda h: (h[0], h[1], h[2], h[9]), reverse=True)
    # Gare per le classifiche: posizione "finale" di ogni atleta in ogni gara
    return {
        "key": sport, "name": s["name"], "kind": s["t"], "generated": "",
        "cols": cols, "rows": [o[0] for o in out], "x": [o[1] for o in out],
        "tournaments": tornei, "athletes": tab, "res": (" / ".join(res_col) if isinstance(res_col, tuple) else res_col) or "",
        "garaFase": bool(s.get("gara_fase")), "heats": heats,
    }


_SCHEDE = {}   # sport -> dati elaborati (per gli atleti casuali)


def _casuali(generato, quanti=3):
    """3 atleti scelti a caso ogni giorno (sempre gli stessi per tutta la giornata), con un riassunto della loro attività."""
    import random
    pool = [(sp, j) for sp, d in _SCHEDE.items() for j, a in enumerate(d["athletes"]) if a[2] >= 8 and a[0] and "," not in a[0]]
    if not pool:
        return []
    rnd = random.Random((generato or "")[:10])
    scelti, sport_usati = [], set()
    for sp, j in rnd.sample(pool, min(len(pool), 40)):
        if sp in sport_usati:           # tre sport diversi
            continue
        sport_usati.add(sp)
        scelti.append((sp, j))
        if len(scelti) == quanti:
            break
    out = []
    for sp, j in scelti:
        d = _SCHEDE[sp]
        righe = [x for x in d["x"] if x[5] == j or x[6] == j or (len(x) > 14 and j in (x[14] or []))]
        evl = lambda x: x[3] if x[2] and x[2].lower().rstrip("s'") in x[3].lower() else " ".join(v for v in (x[2], x[3]) if v)
        ev = collections.Counter(evl(x) for x in righe).most_common(1)
        ultimo = max(righe, key=lambda x: x[0] or "")
        r = {"sport": sp, "a": j, "name": d["athletes"][j][0], "noc": d["athletes"][j][1], "dob": d["athletes"][j][3],
             "event": ev[0][0] if ev else "", "results": len(righe),
             "last": [ultimo[0], d["tournaments"][ultimo[1]][0]]}
        if d["kind"] == M:
            w = sum(1 for x in righe if (x[7] == 1 and x[5] == j) or (x[7] == 2 and x[6] == j))
            l = sum(1 for x in righe if x[7] and not ((x[7] == 1 and x[5] == j) or (x[7] == 2 and x[6] == j)))
            fin = sum(1 for x in righe if x[9] == 9 and ((x[7] == 1 and x[5] == j) or (x[7] == 2 and x[6] == j)))
            r.update(w=w, l=l, titles=fin)
        else:
            gare = {}
            for x in righe:
                k = (x[1], x[2], x[3]) + ((x[4],) if d["garaFase"] else ())
                p = x[11] if x[11] is not None else x[7]
                if p is not None:
                    gare[k] = min(gare.get(k, 999), p)
            r.update(starts=len(gare), wins=sum(1 for v in gare.values() if v == 1),
                     podiums=sum(1 for v in gare.values() if v <= 3), best=min(gare.values()) if gare else None)
        out.append(r)
    return out


def scrivi(generato):
    """Scrive tutti i file JSON dell'app Results. Restituisce un breve riepilogo."""
    os.makedirs(CARTELLA, exist_ok=True)
    indice = {"generated": generato, "sports": [], "athletes": [], "latest": []}
    righe_tot = 0
    sette = (datetime.date.today() - datetime.timedelta(days=7)).isoformat()
    oggi = datetime.date.today().isoformat()
    # le righe in Notion sono già risultati: una data "futura" di pochi giorni è la data di fine dell'evento
    # (es. gara di dressage del 29 registrata con la chiusura del concorso, il 30) e va mostrata lo stesso
    entro = (datetime.date.today() + datetime.timedelta(days=7)).isoformat()
    ultimi = []
    for sport in sorted(_raccolta, key=lambda k: SPORT[k]["name"]):
        try:
            d = _elabora(sport, _raccolta[sport])
        except Exception as e:  # uno sport con problemi non blocca gli altri
            print(f"  Results: ERRORE su {sport}: {e}")
            continue
        d["generated"] = generato
        _SCHEDE[sport] = d
        with open(os.path.join(CARTELLA, f"{sport}.json"), "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, separators=(",", ":"))
        righe_tot += len(d["rows"])
        date = [x[0] for x in d["x"] if x[0]]
        indice["sports"].append({"key": sport, "name": d["name"], "kind": d["kind"], "rows": len(d["rows"]),
                                 "athletes": len(d["athletes"]), "tournaments": len(d["tournaments"]),
                                 "from": min(date) if date else "", "to": max(date) if date else "",
                                 "last7": sum(1 for x in date if sette <= x <= entro),
                                 "draw": d["kind"] == M or bool(d.get("heats"))})
        # i risultati più recenti di ogni sport (per il riquadro "Latest" della home)
        visti = set()
        for i, x in enumerate(d["x"]):
            if not x[0] or x[0] > entro:
                continue
            k = (x[1], x[3], x[2])
            if k in visti:
                continue
            visti.add(k)
            A = d["athletes"]
            if d["kind"] == "m":
                a, b = (x[6], x[5]) if x[7] == 2 else (x[5], x[6])
                if a < 0 or b < 0:
                    continue
                ultimi.append([x[0], sport, d["tournaments"][x[1]][0], " ".join(v for v in (x[2], x[3]) if v), x[4],
                               A[a][0], A[a][1], a, A[b][0], A[b][1], b, x[8], x[7]])
            else:
                if x[5] < 0:
                    continue
                ultimi.append([x[0], sport, d["tournaments"][x[1]][0], " ".join(v for v in (x[2], x[3]) if v), x[4],
                               A[x[5]][0], A[x[5]][1], x[5], "", "", -1, x[8] or x[10], -1])
            if len(visti) >= 2:
                break
        for j, at in enumerate(d["athletes"]):
            indice["athletes"].append([at[0], at[1], sport, j, at[2]])
        print(f"  Results: {sport}: {len(d['rows'])} righe, {len(d['athletes'])} atleti")
    ultimi.sort(key=lambda u: u[0], reverse=True)
    indice["latest"] = ultimi[:8]
    indice["random"] = _casuali(generato)
    with open(os.path.join(CARTELLA, "indice.json"), "w", encoding="utf-8") as f:
        json.dump(indice, f, ensure_ascii=False, separators=(",", ":"))
    return f"{len(indice['sports'])} sport, {righe_tot} righe"
