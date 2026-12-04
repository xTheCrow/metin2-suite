"""
Motore Yutnori — modello del tavoliere e scelta della mossa.

Tavoliere: 20 caselle esterne (0 = START/arrivo) + 9 interne.
Percorso esterno antiorario da START: 5 = vertice alto-destra,
10 = vertice alto-sinistra, 15 = vertice basso-sinistra.
Diagonale 1: vertice 5 -> 20, 21 -> 22 (centro) -> 23, 24 -> vertice 15
Diagonale 2: vertice 10 -> 25, 26 -> 22 (centro) -> 27, 28 -> START

Punteggio = 250 - 10*lanci + 10*mangiate + 10*mie_arrivate
            - 10*mie_perse - 10*ia_arrivate
Oro >= 220 | Argento 150-219 | Bronzo < 150
"""

FIN = 99
VERTICI = (5, 10, 15, 22)

# Se in partita il movimento risultasse orario anziche' antiorario,
# metti SENSO_ANTIORARIO = False e il modello si specchia.
SENSO_ANTIORARIO = True

# I nomi sono quelli che usa il gioco in italiano: il tiro da 2 passi e'
# scritto "Ge" (non "Gae"), quello da 3 "Geol".
# Probabilita' dei tiri senza boost e effetto del menu' Probabilita':
# il tiro scelto guadagna circa +15 punti percentuali (circa +30 sul lancio
# extra), gli altri si riducono in proporzione. Dato da un helper della
# community (misurato su migliaia di lanci), NON verificato da me: vedi
# BOOST / BOOST_EXTRA. Non so se "15%" sia in punti percentuali o relativo:
# ho assunto punti percentuali.
BOOST = 0.15
BOOST_EXTRA = 0.30
TIRI = [
    {"k": "Back-do", "n": -1, "p": 0.05},
    {"k": "Do",      "n": 1,  "p": 0.20},
    {"k": "Ge",      "n": 2,  "p": 0.35},
    {"k": "Geol",    "n": 3,  "p": 0.24},
    {"k": "Yut",     "n": 4,  "p": 0.08, "re": True},
    {"k": "Mo",      "n": 5,  "p": 0.08, "re": True},
]


PRIOR = {"p": {t["n"]: t["p"] for t in TIRI}, "boost": BOOST,
         "boost_extra": BOOST_EXTRA}


def imposta_stime(p, boost, boost_extra):
    """Sostituisce probabilita' e boost con quelli stimati dai tuoi lanci."""
    global BOOST, BOOST_EXTRA
    for t in TIRI:
        t["p"] = p[t["n"]]
    BOOST, BOOST_EXTRA = boost, boost_extra


def distribuzione(scelto, boost):
    """Probabilita' di ogni tiro (per passi) se nel menu' e' scelto `scelto`."""
    base = {t["n"]: t["p"] for t in TIRI}
    if scelto not in base or boost <= 0:
        return base
    p0 = base[scelto]
    nuovo_p = min(1.0, p0 + boost)
    resto = (1 - nuovo_p) / (1 - p0)
    return {n: (nuovo_p if n == scelto else p * resto) for n, p in base.items()}

# Rilancio: dal log reale, dopo un Mo il gioco scrive "Avevi Yut oppure Mo e
# quindi puoi lanciare di nuovo" e il lancio successivo NON costa punti.
# Probabilita' che il lancio extra scatti, per ciascun tiro. Il Mo e' sicuro
# (100%). Per lo Yut il messaggio del gioco lo cita allo stesso modo, ma nei
# log forniti non c'e' nessuno Yut uscito: se scopri che a volte non scatta,
# abbassa qui il valore (es. 0.5) e le statistiche si adeguano da sole.
P_RILANCIO = {4: 1.0, 5: 1.0}

# passi -> nome del tiro, come lo scrive il gioco
NOME_TIRO = {-1: "Back-do", 1: "Do", 2: "Ge", 3: "Geol", 4: "Yut", 5: "Mo"}


def _esterne(da):
    return list(range(da, 20)) + [FIN]


def percorso(p):
    """Caselle davanti a p, in ordine, fino all'arrivo."""
    if p == 22:
        return [27, 28, FIN]
    if p == 5:
        return [20, 21, 22, 23, 24, 15] + _esterne(16)
    if p == 10:
        return [25, 26, 22, 27, 28, FIN]
    if p == 20:
        return [21, 22, 23, 24, 15] + _esterne(16)
    if p == 21:
        return [22, 23, 24, 15] + _esterne(16)
    if p == 23:
        return [24, 15] + _esterne(16)
    if p == 24:
        return [15] + _esterne(16)
    if p == 25:
        return [26, 22, 27, 28, FIN]
    if p == 26:
        return [22, 27, 28, FIN]
    if p == 27:
        return [28, FIN]
    if p == 28:
        return [FIN]
    return _esterne(p + 1)


def avanza(p, n):
    """Dove finisci partendo da p con n passi. L'eccesso si ferma sull'arrivo."""
    if p == FIN:
        return FIN
    if n < 0:
        return p - 1 if 0 < p <= 19 else p
    if n == 0:
        return p
    r = percorso(p)
    return r[n - 1] if n <= len(r) else FIN


def distanza(p):
    """Passi minimi dall'arrivo."""
    if p == FIN:
        return 0
    return percorso(p).index(FIN) + 1


def nome_casella(p):
    if p == FIN:
        return "arrivo"
    if p == 0:
        return "START"
    if p == 5:
        return "vertice alto-dx"
    if p == 10:
        return "vertice alto-sx"
    if p == 15:
        return "vertice basso-sx"
    if p == 22:
        return "CENTRO"
    return f"casella {p}"


def punteggio(lanci, mangiate=0, arrivate=0, perse=0, ia_arrivate=0):
    return (250 - 10 * lanci + 10 * mangiate + 10 * arrivate
            - 10 * perse - 10 * ia_arrivate)


def budget(lanci, mangiate=0, arrivate=0, perse=0, ia_arrivate=0):
    """Lanci di margine residui per oro e argento."""
    netto = mangiate + arrivate - perse - ia_arrivate
    return netto + 3 - lanci, netto + 10 - lanci


def _coppia(mie):
    m = list(mie) + [None] * (2 - len(mie))
    return m[:2]


def _sovrapposte(mie):
    return (mie[0] is not None and mie[0] == mie[1] and mie[0] != FIN)


def scegli_pedina(mie, ia, passi, ia_unite=None, ia_arrivate=0):
    """
    Lancio gia' uscito: decide QUALE pedina muovere di `passi` caselle.
    mie: due posizioni (None = in riserva, FIN = gia' arrivata).
    ia_unite: caselle dove le pedine IA sono impilate (badge "2"): mangiarle
    vale il doppio.
    Restituisce le opzioni, la migliore per prima.
    """
    mie = _coppia(mie)
    ia_unite = set(ia_unite or ())
    sovrapposte = _sovrapposte(mie)
    opzioni = []

    def aggiungi(indice, da, insieme):
        a = avanza(da, passi) if da is not None else avanza(0, passi)
        etichette = []
        mangia = arriva = scorciatoia = unione = urgenza = 0

        if da is None:  # pedina che entra in gioco
            guadagno = 20 - distanza(a)
            etichette.append("ENTRA IN GIOCO")
        else:
            guadagno = distanza(da) - distanza(a)

        if a == FIN:
            arriva = 2 if insieme else 1
            etichette.append("ARRIVANO A CASA" if insieme else "ARRIVA A CASA")
        else:
            if a in ia:
                mangia = 2 if a in ia_unite else 1
                if ia_arrivate == 1:
                    urgenza = 6 * mangia   # un altro goal IA = bronzo sicuro
                etichette.append("MANGIA 2 PEDINE IA" if mangia == 2
                                 else "MANGIA PEDINA IA")
            if a in VERTICI and a != da:
                scorciatoia = 1
                etichette.append("SCORCIATOIA")
            altra = mie[1 - indice]
            if not insieme and altra is not None and altra == a:
                unione = 1
                etichette.append("UP-GI: pedine unite")

        if insieme:
            guadagno *= 2
            etichette.append("muovi la coppia unita")

        valore = (guadagno + 6 * mangia + 5 * arriva + 4 * unione
                  + 2 * scorciatoia + urgenza)
        opzioni.append({
            "indice": indice, "da": da, "a": a, "insieme": insieme,
            "nome_da": "riserva" if da is None else nome_casella(da),
            "nome_a": nome_casella(a),
            "etichette": etichette, "valore": valore, "guadagno": guadagno,
            "mangia": mangia, "arriva": arriva,
            "scorciatoia": scorciatoia, "unione": unione,
        })

    if sovrapposte:
        aggiungi(0, mie[0], True)
    else:
        visti_riserva = False
        for i in range(2):
            p = mie[i]
            if p == FIN:
                continue
            if p is None:
                if passi < 0 or visti_riserva:
                    continue  # niente ingresso con Back-do; una sola opzione
                visti_riserva = True
            aggiungi(i, p, False)

    opzioni.sort(key=lambda o: -o["valore"])
    return opzioni


def muovi(mie, ia, ia_unite, op):
    """Stato dopo aver eseguito l'opzione `op`: (mie, ia, ia_unite)."""
    mie2 = _coppia(mie)
    ia2 = list(ia)
    u2 = set(ia_unite or ())
    if op["insieme"]:
        mie2 = [op["a"], op["a"]]
    else:
        mie2[op["indice"]] = op["a"]
    if op["a"] != FIN and op["a"] in ia2:
        ia2 = [c for c in ia2 if c != op["a"]]
        u2.discard(op["a"])
    return mie2, ia2, u2


def _atteso_prossimo(mie, ia, ia_unite, ia_arrivate=0):
    """
    Valore atteso di un lancio extra giocato bene dallo stato dato: si sceglie
    nel menu' il tiro migliore (+BOOST_EXTRA) e si media sull'esito.
    """
    v = {}
    for t in TIRI:
        ops = scegli_pedina(mie, ia, t["n"], ia_unite, ia_arrivate)
        v[t["n"]] = ops[0]["valore"] if ops else 0
    return max(sum(p * v[n] for n, p in distribuzione(sc, BOOST_EXTRA).items())
               for sc in v)


def valuta_tiri(mie, ia, ia_unite=None, ia_arrivate=0):
    """
    Una riga per ogni tiro selezionabile nel menu' Probabilita', ordinate dal
    migliore. `valore` e' il valore ATTESO di quella scelta: con il tiro
    selezionato che esce piu' spesso (+BOOST) si media il valore della mossa
    di ogni possibile esito. Per Yut e Mo si somma il lancio extra gratuito
    (P_RILANCIO). `opzione` e' la mossa che farai se esce proprio quel tiro.
    """
    mie = _coppia(mie)
    per_tiro = {}
    for t in TIRI:
        ops = scegli_pedina(mie, ia, t["n"], ia_unite, ia_arrivate)
        best = ops[0] if ops else None
        pr = P_RILANCIO.get(t["n"], 0.0)
        bonus = 0.0
        if pr:
            if best is not None:
                m2, i2, u2 = muovi(mie, ia, ia_unite, best)
            else:
                m2, i2, u2 = mie, ia, ia_unite
            bonus = pr * _atteso_prossimo(m2, i2, u2, ia_arrivate)
        per_tiro[t["n"]] = (best, bonus, (best["valore"] if best else 0) + bonus)

    righe = []
    for t in TIRI:
        best, bonus, v_esito = per_tiro[t["n"]]
        dist = distribuzione(t["n"], BOOST)
        atteso = sum(dist[n] * per_tiro[n][2] for n in dist)
        righe.append({
            "tiro": t["k"], "passi": t["n"], "rilancio": P_RILANCIO.get(t["n"], 0) > 0,
            "prob_base": t["p"], "prob_scelto": dist[t["n"]], "opzione": best,
            "esiti": [best["nome_a"]] if best else ["nessuna mossa"],
            "etichette": best["etichette"] if best else [],
            "guadagno": best["guadagno"] if best else 0,
            "mangia": best["mangia"] if best else 0,
            "arriva": best["arriva"] if best else 0,
            "scorciatoia": best["scorciatoia"] if best else 0,
            "unione": best["unione"] if best else 0,
            "bonus": bonus, "valore_esito": v_esito, "valore": atteso,
        })
    righe.sort(key=lambda r: -r["valore"])
    return righe


def motivazione_pedina(o):
    if o["etichette"]:
        return ", ".join(e.lower() for e in o["etichette"])
    delta = o["valore"]
    if delta > 0:
        return f"recuperi {delta} passi"
    return f"arretri di {-delta} passo/i" if delta < 0 else "nessun vantaggio"


def motivazione(r):
    """Frase che spiega perche' quel tiro."""
    parti = []
    if r["mangia"]:
        parti.append(f"mangi {r['mangia']} pedin{'a' if r['mangia'] == 1 else 'e'} "
                     f"IA (+{10 * r['mangia']} punti)")
    if r["arriva"]:
        parti.append(f"porti a casa {r['arriva']} pedina (+{10 * r['arriva']} punti)")
    if r["unione"]:
        parti.append("sovrapponi le pedine: da qui avanzano insieme")
    if r["scorciatoia"]:
        parti.append("agganci una scorciatoia")
    if r["rilancio"] and r.get("bonus", 0) > 0:
        parti.append(f"lancio extra gratis (vale ~{r['bonus']:.1f} passi)")
    if r["guadagno"] > 0:
        parti.append(f"recuperi {r['guadagno']} passi")
    return ", ".join(parti) if parti else "nessun vantaggio particolare"
