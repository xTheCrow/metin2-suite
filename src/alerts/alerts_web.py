"""
Metin2 Alerts — finestra web per metin2alerts.com.  Creato da xTheCrow.

Mostra il sito vero in una finestra incorporata (pywebview: usa Edge WebView2 su Windows).
Cookie, accessi e preferiti restano salvati in <cartella dati>\\webview.
Non legge lo schermo e non interagisce con il client di Metin2.

  python alerts_web.py [indirizzo]
"""
import os
import sys
import webbrowser

URL = "https://metin2alerts.com"
DATI = os.environ.get("M2S_DATA") or os.path.dirname(os.path.abspath(__file__))


def main():
    url = next((a for a in sys.argv[1:] if a.startswith("https://")), URL)
    try:
        import webview
    except ImportError:
        print("pywebview non installato: apro il sito nel browser. Esegui installa.bat per la finestra integrata.")
        webbrowser.open(url)
        return
    storage = os.path.join(DATI, "webview")
    os.makedirs(storage, exist_ok=True)
    webview.create_window("Metin2 Alerts", url, width=1200, height=820, min_size=(700, 500))
    webview.start(private_mode=False, storage_path=storage)


if __name__ == "__main__":
    main()
