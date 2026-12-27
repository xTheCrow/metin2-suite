"""Calcolo della cascata da un angolo dello schermo (il «ventaglio» di Metin2 Suite).

Ogni finestra e' spostata di PASSO (dx, dy) rispetto alla precedente, verso l'interno dello schermo, partendo
dall'angolo scelto; la dimensione delle finestre non cambia. Se non ci stanno tutte il passo si riduce da solo.
L'applicazione alle finestre (spostamento, ordine, ripristino) e' in clienti.py.
"""

ANGOLI = {"alto-sx": "in alto a sinistra", "alto-dx": "in alto a destra",
          "basso-sx": "in basso a sinistra", "basso-dx": "in basso a destra"}
PASSO_MIN = 12
PASSO_PREDEFINITO = (88, 29)     # si vede la barra del titolo (30 px) e una striscia a sinistra di ogni client


def calcola(dimensioni, area, angolo="alto-sx", margine=(0, 0), passo=PASSO_PREDEFINITO):
    """Posizioni del ventaglio.
    dimensioni = [(w, h), ...] delle finestre nell'ordine scelto (la prima sta nell'angolo)
    area       = (x, y, w, h) dello schermo utile
    -> ([(x, y), ...], (dx, dy) usato). Se il ventaglio non ci sta, il passo viene ridotto."""
    if not dimensioni:
        return [], tuple(passo)
    ax, ay, aw, ah = area
    mx, my = max(0, int(margine[0])), max(0, int(margine[1]))
    dx, dy = max(0, int(passo[0])), max(0, int(passo[1]))
    n = len(dimensioni)
    wmax = max(w for w, _ in dimensioni)
    hmax = max(h for _, h in dimensioni)
    if n > 1:                       # riduco il passo finche' l'ultima finestra resta nello schermo
        dx = min(dx, max(PASSO_MIN, (aw - mx - wmax) // (n - 1)))
        dy = min(dy, max(PASSO_MIN, (ah - my - hmax) // (n - 1)))
    destra, basso = angolo.endswith("dx"), angolo.startswith("basso")
    pos = []
    for i, (w, h) in enumerate(dimensioni):
        x = ax + aw - mx - w - i * dx if destra else ax + mx + i * dx
        y = ay + ah - my - h - i * dy if basso else ay + my + i * dy
        pos.append((x, y))
    return pos, (dx, dy)
