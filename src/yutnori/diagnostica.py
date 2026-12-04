"""
Diagnostica — verifica che tutto sia a posto prima di usare l'overlay.

Mettilo nella cartella yutnori_vision e lancia:
    python diagnostica.py

Apri la finestra Yutnori nel gioco prima di eseguirlo.
"""

import os
import sys

OK = "[ok]  "
NO = "[NO]  "
WARN = "[!]   "

print("=" * 58)
print(" DIAGNOSTICA YUTNORI CONSIGLIERE")
print("=" * 58)

errori = 0

# ---------------------------------------------------------------- 1. Python
print(f"\n1. Python {sys.version.split()[0]}")
if sys.version_info < (3, 8):
    print(NO + "serve Python 3.8 o superiore")
    errori += 1
else:
    print(OK + "versione adeguata")

# ----------------------------------------------------------- 2. dipendenze
print("\n2. Librerie")
for nome, pacchetto in [("cv2", "opencv-python"), ("numpy", "numpy"),
                        ("mss", "mss"), ("tkinter", "incluso in Python")]:
    try:
        __import__(nome)
        print(OK + nome)
    except ImportError:
        print(NO + f"{nome} mancante  ->  pip install {pacchetto}")
        errori += 1

try:
    import pytesseract
    print(OK + "pytesseract")
except ImportError:
    print(WARN + "pytesseract mancante -> pip install pytesseract")
    print("      (senza, perdi solo la lettura di Punteggio e Mosse)")
    pytesseract = None

# -------------------------------------------------------------- 3. tesseract
print("\n3. Motore OCR Tesseract")
if pytesseract is None:
    print(WARN + "saltato")
else:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    try:
        from vision import Visione as _V
        print("   percorsi cercati:")
        for p in _V._percorsi_tesseract():
            segno = "trovato" if os.path.exists(p) else "assente"
            print(f"      [{segno}] {p}")
        _v = _V.__new__(_V)
        _v._ocr = None
        _v.ocr_errore = None
        if _v._pytesseract():
            print(OK + f"tesseract attivo: {getattr(_v, 'tesseract_cmd', '?')}")
            print(OK + f"versione {pytesseract.get_tesseract_version()}")
        else:
            print(WARN + str(_v.ocr_errore))
            print("      Apri vision.py e imposta in cima:")
            print(r'      TESSERACT_CMD = r"C:\Program Files\Tesseract-OCR\tesseract.exe"')
    except Exception as exc:
        print(WARN + f"controllo fallito: {exc}")

# ------------------------------------------------------------------ 4. file
print("\n4. File del progetto")
base = os.path.dirname(os.path.abspath(__file__))
for f in ["engine.py", "vision.py", "stats.py", "yutnori_overlay.py",
          "assets/anchor_punteggio.png", "assets/celle.json",
          "assets/pedina_mia.png", "assets/pedina_ia.png"]:
    if os.path.exists(os.path.join(base, f)):
        print(OK + f)
    else:
        print(NO + f + "  MANCANTE")
        errori += 1

if errori:
    print(f"\n{errori} problemi da risolvere prima di continuare.")
    sys.exit(1)

# ------------------------------------------------------------- 5. motore
print("\n5. Motore di gioco")
sys.path.insert(0, base)
import engine as E  # noqa: E402

prove = [(E.distanza(5), 11, "distanza dal vertice alto-dx"),
         (E.distanza(22), 3, "distanza dal centro"),
         (E.distanza(0), 20, "giro esterno completo"),
         (E.punteggio(4, arrivate=2), 230, "punteggio linea perfetta"),
         (E.valuta_tiri([None, None], [])[0]["tiro"], "Mo", "tiro migliore a tavoliere vuoto")]
for ottenuto, atteso, nome in prove:
    simbolo = OK if ottenuto == atteso else NO
    print(f"{simbolo}{nome}: {ottenuto} (atteso {atteso})")
    if ottenuto != atteso:
        errori += 1

# ----------------------------------------------------------- 6. cattura
print("\n6. Lettura dello schermo")
print("   (apri la finestra Yutnori nel gioco, poi attendi)")

import cv2          # noqa: E402
import numpy as np  # noqa: E402
import mss          # noqa: E402

from vision import Visione  # noqa: E402

try:
    visione = Visione()
    with mss.mss() as sct:
        grab = np.array(sct.grab(sct.monitors[0]))
    schermo = cv2.cvtColor(grab, cv2.COLOR_BGRA2BGR)
    print(OK + f"schermo catturato: {schermo.shape[1]}x{schermo.shape[0]} px")

    origine = visione.trova_pannello(schermo)
    if origine is None:
        print(NO + "pannello Yutnori NON trovato")
        print("      Assicurati che la finestra del minigioco sia aperta e")
        print("      completamente visibile, non coperta da altre finestre.")
        cv2.imwrite(os.path.join(base, "debug_schermo.png"), schermo)
        print("      Ho salvato debug_schermo.png: mandamelo se non va.")
        errori += 1
    else:
        print(OK + f"pannello trovato a {origine}")
        pannello = visione.ritaglia_pannello(schermo, origine)
        cv2.imwrite(os.path.join(base, "debug_pannello.png"), pannello)

        mie, ia, dettagli = visione.leggi_tavoliere(pannello)
        print(OK + f"tue pedine su: {[E.nome_casella(c) for c in mie] or 'nessuna'}")
        print(OK + f"pedine IA su : {[E.nome_casella(c) for c in ia] or 'nessuna'}")

        p, m, q = visione.leggi_pannello_destro(pannello)
        print(f"{OK if p is not None else WARN}Punteggio letto: {p}")
        print(f"{OK if m is not None else WARN}Mosse lette    : {m}")
        print(f"{OK if q else WARN}Menù Probabilità: {q}")

        unite = getattr(visione, "celle_unite", set())
        ia_unite = unite & set(ia)
        mie2 = (list(mie) + [None, None])[:2]
        riga = E.valuta_tiri(mie2, ia, ia_unite)[0]
        print(f"\n   Consiglio attuale: {riga['tiro']} — {E.motivazione(riga)}")
        print(f"   Pedine IA impilate: {sorted(ia_unite) or 'nessuna'}")

        print("\n      Salvato debug_pannello.png: controlla che sia il")
        print("      ritaglio corretto della finestra Yutnori.")
except Exception as exc:
    print(NO + f"errore durante la cattura: {exc}")
    errori += 1

print("\n" + "=" * 58)
if errori:
    print(f" {errori} problemi rilevati.")
else:
    print(" Tutto a posto. Avvia con:  python yutnori_overlay.py")
print("=" * 58)
