"""
Statistiche personali: registra ogni lancio (tiro scelto nel menu' Probabilita',
tiro uscito, se era un lancio extra) e ogni partita (punteggio, esito), e da li'
stima le probabilita' REALI del tuo client, correggendo i valori di partenza
presi da un helper della community.

Nessun invio in rete: tutto resta nel file statistiche.json accanto al tool.

Metodo: massima verosimiglianza penalizzata. I valori della community fanno da
"conoscenza a priori": con pochi lanci la stima resta vicina ad essi, con
centinaia di lanci vince quello che hai misurato tu.
"""

import json
import math
import os

BASE = os.path.dirname(os.path.abspath(__file__))
FILE = os.path.join(os.environ.get("M2S_DATA", BASE), "yutnori_statistiche.json")

PASSI = [-1, 1, 2, 3, 4, 5]
NOMI = {-1: "Back-do", 1: "Do", 2: "Ge", 3: "Geol", 4: "Yut", 5: "Mo"}

K_BASE = 80        # peso (in lanci) dei valori di partenza sulle probabilita' base
SIGMA_B = 0.05     # incertezza a priori sul boost del lancio normale
SIGMA_BX = 0.07    # idem sul lancio extra
MIN_LANCI = 1


def _dist(p, scelto, boost):
    """Distribuzione dei tiri se nel menu' e' scelto `scelto` (punti percentuali)."""
    p0 = p[scelto]
    nuovo = min(0.999, p0 + boost)
    resto = (1 - nuovo) / (1 - p0)
    return {n: (nuovo if n == scelto else p[n] * resto) for n in PASSI}


class Archivio:
    def __init__(self, prior_p, prior_b, prior_bx):
        self.prior_p = dict(prior_p)
        self.prior_b = prior_b
        self.prior_bx = prior_bx
        self.dati = {"lanci": [], "partite": []}
        self.carica()

    # ----------------------------------------------------------- file
    def carica(self):
        try:
            with open(FILE, encoding="utf-8") as f:
                d = json.load(f)
            self.dati["lanci"] = [tuple(x) for x in d.get("lanci", [])]
            self.dati["partite"] = list(d.get("partite", []))
        except Exception:
            pass

    def salva(self):
        try:
            tmp = FILE + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"lanci": self.dati["lanci"],
                           "partite": self.dati["partite"]}, f)
            os.replace(tmp, FILE)
        except Exception:
            pass

    # ------------------------------------------------------ registrazione
    def registra_lancio(self, scelto, uscito, extra):
        """scelto/uscito in passi (-1..5). Ritorna True se registrato."""
        if scelto not in PASSI or uscito not in PASSI:
            return False
        self.dati["lanci"].append((int(scelto), int(uscito), 1 if extra else 0))
        self.salva()
        return True

    def registra_partita(self, punteggio, esito, ia_goal):
        self.dati["partite"].append({"punti": punteggio, "esito": esito,
                                     "ia_goal": ia_goal})
        self.salva()

    # ------------------------------------------------------------- stima
    def stima(self):
        """
        Ritorna dict: p (probabilita' base), boost, boost_extra, n_lanci, n_extra.
        """
        lanci = self.dati["lanci"]
        norm, extra = {}, {}
        for s, u, x in lanci:
            tab = extra if x else norm
            tab[(s, u)] = tab.get((s, u), 0) + 1
        n_norm = sum(norm.values())
        n_extra = sum(extra.values())
        if n_norm + n_extra < MIN_LANCI:
            return {"p": dict(self.prior_p), "boost": self.prior_b,
                    "boost_extra": self.prior_bx, "n_lanci": 0, "n_extra": 0}

        prior = self.prior_p

        def softmax(th):
            m = max(th)
            e = [math.exp(t - m) for t in th]
            z = sum(e)
            return {n: e[i] / z for i, n in enumerate(PASSI)}

        def logpost(par):
            p = softmax(par[:6])
            b = min(0.6, max(0.0, par[6]))
            bx = min(0.6, max(0.0, par[7]))
            ll = 0.0
            for (s, u), c in norm.items():
                ll += c * math.log(max(1e-12, _dist(p, s, b)[u]))
            for (s, u), c in extra.items():
                ll += c * math.log(max(1e-12, _dist(p, s, bx)[u]))
            ll += K_BASE * sum(prior[n] * math.log(max(1e-12, p[n])) for n in PASSI)
            ll -= (b - self.prior_b) ** 2 / (2 * SIGMA_B ** 2)
            ll -= (bx - self.prior_bx) ** 2 / (2 * SIGMA_BX ** 2)
            return ll

        par = [math.log(prior[n]) for n in PASSI] + [self.prior_b, self.prior_bx]
        passo = [0.3] * 6 + [0.05, 0.05]
        migliore = logpost(par)
        # ricerca per coordinate: semplice e senza dipendenze
        for _ in range(60):
            mosso = False
            for i in range(8):
                for d in (+1, -1):
                    prova = list(par)
                    prova[i] += d * passo[i]
                    v = logpost(prova)
                    if v > migliore + 1e-9:
                        par, migliore, mosso = prova, v, True
                        break
            if not mosso:
                passo = [x / 2 for x in passo]
                if max(passo) < 1e-4:
                    break
        p = softmax(par[:6])
        return {"p": p, "boost": min(0.6, max(0.0, par[6])),
                "boost_extra": min(0.6, max(0.0, par[7])),
                "n_lanci": n_norm, "n_extra": n_extra}

    def riassunto_partite(self):
        pt = self.dati["partite"]
        n = len(pt)
        if not n:
            return {"n": 0}
        c = {"oro": 0, "argento": 0, "bronzo": 0}
        for p in pt:
            c[p["esito"]] = c.get(p["esito"], 0) + 1
        return {"n": n, "oro": c["oro"], "argento": c["argento"],
                "bronzo": c["bronzo"],
                "medio": sum(p["punti"] for p in pt if p["punti"] is not None) / n}
