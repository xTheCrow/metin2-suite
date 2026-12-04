"""
Stato del Puzzle Pesca ricostruito dalle letture dello schermo.  Creato da xTheCrow.

  * celle confermate: aggiornate solo quando la griglia e' ferma (nessuna sagoma, nessun pezzo
    a cavallo di due celle) per CONFERME fotogrammi di fila, cosi' il pezzo che trascini con il
    mouse non viene scambiato per un pezzo piazzato;
  * pezzo in mano: colore non spiegato dalle celle confermate (stabile per STABILE fotogrammi);
  * mosse fatte ("Quantita'"): lette dalle cifre 4x7; se un glifo non e' ancora noto si conta
    ogni cambio del riquadro come +1 e il glifo viene imparato (e salvato) dal valore atteso.
"""
import json
import os

import numpy as np

import pesca_vision as V

DATI = os.environ.get("M2S_DATA", os.path.dirname(os.path.abspath(__file__)))
FILE_GLIFI = os.path.join(DATI, "pesca_glifi.json")
CONFERME = 3
STABILE = 2


def _carica_glifi():
    try:
        with open(FILE_GLIFI, encoding="utf-8") as f:
            d = json.load(f)
        return {k: np.array([[c == "#" for c in r] for r in v], dtype=bool) for k, v in d.items()}
    except Exception:
        return {}


def _salva_glifi(g):
    try:
        with open(FILE_GLIFI, "w", encoding="utf-8") as f:
            json.dump({k: ["".join("#" if x else "." for x in r) for r in v] for k, v in g.items()}, f)
    except Exception:
        pass


class Partita:
    def __init__(self, log=print):
        self.log = log
        self.celle = {}                 # (r, c) -> indice di classe, celle confermate
        self.tenuto = None              # indice di classe del pezzo in mano
        self.mosse = None               # mosse fatte (Quantita'), None se ignote
        self.deluxe = False             # c'e' almeno un Deluxe disponibile
        self.visibile = False
        self.imparati = _carica_glifi()
        self._pulito_n = 0
        self._cand = None
        self._tenuto_cand = (None, 0)
        self._chiave_q = None
        self._mosse_lette = None

    # -- helper ---------------------------------------------------------------
    def noto(self):
        return dict(self.celle)

    def occupazione(self):
        m = 0
        for (r, c) in self.celle:
            m |= 1 << (r * V.COLONNE + c)
        return m

    def pezzo_in_mano(self):
        return None if self.tenuto is None else V.PEZZO_DI_CLASSE[V.CLASSI[self.tenuto]]

    def imposta_mosse(self, n):
        self.mosse = max(0, int(n))

    # -- aggiornamento --------------------------------------------------------
    def aggiorna(self, lett):
        """lett: risultato di Visione.leggi (None = finestra non trovata). True se qualcosa e' cambiato."""
        prima = (frozenset(self.celle.items()), self.tenuto, self.mosse, self.deluxe, self.visibile)
        if lett is None:
            self.visibile = False
            return prima != (frozenset(self.celle.items()), self.tenuto, self.mosse, self.deluxe, self.visibile)
        self.visibile = True
        self.deluxe = bool(lett["deluxe"])

        # celle confermate: griglia ferma e identica per CONFERME fotogrammi
        ferma = not lett["ombra"] and not lett["parziale"]
        if ferma:
            sol = frozenset(lett["solido"].items())
            if sol == self._cand:
                self._pulito_n += 1
            else:
                self._cand, self._pulito_n = sol, 1
            if self._pulito_n >= CONFERME and dict(sol) != self.celle:
                vecchie = len(self.celle)
                self.celle = dict(sol)
                if len(self.celle) == 0 and vecchie > 0:
                    self.mosse = 0 if self.mosse is not None else None     # nuovo puzzle
                    self.log("NUOVO PUZZLE (griglia svuotata)")
        else:
            self._cand, self._pulito_n = None, 0

        # pezzo in mano. Se la griglia e' ferma e ci sono celle piene nuove, il pezzo e' appena stato
        # piazzato (la conferma arrivera' fra qualche fotogramma): non e' piu' in mano.
        t = lett["tenuto"]
        if ferma and set(lett["solido"]) - set(self.celle):
            t = None
        self._aggiorna_pezzo(t)
        self._aggiorna_mosse(lett["glifi_quantita"])
        dopo = (frozenset(self.celle.items()), self.tenuto, self.mosse, self.deluxe, self.visibile)
        return prima != dopo

    def _aggiorna_pezzo(self, t):
        if t == self._tenuto_cand[0]:
            n = self._tenuto_cand[1] + 1
        else:
            n = 1
        self._tenuto_cand = (t, n)
        if n >= STABILE and t != self.tenuto:
            self.tenuto = t
            return True
        return False

    def _aggiorna_mosse(self, glifi):
        if not glifi:
            return False
        chiave = V.chiave_glifi(glifi)
        cifre = [V.riconosci(g, self.imparati) for g in glifi]
        cambiato = False
        if all(c is not None for c in cifre):
            n = int("".join(cifre))
            if n != self.mosse:
                self.mosse, cambiato = n, True
        elif chiave != self._chiave_q and self._chiave_q is not None and self.mosse is not None:
            self.mosse += 1                                  # glifo non noto: ogni cambio = una mossa
            attese = str(self.mosse)
            if len(attese) == len(glifi):
                for ch, g in zip(attese, glifi):
                    if ch not in V._GLIFI and ch not in self.imparati:
                        self.imparati[ch] = g
                        self.log(f"IMPARATO glifo '{ch}' del riquadro Quantita'")
                _salva_glifi(self.imparati)
            cambiato = True
        self._chiave_q = chiave
        return cambiato
