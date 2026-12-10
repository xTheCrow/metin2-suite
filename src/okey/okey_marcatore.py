"""
Marcatore: disegna un bordo colorato SOPRA le carte da cliccare, direttamente sullo schermo.

Non clicca e non scrive nulla nel gioco: sono solo piccole finestre colorate, trasparenti ai click
(il mouse ci passa attraverso), che stanno appena FUORI dal contorno delle carte, cosi' non coprono
nemmeno quello che l'OCR legge.   verde = gioca     rosso = scarta
"""
import sys
import tkinter as tk

import okey_engine as E
from okey_vision import SLOT_DX, SLOT_DY, SLOT_PASSO, CARTA_W, CARTA_H

SPESSORE = 4          # spessore del bordo
DISTANZA = 2          # distanza dal bordo della carta (la zona letta dall'OCR resta libera)
COL_GIOCA, COL_SCARTA = "#2ee62e", "#ff3030"


def posizioni_carte(d):
    """Indici (0..4) degli slot da cliccare, o [] se la mossa non e' tutta visibile sullo schermo."""
    if not isinstance(d, dict) or d.get("fase") != "consiglio" or not d.get("consiglio"):
        return []
    cards = set(d["consiglio"]["mossa"]["cards"])
    idx = [i for i, s in enumerate(d["slot"]) if isinstance(s, dict) and E.cid(s["num"], s["col"]) in cards]
    return idx if len(idx) == len(cards) else []


def barre(d, origine_schermo=(0, 0)):
    """[(x, y, w, h), ...] in coordinate schermo: 4 barre per ogni carta da cliccare."""
    idx = posizioni_carte(d)
    if not idx or not d.get("origine"):
        return []
    ox, oy = origine_schermo[0] + d["origine"][0], origine_schermo[1] + d["origine"][1]
    S, D, out = SPESSORE, DISTANZA, []
    for i in idx:
        x, y = ox + SLOT_DX + SLOT_PASSO * i, oy + SLOT_DY
        w, h = CARTA_W + 1, CARTA_H + 1          # la carta letta e' 39x52
        out += [(x - D - S, y - D - S, w + 2 * (D + S), S),          # alto
                (x - D - S, y + h + D, w + 2 * (D + S), S),          # basso
                (x - D - S, y - D, S, h + 2 * D),                    # sinistra
                (x + w + D, y - D, S, h + 2 * D)]                    # destra
    return out


class Marcatore:
    def __init__(self, root):
        self.root, self.finestre, self.ultimo = root, [], None

    def _nuova(self):
        w = tk.Toplevel(self.root)
        w.overrideredirect(True)
        w.attributes("-topmost", True)
        w.withdraw()
        return w

    @staticmethod
    def _passa_i_click(w):
        """Windows: la finestra non prende il focus e il mouse la attraversa."""
        if sys.platform != "win32":
            return
        try:
            import ctypes
            w.update_idletasks()
            u = ctypes.windll.user32
            hwnd = u.GetParent(w.winfo_id()) or w.winfo_id()
            stile = u.GetWindowLongW(hwnd, -20)
            u.SetWindowLongW(hwnd, -20, stile | 0x00080000 | 0x00000020 | 0x08000000 | 0x00000080)
        except Exception:
            pass

    def mostra(self, lista, colore):
        chiave = (tuple(lista), colore)
        if chiave == self.ultimo:
            return
        self.ultimo = chiave
        while len(self.finestre) < len(lista):
            w = self._nuova()
            w._pronta = False
            self.finestre.append(w)
        for w, (x, y, ww, hh) in zip(self.finestre, lista):
            w.configure(bg=colore)
            w.geometry(f"{ww}x{hh}{x:+d}{y:+d}")
            w.deiconify()
            if not w._pronta:
                self._passa_i_click(w)
                w._pronta = True
            w.attributes("-topmost", True)
        for w in self.finestre[len(lista):]:
            w.withdraw()

    def nascondi(self):
        if self.ultimo is not None:
            self.ultimo = None
            for w in self.finestre:
                w.withdraw()
