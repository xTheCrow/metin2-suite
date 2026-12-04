"""
Lettura dello stato di gioco dallo schermo. Sola lettura: nessun input
viene mai inviato al client.

1. Localizza il pannello Yutnori dentro lo screenshot con template matching
2. Riconosce le pedine con correlazione normalizzata sui template
3. Legge Punteggio, Mosse e Probabilita' con OCR
"""

import json
import os

import cv2
import numpy as np

ASSETS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets")

# Se la ricerca automatica dell'eseguibile Tesseract non funziona, scrivi qui
# il percorso completo, per esempio:
# TESSERACT_CMD = r"C:\Program Files\Tesseract-OCR\tesseract.exe"
TESSERACT_CMD = None

# dimensioni del pannello Yutnori a scala 1:1
PANNELLO_W, PANNELLO_H = 453, 423

# riquadri di testo, in coordinate relative al pannello
BOX_PUNTEGGIO = (328, 56, 444, 73)
BOX_MOSSE = (328, 103, 444, 120)
BOX_PROB = (330, 150, 422, 169)
BOX_STATO = (8, 396, 448, 422)   # riga di messaggio in fondo alla finestra

# La casella 0 e' il traguardo: la scritta cambia fra "Start" e "Goal"
# durante la partita, quindi non va usata per rilevare pedine.
CELLE_IGNORATE = {0}

# ancora: la striscia con l'etichetta "Punteggio", grafica fissa
ANCORA_OFFSET = (326, 38)  # dove si trova l'ancora dentro il pannello

RAGGIO = 11              # meta' lato del template di una pedina (23x23)
MARGINE = 3              # tolleranza di ricerca attorno al centro della casella
SOGLIA_MATCH = 0.55      # correlazione minima per dire "qui c'e' una pedina"
LATO_RIDOTTO = 17        # si confronta solo l'angolo alto-sinistra della pedina
SOGLIA_BADGE = 0.75      # sotto questa, sul tile c'e' il badge "2" delle pedine unite

# Caselle della riserva in basso: pedine non ancora entrate in gioco
RISERVA_MIE = [(36, 372), (74, 372)]
RISERVA_IA = [(198, 372), (236, 372)]

# Il tavoliere cambia luminosita' (si scurisce quando tocca al computer) e le
# frecce dei vertici pulsano. Per questo il riconoscimento usa la correlazione
# normalizzata contro i template delle pedine, che e' insensibile alle
# variazioni di luce, invece di confrontare i colori con una baseline fissa.

# Nomi come li scrive il gioco. Attenzione: il tiro da 2 passi si chiama "Ge",
# quindi va riconosciuto DOPO "Geol", altrimenti "Geol" verrebbe letto come Ge.
TIRI_VALIDI = ["Back-do", "Do", "Ge", "Geol", "Yut", "Mo"]



# --- Lettura delle cifre a template -----------------------------------------
# Punteggio e mosse sono scritti con un carattere a pixel di 4x7 (3x7 per l'1,
# 5x7 per il 4), identico a ogni fotogramma: invece di affidarsi a Tesseract,
# che confonde 9/3/0, si confrontano i pixel con i glifi misurati sui log.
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
SOGLIA_CIFRA = 110      # luminosita' minima (canale piu' alto) di un pixel acceso
DIST_MAX_CIFRA = 2      # pixel di scarto tollerati fra glifo letto e template


def _glifo_array(righe):
    return np.array([[c == "#" for c in r] for r in righe], dtype=bool)


_GLIFI = {k: _glifo_array(v) for k, v in _GLIFI_TXT.items()}


def leggi_cifre_template(pannello, box):
    """
    Legge un numero scritto con il carattere a pixel del gioco.
    Restituisce la stringa di cifre, oppure None se qualcosa non torna
    (nessun pixel acceso, glifo di forma strana): in quel caso si ricorre
    all'OCR.
    """
    x0, y0, x1, y1 = box
    c = pannello[y0:y1, x0:x1]
    if c.size == 0:
        return None
    acceso = c.max(axis=2) > SOGLIA_CIFRA
    # il riquadro ha un bordo di cornice: si ignorano le colonne ai lati
    acceso[:, :3] = False
    acceso[:, -3:] = False
    acceso[14:] = False     # la cornice inferiore del riquadro
    # Elementi estranei (icone, bordi del popup) a volte entrano nel riquadro:
    # una cifra e' alta esattamente 7 pixel, quindi si scartano i blocchi piu'
    # alti o troppo larghi per essere numeri.
    n_comp, etich, stat, _ = cv2.connectedComponentsWithStats(
        acceso.astype(np.uint8), connectivity=8)
    for k in range(1, n_comp):
        if stat[k, cv2.CC_STAT_HEIGHT] > 7 or stat[k, cv2.CC_STAT_WIDTH] > 24:
            acceso[etich == k] = False
    righe = np.where(acceso.any(axis=1))[0]
    if righe.size == 0:
        return None
    if righe.max() - righe.min() + 1 > 7:
        return None
    r0 = righe.min()
    acceso = acceso[r0:r0 + 7]
    if acceso.shape[0] < 7:
        acceso = np.vstack([acceso, np.zeros((7 - acceso.shape[0], acceso.shape[1]), bool)])
    # Le cifre sono corsive e a volte si toccano ("40"): non si separano per
    # colonne vuote, ma si legge da sinistra provando i template uno a uno.
    n = acceso.shape[1]
    colonne = acceso.any(axis=0)
    pos, risultato = 0, ""
    while True:
        while pos < n and not colonne[pos]:
            pos += 1
        if pos >= n:
            break
        if len(risultato) >= 4:
            return None
        punteggi = []
        for cifra, t in _GLIFI.items():
            w = t.shape[1]
            if pos + w > n:
                continue
            punteggi.append((int((t != acceso[:, pos:pos + w]).sum()), cifra, w))
        if not punteggi:
            return None
        punteggi.sort()
        d, cifra, w = punteggi[0]
        if d > DIST_MAX_CIFRA:
            return None
        if len(punteggi) > 1 and punteggi[1][0] - d < 2:
            return None     # ambiguo: meglio lasciar decidere all'OCR
        risultato += cifra
        pos += w
    return risultato or None


class Visione:
    def __init__(self):
        with open(os.path.join(ASSETS, "celle.json")) as f:
            self.celle = {int(k): tuple(v) for k, v in json.load(f).items()}
        self.ancora = cv2.imread(os.path.join(ASSETS, "anchor_punteggio.png"))
        if self.ancora is None:
            raise RuntimeError("assets/anchor_punteggio.png mancante")
        self.tpl_mia = cv2.imread(os.path.join(ASSETS, "pedina_mia.png"))
        self.tpl_ia = cv2.imread(os.path.join(ASSETS, "pedina_ia.png"))
        if self.tpl_mia is None or self.tpl_ia is None:
            raise RuntimeError("assets/pedina_mia.png o pedina_ia.png mancanti")
        # versione ridotta: esclude l'angolo dove compare il badge "2"
        k = LATO_RIDOTTO
        self.tpl_mia_r = self.tpl_mia[:k, :k].copy()
        self.tpl_ia_r = self.tpl_ia[:k, :k].copy()
        self.ultima_origine = None
        self.ultima_confidenza = 0.0
        self.ocr_errore = None
        self._ocr = None

    # ---------------------------------------------------------------- panello
    def _cerca_in(self, schermo, regione, confidenza):
        """Cerca l'ancora dentro `regione` = (x0, y0, x1, y1). Ritorna origine o None."""
        x0, y0, x1, y1 = regione
        ritaglio = schermo[y0:y1, x0:x1]
        if (ritaglio.shape[0] < self.ancora.shape[0]
                or ritaglio.shape[1] < self.ancora.shape[1]):
            return None
        res = cv2.matchTemplate(ritaglio, self.ancora, cv2.TM_CCOEFF_NORMED)
        _, massimo, _, pos = cv2.minMaxLoc(res)
        self.ultima_confidenza = float(massimo)
        if massimo < confidenza:
            return None
        ox = x0 + pos[0] - ANCORA_OFFSET[0]
        oy = y0 + pos[1] - ANCORA_OFFSET[1]
        h, w = schermo.shape[:2]
        if ox < 0 or oy < 0 or ox + PANNELLO_W > w or oy + PANNELLO_H > h:
            return None
        return ox, oy

    def trova_pannello(self, schermo, confidenza=0.80):
        """
        Restituisce (x, y) dell'angolo alto-sinistra del pannello, o None.

        Con due schermi la cattura e' larga quasi 4000 px: cercare l'ancora su
        tutta l'immagine a ogni fotogramma e' sprecato. Qui si cerca prima in
        una finestrella attorno all'ultima posizione nota, e si ricade sulla
        ricerca completa solo quando il pannello si e' spostato o e' sparito.
        """
        h, w = schermo.shape[:2]

        if self.ultima_origine is not None:
            ox, oy = self.ultima_origine
            m = 60  # tolleranza: il pannello puo' essere stato trascinato poco
            regione = (max(0, ox - m), max(0, oy - m),
                       min(w, ox + PANNELLO_W + m), min(h, oy + PANNELLO_H + m))
            trovato = self._cerca_in(schermo, regione, confidenza)
            if trovato is not None:
                self.ultima_origine = trovato
                self.ricerche_complete = getattr(self, "ricerche_complete", 0)
                return trovato

        trovato = self._cerca_in(schermo, (0, 0, w, h), confidenza)
        self.ricerche_complete = getattr(self, "ricerche_complete", 0) + 1
        self.ultima_origine = trovato
        return trovato

    def ritaglia_pannello(self, schermo, origine):
        ox, oy = origine
        return schermo[oy:oy + PANNELLO_H, ox:ox + PANNELLO_W]

    # --------------------------------------------------------------- tavoliere
    def leggi_tavoliere(self, pannello):
        """
        Restituisce (mie, ia, dettagli).

        Il confronto usa solo l'angolo alto-sinistra della pedina, perche'
        quando due pedine sono unite (Up-gi) il gioco disegna un badge "2"
        nell'angolo opposto. Confrontando poi anche il tile intero si capisce
        se quel badge c'e': e' cosi' che la sovrapposizione viene riconosciuta
        da sola, senza doverla segnalare a mano.
        """
        mie, ia, dettagli = [], [], {}
        unite = set()
        h, w = pannello.shape[:2]
        lato = self.tpl_mia_r.shape[0]

        for idx, (cx, cy) in self.celle.items():
            y0, y1 = cy - RAGGIO - MARGINE, cy + RAGGIO + MARGINE + 1
            x0, x1 = cx - RAGGIO - MARGINE, cx + RAGGIO + MARGINE + 1
            y0, x0 = max(0, y0), max(0, x0)
            y1, x1 = min(h, y1), min(w, x1)
            reg = pannello[y0:y1, x0:x1]
            if reg.shape[0] < lato or reg.shape[1] < lato:
                continue

            m_mia = float(cv2.matchTemplate(reg, self.tpl_mia_r,
                                            cv2.TM_CCOEFF_NORMED).max())
            m_ia = float(cv2.matchTemplate(reg, self.tpl_ia_r,
                                           cv2.TM_CCOEFF_NORMED).max())

            # tile intero: serve solo a scoprire il badge "2"
            pieno_mia = pieno_ia = None
            if reg.shape[0] >= self.tpl_mia.shape[0] and reg.shape[1] >= self.tpl_mia.shape[1]:
                pieno_mia = float(cv2.matchTemplate(reg, self.tpl_mia,
                                                    cv2.TM_CCOEFF_NORMED).max())
                pieno_ia = float(cv2.matchTemplate(reg, self.tpl_ia,
                                                   cv2.TM_CCOEFF_NORMED).max())

            dettagli[idx] = {"mia": round(m_mia, 3), "ia": round(m_ia, 3),
                             "mia_int": None if pieno_mia is None else round(pieno_mia, 3),
                             "ia_int": None if pieno_ia is None else round(pieno_ia, 3)}

            if idx in CELLE_IGNORATE:
                continue
            if max(m_mia, m_ia) < SOGLIA_MATCH:
                continue

            e_mia = m_mia >= m_ia
            (mie if e_mia else ia).append(idx)
            pieno = pieno_mia if e_mia else pieno_ia
            if pieno is not None and pieno < SOGLIA_BADGE:
                unite.add(idx)

        self.celle_unite = unite
        return mie, ia, dettagli

    def conta_riserva(self, pannello):
        """Quante pedine sono ancora nella barra in basso, non entrate in gioco."""
        def presenti(posizioni, tpl):
            n = 0
            k = tpl.shape[0]
            for cx, cy in posizioni:
                y0, y1 = cy - RAGGIO, cy + RAGGIO + 1
                x0, x1 = cx - RAGGIO, cx + RAGGIO + 1
                if y0 < 0 or x0 < 0 or y1 > pannello.shape[0] or x1 > pannello.shape[1]:
                    continue
                reg = pannello[y0:y1, x0:x1]
                if reg.shape[0] < k or reg.shape[1] < k:
                    continue
                if float(cv2.matchTemplate(reg, tpl, cv2.TM_CCOEFF_NORMED).max()) >= SOGLIA_MATCH:
                    n += 1
            return n
        return presenti(RISERVA_MIE, self.tpl_mia_r), presenti(RISERVA_IA, self.tpl_ia_r)

    # --------------------------------------------------------------------- OCR
    @staticmethod
    def _percorsi_tesseract():
        """Posizioni tipiche dell'eseguibile su Windows, piu' il PATH."""
        import shutil
        candidati = [TESSERACT_CMD] if TESSERACT_CMD else []
        trovato = shutil.which("tesseract")
        if trovato:
            candidati.append(trovato)
        local = os.environ.get("LOCALAPPDATA", "")
        candidati += [
            r"C:\Program Files\Tesseract-OCR\tesseract.exe",
            r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
            os.path.join(local, "Programs", "Tesseract-OCR", "tesseract.exe"),
            os.path.join(local, "Tesseract-OCR", "tesseract.exe"),
            "/usr/bin/tesseract",
            "/usr/local/bin/tesseract",
        ]
        return [c for c in candidati if c]

    def _pytesseract(self):
        if self._ocr is not None:
            return self._ocr
        try:
            import pytesseract
        except ImportError:
            self._ocr = False
            self.ocr_errore = "pytesseract non installato (pip install pytesseract)"
            return False

        # 1. com'e' configurato adesso
        try:
            pytesseract.get_tesseract_version()
            self._ocr = pytesseract
            self.ocr_errore = None
            self.tesseract_cmd = pytesseract.pytesseract.tesseract_cmd
            return self._ocr
        except Exception:
            pass

        # 2. cerca l'eseguibile nei percorsi tipici
        for percorso in self._percorsi_tesseract():
            if not os.path.exists(percorso):
                continue
            pytesseract.pytesseract.tesseract_cmd = percorso
            try:
                pytesseract.get_tesseract_version()
                self._ocr = pytesseract
                self.ocr_errore = None
                self.tesseract_cmd = percorso
                return self._ocr
            except Exception:
                continue

        self._ocr = False
        self.ocr_errore = (
            "Tesseract installato ma non raggiungibile. Percorsi provati: "
            + ", ".join(self._percorsi_tesseract())
            + ". Imposta a mano TESSERACT_CMD in cima a vision.py.")
        return False

    # La luminosita' della finestra cambia molto (si scurisce al turno del
    # computer), quindi nessuna soglia fissa va bene sempre: si legge con piu'
    # soglie e si tiene il risultato piu' ricorrente.
    SOGLIE = (25, 50, 75)
    VOTI_SUFFICIENTI = 2   # appena due soglie concordano si smette di provare
    # Ogni chiamata a Tesseract avvia un processo e costa oltre 100 ms: questi
    # riquadri cambiano di rado, quindi si rileggono a intervalli invece che a
    # ogni fotogramma. La riga di stato e' quella che guida il consiglio e ha
    # l'intervallo piu' corto.
    INTERVALLO_PANNELLO = 1.0   # il menu' Probabilita' va letto in fretta (statistiche)
    INTERVALLO_STATO = 0.30     # secondi fra due letture della riga di messaggio

    def _prepara(self, pannello, box, soglia, scala=6, dilata=2, bordo=14):
        x0, y0, x1, y1 = box
        c = pannello[y0:y1, x0:x1]
        if c.size == 0:
            return None
        c = cv2.resize(c, None, fx=scala, fy=scala, interpolation=cv2.INTER_LANCZOS4)
        g = cv2.cvtColor(c, cv2.COLOR_BGR2GRAY)
        _, t = cv2.threshold(g, soglia, 255, cv2.THRESH_BINARY)
        if dilata:
            t = cv2.dilate(t, np.ones((dilata, dilata), np.uint8))
        t = cv2.bitwise_not(t)
        return cv2.copyMakeBorder(t, bordo, bordo, bordo, bordo,
                                  cv2.BORDER_CONSTANT, value=255)

    def _leggi_testo(self, pannello, box, whitelist, valida=None):
        """
        Legge il riquadro con piu' soglie e restituisce il risultato piu'
        frequente fra quelli che superano `valida`.
        """
        ocr = self._pytesseract()
        if not ocr:
            return None

        # Ogni chiamata a Tesseract avvia un processo: su due schermi e quattro
        # riquadri diventa il collo di bottiglia. Punteggio, mosse e menu'
        # cambiano di rado, quindi se i pixel del riquadro sono identici al
        # fotogramma precedente si riusa il risultato.
        x0, y0, x1, y1 = box
        ritaglio = pannello[y0:y1, x0:x1]
        if ritaglio.size == 0:
            return None
        import time as _t
        chiave = str(box)
        memo = getattr(self, "_memo_ocr", None)
        if memo is None:
            memo = self._memo_ocr = {}

        # troppo presto dall'ultima lettura di questo riquadro
        scaduto = _t.time() - memo.get("quando_" + chiave, 0)
        if scaduto < self.INTERVALLO_PANNELLO and "valore_" + chiave in memo:
            return memo["valore_" + chiave]

        firma = (box, ritaglio.shape, hash(ritaglio.tobytes()))
        if memo.get("chiave_" + chiave) == firma:
            memo["quando_" + chiave] = _t.time()
            return memo.get("valore_" + chiave)

        cfg = "--psm 7"
        if whitelist:
            cfg += f" -c tessedit_char_whitelist={whitelist}"

        def esegui(soglia):
            img = self._prepara(pannello, box, soglia)
            if img is None:
                return None
            try:
                return ocr.image_to_string(img, config=cfg).strip()
            except Exception:
                return None

        conteggi = {}
        for soglia in self.SOGLIE:
            testo = esegui(soglia)
            if testo is None:
                return None
            if not testo:
                continue
            if valida is not None and not valida(testo):
                continue
            conteggi[testo] = conteggi.get(testo, 0) + 1
            if conteggi[testo] >= self.VOTI_SUFFICIENTI:
                break

        memo["chiave_" + chiave] = firma
        memo["quando_" + chiave] = _t.time()
        if not conteggi:
            memo["valore_" + chiave] = None
            return None
        # A soglie alte qualche carattere sparisce ("15" diventa "1"), mentre
        # l'OCR non inventa cifre in piu': a parita' di plausibilita' vince la
        # lettura piu' lunga, e solo a parita' di lunghezza il numero di voti.
        scelto = max(conteggi.items(), key=lambda kv: (len(kv[0]), kv[1]))[0]
        memo["valore_" + chiave] = scelto
        return scelto

    def leggi_stato_testo(self, pannello):
        """
        Legge la riga di messaggio in fondo alla finestra e ne ricava il lancio.
        Restituisce (testo_grezzo, dict_lancio_o_None).

        Esempi di messaggio:
          "Il tuo lancio Geol. Muoviti in avanti di 3 casella/e."
          "Clicca su 'Lancia' per decidere chi sara' a iniziare."
        """
        ocr = self._pytesseract()
        if not ocr:
            return None, None
        x0, y0, x1, y1 = BOX_STATO
        c = pannello[y0:y1, x0:x1]
        if c.size == 0:
            return None, None

        import time as _t
        adesso = _t.time()
        if (adesso - getattr(self, "_quando_stato", 0) < self.INTERVALLO_STATO
                and hasattr(self, "_testo_stato")):
            testo = self._testo_stato
            return testo, self.interpreta_lancio(testo)

        firma = hash(c.tobytes())
        if getattr(self, "_firma_stato", None) == firma:
            self._quando_stato = adesso
            testo = self._testo_stato
            return testo, self.interpreta_lancio(testo)

        c = cv2.resize(c, None, fx=4, fy=4, interpolation=cv2.INTER_CUBIC)
        g = cv2.cvtColor(c, cv2.COLOR_BGR2GRAY)
        _, t = cv2.threshold(g, 85, 255, cv2.THRESH_BINARY)
        t = cv2.bitwise_not(t)
        try:
            testo = ocr.image_to_string(t, config="--psm 7").strip()
        except Exception:
            return None, None
        self._firma_stato = firma
        self._testo_stato = testo
        self._quando_stato = adesso
        return testo, self.interpreta_lancio(testo)

    @staticmethod
    def interpreta_fase(testo):
        """
        Riconosce in che momento della partita siamo, dal messaggio di stato.
        Valori: 'tuo_lancio', 'computer', 'mangiata_tua', 'mangiata_subita',
                'rilancio' (Yut/Mo: lancio extra, con popup che copre il
                tavoliere), 'devi_lanciare', 'fine', 'inizio', None
        """
        if not testo:
            return None
        b = testo.lower()
        if "cacciato via il computer" in b or "hai cacciato" in b:
            return "mangiata_tua"
        if "ti ha cacciato" in b or "sei stato cacciato" in b:
            return "mangiata_subita"
        if ("lanciare di nuovo" in b or "avevi yut" in b or "oppure mo" in b
                or "fortuna ti sorride" in b):
            return "rilancio"
        if "partita" in b and ("finita" in b or "conclusa" in b) or "ritira la tua" in b:
            return "fine"
        if "tocca al computer" in b:
            return "computer"
        if "tuo lancio" in b:
            return "tuo_lancio"
        if "lancia i bastoncini" in b and "computer" not in b:
            return "devi_lanciare"
        if "per decidere chi" in b or "clicca su" in b or "clicea su" in b:
            return "inizio"
        return None

    @staticmethod
    def interpreta_lancio(testo):
        """Da messaggio a {'tiro', 'passi', 'mio'} oppure None."""
        if not testo:
            return None
        import re
        basso = testo.lower()
        # di chi e' il lancio
        if "tuo lancio" in basso or "il tuo" in basso:
            mio = True
        elif "lancio del" in basso or "computer" in basso or "avversario" in basso:
            mio = False
        else:
            return None

        # L'OCR confonde le cifre con lettere simili ("di 1 casella" diventa
        # "di i casella"), quindi si accettano anche quelle e si traducono.
        m = re.search(r"di\s+([0-9iIl|oOsS]+)\s*casell", basso)
        if not m:
            return None
        cifre = (m.group(1).replace("i", "1").replace("l", "1").replace("|", "1")
                 .replace("o", "0").replace("s", "5"))
        if not cifre.isdigit():
            return None
        passi = int(cifre)
        if not 1 <= passi <= 5:
            return None
        if "indietro" in basso or "tornare" in basso:
            passi = -passi

        # Il nome si ricava dai passi, non dal testo: il gioco scrive "Ge" sia
        # per il tiro da 2 sia dentro "Geol", e l'OCR confonde i due.
        nomi = {-1: "Back-do", 1: "Do", 2: "Ge", 3: "Geol", 4: "Yut", 5: "Mo"}
        return {"tiro": nomi.get(passi), "passi": passi, "mio": mio}

    # Ordine importante: le sigle piu' lunghe vanno provate per prime, se no
    # "geol" verrebbe riconosciuto come "ge" e "backdo" come "do".
    SIGLE_TIRO = [("backdo", "Back-do"), ("back", "Back-do"),
                  ("geol", "Geol"), ("yut", "Yut"),
                  ("do", "Do"), ("ge", "Ge"), ("yu", "Yut"), ("mo", "Mo")]

    @classmethod
    def _riconosci_tiro(cls, testo):
        """Dal testo del menu' al nome del tiro, o None."""
        pulito = testo.replace(" ", "").replace("-", "").lower()
        for sigla, nome in cls.SIGLE_TIRO:
            if sigla in pulito:
                return nome
        return None

    @classmethod
    def _sigla_tiro(cls, testo):
        return cls._riconosci_tiro(testo) is not None

    def leggi_pannello_destro(self, pannello):
        """Restituisce (punteggio, mosse, probabilita_selezionata)."""
        p = leggi_cifre_template(pannello, BOX_PUNTEGGIO)
        if p is None or not (0 <= int(p) <= 600):
            p = self._leggi_testo(pannello, BOX_PUNTEGGIO, "0123456789",
                                  valida=lambda s: s.isdigit() and 0 <= int(s) <= 600)
        m = leggi_cifre_template(pannello, BOX_MOSSE)
        if m is None or not (0 <= int(m) <= 20):
            m = self._leggi_testo(pannello, BOX_MOSSE, "0123456789",
                                  valida=lambda s: s.isdigit() and 0 <= int(s) <= 20)
        q = self._leggi_testo(pannello, BOX_PROB, "DoGaeolYutMBckdi-",
                              valida=self._sigla_tiro)

        punteggio = int(p) if p and p.isdigit() else None
        mosse = int(m) if m and m.isdigit() else None

        prob = self._riconosci_tiro(q) if q else None
        return punteggio, mosse, prob

    def azzera_ocr(self):
        """Dimentica le letture OCR in cache (serve se una lettura sbagliata
        resta bloccata perche' i pixel non cambiano)."""
        self._memo_ocr = {}
        for nome in ("_firma_stato", "_testo_stato"):
            if hasattr(self, nome):
                delattr(self, nome)

    # Il popup "La fortuna ti sorride! Tocca di nuovo a te." (dopo uno Yut o un
    # Mo) copre una fascia orizzontale del tavoliere: finche' e' aperto le
    # caselle sotto la fascia non sono leggibili.
    FASCIA_POPUP = (158, 268)   # y minima e massima nel pannello

    def celle_coperte(self):
        """Caselle sotto la fascia del popup, da non leggere finche' e' aperto."""
        y0, y1 = self.FASCIA_POPUP
        return {i for i, (cx, cy) in self.celle.items()
                if cy + RAGGIO >= y0 and cy - RAGGIO <= y1}

    # ------------------------------------------------------------------ stato
    def leggi(self, schermo):
        """Legge tutto. Restituisce un dizionario, o None se il pannello non c'e'."""
        origine = self.trova_pannello(schermo)
        if origine is None:
            return None
        pannello = self.ritaglia_pannello(schermo, origine)
        mie, ia, dettagli = self.leggi_tavoliere(pannello)
        riserva_mie, riserva_ia = self.conta_riserva(pannello)

        # La riga di stato si legge per prima: punteggio e mosse cambiano solo
        # dopo un lancio, e il lancio viene annunciato li'. Finche' il messaggio
        # resta lo stesso non ha senso rileggere gli altri riquadri.
        messaggio, lancio = self.leggi_stato_testo(pannello)
        if messaggio != getattr(self, "_ultimo_messaggio", object()):
            self._ultimo_messaggio = messaggio
            memo = getattr(self, "_memo_ocr", None)
            if memo:
                for k in list(memo):
                    if k.startswith("quando_"):
                        memo[k] = 0.0

        punteggio, mosse, prob = self.leggi_pannello_destro(pannello)

        unite = getattr(self, "celle_unite", set())
        mie_unite = sorted(unite & set(mie))
        ia_unite = sorted(unite & set(ia))
        # quante pedine mie sono sul tavoliere (una coppia unita ne vale due)
        in_gioco = len(mie) + len(mie_unite)
        arrivate = max(0, 2 - riserva_mie - in_gioco)

        return {
            "riserva_mie": riserva_mie,
            "riserva_ia": riserva_ia,
            "mie_unite": mie_unite,
            "ia_unite": ia_unite,
            "in_gioco": in_gioco,
            "arrivate": arrivate,
            "origine": origine,
            "confidenza": round(self.ultima_confidenza, 4),
            "mie": mie,
            "ia": ia,
            "punteggio": punteggio,
            "mosse": mosse,
            "probabilita": prob,
            "messaggio": messaggio,
            "lancio": lancio,
            "fase": self.interpreta_fase(messaggio),
            "ocr_errore": self.ocr_errore,
            "dettagli": dettagli,
            "pannello": pannello,
        }
