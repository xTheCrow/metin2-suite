"""Decorazioni natalizie statiche per gli overlay (nessuna animazione: zero impatto sulle prestazioni).
Metti NATALE = False per toglierle."""
import math
import tkinter as tk

NATALE = True
LUCI = ("#e03030", "#f0c030", "#3aa84a", "#3a8ae0")
VERDE_BORDO = "#2f7a3a"
ROSSO_BORDO = "#a02828"


def bordo_colore(default):
    return VERDE_BORDO if NATALE else default


def titolo(testo):
    return ("🎄 " + testo + " ❄") if NATALE else testo


def ghirlanda(parent, bg, larghezza=0):
    """Canvas alto 22 px con un filo di luci colorate; si ridisegna quando cambia la larghezza."""
    if not NATALE:
        return None
    c = tk.Canvas(parent, height=22, bg=bg, highlightthickness=0, bd=0)

    def disegna(_e=None):
        c.delete("all")
        w = max(c.winfo_width(), 60)
        pts = [(x, 4 + 6 * math.sin(x / w * math.pi * 6)) for x in range(0, w + 1, 6)]
        c.create_line(*[v for p in pts for v in p], fill="#2a5a30", width=2, smooth=True)
        for i, x in enumerate(range(10, w - 6, 26)):
            y = 4 + 6 * math.sin(x / w * math.pi * 6) + 3
            col = LUCI[i % len(LUCI)]
            c.create_line(x, y - 3, x, y + 1, fill="#2a5a30")
            c.create_oval(x - 4, y + 1, x + 4, y + 11, fill=col, outline="")
            c.create_oval(x - 2, y + 3, x, y + 5, fill="#ffffffaa" if False else "#ffffff", outline="")
        for sx, sy in ((w - 14, 2), (w - 30, 9), (14, 18), (w // 2, 19)):
            c.create_text(sx, sy, text="✦", fill="#dfe8f0", font=("Segoe UI", 7))

    c.bind("<Configure>", disegna)
    return c
