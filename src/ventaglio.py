"""
Ventaglio: dispone i client METIN2 a scala, uno dietro l'altro, partendo da un angolo dello
schermo.  Metin2 Suite.

  - ogni finestra e' spostata di PASSO (dx, dy) rispetto alla precedente, verso l'interno dello
    schermo; la dimensione delle finestre non cambia;
  - la finestra piu' in alto sta davanti: cosi' di ogni client resta scoperta la barra in basso
    (vita/mana) e si riconosce a colpo d'occhio chi e' chi;
  - prima di spostare salva le posizioni attuali (ventaglio_prima.json) per poterle ripristinare.

Spostare client avviati come amministratore richiede di esserlo: se la Suite non lo e' lancia
questo modulo come amministratore (richiesta di Windows):

  python suite.py --ventaglio disponi --angolo alto-sx --margine 0 0 --passo 45 50 --hwnd 1,2,3
  python suite.py --ventaglio ripristina
"""
import json
import os
import sys

QUI = os.path.dirname(os.path.abspath(__file__))
import finestre_win as _W  # noqa: E402  (modulo reale; nei test si passa un modulo finto con W=...)

ANGOLI = {"alto-sx": "in alto a sinistra", "alto-dx": "in alto a destra",
          "basso-sx": "in basso a sinistra", "basso-dx": "in basso a destra"}
PASSO_MIN = 12


def cartella_dati():
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    p = os.environ.get("M2S_DATA") or os.path.join(base, "Metin2Suite")
    os.makedirs(p, exist_ok=True)
    return p


def _file(nome):
    return os.path.join(cartella_dati(), nome)


def _scrivi(nome, dati):
    tmp = _file(nome) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(dati, f)
    os.replace(tmp, _file(nome))


def _leggi(nome, predefinito):
    try:
        with open(_file(nome), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return predefinito


# ---------------------------------------------------------------------------
def calcola(dimensioni, area, angolo="alto-sx", margine=(0, 0), passo=(45, 50)):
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


def disponi(hwnds, angolo="alto-sx", margine=(0, 0), passo=(45, 50), W=_W):
    """Dispone i client nell'ordine dato. Restituisce un dizionario con l'esito."""
    hwnds = [h for h in hwnds if W.esiste(h)]
    if not hwnds:
        return {"ok": False, "messaggio": "Nessun client da disporre."}
    rett = {h: W.rettangolo_finestra(h) for h in hwnds}
    hwnds = [h for h in hwnds if rett[h]]
    # posizioni attuali, per «Ripristina»
    _scrivi("ventaglio_prima.json", {str(h): list(rett[h][:2]) for h in hwnds})
    area = W.area_lavoro(hwnds[0])
    pos, usato = calcola([rett[h][2:] for h in hwnds], area, angolo, margine, passo)
    negati = [h for h, (x, y) in zip(hwnds, pos) if not W.sposta(h, x, y)]
    W.metti_in_ordine(W.ordine_per_altezza(hwnds))
    msg = f"Disposti {len(hwnds) - len(negati)} client {ANGOLI.get(angolo, angolo)}"
    if tuple(usato) != (int(passo[0]), int(passo[1])):
        msg += f" (passo ridotto a {usato[0]}×{usato[1]} per stare nello schermo)"
    if negati:
        msg += f". {len(negati)} non spostati: Windows l'ha negato (serve l'amministratore)"
    return {"ok": not negati, "messaggio": msg + "."}


def ripristina(W=_W):
    prima = _leggi("ventaglio_prima.json", {})
    rimessi = negati = 0
    for h, (x, y) in prima.items():
        h = int(h)
        if not W.esiste(h):          # la finestra e' stata chiusa (Windows puo' riusare gli identificativi: pazienza)
            continue
        if W.sposta(h, x, y):
            rimessi += 1
        else:
            negati += 1
    if not prima:
        return {"ok": False, "messaggio": "Non ci sono posizioni salvate da ripristinare."}
    msg = f"Rimessi al loro posto {rimessi} client."
    if negati:
        msg += f" {negati} non spostati: Windows l'ha negato (serve l'amministratore)."
    return {"ok": not negati, "messaggio": msg}


# ---------------------------------------------------------------------------
def main(argv):
    """Uso dalla riga di comando (anche come amministratore): scrive l'esito in ventaglio_esito.json."""
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)     # stesse coordinate della Suite
    except Exception:
        pass

    def valore(nome, n=1, predefinito=None):
        if nome not in argv:
            return predefinito
        i = argv.index(nome)
        v = argv[i + 1:i + 1 + n]
        return v[0] if n == 1 else v

    try:
        azione = valore("--ventaglio", predefinito="disponi")
        if azione == "ripristina":
            esito = ripristina()
        else:
            hwnds = [int(x) for x in (valore("--hwnd", predefinito="") or "").split(",") if x.strip()]
            esito = disponi(hwnds, valore("--angolo", predefinito="alto-sx"),
                            [int(x) for x in valore("--margine", 2, ["0", "0"])],
                            [int(x) for x in valore("--passo", 2, ["45", "50"])])
    except Exception as e:                                  # noqa
        esito = {"ok": False, "messaggio": f"Errore: {e}"}
    try:
        _scrivi("ventaglio_esito.json", esito)
    except OSError:
        pass
    return 0 if esito.get("ok") else 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
