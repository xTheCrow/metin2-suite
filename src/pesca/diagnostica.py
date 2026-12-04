"""
Diagnostica del Pesca Consigliere: mostra cosa legge dallo schermo (o da una foto).

  python diagnostica.py              cattura lo schermo ora
  python diagnostica.py foto.png     usa un'immagine

Salva diagnostica_pesca.png con le celle riconosciute e stampa il riepilogo.
"""
import os
import sys

import cv2
import numpy as np

import pesca_vision as V


def main():
    if len(sys.argv) > 1:
        img = cv2.imread(sys.argv[1])
    else:
        import mss
        with mss.mss() as sct:
            img = cv2.cvtColor(np.array(sct.grab(sct.monitors[0])), cv2.COLOR_BGRA2BGR)
    if img is None:
        raise SystemExit("Immagine non leggibile")
    v = V.Visione()
    r = v.leggi(img, None)
    if r is None:
        print(f"Finestra NON trovata (confidenza massima {v.ultima_confidenza:.3f}, serve >= {V.SOGLIA_ANCORA}).")
        print("Controlla: scala Windows 100%, client in italiano, finestra non coperta.")
        return
    ax, ay = r["origine"]
    print(f"Finestra trovata: pulsante Aiuto in ({ax}, {ay})")
    print(f"Celle piene: {len(r['solido'])}/24   sagome (ombra): {len(r['ombra'])}  valida={r['ombra_valida']}")
    print("Griglia (riga per riga):")
    for rr in range(V.RIGHE):
        print("   ", " ".join((V.CLASSI[r['solido'][(rr, c)]][:4] if (rr, c) in r['solido'] else "----").ljust(4)
                              for c in range(V.COLONNE)))
    t = r["tenuto"]
    print("Pezzo in mano (senza stato precedente, quindi vale solo a griglia vuota):",
          V.CLASSI[t] if t is not None else "nessuno")
    cifre = [V.riconosci(g) for g in r["glifi_quantita"]]
    print("Quantita' (mosse):", "".join(c or "?" for c in cifre) or "illeggibile")
    print("Deluxe disponibile:", "si" if r["deluxe"] else "no")
    out = img.copy()
    for rr in range(V.RIGHE):
        for c in range(V.COLONNE):
            x, y = ax + c * V.CELLA, ay + V.GRIGLIA_DY + rr * V.CELLA
            col = (0, 255, 0) if (rr, c) in r["solido"] else (0, 0, 255)
            cv2.rectangle(out, (x, y), (x + V.CELLA, y + V.CELLA), col, 1)
    cv2.imwrite("diagnostica_pesca.png", out)
    print("Salvato diagnostica_pesca.png")


if __name__ == "__main__":
    main()
