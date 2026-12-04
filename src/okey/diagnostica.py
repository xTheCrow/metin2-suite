"""
Controllo dell'installazione e della lettura.

  python diagnostica.py                  legge lo schermo adesso
  python diagnostica.py foto.png         legge un'immagine salvata

Stampa cosa vede (ancora, carte, mazzo, punteggio) e salva diagnostica_okey.png
con i riquadri letti, cosi' puoi controllare a occhio che siano nel posto giusto.
"""
import sys

import cv2
import numpy as np

from okey_vision import Visione, NOMI_COL, BOX_MAZZO, BOX_PUNTI


def main():
    if len(sys.argv) > 1:
        schermo = cv2.imread(sys.argv[1])
        if schermo is None:
            raise SystemExit(f"Non riesco ad aprire {sys.argv[1]}")
    else:
        import mss
        with mss.mss() as sct:
            schermo = cv2.cvtColor(np.array(sct.grab(sct.monitors[0])), cv2.COLOR_BGRA2BGR)
    v = Visione()
    r = v.leggi(schermo)
    if r is None:
        print(f"❌ Finestra Okey non trovata a scala 1:1 (confidenza {v.ultima_confidenza:.3f}, "
              "serve >= 0.90).")
        print(f"   Dimensione schermo catturato: {schermo.shape[1]}x{schermo.shape[0]} px")
        # cerco la scritta "Punti" a scale diverse: rivela zoom/scala di Windows
        migliore = (0.0, 1.0)
        for t in np.arange(0.5, 2.51, 0.05):
            sm = cv2.resize(schermo, None, fx=1 / t, fy=1 / t,
                            interpolation=cv2.INTER_AREA if t > 1 else cv2.INTER_LINEAR)
            if sm.shape[0] < v.ancora.shape[0] or sm.shape[1] < v.ancora.shape[1]:
                continue
            _, mx, _, _ = cv2.minMaxLoc(cv2.matchTemplate(sm, v.ancora, cv2.TM_CCOEFF_NORMED))
            if mx > migliore[0]:
                migliore = (float(mx), float(t))
        print(f"   Miglior corrispondenza della scritta 'Punti': {migliore[0]:.3f} "
              f"alla scala {migliore[1]:.2f}")
        if migliore[0] >= 0.80 and abs(migliore[1] - 1) > 0.04:
            print(f"   👉 Causa probabile: il gioco e' ingrandito/ridotto (x{migliore[1]:.2f}). "
                  "Controlla la scala di Windows (100%) e le dimensioni dell'interfaccia del client.")
        else:
            print("   👉 Cause probabili: finestra Okey chiusa/coperta, interfaccia in un'altra lingua "
                  "(la scritta 'Punti' e' diversa), tema grafico diverso, oppure e' catturato "
                  "il monitor sbagliato.")
        print("   Manda a xTheCrow questo testo e il file diagnostica_okey.png.")
        cv2.imwrite("diagnostica_okey.png", schermo)
        return
    px, py = r["origine"]
    print(f"✅ Finestra trovata: ancora a ({px}, {py}), confidenza {v.ultima_confidenza:.3f}")
    for i, s in enumerate(r["mano"]):
        if s is None:
            txt = "vuoto"
        elif s == "ignota":
            txt = "❓ ILLEGGIBILE"
        else:
            txt = f"{s['num']} {NOMI_COL[s['col']]}" + ("" if s["aff"] == "sicura"
                                                       else "  (cifra dedotta)")
        print(f"  slot {i + 1}: {txt}")
    print(f"  mazzo (X): {r['mazzo']}   punteggio: {r['punti']}")
    out = schermo.copy()
    for i in range(5):
        x, y, w, h = v.rettangolo_slot(r["origine"], i)
        cv2.rectangle(out, (x, y), (x + w, y + h), (0, 255, 0), 1)
    for (dx, dy, w, h) in (BOX_MAZZO, BOX_PUNTI):
        cv2.rectangle(out, (px + dx, py + dy), (px + dx + w, py + dy + h), (0, 255, 255), 1)
    cv2.imwrite("diagnostica_okey.png", out)
    print("Salvato diagnostica_okey.png")


if __name__ == "__main__":
    main()
