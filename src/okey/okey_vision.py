"""
Lettura della finestra "Gioco di carte Okey" dallo schermo.

Solo cattura di immagini: nessun input verso il client.

Geometria (misurata sugli screenshot, scala 1:1):
  ancora = parola "Punti" in basso nella finestra (template identico al pixel)
  slot mano i = (px-145+59*i, py-216), carta 38x51
  riquadro X (carte rimaste nel mazzo) = (px-72, py-4, 24x17)
  riquadro punteggio                   = (px+34, py-4, 89x17)
"""
import json
import os

import cv2
import numpy as np

BASE = os.path.dirname(os.path.abspath(__file__))
ASSETS = os.path.join(BASE, "assets")

SLOT_DX, SLOT_DY, SLOT_PASSO = -145, -216, 59
CARTA_W, CARTA_H = 38, 51
BOX_MAZZO = (-72, -4, 24, 17)
BOX_PUNTI = (34, -4, 89, 17)
SOGLIA_ANCORA = 0.90

# colori: 0 blu, 1 rosso, 2 giallo  (tonalita' HSV di OpenCV, 0..179)
NOMI_COL = ("blu", "rosso", "giallo")


# ---------------------------------------------------------------------------
# Cifre in carattere a pixel (punteggio e mazzo): stessi glifi di Yutnori.
# ---------------------------------------------------------------------------
_GLIFI_TXT = {
    "0": [".##.", "#..#", "#..#", "#..#", "#..#", "#..#", ".##."],
    "1": [".#.", "##.", ".#.", ".#.", ".#.", ".#.", "###"],
    "2": ["###.", "...#", "...#", "..#.", ".#..", "#...", "####"],
    "3": ["###.", "...#", "...#", ".##.", "...#", "...#", "###."],
    "4": ["...#.", "..##.", ".#.#.", "#..#.", "#####", "...#.", "...#."],
    "5": ["####", "#...", "#...", "###.", "...#", "...#", "###."],
    "6": [".##.", "#...", "#...", "###.", "#..#", "#..#", ".##."],
    "7": ["####", "...#", "..#.", "..#.", ".#..", ".#..", "#..."],
    "8": [".##.", "#..#", "#..#", ".##.", "#..#", "#..#", ".##."],
    "9": [".##.", "#..#", "#..#", ".###", "...#", "...#", ".##."],
}
_GLIFI = {k: np.array([[c == "#" for c in r] for r in v], dtype=bool)
          for k, v in _GLIFI_TXT.items()}
SOGLIA_CIFRA = 110
DIST_MAX_CIFRA = 2
AREA_MIN_CIFRA = 5          # pixel: sotto e' rumore (la cifra "1" ne ha 9)


def leggi_cifre(schermo, x0, y0, w, h):
    """Numero scritto col carattere a pixel; None se qualcosa non torna."""
    c = schermo[y0:y0 + h, x0:x0 + w]
    if c.size == 0:
        return None
    acceso = c.max(axis=2) > SOGLIA_CIFRA
    acceso[:, :2] = False
    acceso[:, -2:] = False
    n_comp, etich, stat, _ = cv2.connectedComponentsWithStats(
        acceso.astype(np.uint8), connectivity=8)
    for k in range(1, n_comp):
        # via i pezzi troppo grandi (bordi, decorazioni) e i puntini isolati (neve/scintille delle decorazioni):
        # la cifra piu' piccola ("1") ha 9 pixel, quindi meno di 5 pixel non e' mai una cifra
        if stat[k, cv2.CC_STAT_HEIGHT] > 7 or stat[k, cv2.CC_STAT_WIDTH] > 30 or \
                stat[k, cv2.CC_STAT_AREA] < AREA_MIN_CIFRA:
            acceso[etich == k] = False
    righe = np.where(acceso.any(axis=1))[0]
    if righe.size == 0 or righe.max() - righe.min() + 1 > 7:
        return None
    acceso = acceso[righe.min():righe.min() + 7]
    if acceso.shape[0] < 7:
        acceso = np.vstack([acceso, np.zeros((7 - acceso.shape[0], acceso.shape[1]), bool)])
    n = acceso.shape[1]
    colonne = acceso.any(axis=0)
    pos, out = 0, ""
    while True:
        while pos < n and not colonne[pos]:
            pos += 1
        if pos >= n:
            break
        if len(out) >= 4:
            return None
        punt = []
        for cifra, t in _GLIFI.items():
            wt = t.shape[1]
            if pos + wt <= n:
                punt.append((int((t != acceso[:, pos:pos + wt]).sum()), cifra, wt))
        if not punt:
            return None
        punt.sort()
        d, cifra, wt = punt[0]
        if d > DIST_MAX_CIFRA or (len(punt) > 1 and punt[1][0] - d < 2):
            return None
        out += cifra
        pos += wt
    return out or None


# ---------------------------------------------------------------------------
# Carte
# ---------------------------------------------------------------------------
def _carica_modelli():
    with open(os.path.join(ASSETS, "cifre_carte.json")) as f:
        d = json.load(f)
    mod = {}
    for cifra, lista in d.items():
        mod[int(cifra)] = [np.array([[c == "#" for c in r] for r in g], dtype=bool)
                           for g in lista]
    return mod


def _norm(g):
    return cv2.resize(g.astype(np.uint8) * 255, (24, 32), interpolation=cv2.INTER_AREA) > 127


def _iou(a, b):
    return float((a & b).sum()) / max(1, int((a | b).sum()))


def _buchi(g):
    """Numero di buchi (aree chiuse di almeno 6 pixel) del glifo."""
    m = np.pad((~g).astype(np.uint8), 1, constant_values=1)
    n, _, stat, _ = cv2.connectedComponentsWithStats(m, connectivity=4)
    # componente 0..: lo sfondo esterno e' quello che tocca il bordo del padding
    _, lab = cv2.connectedComponents(m, connectivity=4)
    esterno = lab[0, 0]
    cont = 0
    for k in range(1, n):
        if k != esterno and stat[k, cv2.CC_STAT_AREA] >= 6:
            cont += 1
    return cont


class LettoreCarte:
    SOGLIA_SI = 0.80        # somiglianza minima per accettare una cifra nota

    def __init__(self):
        self.modelli = _carica_modelli()
        self._norme = {c: [_norm(g) for g in lst] for c, lst in self.modelli.items()}

    # -- tipo di slot -------------------------------------------------------
    @staticmethod
    def colore(tile):
        """(colore, frazione) o (None, 0) se lo slot e' vuoto (dorso scuro)."""
        hsv = cv2.cvtColor(tile, cv2.COLOR_BGR2HSV)
        h, s, v = hsv[..., 0], hsv[..., 1], hsv[..., 2]
        vivo = (s > 130) & (v > 110)
        n = vivo.size
        blu = vivo & (h >= 98) & (h <= 125)
        rosso = vivo & ((h <= 8) | (h >= 170))
        giallo = vivo & (h >= 18) & (h <= 36)
        fr = [blu.sum() / n, rosso.sum() / n, giallo.sum() / n]
        k = int(np.argmax(fr))
        return (k, fr[k]) if fr[k] > 0.30 else (None, fr[k])

    SOGLIE_GLIFO = (90, 110, 130)     # luminosita' massima dei pixel "scuri": si prova la piu' severa, poi le tolleranti

    @staticmethod
    def glifo(tile, soglia=90):
        m = tile.max(axis=2) < soglia
        m[:8] = False
        m[44:] = False
        m[:, :5] = False
        m[:, 35:] = False
        ys, xs = np.where(m)
        if len(ys) < 20:
            return None
        return m[ys.min():ys.max() + 1, xs.min():xs.max() + 1]

    # similarita' minima e distacco dal secondo classificato per accettare una cifra su un'immagine
    # degradata (video compresso, finestra ridimensionata): con tutte le cifre 1..8 note non serve piu' dedurre
    SOGLIA_DEBOLE = 0.60
    DISTACCO = 0.10

    def numero(self, g):
        """(cifra, affidabilita) dal glifo scuro. Affidabilita: 'sicura', 'dedotta' o None."""
        gn = _norm(g)
        per_cifra = {}
        for c, lst in self._norme.items():
            per_cifra[c] = max(_iou(gn, t) for t in lst)
        ordine = sorted(per_cifra.items(), key=lambda kv: -kv[1])
        migliore, sim = ordine[0]
        secondo = ordine[1][1] if len(ordine) > 1 else 0.0
        if sim >= self.SOGLIA_SI:
            return migliore, "sicura"
        if sim >= self.SOGLIA_DEBOLE and sim - secondo >= self.DISTACCO:
            return migliore, "dedotta"        # lettura incerta ma netta: marcata col "?"
        # cifra mai vista (solo se manca un modello): l'Okey usa solo 1..8
        b = _buchi(g)
        manca = [c for c in range(1, 9) if c not in self.modelli]
        if b == 2 and 8 in manca:
            return 8, "dedotta"
        if b == 0 and 5 in manca and sim < self.SOGLIA_DEBOLE:
            return 5, "dedotta"
        return None, None

    def leggi_slot(self, tile):
        """-> None (vuoto) | dict(num, col, aff) | 'ignota'.
        Se la lettura con la soglia severa non e' sicura (immagine sfocata o compressa) riprova con soglie
        piu' tolleranti e tiene la prima lettura sicura, altrimenti la prima almeno netta."""
        k, fr = self.colore(tile)
        if k is None:
            return None
        prima = None
        for soglia in self.SOGLIE_GLIFO:
            g = self.glifo(tile, soglia)
            if g is None:
                continue
            n, aff = self.numero(g)
            if n is None:
                continue
            if aff == "sicura":
                return {"num": n, "col": k, "aff": aff}
            if prima is None:
                prima = {"num": n, "col": k, "aff": aff}
        return prima if prima else "ignota"


class Visione:
    def __init__(self):
        self.ancora = cv2.imread(os.path.join(ASSETS, "anchor_punti.png"))
        self.lettore = LettoreCarte()
        self.ultima = None            # (x, y) ultima posizione dell'ancora
        self.ultima_confidenza = 0.0

    def trova(self, schermo):
        a = self.ancora
        h, w = a.shape[:2]
        if self.ultima:
            x, y = self.ultima
            xa, ya = max(0, x - 6), max(0, y - 6)
            reg = schermo[ya:y + h + 6, xa:x + w + 6]
            if reg.shape[0] >= h and reg.shape[1] >= w:
                r = cv2.matchTemplate(reg, a, cv2.TM_CCOEFF_NORMED)
                _, mx, _, loc = cv2.minMaxLoc(r)
                if mx >= SOGLIA_ANCORA:
                    self.ultima = (xa + loc[0], ya + loc[1])
                    self.ultima_confidenza = mx
                    return self.ultima
        r = cv2.matchTemplate(schermo, a, cv2.TM_CCOEFF_NORMED)
        _, mx, _, loc = cv2.minMaxLoc(r)
        self.ultima_confidenza = float(mx)
        if mx >= SOGLIA_ANCORA:
            self.ultima = loc
            return loc
        self.ultima = None
        return None

    def leggi(self, schermo):
        """None se la finestra non c'e'; altrimenti dict con mano, mazzo, punti."""
        pos = self.trova(schermo)
        if pos is None:
            return None
        px, py = pos
        mano = []
        for i in range(5):
            x = px + SLOT_DX + SLOT_PASSO * i
            y = py + SLOT_DY
            if x < 0 or y < 0:
                mano.append("ignota")
                continue
            tile = schermo[y:y + 52, x:x + 39]
            if tile.shape[:2] != (52, 39):
                mano.append("ignota")
                continue
            mano.append(self.lettore.leggi_slot(tile))
        mx, my, mw, mh = BOX_MAZZO
        px_, py_, pw, ph = BOX_PUNTI
        mazzo = leggi_cifre(schermo, px + mx, py + my, mw, mh)
        punti = leggi_cifre(schermo, px + px_, py + py_, pw, ph)
        return {
            "origine": pos,
            "mano": mano,
            "mazzo": int(mazzo) if mazzo and int(mazzo) <= 24 else None,
            "punti": int(punti) if punti is not None else None,
        }

    def rettangolo_slot(self, origine, i):
        px, py = origine
        return (px + SLOT_DX + SLOT_PASSO * i, py + SLOT_DY, CARTA_W + 1, CARTA_H + 1)
