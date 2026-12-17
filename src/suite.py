"""
Metin2 Suite — punto di ingresso.  Creato da xTheCrow.

  python suite.py                 apre la finestra (Timer + schede degli helper)
  python suite.py --nascosto      parte direttamente nell'icona vicino all'orologio
  python suite.py --dopo-aggiornamento   (usato dal pulsante Update per riavviarsi)
  python suite.py --helper okey|yutnori|pesca|alerts   (usato internamente dalle schede)
"""
import os
import sys

QUI = os.path.dirname(os.path.abspath(__file__))
CARTELLE = {"okey": "okey", "yutnori": "yutnori", "pesca": "pesca", "alerts": "alerts"}
MODULI = {"okey": "okey_overlay", "yutnori": "yutnori_overlay", "pesca": "pesca_helper", "alerts": "alerts_web"}


def _dati():
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    p = os.environ.get("M2S_DATA") or os.path.join(base, "Metin2Suite")
    os.makedirs(p, exist_ok=True)
    os.environ["M2S_DATA"] = p
    return p


def avvia_helper(nome):
    dati = _dati()
    # senza console (pythonw / exe senza finestra) sys.stdout e' None: i print() andrebbero in errore
    try:
        log = open(os.path.join(dati, f"{nome}_console.txt"), "a", encoding="utf-8", buffering=1)
        sys.stdout = sys.stderr = log
    except Exception:
        pass
    sys.path.insert(0, os.path.join(QUI, CARTELLE[nome]))
    try:
        os.chdir(os.path.join(QUI, CARTELLE[nome]))
    except OSError:                       # pacchetto .exe: i moduli stanno tutti nella stessa cartella
        pass
    sys.argv = [MODULI[nome] + ".py"] + [a for a in sys.argv[1:] if a != "--helper" and a.lower() != nome]
    mod = __import__(MODULI[nome])
    mod.main()


if __name__ == "__main__":
    if "--ventaglio" in sys.argv:                   # disposizione dei client (anche come amministratore)
        sys.path.insert(0, QUI)
        import ventaglio
        sys.exit(ventaglio.main(sys.argv))
    if "--helper" in sys.argv:
        nome = sys.argv[sys.argv.index("--helper") + 1].lower()
        avvia_helper(nome)
    else:
        sys.path.insert(0, QUI)
        import app
        if "--dopo-aggiornamento" in sys.argv:       # aspetta che la vecchia istanza si chiuda
            import time
            time.sleep(1.5)
            for _ in range(20):
                if not app.altra_istanza():
                    break
                time.sleep(0.75)
        if app.altra_istanza():
            sys.exit(0)
        app.App(nascosto="--nascosto" in sys.argv).avvia_loop()
