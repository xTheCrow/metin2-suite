"""Spiegazione della mossa consigliata dall'Okey: perche' proprio quella e non le altre.

Tutto quello che compare e' calcolato dai dati dell'engine (percentuali, combinazioni in mano, carte non ancora
uscite): niente frasi generiche. Con il mazzo grande le percentuali sono stime da simulazioni (errore ~2 punti
percentuali, e di solito per difetto); nel finale sono esatte (okey_esatto).
"""
import okey_engine as E

LIMITE_ALT = 3                      # quante alternative commentare (piu' la miglior giocata, se c'e')


def _nome(c):
    return f"{E.num(c)} {E.COL_NAME[E.col(c)]}"


def _comb(cards):
    """«scala pura 3-4-5 blu» / «scala mista 3-4-5» / «tris di 7»."""
    t = sorted(cards, key=E.num)
    kind = E.triple_kind(t)
    if kind == "tris":
        return f"tris di {E.num(t[0])}"
    nums = "-".join(str(E.num(c)) for c in t)
    return f"{kind} {nums}" + (f" {E.COL_NAME[E.col(t[0])]}" if kind == "scala pura" else "")


def attese(mano, non_viste):
    """Combinazioni a UNA carta dal completamento, con la carta mancante ancora fra quelle non viste.
    -> [(punti, carte_della_combinazione, carta_mancante)] per punti decrescenti."""
    hm, um = E.mask_of(mano), E.mask_of(non_viste)
    out = []
    for i in range(E.NT):
        cs = E.TR_CARDS[i]
        dentro = [c for c in cs if hm >> c & 1]
        if len(dentro) == 2:
            manca = next(c for c in cs if c not in dentro)
            if um >> manca & 1:
                out.append((int(E.TR_PTS[i]), cs, manca))
    out.sort(key=lambda t: -t[0])
    return out


def potenziale(carta, mano, non_viste):
    """Combinazioni ancora realizzabili che comprendono `carta` (le altre due in mano o non ancora viste).
    -> (quante, punti massimi)."""
    base = E.mask_of([c for c in mano if c != carta]) | E.mask_of(non_viste)
    n, mx = 0, 0
    for i in range(E.NT):
        cs = E.TR_CARDS[i]
        if carta in cs and all(c == carta or base >> c & 1 for c in cs):
            n += 1
            mx = max(mx, int(E.TR_PTS[i]))
    return n, mx


def _etich(m):
    return ("Gioca " if m["type"] == "play" else "Scarta ") + " · ".join(_nome(c) for c in m["cards"])


def _resto(mano, m):
    return [c for c in mano if c not in m["cards"]]


def _elenco_attese(att, n=3):
    if not att:
        return "nessuna"
    return "; ".join(f"{_nome(m)} → {_comb(cs)} (+{p})" for p, cs, m in att[:n])


def _pp(x):
    return f"{x * 100:.1f}%"


def spiega(mano, non_viste, punti, mazzo_x, ordinate, best, target_eff, crit, tol, dinamico=False, soglia=0.20,
           max_disp=None, sims=1500, esatto=False, peso=None):
    """-> [(titolo, [righe])]. crit == "util": modalita' dinamica a valore atteso (argento 1, oro `peso`)."""
    sezioni = []
    obiettivo = 400 if target_eff >= 400 else 300
    nome_ob = "oro (400)" if obiettivo == 400 else "argento (300)"

    # ---- 1. situazione e obiettivo -------------------------------------------------------
    r = []
    if punti >= 300:
        r.append("Obiettivo oro (400): l'argento è già fatto, quindi è l'unica cosa che resta da guadagnare.")
    elif crit == "util":
        r.append(f"Modalità dinamica: scelgo la mossa con il valore più alto, valore = argento% + "
                 f"{peso - 1:g} × oro% (con soglia {soglia * 100:.0f}% l'oro vale {peso:g} volte l'argento). "
                 f"È la stessa regola per tutta la partita, quindi niente cambi oro/argento a metà strada.")
        if max(m["p400"] for m in ordinate) == 0:
            r.append("Nessuna mossa può arrivare all'oro: conta solo l'argento.")
        else:
            r.append("Mossa scelta: " + ("quella con più probabilità di oro." if obiettivo == 400 else
                                         "rinuncia a un po' di oro per proteggere l'argento, perché conviene di più."))
    elif dinamico:
        r.append(f"Modalità dinamica: obiettivo {nome_ob}" + (
            f", perché la miglior mossa ha più del {soglia * 100:.0f}% di probabilità di arrivare a 400."
            if obiettivo == 400 else f", perché nessuna mossa supera il {soglia * 100:.0f}% di probabilità di arrivare a 400."))
    else:
        r.append(f"Obiettivo scelto: {nome_ob}.")
    mancano = max(0, obiettivo - punti)
    r.append(f"Hai {punti} punti" + (f": te ne mancano {mancano}." if mancano else ": l'obiettivo è già raggiunto, ora conta salire."))
    r.append(f"Mazzo: {mazzo_x} carte. Ogni scarto ne pesca 1, ogni combinazione giocata ne pesca 3: "
             f"puoi fare al massimo {mazzo_x} scarti prima che finisca.")
    if max_disp is not None:
        r.append(f"Massimo teorico ancora ottenibile con le carte non uscite: {max_disp} punti.")
    sezioni.append(("Situazione", r))

    # ---- 2. criterio ---------------------------------------------------------------------
    if crit == "util":
        crit_txt = (f"Criterio: 1) valore = argento% + {peso - 1:g} × oro%; 2) a parità, più oro; 3) più argento; "
                    "4) punteggio medio finale.")
    elif crit == "mean" and best["p400"] == 0 and (obiettivo == 300 and best["p300"] == 0 or obiettivo == 400):
        crit_txt = (f"Nessuna mossa può più raggiungere {obiettivo}: si sceglie quella che dà il punteggio medio finale più alto.")
    elif obiettivo == 400:
        crit_txt = ("Criterio: 1) probabilità di arrivare ad almeno 400; 2) a parità, punteggio medio finale.")
    else:
        crit_txt = ("Criterio: 1) probabilità di arrivare ad almeno 300; 2) a parità, probabilità di arrivare a 400; "
                    "3) punteggio medio finale.")
    if esatto:
        metodo = ("Percentuali ESATTE: ho considerato tutte le pescate possibili e per ognuna la giocata migliore "
                  "(nessun errore statistico). «Punteggio medio» = media giocando per fare più punti possibile.")
    else:
        metodo = (f"Percentuali STIMATE con {sims} simulazioni: «a parità» = differenza entro ±{tol * 100:.1f} punti "
                  f"percentuali (rumore statistico). Le simulazioni giocano in modo semplice, quindi le % sono più "
                  f"basse di quelle vere (su 500 partite di prova, a inizio partita circa la metà). Da mazzo "
                  f"≤ 9 diventano esatte.")
    sezioni.append(("Come scelgo", [crit_txt, metodo]))

    # ---- 3. perche' questa mossa ---------------------------------------------------------
    r = []
    resto = _resto(mano, best)
    att_best = attese(resto, non_viste)
    r.append(f"{_etich(best)}: argento {_pp(best['p300'])}, oro {_pp(best['p400'])}, punteggio medio finale "
             f"{best['mean']:.0f}.")
    if best["type"] == "play":
        r.append(f"Vale +{best['pts']} punti ({_comb(best['cards'])}) e subito {punti + best['pts']} in totale; "
                 f"pesca 3 carte (mazzo da {mazzo_x} a {max(0, mazzo_x - 3)}).")
    else:
        c = best["cards"][0]
        n, mx = potenziale(c, mano, non_viste)
        if n == 0:
            r.append(f"La {_nome(c)} non può più entrare in nessuna combinazione realizzabile: è la carta meno utile.")
        else:
            r.append(f"Della {_nome(c)} restano {n} combinazioni ancora realizzabili (la migliore vale {mx} punti).")
        gioc = next((m for m in ordinate if m["type"] == "play"), None)
        if gioc is not None:
            r.append(f"Hai già {_comb(gioc['cards'])} da giocare (+{gioc['pts']}), ma giocarla ora darebbe "
                     f"{'oro' if obiettivo >= 400 else 'argento'} {_pp(gioc['p400'] if obiettivo >= 400 else gioc['p300'])} "
                     f"contro {_pp(best['p400'] if obiettivo >= 400 else best['p300'])}: pescare 3 carte svuota il mazzo "
                     f"(da {mazzo_x} a {max(0, mazzo_x - 3)}) e lascia meno turni.")
    r.append("Dopo la mossa ti restano a una carta dal completamento: " + _elenco_attese(att_best) + ".")
    r = [x for x in r if x]
    sezioni.append(("Perché questa mossa", r))

    # ---- 4. perche' non le altre -----------------------------------------------------------
    alt = [m for m in ordinate if m is not best][:LIMITE_ALT]
    gioc = next((m for m in ordinate if m is not best and m["type"] == "play"), None)
    if gioc is not None and gioc not in alt:
        alt.append(gioc)
    r = []
    prim = "p400" if obiettivo >= 400 else "p300"
    for m in alt:
        gap = best[prim] - m[prim]
        riga = (f"{_etich(m)}: argento {_pp(m['p300'])}, oro {_pp(m['p400'])}, media {m['mean']:.0f}")
        if crit == "util":
            gu = best["util"] - m["util"]
            if abs(gu) <= tol:
                riga += " → alla pari sul valore: va bene anche questa; a parità scelgo più oro."
            else:
                riga += (f" → valore {m['util'] * 100:.1f} contro {best['util'] * 100:.1f}"
                         + (": più oro ma perde troppo argento." if m["p400"] > best["p400"] else "."))
        elif abs(gap) <= tol:
            riga += (f" → alla pari con la consigliata su {'oro' if obiettivo >= 400 else 'argento'}: "
                     f"va bene anche questa; a parità scelgo più punti medi ({best['mean']:.0f} contro {m['mean']:.0f}).")
        else:
            riga += f" → {gap * 100:.1f} punti percentuali in meno su {'oro' if obiettivo >= 400 else 'argento'}."
            if obiettivo < 400 and m["p400"] > best["p400"] + tol:
                riga += " Ha più oro, ma l'obiettivo è prima assicurare l'argento."
        r.append(riga)
        motivi = []
        if m["type"] == "play":
            motivi.append(f"vale +{m['pts']} ma pesca 3 carte: il mazzo scende da {mazzo_x} a {max(0, mazzo_x - 3)} "
                          f"e restano meno turni per costruire altro")
        else:
            c = m["cards"][0]
            n, mx = potenziale(c, mano, non_viste)
            if n:
                motivi.append(f"la {_nome(c)} partecipa a {n} combinazioni ancora realizzabili (max {mx})")
            else:
                motivi.append(f"la {_nome(c)} non serve a nessuna combinazione, ma scartarla non migliora le tue attese")
        att_m = attese(_resto(mano, m), non_viste)
        perse = [t for t in att_best if t[1] not in [a[1] for a in att_m]]
        nuove = [t for t in att_m if t[1] not in [a[1] for a in att_best]]
        if perse:
            motivi.append("perderesti: " + _elenco_attese(perse, 2))
        if nuove:
            motivi.append("in più avresti: " + _elenco_attese(nuove, 2))
        r.append("    " + "; ".join(motivi) + ".")
    if r:
        sezioni.append(("Perché non le altre", r))
    return sezioni
