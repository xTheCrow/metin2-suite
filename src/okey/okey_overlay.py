"""
Okey Consigliere — overlay in tempo reale per il "Gioco di carte Okey" di Metin2.
Creato da xTheCrow.

Legge SOLO lo schermo (cattura immagini): non clicca, non scrive, non tocca la
memoria del gioco. Riconosce da solo le carte in mano, il mazzo residuo e il
punteggio, e consiglia la mossa con il motore Monte Carlo dell'Okey Helper.

Uso:   python okey_overlay.py
       python okey_overlay.py --immagine screenshot.png     (prova su una foto)
"""
try:
    import natale
except Exception:                      # decorazioni opzionali: mai bloccare l'overlay
    class natale:                      # noqa
        NATALE = False
        bordo_colore = staticmethod(lambda d: d)
        titolo = staticmethod(lambda t: t)
        ghirlanda = staticmethod(lambda *a, **k: None)

import datetime
import json
import os
import sys
import threading
import time
import tkinter as tk

import cv2
import numpy as np

try:
    import mss
except ImportError:
    mss = None

import okey_engine as E
import okey_spiega
import okey_esatto
from okey_partita import Partita
from okey_vision import Visione
from okey_marcatore import Banner, Marcatore, barre, posizioni_carte, COL_GIOCA, COL_SCARTA

BASE = os.path.dirname(os.path.abspath(__file__))
# dove scrivere log/storico/posizione (la suite imposta M2S_DATA; da sola resta la cartella del programma)
DATI = os.environ.get("M2S_DATA", BASE)
CARTELLA_LOG = os.path.join(DATI, "log")
os.makedirs(CARTELLA_LOG, exist_ok=True)
SOGLIA_DINAMICO = 0.20      # valore di default (modificabile dalla suite, --soglia): dinamico punta all'oro se P(oro) della miglior mossa la supera
_avvio = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
FILE_LOG = os.path.join(CARTELLA_LOG, f"okey_{_avvio}.log")
_lock_log = threading.Lock()


def log(testo):
    riga = f"{datetime.datetime.now().strftime('%H:%M:%S.%f')[:-3]}  {testo}"
    with _lock_log:
        try:
            with open(FILE_LOG, "a", encoding="utf-8") as f:
                f.write(riga + "\n")
        except Exception:
            pass
    print(riga)


COL_BG = "#1a1108"
COL_PANEL = "#231808"
COL_RIM = "#6b4c1a"
COL_ORO = "#f0c030"
COL_ARG = "#b8c4d0"
COL_TXT = "#f0d080"
COL_MUTO = "#8a7040"
COL_VERDE = "#5a9a35"
COL_ROSSO = "#c03020"
COL_CARTE = ("#2a7fd0", "#d03030", "#e0b820")     # blu, rosso, giallo
FPS = 10                 # letture al secondo con la finestra Okey trovata (si cattura solo il suo riquadro: pochi ms)
RICERCA_OGNI = 0.9       # s fra due ricerche a tutto schermo quando la finestra non c'e' (quella e' la parte pesante)
MARGINI_ROI = {"sx": 185, "su": 245, "dx": 150, "giu": 45}     # riquadro catturato attorno all'ancora "Punti"
SIMULAZIONI = 1500


class Stato:
    def __init__(self):
        self.lock = threading.Lock()
        self.attivo = True
        self.errore = None
        self.ultimo_ok = 0.0
        self.dati = None          # dict per l'interfaccia
        self.target = 300         # 300 = argento, 400 = oro, 0 = dinamico (oro se P(oro) > 20%, altrimenti argento)
        self.versione_target = 0
        self.soglia = SOGLIA_DINAMICO
        self.storico = {"oro": 0, "argento": 0, "bronzo": 0}


# ---------------------------------------------------------------------------
# Consiglio
# ---------------------------------------------------------------------------
_ESATTO = okey_esatto.Esatto()          # memoria condivisa: i valori dipendono solo dallo stato, valgono fra partite


def calcola_consiglio(p: Partita, target, soglia=SOGLIA_DINAMICO):
    mano, deck = list(p.mano), p.mazzo_ignoto
    dl = p.mazzo_x
    k = len(deck) if dl is None else max(0, min(dl, len(deck)))
    dinamico = target == 0
    # dinamico: valore atteso con l'oro che vale 1/soglia volte l'argento (una regola coerente per tutta la
    # partita). Con l'argento gia' fatto resta solo l'oro: si usa direttamente la probabilita' di oro.
    peso = okey_esatto.peso_da_soglia(soglia) if dinamico and p.punti < 300 else None
    res, esatto = None, False
    if okey_esatto.fattibile(k, len(deck)):   # finale: calcolo esatto (tutte le pescate, gioco perfetto)
        try:
            if len(_ESATTO.p) + len(_ESATTO.m) > 1_500_000:      # limite di memoria (~300 MB)
                _ESATTO.svuota()
            res, esatto = _ESATTO.valuta(mano, deck, p.punti, k, peso_oro=peso), True
        except okey_esatto.Troppo:
            res, esatto = None, False
    if res is None:
        res = E.evaluate(mano, deck, p.punti, sims=SIMULAZIONI, deck_len=dl)
        if peso is not None:
            for r in res:
                r["util"], r["peso"] = r["p300"] + (peso - 1) * r["p400"], peso
    if not res:
        return None
    if peso is not None:
        rk = okey_esatto.rank_util(res, None if esatto else SIMULAZIONI)
        b = rk["sorted"][0]
        mx4 = max(r["p400"] for r in res)
        tol4 = 1e-9 if esatto else max(2 * (max(mx4, 1 / SIMULAZIONI) * (1 - mx4) / SIMULAZIONI) ** 0.5,
                                       1 / SIMULAZIONI)
        target = 400 if mx4 > 0 and b["p400"] >= mx4 - tol4 else 300     # per i testi: verso l'oro o l'argento
    else:
        if target == 0 or p.punti >= 300:  # argento gia' fatto: l'unica cosa che resta da guadagnare e' l'oro
            target = 400
        rk = okey_esatto.rank_esatto(res, target) if esatto else E.rank_moves(res, SIMULAZIONI, target)
    ordinate = rk["sorted"]
    best = ordinate[0]
    nxt = ordinate[1] if len(ordinate) > 1 else None
    crit, tol = rk["criterion"], rk["tol"]

    # le carte che il gioco ha tolto senza che le vedessimo restano nel conto
    # del massimo teorico: e' solo un limite superiore, quindi va bene
    max_disp = p.punti + E.max_remaining(E.mask_of(mano) | E.mask_of(deck))
    oro_aperto = p.punti >= 400 or max_disp >= 400
    arg_aperto = p.punti >= 300 or max_disp >= 300

    # Terminare conviene quando altri punti non possono piu' cambiare la ricompensa. Solo se e' CERTO:
    # oro gia' fatto, oppure argento fatto e oro impossibile (massimo teorico < 400, o 0% nel calcolo esatto:
    # nessuna sequenza di pescate ci arriva). Lo 0% delle simulazioni non basta: sottostimano.
    max_p400 = max(r["p400"] for r in res)
    oro_impossibile = not oro_aperto or (esatto and max_p400 == 0)
    # controllo di sicurezza: il punteggio letto deve essere ottenibile con le carte gia' uscite dalla mano
    # (se no e' una lettura sbagliata, o l'overlay e' partito a partita iniziata): in quel caso niente «termina»
    punti_coerenti = p.punti <= E.max_remaining(E.mask_of(p.usate))
    termina, termina_perche = None, ""
    if not punti_coerenti and p.punti >= 300:
        pass
    elif p.punti >= 400:
        termina = "oro"
        termina_perche = f"Hai {p.punti} punti: l'oro è già tuo. Altri punti non cambiano la ricompensa."
    elif p.punti >= 300 and oro_impossibile:
        termina = "argento"
        termina_perche = (f"Hai {p.punti} punti: l'argento è già tuo. L'oro è impossibile: " +
                          (f"anche usando tutte le carte rimaste arrivi al massimo a {max_disp}."
                           if not oro_aperto else "nessuna sequenza di pescate arriva a 400 (calcolo esatto).") +
                          " Altri punti non cambiano la ricompensa.")

    avviso = ""
    if not punti_coerenti and p.punti >= 300:
        avviso = (f"Punteggio letto ({p.punti}) più alto di quello ottenibile con le carte uscite: "
                  "non consiglio di terminare (lettura dubbia o overlay avviato a partita iniziata).")
    elif p.punti >= 300 and termina is None and max_p400 == 0:
        avviso = (f"Argento già tuo. Oro 0% nelle simulazioni ma non impossibile (massimo teorico {max_disp}): "
                  "continuare non ti fa perdere niente.")
    elif target >= 400 and not oro_aperto:
        avviso = f"Oro non più raggiungibile (max {max_disp}): ottimizzo l'argento."
    elif target >= 300 and not arg_aperto:
        avviso = f"Argento non più raggiungibile (max {max_disp}): ottimizzo il punteggio."

    lungo = lambda c: f"{E.num(c)} {E.COL_NAME[E.col(c)]}"
    etich = lambda m: ("Gioca " if m["type"] == "play" else "Scarta ") + \
        " · ".join(lungo(c) for c in m["cards"])
    if nxt is None:
        perche = "Unica mossa disponibile."
    elif crit == "util":
        pc = lambda x: f"{x * 100:.1f}%".replace(".0%", "%")
        if best["util"] - nxt["util"] <= tol:
            perche = (f'Alla pari con "{etich(nxt).lower()}" sul valore' +
                      (" (identico)" if esatto else "") + ': va bene anche quella; a parità scelgo più oro.')
        else:
            perche = (f'Meglio di "{etich(nxt).lower()}": oro {pc(best["p400"])} e argento {pc(best["p300"])} '
                      f'contro oro {pc(nxt["p400"])} e argento {pc(nxt["p300"])} '
                      f'(valore = argento + {peso - 1:g}×oro).')
    elif crit == "mean":
        perche = (f'Batte "{etich(nxt).lower()}" di '
                  f'{best["mean"] - nxt["mean"]:.0f} punti di media.')
    else:
        gap = best[crit] - nxt[crit]
        cosa = "sull'oro" if crit == "p400" else "sull'argento"
        perche = (f'Alla pari con "{etich(nxt).lower()}" {cosa}' +
                  (" (stessa identica probabilità)" if esatto else "") +
                  ': va bene anche quella; a parità scelgo più punti medi.'
                  if gap <= tol else
                  f'Preferita a "{etich(nxt).lower()}" di {gap * 100:.1f} pp {cosa}.')
    if best["type"] == "play":
        perche += f' Vale +{best["pts"]} pt ({E.triple_kind(best["cards"])}).'

    try:
        spiegazione = okey_spiega.spiega(
            mano, deck, p.punti, p.mazzo_x, ordinate, best, target, crit, tol,
            dinamico=dinamico, soglia=soglia, max_disp=max_disp, sims=SIMULAZIONI, esatto=esatto, peso=peso)
    except Exception:                      # la spiegazione e' un extra: non deve mai bloccare il consiglio
        spiegazione = []
    return {
        "spiegazione": spiegazione,
        "mossa": best, "titolo": etich(best), "perche": perche, "avviso": avviso,
        "alternative": [{"nome": ("Gioca " if m["type"] == "play" else "Scarta ")
                                  + " ".join(E.cname(c) for c in m["cards"]), "pts": m["pts"], "p400": m["p400"],
                         "p300": m["p300"]} for m in ordinate[1:4]],
        "p400": best["p400"], "p300": best["p300"], "oro_aperto": oro_aperto, "arg_aperto": arg_aperto,
        "target_eff": target, "esatto": esatto, "termina": termina, "termina_perche": termina_perche,
        "max_disp": max_disp,
    }


# ---------------------------------------------------------------------------
# Ciclo di cattura
# ---------------------------------------------------------------------------
FILE_STORICO = os.path.join(DATI, "okey_storico.json")


FILE_OPZIONI = os.path.join(DATI, "okey_opzioni.json")


def _carica_opzioni():
    try:
        with open(FILE_OPZIONI) as f:
            return dict(json.load(f))
    except Exception:
        return {}


def _salva_opzioni(o):
    try:
        with open(FILE_OPZIONI, "w") as f:
            json.dump(o, f)
    except Exception:
        pass


def _carica_storico():
    try:
        with open(FILE_STORICO) as f:
            d = json.load(f)
        return {k: int(d.get(k, 0)) for k in ("oro", "argento", "bronzo")}
    except Exception:
        return {"oro": 0, "argento": 0, "bronzo": 0}


def _salva_storico(s):
    try:
        with open(FILE_STORICO, "w") as f:
            json.dump(s, f)
    except Exception:
        pass


def ciclo_cattura(stato: Stato, immagine=None):
    visione = Visione()
    partita = Partita()
    n_vista, registrata = 0, False      # partita corrente e se e' gia' entrata nello storico
    stato.storico = _carica_storico()
    cache = {"chiave": None, "target": None, "consiglio": None, "calcolo": False}
    fine_registrata = False
    bloccata_loggata = False
    mancante = False
    ultimo_snapshot = 0.0

    def calcola(chiave, target, snap, soglia):
        try:
            c = calcola_consiglio(snap, target, soglia)
        except Exception as e:                                   # noqa
            log(f"ERRORE calcolo consiglio: {e!r}")
            c = None
        cache.update(chiave=chiave, target=(target, soglia), consiglio=c, calcolo=False)

    sct = mss.mss() if (mss and immagine is None) else None
    monitor = sct.monitors[0] if sct else None
    roi = None              # riquadro catturato (coordinate assolute dello schermo) quando la finestra e' trovata
    atteso_roi = None
    ultima_ricerca = 0.0
    log(f"AVVIO  sorgente={'immagine ' + immagine if immagine else monitor}  "
        f"log={os.path.basename(FILE_LOG)}")
    try:
        while stato.attivo:
            t0 = time.time()
            try:
                if immagine:
                    schermo, origine_cattura = cv2.imread(immagine), (0, 0)
                elif roi:
                    # finestra gia' trovata: catturo solo il suo riquadro (pochi ms invece di tutto lo schermo)
                    schermo = cv2.cvtColor(np.array(sct.grab(roi)), cv2.COLOR_BGRA2BGR)
                    origine_cattura = (roi["left"], roi["top"])
                    visione.ultima = atteso_roi
                else:
                    if t0 - ultima_ricerca < RICERCA_OGNI:          # finestra non trovata: cerco piano
                        time.sleep(0.05)
                        continue
                    ultima_ricerca = t0
                    schermo = cv2.cvtColor(np.array(sct.grab(monitor)), cv2.COLOR_BGRA2BGR)
                    origine_cattura = (monitor["left"], monitor["top"])
                    visione.ultima = None
                lettura = visione.leggi(schermo)
                if sct is not None:
                    if lettura is None:
                        if roi:
                            log("finestra persa: ricerca su tutto lo schermo")
                        roi = None
                    else:
                        ox, oy = lettura["origine"]
                        if roi is None:          # trovata a tutto schermo: da ora catturo solo il riquadro utile
                            g = MARGINI_ROI
                            gx, gy = origine_cattura[0] + ox, origine_cattura[1] + oy       # ancora in coordinate assolute
                            l0, t0_ = max(monitor["left"], gx - g["sx"]), max(monitor["top"], gy - g["su"])
                            r0 = min(monitor["left"] + monitor["width"], gx + g["dx"])
                            b0 = min(monitor["top"] + monitor["height"], gy + g["giu"])
                            roi = {"left": l0, "top": t0_, "width": r0 - l0, "height": b0 - t0_}
                            atteso_roi = (gx - l0, gy - t0_)
                            log(f"FINESTRA TROVATA in ({gx},{gy}) -> cattura ridotta {roi['width']}x{roi['height']}")
                        else:
                            atteso_roi = (ox, oy)
                if lettura is None:
                    if not mancante:
                        log(f"FINESTRA NON TROVATA  confidenza_max="
                            f"{visione.ultima_confidenza:.3f} (serve >= 0.90)")
                        mancante = True
                    with stato.lock:
                        stato.errore = "Finestra Okey non trovata sullo schermo"
                else:
                    mancante = False
                    prima = (partita.mano[:], partita.mazzo_x, partita.punti)
                    cambiato = partita.aggiorna(lettura)
                    if partita.n_partita != n_vista:
                        # nuova partita: se la precedente e' stata chiusa con «Termina» prima della fine,
                        # non e' passata da "fine" e va contata adesso con i punti che aveva
                        pp = partita.punti_precedente
                        if not registrata and pp:
                            k = "oro" if pp >= 400 else "argento" if pp >= 300 else "bronzo"
                            stato.storico[k] += 1
                            _salva_storico(stato.storico)
                            log(f"PARTITA TERMINATA PRIMA DELLA FINE  punti={pp} -> {k}")
                        n_vista, registrata = partita.n_partita, False
                    while partita.rettifiche:
                        log("RETTIFICA " + partita.rettifiche.pop(0))
                    if any(s == "ignota" for s in lettura["mano"]) and \
                            time.time() - ultimo_snapshot > 5:
                        ultimo_snapshot = time.time()
                        nome = f"carta_ignota_{datetime.datetime.now():%H%M%S}.png"
                        x, y = lettura["origine"]
                        cv2.imwrite(os.path.join(CARTELLA_LOG, nome),
                                    schermo[max(0, y - 230):y + 40, max(0, x - 160):x + 190])
                        log(f"CARTA ILLEGGIBILE  salvato log/{nome}")
                    if cambiato:
                        log(f"STATO mano={[E.cname(c) for c in partita.mano]} "
                            f"X={partita.mazzo_x} punti={partita.punti} "
                            f"usate={len(partita.usate)} mancanti={partita.mancanti}"
                            + (f" (prima {prima})" if prima[0] != partita.mano else ""))

                    fase = partita.fase()
                    if partita.bloccata:
                        # carte cambiate ma contatore X illeggibile: niente consiglio vecchio
                        fase = "lettura"
                        if not bloccata_loggata:
                            bloccata_loggata = True
                            nome = f"mazzo_illeggibile_{datetime.datetime.now():%H%M%S}.png"
                            x, y = lettura["origine"]
                            cv2.imwrite(os.path.join(CARTELLA_LOG, nome),
                                        schermo[max(0, y - 230):y + 40, max(0, x - 160):x + 190])
                            log(f"MAZZO ILLEGGIBILE  carte lette {[E.cname(E.cid(s['num'], s['col'])) for s in lettura['mano'] if isinstance(s, dict)]} "
                                f"mano memorizzata {[E.cname(c) for c in partita.mano]}  salvato log/{nome}")
                    else:
                        bloccata_loggata = False
                    with stato.lock:
                        target = stato.target
                        soglia = stato.soglia
                    consiglio = None
                    if fase == "consiglio":
                        chiave = partita.stato_chiave()
                        if cache["chiave"] == chiave and cache["target"] == (target, soglia):
                            consiglio = cache["consiglio"]
                        elif not cache["calcolo"]:
                            cache["calcolo"] = True
                            snap = Partita()
                            snap.mano, snap.usate = list(partita.mano), set(partita.usate)
                            snap.punti, snap.mazzo_x = partita.punti, partita.mazzo_x
                            threading.Thread(target=calcola, args=(chiave, target, snap, soglia),
                                             daemon=True).start()

                    if fase == "fine" and not fine_registrata and partita.punti:
                        k = partita.esito().lower()
                        stato.storico[k] += 1
                        _salva_storico(stato.storico)
                        fine_registrata = registrata = True
                        log(f"FINE PARTITA  punti={partita.punti} -> {k}")
                    if fase != "fine":
                        fine_registrata = False

                    with stato.lock:
                        stato.errore = None
                        stato.ultimo_ok = time.time()
                        stato.dati = {
                            "fase": fase, "mano": list(partita.mano),
                            "slot": lettura["mano"], "punti": partita.punti,
                            "origine": tuple(int(v) for v in lettura["origine"]),
                            "orig_schermo": origine_cattura,
                            "mazzo": partita.mazzo_x, "mancanti": partita.mancanti,
                            "da_pescare": partita.da_pescare(),
                            "inferite": sorted(partita.inferite), "usate": sorted(partita.usate),
                            "consiglio": consiglio, "esito": partita.esito(),
                            "calcolo": fase == "consiglio" and consiglio is None,
                        }
            except Exception as e:                                # noqa
                log(f"ERRORE ciclo: {e!r}")
                with stato.lock:
                    stato.errore = f"Errore: {e}"
            time.sleep(max(0.0, 1.0 / FPS - (time.time() - t0)))
    finally:
        if sct:
            sct.close()


# ---------------------------------------------------------------------------
# Interfaccia
# ---------------------------------------------------------------------------
class Finestra:
    FILE_POS = os.path.join(DATI, "okey_posizione.json")

    def __init__(self, stato: Stato):
        self.stato = stato
        self.root = tk.Tk()
        self.root.title("Okey Consigliere")
        self.root.configure(bg=COL_BG)
        self.root.attributes("-topmost", True)
        self.root.overrideredirect(True)
        self.root.geometry(self._posizione_salvata())

        bordo = tk.Frame(self.root, bg=natale.bordo_colore(COL_RIM), padx=2 if natale.NATALE else 1,
                         pady=2 if natale.NATALE else 1)
        bordo.pack(fill="both", expand=True)
        corpo = tk.Frame(bordo, bg=COL_PANEL, padx=14, pady=12)
        corpo.pack(fill="both", expand=True)
        gh = natale.ghirlanda(corpo, COL_PANEL)
        if gh is not None:
            gh.pack(fill="x", pady=(0, 4))

        barra = tk.Frame(corpo, bg=COL_PANEL)
        barra.pack(fill="x")
        tk.Label(barra, text=natale.titolo("OKEY  ·  xTheCrow"), bg=COL_PANEL, fg=COL_MUTO,
                 font=("Segoe UI", 8, "bold")).pack(side="left")
        self.l_icona = tk.Label(barra, text=" ▁ ", bg="#3a2c10", fg=COL_ORO, cursor="hand2",
                                font=("Segoe UI", 8, "bold"))
        self.l_icona.pack(side="right", padx=(10, 0))
        self.l_icona.bind("<ButtonRelease-1>", lambda e: self._riduci())
        self.l_target = tk.Label(barra, text="", bg=COL_PANEL, fg=COL_ORO,
                                 font=("Segoe UI", 8, "bold"))
        self.l_target.pack(side="right")
        self.l_riquadri = tk.Label(barra, text="", bg=COL_PANEL, fg=COL_VERDE, cursor="hand2",
                                   font=("Segoe UI", 8, "bold"))
        self.l_riquadri.pack(side="right", padx=(8, 0))
        self.l_riquadri.bind("<Button-1>", lambda e: self._tasto_marcatore())
        self.l_spieg_tasto = tk.Label(barra, text="", bg=COL_PANEL, fg=COL_VERDE, cursor="hand2",
                                      font=("Segoe UI", 8, "bold"))
        self.l_spieg_tasto.pack(side="right", padx=(8, 0))
        self.l_spieg_tasto.bind("<Button-1>", lambda e: self._tasto_spiegazione())
        tk.Label(barra, text="trascina · O/A/D obiettivo · M riquadri · S carte · I icona · Esc   ", bg=COL_PANEL,
                 fg="#5a4a2a", font=("Segoe UI", 7)).pack(side="right")
        tk.Frame(corpo, bg=COL_RIM, height=1).pack(fill="x", pady=(7, 9))

        self.l_titolo = tk.Label(corpo, text="In attesa…", bg=COL_PANEL, fg=COL_ORO,
                                 font=("Segoe UI", 17, "bold"), anchor="w")
        self.l_titolo.pack(fill="x")
        self.l_sotto = tk.Label(corpo, text="", bg=COL_PANEL, fg=COL_VERDE,
                                font=("Segoe UI", 10, "bold"), anchor="w",
                                wraplength=320, justify="left")
        self.l_sotto.pack(fill="x", pady=(1, 0))

        self.mano = tk.Canvas(corpo, width=320, height=84, bg=COL_PANEL,
                              highlightthickness=0)
        self.mano.pack(pady=(8, 4))

        self.l_perche = tk.Label(corpo, text="", bg=COL_PANEL, fg=COL_MUTO,
                                 font=("Segoe UI", 9), anchor="w", wraplength=320,
                                 justify="left")
        self.l_perche.pack(fill="x", pady=(0, 6))

        riga = tk.Frame(corpo, bg=COL_PANEL)
        riga.pack(fill="x")
        self.l_p400 = self._cella(riga, "oro 400+")
        self.l_p300 = self._cella(riga, "argento 300+")
        self.l_punti = self._cella(riga, "punteggio")
        self.l_mazzo = self._cella(riga, "mazzo")
        self.l_metodo = tk.Label(corpo, text="", bg=COL_PANEL, fg="#5a4a2a", font=("Segoe UI", 7), anchor="w")
        self.l_metodo.pack(fill="x")

        tk.Frame(corpo, bg=COL_RIM, height=1).pack(fill="x", pady=(9, 5))
        self.l_alt = tk.Label(corpo, text="", bg=COL_PANEL, fg="#a08a50",
                              font=("Consolas", 8), anchor="w", justify="left")
        self.l_alt.pack(fill="x")
        self.l_avviso = tk.Label(corpo, text="", bg=COL_PANEL, fg=COL_ORO,
                                 font=("Segoe UI", 8), anchor="w", wraplength=320,
                                 justify="left")
        self.l_avviso.pack(fill="x", pady=(4, 0))
        self.l_storico = tk.Label(corpo, text="", bg=COL_PANEL, fg="#5a4a2a",
                                  font=("Segoe UI", 8), anchor="w")
        self.l_storico.pack(fill="x", pady=(4, 0))

        self._rendi_trascinabile(self.root)
        self.root.bind("<Escape>", lambda e: self._chiudi())
        for k in "oO":
            self.root.bind(f"<KeyPress-{k}>", lambda e: self._set_target(400))
        for k in "aA":
            self.root.bind(f"<KeyPress-{k}>", lambda e: self._set_target(300))
        for k in "dD":
            self.root.bind(f"<KeyPress-{k}>", lambda e: self._set_target(0))
        self.marcatore = Marcatore(self.root)
        self.banner = Banner(self.root)
        self._crea_spiegazione()
        for k in "sS":
            self.root.bind(f"<KeyPress-{k}>", lambda e: self._tasto_spiegazione())
        self.marcatore_attivo = bool(_carica_opzioni().get("riquadri", True))
        self._mostra_stato_riquadri()
        for k in "mM":
            self.root.bind(f"<KeyPress-{k}>", lambda e: self._tasto_marcatore())
        self._crea_icona()
        for k in "iI":
            self.root.bind(f"<KeyPress-{k}>", lambda e: self._riduci())
        self.root.focus_force()
        if _carica_opzioni().get("ridotto"):
            self.root.after(300, self._riduci)
        self._aggiorna()


    # ------------------------------------------------------------------
    # Modulo «Spiegazione»: finestra agganciata SOTTO il pannello principale
    # ------------------------------------------------------------------
    def _crea_spiegazione(self):
        self.spieg_attiva = bool(_carica_opzioni().get("spiegazione", True))
        self._spieg_chiave = None
        w = self.spieg = tk.Toplevel(self.root)
        w.overrideredirect(True)
        w.attributes("-topmost", True)
        w.configure(bg=natale.bordo_colore(COL_RIM))
        corpo = tk.Frame(w, bg=COL_PANEL, padx=12, pady=8)
        corpo.pack(fill="both", expand=True, padx=1, pady=1)
        self.scheda = _carica_opzioni().get("modulo_scheda", "carte")
        self._matrice_chiave = None
        testa = tk.Frame(corpo, bg=COL_PANEL)
        testa.pack(fill="x")
        self.l_schede = {}
        for nome, testo in (("carte", "CARTE DEL MAZZO"), ("spiegazione", "SPIEGAZIONE")):
            l = tk.Label(testa, text=testo, bg=COL_PANEL, cursor="hand2", font=("Segoe UI", 8, "bold"), padx=6)
            l.pack(side="left")
            l.bind("<Button-1>", lambda e, n=nome: self._cambia_scheda(n))
            self.l_schede[nome] = l
        self.l_spieg_stato = tk.Label(testa, text="", bg=COL_PANEL, fg="#5a4a2a", cursor="hand2",
                                      font=("Segoe UI", 7))
        self.l_spieg_stato.pack(side="right")
        self.l_spieg_stato.bind("<Button-1>", lambda e: self._tasto_spiegazione())
        tk.Frame(corpo, bg=COL_RIM, height=1).pack(fill="x", pady=(5, 5))
        self.contenuto = corpo
        # --- matrice delle 24 carte
        self.f_carte = tk.Frame(corpo, bg=COL_PANEL)
        self.c_matrice = tk.Canvas(self.f_carte, width=700, height=200, bg=COL_PANEL, highlightthickness=0)
        self.c_matrice.pack(anchor="w")
        self.l_matrice = tk.Label(self.f_carte, text="", bg=COL_PANEL, fg=COL_TXT, font=("Segoe UI", 9),
                                  justify="left", anchor="w", wraplength=760)
        self.l_matrice.pack(fill="x", pady=(4, 0))
        self.l_matrice_avv = tk.Label(self.f_carte, text="", bg=COL_PANEL, fg="#ff8070", font=("Segoe UI", 8),
                                      justify="left", anchor="w", wraplength=760)
        self.l_matrice_avv.pack(fill="x")
        # --- spiegazione testuale
        self.t_spieg = tk.Text(corpo, width=52, height=1, bg=COL_PANEL, fg=COL_TXT, bd=0,
                               highlightthickness=0, wrap="word", font=("Segoe UI", 9),
                               cursor="arrow", padx=0, pady=0, spacing1=1, spacing3=1)
        self.t_spieg.tag_configure("h", foreground=COL_ORO, font=("Segoe UI", 9, "bold"), spacing1=6)
        self.t_spieg.tag_configure("r", foreground=COL_TXT)
        self.t_spieg.tag_configure("sub", foreground=COL_MUTO, lmargin1=14, lmargin2=14,
                                   font=("Segoe UI", 8))
        self.t_spieg.config(state="disabled")
        self._mostra_scheda()
        self.root.bind("<Configure>", lambda e: self._aggancia_spiegazione(), add="+")
        self._aggancia_spiegazione()
        self._mostra_stato_spiegazione()

    def _aggancia_spiegazione(self):
        """Mette il modulo subito sotto il pannello principale (stessa larghezza), anche mentre lo trascini."""
        if not self.spieg_attiva or getattr(self, "ridotto", False):
            return
        try:
            x, y = self.root.winfo_x(), self.root.winfo_y()
            larg = max(self.root.winfo_width(), 200)
            h = self.spieg.winfo_reqheight()
            self.spieg.geometry(f"{larg}x{h}+{x}+{y + self.root.winfo_height() + 4}")
        except Exception:
            pass

    def _mostra_stato_spiegazione(self):
        nome = "CARTE" if getattr(self, "scheda", "carte") == "carte" else "SPIEGAZIONE"
        self.l_spieg_tasto.config(text=f"{nome}: " + ("ON" if self.spieg_attiva else "OFF"),
                                  fg=COL_VERDE if self.spieg_attiva else COL_MUTO)
        if self.spieg_attiva:
            self.l_spieg_stato.config(text="S · nascondi")
            if not getattr(self, "ridotto", False):
                self.spieg.deiconify()
                self._aggancia_spiegazione()
        else:
            self.l_spieg_stato.config(text="")
            self.spieg.withdraw()

    def _mostra_scheda(self):
        for nome, l in self.l_schede.items():
            l.config(fg=COL_ORO if nome == self.scheda else "#5a4a2a")
        if self.scheda == "carte":
            self.t_spieg.pack_forget()
            self.f_carte.pack(fill="both", expand=True)
        else:
            self.f_carte.pack_forget()
            self.t_spieg.pack(fill="both", expand=True)
        self._spieg_chiave = self._matrice_chiave = None

    def _cambia_scheda(self, nome):
        if nome == self.scheda:
            return
        self.scheda = nome
        _salva_opzioni({**_carica_opzioni(), "modulo_scheda": nome})
        self._mostra_scheda()
        self._mostra_stato_spiegazione()
        with self.stato.lock:
            dati, fresco = self.stato.dati, time.time() - self.stato.ultimo_ok < 3.0
        self._aggiorna_spiegazione(dati if fresco else None)
        self.root.after(30, self._aggancia_spiegazione)

    # colori spenti per le carte gia' uscite
    COL_SPENTE = ("#2c4a68", "#683030", "#6a5a24")

    def _disegna_matrice(self, dati):
        """Le 24 carte (righe = colori, colonne = numeri): in mano, uscite, ancora da uscire."""
        attivo = isinstance(dati, dict) and dati.get("fase") not in (None, "attesa")
        mano = set(dati.get("mano") or []) if attivo else set()
        usate = set(dati.get("usate") or []) if attivo else set()
        inferite = set(dati.get("inferite") or []) if attivo else set()
        mancanti = (dati.get("mancanti") or 0) if attivo else 0
        mazzo = dati.get("mazzo") if attivo else None
        chiave = (attivo, tuple(sorted(mano)), tuple(sorted(usate)), tuple(sorted(inferite)), mancanti, mazzo)
        if chiave == self._matrice_chiave:
            return
        self._matrice_chiave = chiave
        c = self.c_matrice
        c.delete("all")
        LX, TY, W, H, G = 58, 18, 42, 50, 6           # colonna etichette, riga numeri, carta, spazio
        for n in range(1, 9):
            c.create_text(LX + (n - 1) * (W + G) + W / 2, 8, text=str(n), fill=COL_MUTO, font=("Segoe UI", 8, "bold"))
        da_uscire = 0
        for col, nome in enumerate(E.COL_NAME):
            y0 = TY + col * (H + G)
            c.create_text(LX - 8, y0 + H / 2, text=nome, fill=COL_CARTE[col], anchor="e", font=("Segoe UI", 8, "bold"))
            for n in range(1, 9):
                cid = E.cid(n, col)
                x0 = LX + (n - 1) * (W + G)
                if cid in usate:                       # uscita: spenta e barrata
                    c.create_rectangle(x0, y0, x0 + W, y0 + H, fill="#1c140a", outline="#3a2e1c")
                    c.create_text(x0 + W / 2, y0 + H / 2, text=str(n), fill=self.COL_SPENTE[col],
                                  font=("Georgia", 15, "bold"))
                    c.create_line(x0 + 4, y0 + H - 4, x0 + W - 4, y0 + 4, fill="#5a4a2a", width=2)
                else:
                    in_mano = cid in mano
                    if not in_mano:
                        da_uscire += 1
                    c.create_rectangle(x0, y0, x0 + W, y0 + H, fill=COL_CARTE[col],
                                       outline=COL_VERDE if in_mano else "#10202a", width=4 if in_mano else 1)
                    c.create_text(x0 + W / 2, y0 + H / 2, text=str(n), fill="white", font=("Georgia", 15, "bold"))
                    if cid in inferite:
                        c.create_text(x0 + W - 6, y0 + 8, text="?", fill="white", font=("Segoe UI", 8, "bold"))
        # legenda
        lx = LX + 8 * (W + G) + 24
        for i, (fill, out, wd, testo) in enumerate((
                (COL_CARTE[0], COL_VERDE, 3, "in mano"),
                (COL_CARTE[0], "#10202a", 1, "ancora da uscire"),
                ("#1c140a", "#3a2e1c", 1, "già uscita (giocata o scartata)"))):
            y = TY + 6 + i * 26
            c.create_rectangle(lx, y, lx + 16, y + 20, fill=fill, outline=out, width=wd)
            if i == 2:
                c.create_line(lx + 2, y + 18, lx + 14, y + 2, fill="#5a4a2a", width=2)
            c.create_text(lx + 24, y + 10, text=testo, fill=COL_TXT, anchor="w", font=("Segoe UI", 8))
        c.create_text(lx, TY + 6 + 3 * 26 + 4, text="? = carta riconosciuta per deduzione", fill=COL_MUTO,
                      anchor="nw", font=("Segoe UI", 7))
        c.config(width=lx + 230, height=TY + 3 * (H + G) + 6)
        if not attivo:
            self.l_matrice.config(text="In attesa del gioco…", fg=COL_MUTO)
            self.l_matrice_avv.config(text="")
        else:
            self.l_matrice.config(
                fg=COL_TXT,
                text=f"In mano {len(mano)}  ·  uscite {len(usate)}  ·  ancora da uscire {da_uscire}  ·  "
                     f"mazzo letto (X): {'—' if mazzo is None else mazzo}")
            self.l_matrice_avv.config(text=(
                f"⚠️ {mancanti} cart{'a è uscita' if mancanti == 1 else 'e sono uscite'} senza che le vedessi: "
                f"non so quali, quindi fra le «ancora da uscire» "
                + ("ce n'è una che in realtà non c'è più" if mancanti == 1 else
                   f"ce ne sono {mancanti} che in realtà non ci sono più")
                + ". Le % tengono conto di questa incertezza."
            ) if mancanti > 0 else "")
        self.f_carte.update_idletasks()
        self._aggancia_spiegazione()

    def _tasto_spiegazione(self):
        self.spieg_attiva = not self.spieg_attiva
        o = _carica_opzioni()
        o["spiegazione"] = self.spieg_attiva
        _salva_opzioni(o)
        self._spieg_chiave = None
        self._mostra_stato_spiegazione()

    def _scrivi_spiegazione(self, sezioni, vuoto=""):
        """Riscrive il testo solo se e' cambiato (evita sfarfallio e lavoro inutile a 4 Hz)."""
        chiave = (tuple((t, tuple(r)) for t, r in sezioni), vuoto)
        if chiave == self._spieg_chiave:
            return
        self._spieg_chiave = chiave
        t = self.t_spieg
        t.config(state="normal")
        t.delete("1.0", "end")
        if not sezioni:
            t.insert("end", vuoto, "sub")
        for tit, righe in sezioni:
            t.insert("end", tit + "\n", "h")
            for r in righe:
                sub = r.startswith("    ")
                t.insert("end", r.strip() + "\n", "sub" if sub else "r")
        t.config(state="disabled")
        # altezza = righe visuali reali (con ritorno a capo), massimo 22
        t.update_idletasks()
        try:
            n = t.count("1.0", "end", "displaylines")[0]
        except Exception:
            n = int(t.index("end-1c").split(".")[0])
        t.config(height=max(2, min(22, n)))
        t.update_idletasks()
        self._aggancia_spiegazione()

    # ------------------------------------------------------------------
    # Pannello ridotto a icona (scelta dell'utente: pulsante ▁ o tasto I; clic sull'icona per riaprire)
    # ------------------------------------------------------------------
    def _crea_icona(self):
        self.ridotto = False
        w = self.icona = tk.Toplevel(self.root)
        w.overrideredirect(True)
        w.attributes("-topmost", True)
        w.configure(bg=natale.bordo_colore(COL_RIM))
        corpo = tk.Frame(w, bg=COL_PANEL, padx=8, pady=5, cursor="hand2")
        corpo.pack(fill="both", expand=True, padx=2 if natale.NATALE else 1, pady=2 if natale.NATALE else 1)
        tk.Label(corpo, text=natale.titolo("OKEY"), bg=COL_PANEL, fg=COL_ORO,
                 font=("Segoe UI", 9, "bold")).pack()
        self.l_icona_stato = tk.Label(corpo, text="", bg=COL_PANEL, fg=COL_VERDE, font=("Segoe UI", 7, "bold"))
        self.l_icona_stato.pack()
        tk.Label(corpo, text="clic: apri", bg=COL_PANEL, fg="#5a4a2a", font=("Segoe UI", 7)).pack()

        def lega(x):
            x.bind("<Button-1>", self._icona_premi)
            x.bind("<B1-Motion>", self._icona_trascina)
            x.bind("<ButtonRelease-1>", self._icona_rilascia)
            for f in x.winfo_children():
                lega(f)
        lega(w)
        w.withdraw()

    def _icona_premi(self, e):
        self._idx, self._idy = e.x_root - self.icona.winfo_x(), e.y_root - self.icona.winfo_y()
        self._ipartenza, self._imosso = (e.x_root, e.y_root), False

    def _icona_trascina(self, e):
        if abs(e.x_root - self._ipartenza[0]) + abs(e.y_root - self._ipartenza[1]) > 4:
            self._imosso = True
        if self._imosso:
            self.icona.geometry(f"+{e.x_root - self._idx}+{e.y_root - self._idy}")

    def _icona_rilascia(self, _e):
        if getattr(self, "_imosso", False):
            _salva_opzioni({**_carica_opzioni(), "icona_pos": [self.icona.winfo_x(), self.icona.winfo_y()]})
        else:
            self._ripristina()

    def _aggiorna_icona(self):
        on = self.marcatore_attivo
        self.l_icona_stato.config(text="riquadri ON" if on else "riquadri OFF",
                                  fg=COL_VERDE if on else "#ff8070")

    def _riduci(self):
        if self.ridotto:
            return
        self.ridotto = True
        _salva_opzioni({**_carica_opzioni(), "ridotto": True})
        pos = _carica_opzioni().get("icona_pos")
        x, y = (pos if pos else (self.root.winfo_x(), self.root.winfo_y()))
        self._aggiorna_icona()
        self.icona.geometry(f"+{int(x)}+{int(y)}")
        self.root.withdraw()
        self.spieg.withdraw()
        self.icona.deiconify()
        self.icona.attributes("-topmost", True)
        self.icona.lift()

    def _ripristina(self):
        if not self.ridotto:
            return
        self.ridotto = False
        _salva_opzioni({**_carica_opzioni(), "ridotto": False})
        self.icona.withdraw()
        self.root.deiconify()
        self.root.attributes("-topmost", True)
        self.root.lift()
        self._mostra_stato_spiegazione()
        self.root.focus_force()

    def _cella(self, padre, etichetta):
        f = tk.Frame(padre, bg=COL_PANEL)
        f.pack(side="left", expand=True, fill="x")
        v = tk.Label(f, text="—", bg=COL_PANEL, fg=COL_TXT, font=("Consolas", 14),
                     anchor="w")
        v.pack(fill="x")
        tk.Label(f, text=etichetta, bg=COL_PANEL, fg="#5a4a2a", font=("Segoe UI", 7),
                 anchor="w").pack(fill="x")
        return v

    def _tasto_marcatore(self):
        self.marcatore_attivo = not self.marcatore_attivo
        if not self.marcatore_attivo:
            self.marcatore.nascondi()
            self.banner.nascondi()
        _salva_opzioni({**_carica_opzioni(), "riquadri": self.marcatore_attivo})
        self._mostra_stato_riquadri()

    def _mostra_stato_riquadri(self):
        on = self.marcatore_attivo
        self.l_riquadri.config(text="RIQUADRI IN GIOCO: " + ("ON" if on else "OFF"),
                               fg=COL_VERDE if on else COL_MUTO)
        if hasattr(self, "l_icona_stato"):
            self._aggiorna_icona()

    def _aggiorna_marcatore(self, dati, fresco):
        if not (self.marcatore_attivo and fresco and isinstance(dati, dict)):
            self.marcatore.nascondi()
            return
        lista = barre(dati, dati.get("orig_schermo", (0, 0)))
        if not lista:
            self.marcatore.nascondi()
            return
        gioca = dati["consiglio"]["mossa"]["type"] == "play"
        self.marcatore.mostra(lista, COL_GIOCA if gioca else COL_SCARTA)

    def _set_target(self, t):
        with self.stato.lock:
            self.stato.target = t

    def _posizione_salvata(self):
        try:
            with open(self.FILE_POS) as f:
                x, y = json.load(f)
            if mss:
                with mss.mss() as sct:
                    m = sct.monitors[0]
                if (m["left"] - 100 <= x <= m["left"] + m["width"] - 100
                        and m["top"] - 10 <= y <= m["top"] + m["height"] - 100):
                    return f"+{int(x)}+{int(y)}"
        except Exception:
            pass
        return "+40+40"

    def _rendi_trascinabile(self, w):
        w.bind("<Button-1>", self._premi, add="+")
        w.bind("<B1-Motion>", self._trascina, add="+")
        w.bind("<ButtonRelease-1>", self._rilascia, add="+")
        for f in w.winfo_children():
            self._rendi_trascinabile(f)

    def _premi(self, e):
        self._dx, self._dy = e.x_root - self.root.winfo_x(), e.y_root - self.root.winfo_y()

    def _trascina(self, e):
        self.root.geometry("+%d+%d" % (e.x_root - self._dx, e.y_root - self._dy))

    def _rilascia(self, _e):
        try:
            with open(self.FILE_POS, "w") as f:
                json.dump([self.root.winfo_x(), self.root.winfo_y()], f)
        except Exception:
            pass

    def _chiudi(self):
        self.stato.attivo = False
        for w in (getattr(self, "spieg", None), getattr(self, "icona", None)):
            try:
                w.destroy()
            except Exception:
                pass
        self.root.destroy()

    # ------------------------------------------------------------------
    def _disegna_mano(self, slot, evidenzia, inferite):
        c = self.mano
        c.delete("all")
        for i in range(5):
            x0, y0, w, h = 4 + i * 63, 6, 52, 70
            s = slot[i] if i < len(slot) else None
            if isinstance(s, dict):
                cid = E.cid(s["num"], s["col"])
                evid = cid in evidenzia
                c.create_rectangle(x0, y0, x0 + w, y0 + h, fill=COL_CARTE[s["col"]],
                                   outline="#7CFC00" if evid else "#10202a",
                                   width=4 if evid else 1)
                c.create_text(x0 + w / 2, y0 + h / 2, text=str(s["num"]), fill="white",
                              font=("Georgia", 26, "bold"))
                if cid in inferite:
                    c.create_text(x0 + w - 6, y0 + 8, text="?", fill="white",
                                  font=("Segoe UI", 9, "bold"))
                if evid:
                    c.create_text(x0 + w / 2, y0 + h + 0, text="▲", fill="#7CFC00",
                                  font=("Segoe UI", 8), anchor="n")
            else:
                c.create_rectangle(x0, y0, x0 + w, y0 + h, fill="#10201a",
                                   outline="#2a4a3a", dash=(3, 3))
                if s == "ignota":
                    c.create_text(x0 + w / 2, y0 + h / 2, text="?", fill="#c03020",
                                  font=("Segoe UI", 18, "bold"))

    def _aggiorna(self):
        with self.stato.lock:
            dati, errore = self.stato.dati, self.stato.errore
            fresco = time.time() - self.stato.ultimo_ok < 3.0
            target = self.stato.target
            storico = dict(self.stato.storico)
            soglia = self.stato.soglia
        eff = target
        if target == 0:
            # dinamico = valore atteso con l'oro che vale 1/soglia volte l'argento: una regola sola, niente
            # «→ oro / → argento» che cambia a ogni mossa
            argento_fatto = isinstance(dati, dict) and (dati.get("punti") or 0) >= 300
            eff = 400 if argento_fatto else 0
            testo = "DINAMICO → ORO (argento fatto)" if argento_fatto else \
                f"DINAMICO (ORO ×{okey_esatto.peso_da_soglia(soglia):g})"
        else:
            testo = "PUNTA ALL'ORO" if target >= 400 else "PUNTA ALL'ARGENTO"
        self.l_target.config(text=testo, fg=COL_ORO if eff >= 400 or eff == 0 else COL_ARG)
        self.l_storico.config(
            text=f"Storico:  oro {storico['oro']}  ·  argento {storico['argento']}  ·  "
                 f"bronzo {storico['bronzo']}")

        self._aggiorna_marcatore(dati, fresco)
        if dati is None or not fresco:
            self._banner_bronzo(None, None)
            self.l_titolo.config(text="In attesa…", fg=COL_MUTO)
            self.l_sotto.config(text="")
            self.l_perche.config(text=errore or "Apri il Gioco di carte Okey nel gioco.")
            self.l_metodo.config(text="")
            self.l_alt.config(text="")
            self.l_avviso.config(text="")
            for l in (self.l_p400, self.l_p300, self.l_punti, self.l_mazzo):
                l.config(text="—")
            self._disegna_mano([None] * 5, set(), set())
        else:
            self._mostra(dati)
        if self.spieg_attiva:
            self._aggiorna_spiegazione(dati if fresco else None)
        if self.stato.attivo:
            self.root.after(250, self._aggiorna)

    def _aggiorna_spiegazione(self, dati):
        if getattr(self, "scheda", "spiegazione") == "carte":
            self._disegna_matrice(dati)
            return
        if not isinstance(dati, dict):
            self._scrivi_spiegazione([], "In attesa del gioco…")
            return
        fase, cons = dati["fase"], dati["consiglio"]
        if fase == "consiglio" and cons and cons.get("termina"):
            righe = [cons["termina_perche"],
                     "La ricompensa dipende solo dalla fascia (bronzo sotto 300, argento 300-399, oro da 400): "
                     "una volta dentro la fascia più alta raggiungibile, ogni altra mossa fa solo perdere tempo."]
            if cons["termina"] == "argento":
                righe.append(f"Massimo teorico con le carte rimaste: {cons.get('max_disp')} punti.")
            self._scrivi_spiegazione([("Perché terminare", righe)])
        elif fase == "consiglio" and cons:
            sez = cons.get("spiegazione") or []
            self._scrivi_spiegazione(sez, "Spiegazione non disponibile per questa mano.")
        elif fase == "lettura":
            self._scrivi_spiegazione([], "Il contatore del mazzo non si legge: spiegazione sospesa.")
        elif fase == "pesca":
            self._scrivi_spiegazione([], "Devi prima pescare: la spiegazione arriva con il prossimo consiglio.")
        elif fase == "fine":
            self._scrivi_spiegazione([], "Partita finita.")
        else:
            self._scrivi_spiegazione([], "Calcolo in corso…")

    def _banner_bronzo(self, cons, dati=None):
        """Fascia SULLO SCHERMO, sopra le carte del gioco: % di oro e argento; rossa se il bronzo e' gia' deciso."""
        if not (self.marcatore_attivo and cons and dati):
            self.banner.nascondi()
            return
        orig = dati.get("orig_schermo", (0, 0))
        if cons.get("termina") == "oro":
            self.banner.mostra(dati, "ORO RAGGIUNTO — termina partita", orig, COL_ORO, "#1a1408")
        elif cons.get("termina") == "argento":
            self.banner.mostra(dati, "ARGENTO ASSICURATO — termina partita (oro impossibile)", orig, "#c8d0d8", "#1a1408")
        elif cons["p400"] == 0 and cons["p300"] == 0:
            certo = not cons.get("arg_aperto", True)
            self.banner.mostra(dati, "BRONZO ASSICURATO — termina partita" + ("" if certo else "  (0% nelle simulazioni)"),
                               orig, "#c03020", "white")
        else:
            self.banner.mostra(dati, f"ORO {cons['p400'] * 100:.1f}%    ·    ARGENTO {cons['p300'] * 100:.1f}%",
                               orig, "#1a1408", COL_ORO)

    def _mostra(self, d):
        fase, cons = d["fase"], d["consiglio"]
        if fase != "consiglio" or cons is None:
            self.l_metodo.config(text="")
        self._banner_bronzo(cons if fase == "consiglio" else None, d)
        evid = set(cons["mossa"]["cards"]) if cons and not cons.get("termina") else set()
        self._disegna_mano(d["slot"], evid, set(d["inferite"]))
        self.l_punti.config(text=str(d["punti"]))
        self.l_mazzo.config(text="—" if d["mazzo"] is None else str(d["mazzo"]))
        avvisi = []
        if any(s == "ignota" for s in d["slot"]):
            avvisi.append("⚠️ una carta non è leggibile (vedi log)")
        if d["inferite"]:
            avvisi.append("❓ carta riconosciuta per deduzione (5/8 mai visti): "
                          + ", ".join(E.cname(c) for c in d["inferite"]))
        if d["mancanti"] > 0:
            avvisi.append(f"⚠️ {d['mancanti']} carte pescate non viste: mazzo stimato")
        elif d["mancanti"] < 0:
            avvisi.append("⚠️ più carte viste di quelle pescate: lettura incoerente")

        if fase == "lettura":
            self.l_titolo.config(text="Non leggo il mazzo", fg=COL_MUTO)
            self.l_sotto.config(text="consiglio sospeso finché il contatore X non si legge", fg="#ff8070")
            self.l_perche.config(text="Le carte sono cambiate ma il numero del mazzo (X) non si legge: "
                                      "non mostro il consiglio della mano precedente. Se resta così, "
                                      "manda la cartella log.")
            self.l_alt.config(text="")
            for l in (self.l_p400, self.l_p300):
                l.config(text="—")
        elif fase == "pesca":
            n = d["da_pescare"]
            self.l_titolo.config(text=f"Pesca {n} cart{'a' if n == 1 else 'e'}", fg=COL_ORO)
            self.l_sotto.config(text="clicca il mazzo nel gioco", fg=COL_MUTO)
            self.l_perche.config(text="")
            self.l_alt.config(text="")
            for l in (self.l_p400, self.l_p300):
                l.config(text="—")
        elif fase == "fine":
            col = COL_ORO if d["punti"] >= 400 else COL_ARG if d["punti"] >= 300 else COL_MUTO
            self.l_titolo.config(text=f"Finita: {d['esito']}", fg=col)
            self.l_sotto.config(text="ritira la ricompensa", fg=COL_VERDE)
            self.l_perche.config(text="Mazzo finito e nessuna combinazione possibile.")
            self.l_alt.config(text="")
            for l in (self.l_p400, self.l_p300):
                l.config(text="—")
        elif cons is None:
            self.l_titolo.config(text="Calcolo…", fg=COL_MUTO)
            self.l_sotto.config(text="")
            self.l_perche.config(text="")
        elif cons.get("termina"):
            oro = cons["termina"] == "oro"
            self.l_titolo.config(text="Termina la partita", fg=COL_ORO if oro else COL_ARG)
            self.l_sotto.config(text=("Oro" if oro else "Argento") + " assicurato: clicca «Termina» nel gioco",
                                fg=COL_VERDE)
            self.l_perche.config(text=cons["termina_perche"])
            self.l_metodo.config(text="")
            self.l_alt.config(text="")
            self.l_p400.config(text=f"{cons['p400'] * 100:.1f}%".replace(".0%", "%"), fg=COL_TXT)
            self.l_p300.config(text="100%", fg=COL_ARG)
        else:
            m = cons["mossa"]
            self.l_titolo.config(text=cons["titolo"], fg=COL_VERDE if m["type"] == "play"
                                 else COL_ORO)
            pos = " · ".join(str(i + 1) for i in posizioni_carte(d))
            if m["type"] == "play":
                sotto = f"Gioca le carte n. {pos} (da sinistra)" if pos else "Gioca la combinazione"
            else:
                sotto = f"Scarta la carta n. {pos} (tasto destro)" if pos else "Scarta questa carta (tasto destro)"
            self.l_sotto.config(text=sotto, fg=COL_VERDE)
            self.l_perche.config(text=cons["perche"])
            self.l_metodo.config(
                text="% esatte: tutte le pescate possibili, giocando al meglio" if cons.get("esatto") else
                "% stimate con simulazioni: più basse del reale (a inizio partita circa la metà); "
                f"esatte da mazzo ≤ {okey_esatto.MAZZO_MAX}", fg=COL_VERDE if cons.get("esatto") else "#5a4a2a")
            self.l_p400.config(text=f"{cons['p400'] * 100:.1f}%".replace(".0%", "%"),
                               fg=COL_ORO if cons["p400"] > 0 else COL_TXT)
            self.l_p300.config(text=f"{cons['p300'] * 100:.1f}%".replace(".0%", "%"),
                               fg=COL_ARG if cons["p300"] > 0 else COL_TXT)
            righe = [f"{a['nome']:<22} {('+%d' % a['pts']) if a['pts'] else '—':>4}  "
                     f"{a['p400'] * 100:5.1f}%  {a['p300'] * 100:5.1f}%"
                     for a in cons["alternative"]]
            self.l_alt.config(text=("alternative            pt     oro    arg\n"
                                    + "\n".join(righe)) if righe else "")
            if cons["avviso"]:
                avvisi.insert(0, cons["avviso"])
        self.l_avviso.config(text="\n".join(avvisi))

    def avvia(self):
        self.root.mainloop()


def _dpi_fisici():
    """Windows: coordinate in pixel fisici, le stesse della cattura (cosi' il marcatore cade sulla carta giusta)."""
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            pass


def main():
    _dpi_fisici()
    immagine = None
    if "--immagine" in sys.argv:
        immagine = sys.argv[sys.argv.index("--immagine") + 1]
    if mss is None and immagine is None:
        raise SystemExit("Manca mss. Installa con:  pip install mss")
    stato = Stato()
    if "--soglia" in sys.argv:
        try:
            stato.soglia = max(1, min(99, int(sys.argv[sys.argv.index("--soglia") + 1]))) / 100
        except ValueError:
            pass
    if "--target" in sys.argv:
        stato.target = {"oro": 400, "argento": 300, "dinamico": 0}.get(
            sys.argv[sys.argv.index("--target") + 1], 300)
    th = threading.Thread(target=ciclo_cattura, args=(stato, immagine), daemon=True)
    th.start()
    Finestra(stato).avvia()
    stato.attivo = False


if __name__ == "__main__":
    main()
