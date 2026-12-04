"""
Lettura della finestra "Il Puzzle dei pesci" dallo schermo.  Creato da xTheCrow.

Solo cattura di immagini: nessun input verso il client.

Geometria (misurata sugli screenshot ricevuti, client italiano, scala 1:1).
  ancora = pulsante "Aiuto" (template identico al pixel), angolo alto-sinistra = (ax, ay)
  griglia 6 colonne x 4 righe, celle 32x32 px, angolo alto-sinistra = (ax, ay-142)
  riquadro "Quantita'" (mosse fatte) = (ax+202, ay+3, 52x22), cifre 4x7 px
  riquadro Deluxe (in alto a destra)  = (ax+214, ay-117, 33x32)
  riquadro baule normale (sotto)      = (ax+214, ay-66, 33x42)

Colori dei pezzi (fissi per forma, tonalita' HSV di OpenCV 0..179):
  rosso 4 (Z) · arancione 17 (singolo) · giallo 26 (angolo) · verde 60 (L)
  ciano 91 (quadrato) · blu 110 (barra) · viola ~145 (Deluxe 2x3)

Il pezzo "in mano" segue il mouse; sotto di lui il gioco disegna la sagoma grigia
dove si incastrerebbe (rosso scuro se la posizione non e' valida).
"""
import os

import cv2
import numpy as np

BASE = os.path.dirname(os.path.abspath(__file__))
ASSETS = os.path.join(BASE, "assets")

RIGHE, COLONNE, CELLA = 4, 6, 32
GRIGLIA_DY = -142
BOX_QUANTITA = (202, 3, 52, 22)
BOX_DELUXE = (214, -117, 33, 32)
BOX_BAULE = (214, -66, 33, 42)
SOGLIA_ANCORA = 0.90

CLASSI = ("rosso", "arancione", "giallo", "verde", "ciano", "blu", "viola")
PEZZO_DI_CLASSE = {"arancione": "singolo", "blu": "barra", "verde": "elle", "giallo": "angolo",
                   "ciano": "quadrato", "rosso": "zeta", "viola": "deluxe"}
CELLE_DI_CLASSE = {"arancione": 1, "blu": 3, "verde": 3, "giallo": 3, "ciano": 4, "rosso": 4, "viola": 6}

SOGLIA_SOLIDA = 0.80      # frazione minima di una cella coperta da un solo colore per dirla "piena"
SOGLIA_OMBRA = 20         # pixel minimi di sagoma in una cella perche' la cella conti come 'sotto il pezzo'
SOGLIA_BLOB = 300         # pixel minimi di un pezzo in mano (un quadratino pieno ne ha ~900)

# ---------------------------------------------------------------------------
# Cifre a pixel 4x7 (stesso carattere del client usato in Yutnori/Okey).
# ✅ 0 e 3 verificati sul riquadro "Quantita'" degli screenshot; le altre arrivano dalle
# tabelle di Yutnori/Okey (❓ qui non ancora viste).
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
_GLIFI = {k: np.array([[c == "#" for c in r] for r in v], dtype=bool) for k, v in _GLIFI_TXT.items()}
SOGLIA_CIFRA = 150
DIST_MAX_CIFRA = 2


def glifi_in_box(img, x0, y0, w, h):
    """Bitmap booleane (7 righe) dei glifi bianchi trovati nel riquadro, da sinistra a destra."""
    c = img[y0:y0 + h, x0:x0 + w]
    if c.size == 0:
        return []
    acceso = c.min(axis=2) > SOGLIA_CIFRA          # bianco: tutti i canali alti
    acceso[:, :3] = False
    acceso[:, -3:] = False
    acceso[:2, :] = False
    acceso[-2:, :] = False
    n_comp, etich, stat, _ = cv2.connectedComponentsWithStats(acceso.astype(np.uint8), connectivity=8)
    for k in range(1, n_comp):
        if stat[k, cv2.CC_STAT_HEIGHT] > 8 or stat[k, cv2.CC_STAT_WIDTH] > 8:
            acceso[etich == k] = False
    righe = np.where(acceso.any(axis=1))[0]
    if righe.size == 0 or righe.max() - righe.min() + 1 > 7:
        return []
    acceso = acceso[righe.min():righe.min() + 7]
    if acceso.shape[0] < 7:
        acceso = np.vstack([acceso, np.zeros((7 - acceso.shape[0], acceso.shape[1]), bool)])
    cols = acceso.any(axis=0)
    out, i, n = [], 0, acceso.shape[1]
    while i < n:
        if not cols[i]:
            i += 1
            continue
        j = i
        while j < n and cols[j]:
            j += 1
        out.append(acceso[:, i:j].copy())
        i = j
    return out


def riconosci(glifo, extra=None):
    """Cifra corrispondente al glifo (con eventuali glifi imparati), None se incerto."""
    punt = []
    for k, t in {**_GLIFI, **(extra or {})}.items():
        if t.shape == glifo.shape:
            punt.append((int((t != glifo).sum()), k))
    if not punt:
        return None
    punt.sort()
    d, k = punt[0]
    if d > DIST_MAX_CIFRA or (len(punt) > 1 and punt[1][0] - d < 2):
        return None
    return k


def chiave_glifi(glifi):
    return b"|".join(np.packbits(g).tobytes() + bytes(g.shape) for g in glifi)


# ---------------------------------------------------------------------------
def classi_pixel(bgr):
    """Matrice (H,W) di int8: indice in CLASSI, -1 sfondo, 10 = sagoma grigia (valida),
    11 = sagoma rosso scuro (posizione non valida)."""
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    h, s, v = hsv[..., 0].astype(int), hsv[..., 1].astype(int), hsv[..., 2].astype(int)
    out = np.full(h.shape, -1, dtype=np.int8)
    vivo = (s >= 150) & (v >= 160)
    out[vivo & ((h <= 9) | (h >= 170))] = 0      # rosso
    out[vivo & (h >= 10) & (h <= 21)] = 1        # arancione
    out[vivo & (h >= 22) & (h <= 40)] = 2        # giallo
    out[vivo & (h >= 41) & (h <= 80)] = 3        # verde
    out[vivo & (h >= 81) & (h <= 100)] = 4       # ciano
    out[vivo & (h >= 101) & (h <= 125)] = 5      # blu
    out[vivo & (h >= 126) & (h <= 169)] = 6      # viola
    out[(s <= 45) & (v >= 115) & (v <= 165)] = 10                                    # grigio
    out[((h <= 9) | (h >= 170)) & (s >= 200) & (v >= 100) & (v < 160)] = 11          # rosso scuro
    return out


class Visione:
    def __init__(self):
        p = os.path.join(ASSETS, "anchor_aiuto.png")
        self.ancora = cv2.imread(p)
        if self.ancora is None:
            raise RuntimeError("assets/anchor_aiuto.png mancante")
        self.ancora2 = cv2.imread(os.path.join(ASSETS, "anchor_quantita.png"))   # parola "Quantita'"
        self.ultima = None
        self.ultima_confidenza = 0.0

    def trova(self, schermo):
        """Angolo alto-sinistra del pulsante Aiuto (o, se coperto, ricavato dalla scritta Quantita')."""
        p = self._trova(schermo, self.ancora, (0, 0))
        if p is None and self.ancora2 is not None:
            p = self._trova(schermo, self.ancora2, (144, 6))
        self.ultima = p
        return p

    def _trova(self, schermo, ancora, scost):
        th, tw = ancora.shape[:2]
        ultima = (self.ultima[0] + scost[0], self.ultima[1] + scost[1]) if self.ultima else None
        zone = []
        if ultima:                                       # prima cerco vicino a dove l'ho trovata
            x, y = ultima
            zone.append((max(0, x - 60), max(0, y - 60)))
        zone.append((0, 0))
        for zx, zy in zone:
            if zx or zy:
                sub = schermo[zy:zy + th + 120, zx:zx + tw + 120]
            else:
                sub = schermo
            if sub.shape[0] < th or sub.shape[1] < tw:
                continue
            res = cv2.matchTemplate(sub, ancora, cv2.TM_CCOEFF_NORMED)
            _, mx, _, loc = cv2.minMaxLoc(res)
            self.ultima_confidenza = float(mx)
            if mx >= SOGLIA_ANCORA:
                return (loc[0] + zx - scost[0], loc[1] + zy - scost[1])
        return None

    def leggi(self, schermo, noto=None):
        """
        noto: dict {(r, c): indice_classe} delle celle gia' confermate (serve a distinguere il
        pezzo in mano dai pezzi gia' piazzati).  Restituisce None se la finestra non c'e'.
        """
        pos = self.trova(schermo)
        if pos is None:
            return None
        ax, ay = pos
        gx, gy = ax, ay + GRIGLIA_DY
        H, W = schermo.shape[:2]
        # zona di analisi: griglia + un po' di margine e la fascia a destra, senza i riquadri dei bauli
        x0, y0 = max(0, gx - 14), max(0, gy - 14)
        x1, y1 = min(W, gx + COLONNE * CELLA + 70), min(H, gy + RIGHE * CELLA + 14)
        if x1 - x0 < 100 or y1 - y0 < 100:
            return None
        roi = schermo[y0:y1, x0:x1]
        cls = classi_pixel(roi)
        for bx, by, bw, bh in (BOX_DELUXE, BOX_BAULE):
            xa, ya = ax + bx - x0, ay + by - y0
            cls[max(0, ya):max(0, ya + bh), max(0, xa):max(0, xa + bw)] = -1

        # sagome fantasma (grigio = valida, rosso scuro = non valida): solo regioni larghe almeno 3 px,
        # cosi' le linee sottili dei bordi non contano
        k3 = np.ones((3, 3), np.uint8)
        gri = cv2.morphologyEx((cls == 10).astype(np.uint8), cv2.MORPH_OPEN, k3)
        ros = cv2.morphologyEx((cls == 11).astype(np.uint8), cv2.MORPH_OPEN, k3)
        frac = np.zeros((RIGHE, COLONNE, 7), dtype=float)
        n_gri = np.zeros((RIGHE, COLONNE), dtype=int)
        n_ros = np.zeros((RIGHE, COLONNE), dtype=int)
        for r in range(RIGHE):
            for c in range(COLONNE):
                xa, ya = gx + c * CELLA - x0, gy + r * CELLA - y0
                n_gri[r, c] = int(gri[max(0, ya):ya + CELLA, max(0, xa):xa + CELLA].sum())
                n_ros[r, c] = int(ros[max(0, ya):ya + CELLA, max(0, xa):xa + CELLA].sum())
                xa, ya = xa + 6, ya + 6                    # area interna 20x20 per i colori pieni
                blocco = cls[ya:ya + 20, xa:xa + 20]
                if blocco.shape != (20, 20):
                    continue
                for k in range(7):
                    frac[r, c, k] = (blocco == k).mean()
        solido = {}
        parziale = False
        for r in range(RIGHE):
            for c in range(COLONNE):
                k = int(frac[r, c].argmax())
                if frac[r, c, k] >= SOGLIA_SOLIDA:
                    solido[(r, c)] = k
                elif frac[r, c].max() >= 0.04:
                    parziale = True
        ombra = [(r, c) for r in range(RIGHE) for c in range(COLONNE)
                 if n_gri[r, c] >= SOGLIA_OMBRA or n_ros[r, c] >= SOGLIA_OMBRA]
        ombra_valida = (n_gri.sum() >= n_ros.sum()) if ombra else None
        # --- pezzo in mano: colore non spiegato dalle celle gia' note
        spiegato = np.zeros(cls.shape, dtype=bool)
        for (r, c), k in (noto or {}).items():
            xa, ya = gx + c * CELLA - x0, gy + r * CELLA - y0
            sub = cls[max(0, ya):ya + CELLA, max(0, xa):xa + CELLA]
            spiegato[max(0, ya):ya + CELLA, max(0, xa):xa + CELLA] |= (sub == k)
        tenuto, area_t = None, 0
        for k in range(7):
            m = ((cls == k) & ~spiegato).astype(np.uint8)
            if m.sum() < SOGLIA_BLOB:
                continue
            n, _, stat, _ = cv2.connectedComponentsWithStats(m, connectivity=8)
            a = int(stat[1:, cv2.CC_STAT_AREA].max()) if n > 1 else 0
            if a >= SOGLIA_BLOB and a > area_t:
                tenuto, area_t = k, a
        pulito = not ombra and not parziale and tenuto is None
        # --- contatori
        qx, qy, qw, qh = BOX_QUANTITA
        gl = glifi_in_box(schermo, ax + qx, ay + qy, qw, qh)
        dx, dy, dw, dh = BOX_DELUXE
        zona = schermo[ay + dy + 6:ay + dy + dh - 6, ax + dx + 6:ax + dx + dw - 6]
        deluxe = bool(zona.size and zona.mean() > 45)      # riquadro vuoto = quasi nero (media ~9), pieno ~125
        return {
            "origine": (ax, ay), "solido": solido, "parziale": parziale, "ombra": ombra,
            "ombra_valida": ombra_valida, "tenuto": tenuto, "area_tenuto": area_t, "pulito": pulito,
            "glifi_quantita": gl, "deluxe": deluxe,
        }
