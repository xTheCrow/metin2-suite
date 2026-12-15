"""
Yutnori Consigliere — overlay in tempo reale.
Creato da xTheCrow.

Legge lo schermo e mostra il tiro da selezionare. Non invia mai input
al client: cattura immagini e basta.

Avvio:  python yutnori_overlay.py
Tasti:  S = pedine sovrapposte (quando ne vedi una sola)
        T = mostra / nascondi la tabella
        D = pannello diagnostica
        Esc = chiudi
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
import threading
import time
import tkinter as tk

import cv2
import numpy as np

import engine as E
import stats
from vision import Visione

# ---------------------------------------------------------------- logging
BASE = os.path.dirname(os.path.abspath(__file__))
DATI = os.environ.get("M2S_DATA", BASE)     # la suite imposta M2S_DATA (log/posizione fuori dal pacchetto)
CARTELLA_LOG = os.path.join(DATI, "log")
os.makedirs(CARTELLA_LOG, exist_ok=True)
_avvio = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
FILE_LOG = os.path.join(CARTELLA_LOG, f"yutnori_{_avvio}.log")
MAX_SNAPSHOT = 30          # quante immagini del pannello salvare al massimo
_snapshot_salvati = 0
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


def salva_snapshot(pannello, etichetta):
    global _snapshot_salvati
    if _snapshot_salvati >= MAX_SNAPSHOT or pannello is None:
        return
    _snapshot_salvati += 1
    nome = f"pannello_{_snapshot_salvati:02d}_{etichetta}.png"
    try:
        cv2.imwrite(os.path.join(CARTELLA_LOG, nome), pannello)
        log(f"SNAPSHOT salvato: {nome}")
    except Exception as exc:
        log(f"SNAPSHOT fallito: {exc}")

try:
    import mss
except ImportError:
    raise SystemExit("Manca mss. Installa con:  pip install mss")

FPS = 3  # il gioco e' a turni: tre letture al secondo bastano e tengono
         # basso il carico dell'OCR, che e' la parte costosa

COL_BG = "#1a1108"
COL_PANEL = "#231808"
COL_RIM = "#6b4c1a"
COL_ORO = "#f0c030"
COL_TXT = "#f0d080"
COL_MUTO = "#8a7040"
COL_VERDE = "#5a9a35"
COL_ROSSO = "#c03020"


class Stato:
    """Stato condiviso fra il thread di cattura e la finestra."""

    def __init__(self):
        self.lock = threading.Lock()
        self.attivo = True
        self.sovrapposte = False
        self.diagnostica = False
        self.tabella = True
        self.stat = None
        self.dati = None
        self.errore = None
        self.ultimo_ok = 0.0


class Stabilizzatore:
    """
    L'OCR su cifre piccole sbaglia ogni tanto (18 letto 13, 15 letto 1).
    Queste due grandezze pero' si muovono in modo prevedibile: le mosse solo
    in giu' e di poco, il punteggio a multipli di 10. Le letture incompatibili
    vengono scartate invece di finire sullo schermo.
    """

    RIPETIZIONI = 3     # un valore "incompatibile" ma letto sempre uguale e' vero

    def __init__(self):
        self.mosse = None
        self.punteggio = None
        self._rif = {"mosse": (None, 0), "punteggio": (None, 0)}

    def _ripetuto(self, nome, valore):
        """True se `valore` incompatibile e' stato letto RIPETIZIONI volte di fila."""
        v, n = self._rif[nome]
        n = n + 1 if v == valore else 1
        self._rif[nome] = (valore, n)
        return n >= self.RIPETIZIONI

    def filtra_mosse(self, valore):
        if valore is None:
            return self.mosse
        if valore == 20 or self.mosse is None or self.mosse - 3 <= valore <= self.mosse:
            self.mosse = valore
            self._rif["mosse"] = (None, 0)
        elif self._ripetuto("mosse", valore):
            self.mosse = valore
            self._rif["mosse"] = (None, 0)
        return self.mosse

    def filtra_punteggio(self, valore):
        if valore is None:
            return self.punteggio
        if self.punteggio is None or (valore % 10 == 0 and abs(valore - self.punteggio) <= 40):
            self.punteggio = valore
            self._rif["punteggio"] = (None, 0)
        elif valore % 10 == 0 and self._ripetuto("punteggio", valore):
            self.punteggio = valore
            self._rif["punteggio"] = (None, 0)
        return self.punteggio


class Memoria:
    """
    Tiene lo stato STABILE del tavoliere, perche' un singolo fotogramma non
    basta: durante le animazioni (pedine che volano, bastoncini al centro) e
    sotto il popup del rilancio la lettura sfarfalla.

    - una nuova configurazione viene accettata solo se letta due volte di fila
    - mentre e' aperto il popup "La fortuna ti sorride", le caselle sotto il
      popup mantengono il valore precedente
    - quando esce un tuo lancio salva la FOTO del tavoliere in quel momento
      (la "base"): il consiglio resta quello, anche dopo che hai mosso
    - una tua pedina che sparisce dalla scacchiera con un lancio sufficiente
      ad arrivare e compare al CENTRO viene contata come arrivata, non come
      pedina in gioco sul centro
    """

    def __init__(self):
        self.stabile = None
        self.candidato = None
        self.conferme = 0
        self.base = None
        self.in_lancio = False
        self.passi_ultimo = None
        self.centro_arrivato = False
        self.ia_arr = 0          # pedine IA arrivate a casa (non scende mai)
        self.ia_arr_cand = 0
        self.ia_arr_n = 0
        self.finita = False      # vista la schermata di fine partita
        self.nuovo_lancio = None  # lancio appena comparso (una volta sola)

    CHIAVI = ("mie", "ia", "mie_unite", "ia_unite", "riserva_mie", "riserva_ia")
    FASI_FINE_LANCIO = ("computer", "rilancio", "devi_lanciare", "mangiata_tua",
                        "mangiata_subita", "inizio", "fine")

    def _estrai(self, letto):
        return {k: (sorted(letto[k]) if isinstance(letto[k], list) else letto[k])
                for k in self.CHIAVI}

    def _accetta(self, cand):
        prec = self.stabile
        if prec is not None and self.passi_ultimo:
            p = self.passi_ultimo
            if 22 in cand["mie"] and 22 not in prec["mie"]:
                spariti = [c for c in prec["mie"] if c not in cand["mie"]]
                if any(E.distanza(c) <= p and E.avanza(c, p) == E.FIN
                       for c in spariti):
                    self.centro_arrivato = True
                    log("  pedina arrivata mostrata al centro: non conta come in gioco")
        if 22 not in cand["mie"]:
            self.centro_arrivato = False
        self.stabile = cand

    def _pulito(self, cand):
        """Copia dello stato senza l'eventuale pedina arrivata sul centro."""
        c = {k: (list(v) if isinstance(v, list) else v) for k, v in cand.items()}
        if self.centro_arrivato and 22 in c["mie"]:
            c["mie"].remove(22)
            if 22 in c["mie_unite"]:
                c["mie_unite"].remove(22)
        return c

    def _controlla_base(self, lancio):
        """
        La foto presa quando compare il messaggio puo' essere vecchia (il
        tavoliere stabile arriva con un po' di ritardo). Se il tavoliere
        attuale non e' ne' uguale alla foto ne' il risultato di una mossa
        possibile con quel lancio, la foto era stantia: si riparte da quello
        attuale.
        """
        if not (self.in_lancio and self.base is not None and lancio
                and lancio.get("mio")):
            return
        attuale = self._pulito(self.stabile)
        prima = cella_a_posizioni(pezzi(self.base))
        ora = cella_a_posizioni(pezzi(attuale))
        if ora == prima:
            return
        mie_b = pezzi(self.base)
        for o in E.scegli_pedina(mie_b, self.base["ia"], lancio["passi"],
                                 set(self.base["ia_unite"])):
            atteso, _, _ = E.muovi(mie_b, self.base["ia"],
                                   set(self.base["ia_unite"]), o)
            if cella_a_posizioni(atteso) == ora:
                return          # e' una mossa legale: l'hai fatta tu
        log(f"  foto del tavoliere rinnovata: {prima} -> {ora}")
        self.base = attuale

    def aggiorna(self, letto, coperte):
        cand = self._estrai(letto)
        fase = letto.get("fase")

        if fase == "rilancio" and self.stabile is not None:
            for k, u in (("mie", "mie_unite"), ("ia", "ia_unite")):
                cand[k] = sorted([c for c in cand[k] if c not in coperte]
                                 + [c for c in self.stabile[k] if c in coperte])
                cand[u] = sorted([c for c in cand[u] if c not in coperte]
                                 + [c for c in self.stabile[u] if c in coperte])
            cand["riserva_mie"] = self.stabile["riserva_mie"]
            cand["riserva_ia"] = self.stabile["riserva_ia"]

        if fase == "mangiata_subita" and self.stabile is not None:
            # le pedine mangiate volano verso la riserva e per un attimo non
            # sono ne' sul tavoliere ne' in riserva: non vanno scambiate per
            # pedine arrivate a casa. Il numero di arrivate resta quello di prima.
            def sul_tav(t):
                return len(t["mie"]) + len(t["mie_unite"])
            arr = max(0, 2 - self.stabile["riserva_mie"] - sul_tav(self.stabile))
            cand["riserva_mie"] = max(0, 2 - arr - sul_tav(cand))

        if fase == "mangiata_tua" and self.stabile is not None:
            # le pedine IA mangiate volano verso la loro riserva: stessa cautela
            def sul_tav_ia(t):
                return len(t["ia"]) + len(t["ia_unite"])
            arr = max(0, 2 - self.stabile["riserva_ia"] - sul_tav_ia(self.stabile))
            cand["riserva_ia"] = max(0, 2 - arr - sul_tav_ia(cand))

        # Pedine IA arrivate: quando l'IA fa goal la sua icona viene parcheggiata
        # al centro, fuori da ogni casella. Il conto e' 2 - riserva - sul tavoliere,
        # ma durante le animazioni puo' risultare troppo alto per un attimo:
        # si accetta solo se resta uguale per 5 fotogrammi, e non scende mai.
        ia_tav = len(cand["ia"]) + len(cand["ia_unite"])
        if fase == "fine":
            self.finita = True
        if cand["riserva_ia"] == 2 and ia_tav == 0:
            self.ia_arr = 0                      # nuova partita
            self.ia_arr_cand = self.ia_arr_n = 0
            if cand["riserva_mie"] == 2:
                self.finita = False
        # Un goal dell'IA avviene nel SUO turno. A fine partita (quando finisci
        # tu) il tavoliere si svuota: le pedine IA che spariscono allora non
        # sono arrivate, e il conto non va toccato.
        elif fase in ("computer", "devi_lanciare") and not self.finita:
            n = max(0, 2 - cand["riserva_ia"] - ia_tav)
            if n > self.ia_arr:
                if n == self.ia_arr_cand:
                    self.ia_arr_n += 1
                else:
                    self.ia_arr_cand, self.ia_arr_n = n, 1
                    # una pedina che sta davvero arrivando sparisce da una
                    # casella vicina al traguardo (al massimo 10 passi: un
                    # lancio piu' un eventuale rilancio); se sparisce da lontano
                    # e' un'animazione o una pedina in volo
                    prima = self.stabile["ia"] if self.stabile else []
                    spariti = [c for c in prima if c not in cand["ia"]]
                    self.ia_arr_ok = any(E.distanza(c) <= 10 for c in spariti)
                if self.ia_arr_n >= 5 and getattr(self, "ia_arr_ok", False):
                    self.ia_arr = n
                    log(f"  IA a casa: {n} pedina/e (-10 punti a te per ciascuna)")
            else:
                self.ia_arr_cand = self.ia_arr_n = 0

        if self.stabile is None:
            self._accetta(cand)
        elif cand != self.stabile:
            if cand == self.candidato:
                self.conferme += 1
            else:
                self.candidato, self.conferme = cand, 1
            if self.conferme >= 2:
                self._accetta(cand)
                self.candidato, self.conferme = None, 0
        else:
            self.candidato, self.conferme = None, 0

        lancio = letto.get("lancio")
        if lancio and lancio.get("mio"):
            if not self.in_lancio:
                self.in_lancio = True
                self.nuovo_lancio = dict(lancio)
                self.base = self._pulito(self.stabile)
                if lancio["passi"] > 0:
                    self.passi_ultimo = lancio["passi"]
                log(f"  nuovo lancio {lancio['tiro']}: foto del tavoliere salvata "
                    f"mie={self.base['mie']} ia={self.base['ia']}")
        elif fase in self.FASI_FINE_LANCIO:
            self.in_lancio = False
            self.base = None

        self._controlla_base(lancio)
        letto["nuovo_lancio"], self.nuovo_lancio = self.nuovo_lancio, None
        letto["tav"] = self._pulito(self.stabile)
        letto["base"] = self.base
        letto["centro_arrivato"] = self.centro_arrivato
        letto["ia_arrivate"] = self.ia_arr


SIGLA_PASSI = {"Back-do": -1, "Do": 1, "Ge": 2, "Geol": 3, "Yut": 4, "Mo": 5}


def ricalcola_stime(archivio, stato):
    """Aggiorna il motore con le probabilita' stimate dai tuoi lanci."""
    try:
        r = archivio.stima()
        E.imposta_stime(r["p"], r["boost"], r["boost_extra"])
        pt = archivio.riassunto_partite()
        with stato.lock:
            stato.stat = {"stima": r, "partite": pt}
        log(f"  STAT stime: boost +{r['boost']*100:.1f}pp "
            f"(extra +{r['boost_extra']*100:.1f}pp) su {r['n_lanci']}+{r['n_extra']} "
            f"lanci; " + " ".join(f"{stats.NOMI[n]} {p*100:.0f}%"
                                   for n, p in r["p"].items()))
    except Exception as exc:
        log(f"  STAT errore: {exc}")


def ciclo_cattura(stato: Stato):
    visione = Visione()
    precedente = None
    mancante_loggato = False
    stab = Stabilizzatore()
    mem = Memoria()
    archivio = stats.Archivio(E.PRIOR["p"], E.PRIOR["boost"], E.PRIOR["boost_extra"])
    ricalcola_stime(archivio, stato)
    ultimo_pick = None
    prossimo_extra = False
    fine_vista = None
    fine_registrata = False
    scartate = 0
    coperte = visione.celle_coperte()

    with mss.mss() as sct:
        monitor = sct.monitors[0]  # tutti gli schermi
        log(f"AVVIO  monitor={monitor}  file log={os.path.basename(FILE_LOG)}")
        while stato.attivo:
            inizio = time.time()
            try:
                grab = np.array(sct.grab(monitor))
                schermo = cv2.cvtColor(grab, cv2.COLOR_BGRA2BGR)
                letto = visione.leggi(schermo)

                if letto is None:
                    if not mancante_loggato:
                        log(f"PANNELLO NON TROVATO  confidenza_max="
                            f"{visione.ultima_confidenza:.3f}  (serve >= 0.80)")
                        try:
                            p = os.path.join(CARTELLA_LOG, "schermo_non_trovato.png")
                            cv2.imwrite(p, schermo)
                            log("salvato log/schermo_non_trovato.png")
                        except Exception:
                            pass
                        mancante_loggato = True
                    with stato.lock:
                        stato.errore = "Pannello Yutnori non trovato sullo schermo"
                else:
                    mancante_loggato = False
                    pannello = letto.pop("pannello", None)

                    grezzi = (letto["punteggio"], letto["mosse"])
                    letto["mosse"] = stab.filtra_mosse(letto["mosse"])
                    letto["punteggio"] = stab.filtra_punteggio(letto["punteggio"])
                    if grezzi != (letto["punteggio"], letto["mosse"]):
                        scartate += 1
                        # logga solo la prima scartata e poi ogni 30: prima
                        # riempiva il file con centinaia di righe uguali
                        if scartate == 1 or scartate % 30 == 0:
                            log(f"  OCR corretto: letto {grezzi} -> usato "
                                f"({letto['punteggio']}, {letto['mosse']})"
                                f"  [x{scartate}]")
                        # una lettura sbagliata puo' restare in cache finche'
                        # i pixel non cambiano: ogni tanto la si butta
                        if scartate % 20 == 0:
                            visione.azzera_ocr()
                    else:
                        scartate = 0

                    mem.aggiorna(letto, coperte)

                    # ---- statistiche personali: tiro scelto -> tiro uscito
                    if (letto.get("fase") in ("devi_lanciare", "rilancio", "inizio")
                            and letto["probabilita"] in SIGLA_PASSI):
                        ultimo_pick = SIGLA_PASSI[letto["probabilita"]]
                    nl = letto.get("nuovo_lancio")
                    if nl and nl["passi"] in stats.PASSI:
                        if ultimo_pick is not None and archivio.registra_lancio(
                                ultimo_pick, nl["passi"], prossimo_extra):
                            log(f"  STAT lancio: scelto {stats.NOMI[ultimo_pick]} "
                                f"-> uscito {nl['tiro']}"
                                f"{' (extra)' if prossimo_extra else ''}")
                            ricalcola_stime(archivio, stato)
                        prossimo_extra = nl["passi"] in (4, 5)
                        ultimo_pick = None

                    # ---- statistiche personali: esito della partita
                    if letto.get("fase") == "fine" and fine_vista is None:
                        fine_vista = time.time()
                    if letto.get("fase") != "fine" and fine_registrata:
                        if letto["tav"]["riserva_mie"] == 2:    # nuova partita
                            fine_vista, fine_registrata = None, False
                            prossimo_extra = False
                    if (fine_vista is not None and not fine_registrata
                            and time.time() - fine_vista > 4.0
                            and letto["punteggio"] is not None):
                        pt = letto["punteggio"]
                        esito = ("bronzo" if letto["ia_arrivate"] >= 2 else
                                 "oro" if pt >= 220 else
                                 "argento" if pt >= 150 else "bronzo")
                        archivio.registra_partita(pt, esito, letto["ia_arrivate"])
                        fine_registrata = True
                        log(f"  STAT partita: {pt} punti -> {esito}")
                        ricalcola_stime(archivio, stato)

                    # firma dello stato: logga solo quando cambia qualcosa
                    firma = (tuple(letto["tav"]["mie"]), tuple(letto["tav"]["ia"]),
                             tuple(letto["tav"]["mie_unite"]),
                             tuple(letto["tav"]["ia_unite"]),
                             letto["tav"]["riserva_mie"], letto["ia_arrivate"],
                             letto["punteggio"], letto["mosse"],
                             letto["probabilita"], letto.get("messaggio"))
                    if firma != precedente:
                        tav = letto["tav"]
                        log(f"STATO origine={letto['origine']} "
                            f"conf={letto['confidenza']:.3f} "
                            f"mie={tav['mie']} (unite {tav['mie_unite']}) "
                            f"ia={tav['ia']} (unite {tav['ia_unite']}) "
                            f"riserva={tav['riserva_mie']}/{tav['riserva_ia']} "
                            f"ia_a_casa={letto['ia_arrivate']} "
                            f"punti={letto['punteggio']} mosse={letto['mosse']} "
                            f"prob={letto['probabilita']!r} fase={letto.get('fase')}")
                        log(f"  messaggio={letto.get('messaggio')!r}")
                        log(f"  lancio={letto.get('lancio')}")
                        attive = {k: v for k, v in letto["dettagli"].items()
                                  if max(v["mia"], v["ia"]) > 0.35}
                        log("  correlazioni sopra 0.35: " + (
                            " ".join(f"{k}(mia{v['mia']:.2f},ia{v['ia']:.2f})"
                                     for k, v in sorted(attive.items())) or "nessuna"))
                        if letto.get("ocr_errore"):
                            log(f"  OCR NON DISPONIBILE: {letto['ocr_errore']}")
                        salva_snapshot(pannello, f"mie{len(letto['tav']['mie'])}_"
                                                 f"ia{len(letto['tav']['ia'])}")
                        precedente = firma

                    with stato.lock:
                        stato.dati = letto
                        stato.errore = None
                        stato.ultimo_ok = time.time()

            except Exception as exc:  # non far morire il thread
                import traceback
                log(f"ECCEZIONE: {exc}\n{traceback.format_exc()}")
                with stato.lock:
                    stato.errore = f"Errore di lettura: {exc}"
            attesa = max(0.0, 1.0 / FPS - (time.time() - inizio))
            time.sleep(attesa)


def pezzi(tav, sovrapposte=False):
    """
    Dalla lettura del tavoliere alle due pedine per il motore:
    posizione, None = in riserva, FIN = gia' arrivata a casa.
    """
    board = []
    for c in tav["mie"]:
        board.append(c)
        if c in tav["mie_unite"]:
            board.append(c)
    if len(board) == 1 and sovrapposte:
        board.append(board[0])
    board = board[:2]
    arrivate = max(0, 2 - tav["riserva_mie"] - len(board))
    nessuna = 2 - len(board) - arrivate
    return board + [None] * nessuna + [E.FIN] * arrivate


def cella_a_posizioni(lista):
    """Posizioni sul tavoliere (senza riserva/arrivate), con i doppioni."""
    return sorted(c for c in lista if c is not None and c != E.FIN)


SIGLE = {"Back-do": "Bd", "Do": "Do", "Ge": "Ge", "Geol": "Gl", "Yut": "Yu", "Mo": "Mo"}

# Colori della tabella, ispirati a quella del gioco
T_SFONDO = "#a8520f"
T_LINEA = "#120a04"
T_CERCHIO = "#1c1006"
T_BORDO = "#e8902a"
T_MIA = "#ffb52e"
T_MIA_BORDO = "#2e7d32"
T_IA = "#e9e2da"
T_IA_BORDO = "#a31515"
T_EVID = "#7cfc00"


class Tabella:
    """Tavoliere disegnato come quello del gioco, con mosse presenti e consigliate."""

    W, H = 300, 366
    PAD = 30
    ORIGINE = (44, 66)       # angolo alto-sinistra delle caselle in celle.json
    RISERVA_Y = 330
    STATO_Y = 303

    def __init__(self, padre):
        with open(os.path.join(BASE, "assets", "celle.json")) as f:
            self.celle = {int(k): tuple(v) for k, v in json.load(f).items()}
        self.c = tk.Canvas(padre, width=self.W, height=self.H, bg=COL_PANEL,
                           highlightthickness=0)
        self.tick = 0

    def xy(self, cella):
        if cella == E.FIN:
            cella = 0
        x, y = self.celle[cella]
        return (x - self.ORIGINE[0] + self.PAD, y - self.ORIGINE[1] + self.PAD)

    def slot_riserva(self, i):
        return (56 + 36 * i, self.RISERVA_Y)

    def slot_casa(self, i):
        return (self.W - 56 - 36 * i, self.RISERVA_Y)

    # ----------------------------------------------------------- primitive
    def _cerchio(self, x, y, r, **kw):
        return self.c.create_oval(x - r, y - r, x + r, y + r, **kw)

    def _pedina(self, x, y, mia, doppia=False, r=10, ghost=False):
        fill, bordo = (T_MIA, T_MIA_BORDO) if mia else (T_IA, T_IA_BORDO)
        if ghost:
            self._cerchio(x, y, r, fill=T_EVID, outline=T_EVID, stipple="gray50",
                          width=2)
            return
        self._cerchio(x, y, r, fill=fill, outline=bordo, width=3)
        if mia:   # zucca stilizzata
            self.c.create_line(x - 4, y - 2, x - 1, y - 2, fill="#5a2d00", width=2)
            self.c.create_line(x + 1, y - 2, x + 4, y - 2, fill="#5a2d00", width=2)
            self.c.create_arc(x - 5, y - 1, x + 5, y + 6, start=200, extent=140,
                              style="arc", outline="#5a2d00", width=2)
        else:     # teschio stilizzato
            self._cerchio(x - 3, y - 1, 2, fill="#222", outline="")
            self._cerchio(x + 3, y - 1, 2, fill="#222", outline="")
            self.c.create_line(x - 3, y + 5, x + 3, y + 5, fill="#222", width=2)
        if doppia:
            self.c.create_rectangle(x + 5, y - 17, x + 16, y - 5, fill="#111",
                                    outline="#eee")
            self.c.create_text(x + 10.5, y - 11, text="2", fill="#fff",
                               font=("Segoe UI", 8, "bold"))

    def _tavoliere_vuoto(self):
        c = self.c
        c.create_rectangle(8, 8, self.W - 8, 8 + 284 - 6, fill=T_SFONDO,
                           outline=COL_RIM, width=2)
        giro = list(range(20)) + [0]
        for a, b in zip(giro, giro[1:]):
            c.create_line(*self.xy(a), *self.xy(b), fill=T_LINEA, width=5)
        for catena in ([5, 20, 21, 22, 23, 24, 15], [10, 25, 26, 22, 27, 28, 0]):
            for a, b in zip(catena, catena[1:]):
                c.create_line(*self.xy(a), *self.xy(b), fill=T_LINEA, width=5)
        for idx in self.celle:
            x, y = self.xy(idx)
            r = 12 if idx in (0, 5, 10, 15, 22) else 9
            self._cerchio(x, y, r, fill=T_CERCHIO, outline=T_BORDO, width=2)
        x, y = self.xy(0)
        c.create_text(x, y, text="Goal", fill=T_BORDO, font=("Segoe UI", 7, "bold"))
        for idx in (5, 10, 15, 22):
            x, y = self.xy(idx)
            c.create_text(x, y, text="●", fill=T_BORDO, font=("Segoe UI", 6))

    # -------------------------------------------------------------- disegno
    def disegna(self, vista):
        """
        vista: dict con
          mie        due posizioni (None = riserva, FIN = a casa)
          ia         caselle IA;  ia_unite  caselle con due pedine IA
          mossa      opzione di engine.scegli_pedina da evidenziare, o None
          passi      passi del lancio per cui si disegna il percorso
          sigla      sigla del tiro per la mossa evidenziata
          altre      {casella: [sigle]} destinazioni delle altre scelte di tiro
          stato      testo breve da mostrare sopra la tabella (opzionale)
        """
        self.tick += 1
        lamp = self.tick % 2 == 0
        c = self.c
        c.delete("all")
        self._tavoliere_vuoto()

        mie = vista["mie"]
        mossa = vista.get("mossa")

        # destinazioni delle altre scelte (mosse future alternative)
        for cella, sigle in sorted(vista.get("altre", {}).items()):
            if cella == E.FIN:
                continue
            x, y = self.xy(cella)
            c.create_text(x, y - 17, text="/".join(sigle), fill="#ffe9a0",
                          font=("Segoe UI", 7, "bold"))

        # pedine IA
        for cella in vista["ia"]:
            if cella == 0:
                continue
            x, y = self.xy(cella)
            self._pedina(x, y, False, doppia=cella in vista.get("ia_unite", ()))

        # pedine IA arrivate: nel gioco la loro icona resta al centro in basso
        n_ia_casa = vista.get("ia_arrivate", 0)
        for i in range(n_ia_casa):
            # nel gioco l'icona parcheggiata sta in basso al centro (panello 187,265)
            self._pedina(173 + 22 * i, 229, False, r=10)
        if n_ia_casa:
            c.create_text(173 + 11 * (n_ia_casa - 1), 247, text="IA a casa",
                          fill="#ffb0a0", font=("Segoe UI", 7, "bold"))

        # le mie pedine sul tavoliere (una coppia unita = badge 2)
        sul_tavoliere = [p for p in mie if p is not None and p != E.FIN]
        for cella in sorted(set(sul_tavoliere)):
            x, y = self.xy(cella)
            self._pedina(x, y, True, doppia=sul_tavoliere.count(cella) == 2)

        # riserva e casa
        n_riserva = mie.count(None)
        n_casa = mie.count(E.FIN)
        c.create_text(74, self.RISERVA_Y + 20, text="riserva", fill=COL_MUTO,
                      font=("Segoe UI", 7))
        c.create_text(self.W - 74, self.RISERVA_Y + 20, text="a casa",
                      fill=COL_MUTO, font=("Segoe UI", 7))
        for i in range(2):
            x, y = self.slot_riserva(i)
            self._cerchio(x, y, 11, fill=T_CERCHIO, outline="#5a4a2a", width=2)
            if i < n_riserva:
                self._pedina(x, y, True)
            x, y = self.slot_casa(i)
            self._cerchio(x, y, 11, fill=T_CERCHIO, outline="#5a4a2a", width=2)
            if i < n_casa:
                self._pedina(x, y, True)
                c.create_text(x, y, text="✓", fill="#1b5e20",
                              font=("Segoe UI", 11, "bold"))

        if mossa is not None:
            self._evidenzia(mossa, vista.get("passi"), vista.get("sigla"), lamp,
                            n_riserva, vista.get("stile", "pendente"))

        if vista.get("stato"):
            c.create_text(self.W // 2, self.STATO_Y, text=vista["stato"],
                          fill="#fff2c0", font=("Segoe UI", 9, "bold"))

    def _evidenzia(self, mossa, passi, sigla, lamp, n_riserva, stile="pendente"):
        c = self.c
        pendente = stile == "pendente"
        col = T_EVID if pendente else ("#9fd18b" if stile == "eseguita" else "#b8b8b8")
        da, a = mossa["da"], mossa["a"]
        verde = T_EVID if lamp else "#ffffff"

        if da is None:
            px, py = self.slot_riserva(0)
            percorso = [(px, py)]
            cammino = E.percorso(0)[:abs(passi or 1)]
            percorso += [self.xy(k) for k in cammino]
        else:
            px, py = self.xy(da)
            percorso = [(px, py)]
            if passi is not None and passi < 0:
                percorso.append(self.xy(a))
            else:
                cammino = E.percorso(da)[:abs(passi or 1)]
                percorso += [self.xy(k) for k in cammino]
        if len(percorso) == 1:
            percorso.append(self.xy(a))

        if pendente:
            # anello attorno alla pedina da muovere
            self._cerchio(px, py, 17, outline=verde, width=4)
            c.create_text(px - 38 if px > 70 else px + 38, py + 1, text="MUOVI",
                          fill=T_EVID, font=("Segoe UI", 8, "bold"))

        # percorso con freccia
        pts = [v for p in percorso for v in p]
        c.create_line(*pts, fill=col, width=3 if pendente else 2, arrow="last",
                      arrowshape=(10, 12, 5), dash=(6, 3), capstyle="round")

        # destinazione: pedina fantasma (gia' occupata se la mossa e' eseguita)
        ax, ay = self.xy(a)
        if a == E.FIN:
            self._cerchio(ax, ay, 19, outline=col, width=4)
            c.create_text(ax, ay - 24, text="CASA", fill=col,
                          font=("Segoe UI", 8, "bold"))
        else:
            if pendente:
                self._pedina(ax, ay, True, ghost=True, r=11)
            self._cerchio(ax, ay, 17, outline=verde if pendente else col,
                          width=3, dash=(4, 3))
            etichetta = (sigla + " " if sigla else "")
            if not pendente and stile == "diversa":
                etichetta = "consigliata "
            if stile == "diversa":
                pass
            elif mossa.get("mangia"):
                etichetta += f"×{mossa['mangia']} MANGI"
            elif mossa.get("unione"):
                etichetta += "UP-GI"
            if etichetta.strip():
                c.create_text(ax, ay - 25, text=etichetta.strip(), fill=col,
                              font=("Segoe UI", 8, "bold"))


class Finestra:
    def __init__(self, stato: Stato):
        self.stato = stato
        self.root = tk.Tk()
        self.root.title("Yutnori Consigliere")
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

        # barra di trascinamento
        barra = tk.Frame(corpo, bg=COL_PANEL)
        barra.pack(fill="x")
        tk.Label(barra, text=natale.titolo("YUTNORI  ·  xTheCrow"), bg=COL_PANEL, fg=COL_MUTO,
                 font=("Segoe UI", 8, "bold")).pack(side="left")
        tk.Label(barra, text="trascina ovunque   S   T   D   Esc",
                 bg=COL_PANEL, fg="#5a4a2a",
                 font=("Segoe UI", 7)).pack(side="right")
        tk.Frame(corpo, bg=COL_RIM, height=1).pack(fill="x", pady=(7, 9))

        self.l_tiro = tk.Label(corpo, text="In attesa…", bg=COL_PANEL, fg=COL_ORO,
                               font=("Segoe UI", 21, "bold"), anchor="w")
        self.l_tiro.pack(fill="x")
        self.l_azione = tk.Label(corpo, text="", bg=COL_PANEL, fg=COL_VERDE,
                                 font=("Segoe UI", 10, "bold"), anchor="w",
                                 wraplength=330, justify="left")
        self.l_azione.pack(fill="x", pady=(1, 0))
        self.l_motivo = tk.Label(corpo, text="", bg=COL_PANEL, fg=COL_MUTO,
                                 font=("Segoe UI", 9), anchor="w",
                                 wraplength=330, justify="left")
        self.l_motivo.pack(fill="x", pady=(2, 9))

        self.tabella = Tabella(corpo)
        self.tabella.c.pack(pady=(0, 6))

        riga = tk.Frame(corpo, bg=COL_PANEL)
        riga.pack(fill="x")
        self.l_punti = self._cella(riga, "punteggio")
        self.l_oro = self._cella(riga, "margine oro")
        self.l_arg = self._cella(riga, "margine arg.")

        tk.Frame(corpo, bg=COL_RIM, height=1).pack(fill="x", pady=(9, 5))
        self.l_stat = tk.Label(corpo, text="", bg=COL_PANEL, fg="#a08a50",
                               font=("Segoe UI", 8), anchor="w",
                               wraplength=330, justify="left")
        self.l_stat.pack(fill="x", pady=(0, 5))
        self.l_stato = tk.Label(corpo, text="", bg=COL_PANEL, fg=COL_MUTO,
                                font=("Consolas", 8), anchor="w",
                                wraplength=330, justify="left")
        self.l_stato.pack(fill="x")

        # si trascina da qualunque punto della finestra, anche sopra testi e tabella
        self._rendi_trascinabile(self.root)

        self.root.bind("<Escape>", lambda e: self._chiudi())
        for k in "sS":
            self.root.bind(f"<KeyPress-{k}>", self._toggle_sovrapposte)
        for k in "dD":
            self.root.bind(f"<KeyPress-{k}>", self._toggle_diagnostica)
        for k in "tT":
            self.root.bind(f"<KeyPress-{k}>", self._toggle_tabella)
        self.root.focus_force()
        self._aggiorna()

    def _cella(self, padre, etichetta):
        f = tk.Frame(padre, bg=COL_PANEL)
        f.pack(side="left", expand=True, fill="x")
        v = tk.Label(f, text="—", bg=COL_PANEL, fg=COL_TXT,
                     font=("Consolas", 15), anchor="w")
        v.pack(fill="x")
        tk.Label(f, text=etichetta, bg=COL_PANEL, fg="#5a4a2a",
                 font=("Segoe UI", 7), anchor="w").pack(fill="x")
        return v

    FILE_POS = os.path.join(DATI, "yutnori_posizione.json")

    def _posizione_salvata(self):
        """Ultima posizione usata, se ancora dentro l'area degli schermi."""
        try:
            with open(self.FILE_POS) as f:
                x, y = json.load(f)
            with mss.mss() as sct:
                m = sct.monitors[0]
            if (m["left"] - 100 <= x <= m["left"] + m["width"] - 100
                    and m["top"] - 10 <= y <= m["top"] + m["height"] - 100):
                return f"+{int(x)}+{int(y)}"
        except Exception:
            pass
        return "+40+40"

    def _rendi_trascinabile(self, widget):
        widget.bind("<Button-1>", self._premi, add="+")
        widget.bind("<B1-Motion>", self._trascina, add="+")
        widget.bind("<ButtonRelease-1>", self._rilascia, add="+")
        for figlio in widget.winfo_children():
            self._rendi_trascinabile(figlio)

    def _premi(self, e):
        self._dx, self._dy = e.x_root - self.root.winfo_x(), e.y_root - self.root.winfo_y()

    def _trascina(self, e):
        # le coordinate possono essere negative (schermo a sinistra del principale)
        self.root.geometry("+%d+%d" % (e.x_root - self._dx, e.y_root - self._dy))

    def _rilascia(self, _e):
        try:
            with open(self.FILE_POS, "w") as f:
                json.dump([self.root.winfo_x(), self.root.winfo_y()], f)
        except Exception:
            pass

    def _toggle_sovrapposte(self, _e=None):
        with self.stato.lock:
            self.stato.sovrapposte = not self.stato.sovrapposte

    def _toggle_diagnostica(self, _e=None):
        with self.stato.lock:
            self.stato.diagnostica = not self.stato.diagnostica

    def _toggle_tabella(self, _e=None):
        with self.stato.lock:
            self.stato.tabella = not self.stato.tabella
            visibile = self.stato.tabella
        if visibile:
            self.tabella.c.pack(pady=(0, 6), after=self.l_motivo)
        else:
            self.tabella.c.pack_forget()

    def _chiudi(self):
        self.stato.attivo = False
        self.root.destroy()

    @staticmethod
    def _passi_testo(p):
        return "indietro di 1" if p < 0 else f"{p} pass" + ("o" if p == 1 else "i")

    # ------------------------------------------------------------------
    def _aggiorna(self):
        with self.stato.lock:
            dati = self.stato.dati
            errore = self.stato.errore
            sovrapposte = self.stato.sovrapposte
            diagnostica = self.stato.diagnostica
            tabella_on = self.stato.tabella
            stat = self.stato.stat
            fresco = time.time() - self.stato.ultimo_ok < 3.0

        if dati is None or not fresco:
            self.l_tiro.config(text="In attesa…", fg=COL_MUTO)
            self.l_azione.config(text="")
            self.l_motivo.config(text=errore or "Apri la finestra Yutnori nel gioco.")
            self.l_stato.config(text="")
            for l in (self.l_punti, self.l_oro, self.l_arg):
                l.config(text="—")
            if tabella_on:
                self.tabella.disegna({"mie": [None, None], "ia": [],
                                      "stato": "in attesa del gioco"})
        else:
            tav = dati["tav"]
            mie = pezzi(tav, sovrapposte)
            ia = list(tav["ia"])
            ia_unite = set(tav["ia_unite"])
            lancio = dati.get("lancio")
            fase = dati.get("fase")
            ia_arr = dati.get("ia_arrivate", 0)
            vista = {"mie": mie, "ia": ia, "ia_unite": ia_unite, "mossa": None,
                     "ia_arrivate": ia_arr}

            # ---- l'IA ha 2 pedine a casa: bronzo garantito ----
            if ia_arr >= 2:
                self.l_tiro.config(text="Persa: BRONZO", fg=COL_ROSSO)
                self.l_azione.config(text="l'IA ha portato a casa 2 pedine",
                                     fg=COL_ROSSO)
                self.l_motivo.config(text="Con 2 goal dell'IA il premio e' sempre "
                                          "bronzo, qualunque sia il punteggio.")
                vista["stato"] = "partita persa"

            # ---- partita finita ----
            elif fase == "fine":
                p = dati["punteggio"] or 0
                esito = "ORO" if p >= 220 else "ARGENTO" if p >= 150 else "BRONZO"
                self.l_tiro.config(text=f"Finita: {esito}", fg=COL_ORO)
                self.l_azione.config(text="ritira la ricompensa", fg=COL_VERDE)
                self.l_motivo.config(text="")
                vista["stato"] = "partita finita"

            # ---- tocca al computer / mangiata appena fatta ----
            elif fase in ("computer", "mangiata_tua"):
                self.l_tiro.config(text="Tocca al computer", fg=COL_MUTO)
                self.l_azione.config(
                    text="hai mangiato! +10 punti" if fase == "mangiata_tua"
                    else "aspetta il tuo turno", fg=COL_MUTO)
                self.l_motivo.config(text="")
                vista["stato"] = "turno del computer"

            # ---- MODALITA' 1: il lancio e' gia' uscito, scegli la pedina ----
            elif lancio and lancio.get("mio"):
                passi = lancio["passi"]
                base = dati.get("base") or tav
                mie_base = pezzi(base, sovrapposte)
                ia_base = list(base["ia"])
                unite_base = set(base["ia_unite"])
                opzioni = E.scegli_pedina(mie_base, ia_base, passi, unite_base, ia_arr)
                etichetta = lancio["tiro"] or f"{abs(passi)} passi"
                self.l_tiro.config(
                    text=f"{etichetta}  ({self._passi_testo(passi)})", fg=COL_VERDE)
                # la tabella mostra SEMPRE le pedine com'e' adesso; la mossa
                # consigliata (calcolata sulla foto di prima) e' sovrapposta
                vista.update(passi=passi, sigla=SIGLE.get(lancio["tiro"], ""),
                             stile="pendente")

                if not opzioni:
                    self.l_azione.config(text="nessuna mossa possibile", fg=COL_MUTO)
                    self.l_motivo.config(text="")
                    vista["stato"] = "nessuna mossa"
                else:
                    o = opzioni[0]
                    vista["mossa"] = o
                    if o["insieme"]:
                        testo = f"MUOVI la coppia:  {o['nome_da']}  →  {o['nome_a']}"
                    elif o["da"] is None:
                        testo = f"FAI ENTRARE una pedina  →  {o['nome_a']}"
                    else:
                        testo = f"MUOVI la pedina su {o['nome_da']}  →  {o['nome_a']}"

                    # controllo: l'hai eseguita come consigliato?
                    atteso, _, _ = E.muovi(mie_base, ia_base, unite_base, o)
                    ora = cella_a_posizioni(mie)
                    prima = cella_a_posizioni(mie_base)
                    if ora != prima:
                        if ora == cella_a_posizioni(atteso):
                            testo = "✓ eseguita come consigliato"
                            vista["stato"] = "mossa eseguita"
                            vista["stile"] = "eseguita"
                        else:
                            testo = "hai mosso diversamente dal consiglio"
                            vista["stato"] = "mossa diversa (in grigio il consiglio)"
                            vista["stile"] = "diversa"
                    self.l_azione.config(text=testo, fg=COL_VERDE)

                    riga = E.motivazione_pedina(o).capitalize() + "."
                    if len(opzioni) > 1:
                        alt = opzioni[1]
                        riga += (f"  Alternativa: {alt['nome_da']} → "
                                 f"{alt['nome_a']} (meno conveniente di "
                                 f"{o['valore'] - alt['valore']} punti).")
                    self.l_motivo.config(text=riga)

            # ---- MODALITA' 2: devi ancora lanciare, scegli la probabilita' ----
            else:
                if fase == "inizio":
                    consigliato = "Mo"
                    self.l_tiro.config(text="Mo  (5 passi)", fg=COL_ORO)
                    self.l_motivo.config(
                        text="Il lancio piu' alto decide chi inizia: imposta Mo.")
                    vista["stato"] = "inizio partita"
                else:
                    righe = E.valuta_tiri(mie, ia, ia_unite, ia_arr)
                    best = righe[0]
                    consigliato = best["tiro"]
                    p = best["passi"]
                    prefisso = "Lancio extra gratuito.  " if fase == "rilancio" else ""
                    self.l_tiro.config(
                        text=f"{best['tiro']}  ({self._passi_testo(p)})", fg=COL_ORO)
                    self.l_motivo.config(
                        text=prefisso + E.motivazione(best).capitalize()
                        + f".  (se lo scegli esce ~{best['prob_scelto']:.0%})")
                    vista.update(mossa=best["opzione"], passi=p,
                                 sigla=SIGLE.get(best["tiro"], ""))
                    altre = {}
                    if ia_arr == 1:
                        self.l_motivo.config(
                            text=self.l_motivo.cget("text")
                            + "  ⚠️ L'IA ha già 1 pedina a casa: un altro suo goal = bronzo.")
                    for r in righe[1:]:
                        o = r["opzione"]
                        if o is not None and o["a"] != (best["opzione"] or {}).get("a"):
                            altre.setdefault(o["a"], []).append(SIGLE[r["tiro"]])
                    vista["altre"] = altre
                    vista["stato"] = ("lancio extra" if fase == "rilancio"
                                      else "mossa consigliata")

                attuale = dati["probabilita"]
                if attuale is None:
                    self.l_azione.config(text="imposta nel menù Probabilità",
                                         fg=COL_MUTO)
                elif attuale == consigliato:
                    self.l_azione.config(text="già selezionato, lancia pure",
                                         fg=COL_VERDE)
                else:
                    self.l_azione.config(
                        text=f"cambia nel menù:  {attuale}  →  {consigliato}",
                        fg=COL_ORO)

            if tabella_on:
                self.tabella.disegna(vista)

            punteggio = dati["punteggio"]
            mosse = dati["mosse"]
            lanci = (20 - mosse) if isinstance(mosse, int) else None

            self.l_punti.config(
                text=str(punteggio) if punteggio is not None else "—",
                fg=(COL_ORO if (punteggio or 0) >= 220
                    else COL_TXT if (punteggio or 0) >= 150 else "#8a6a3a"))

            arrivate = mie.count(E.FIN)
            if lanci is not None:
                # Il netto degli eventi si ricava dal punteggio stesso:
                #   punteggio = 250 - 10*lanci + 10*netto
                if punteggio is not None:
                    netto = (punteggio - 250 + 10 * lanci) // 10
                else:
                    netto = arrivate
                restano = max(0, 2 - arrivate)
                b_oro = netto + restano + 3 - lanci
                b_arg = netto + restano + 10 - lanci
                if ia_arr >= 2:
                    b_oro = b_arg = -1
                self.l_oro.config(text=str(b_oro) if b_oro >= 0 else "✗",
                                  fg=COL_ORO if b_oro >= 0 else COL_ROSSO)
                self.l_arg.config(text=str(b_arg) if b_arg >= 0 else "✗",
                                  fg=COL_TXT if b_arg >= 0 else COL_ROSSO)
            else:
                self.l_oro.config(text="—")
                self.l_arg.config(text="—")

            def nomi(celle, unite):
                return ", ".join(E.nome_casella(c) + (" (x2)" if c in unite else "")
                                 for c in celle) or "nessuna"

            msg = (dati.get("messaggio") or "").strip()
            if len(msg) > 58:
                msg = msg[:58] + "…"
            testo = (f"tue: {nomi(tav['mie'], tav['mie_unite'])}"
                     f"  | riserva {tav['riserva_mie']}  casa {arrivate}\n"
                     f"IA : {nomi(tav['ia'], tav['ia_unite'])}"
                     f"  | a casa {ia_arr}\n"
                     f"menù Probabilità: {dati['probabilita'] or '?'}"
                     f"{'   [sovrapposte]' if sovrapposte else ''}\n"
                     f"gioco: {msg or '—'}")
            if diagnostica:
                attive = {k: v for k, v in dati["dettagli"].items()
                          if max(v["mia"], v["ia"]) > 0.35}
                testo += "\ncorr: " + " ".join(
                    f"{k}:{max(v['mia'], v['ia']):.2f}" for k, v in sorted(attive.items()))
            self.l_stato.config(text=testo)

        if stat:
            r, pt = stat["stima"], stat["partite"]
            riga = (f"Stime sui tuoi lanci: boost menù +{r['boost'] * 100:.0f}pp "
                    f"({r['n_lanci']} lanci registrati)")
            if pt.get("n"):
                n = pt["n"]
                riga += (f"\nPartite {n}: oro {100 * pt['oro'] / n:.0f}%  "
                         f"argento {100 * pt['argento'] / n:.0f}%  "
                         f"bronzo {100 * pt['bronzo'] / n:.0f}%  "
                         f"(punti medi {pt['medio']:.0f})")
            self.l_stat.config(text=riga)

        self.root.after(int(1000 / FPS), self._aggiorna)

    def avvia(self):
        self.root.mainloop()


def main():
    stato = Stato()
    log("=" * 60)
    log("Yutnori Consigliere — sessione di debug")
    log(f"cartella log: {CARTELLA_LOG}")
    log("=" * 60)
    t = threading.Thread(target=ciclo_cattura, args=(stato,), daemon=True)
    t.start()
    try:
        Finestra(stato).avvia()
    finally:
        stato.attivo = False
        log("CHIUSURA")
        print(f"\nLog salvato in: {FILE_LOG}")
        print("Mandami la cartella 'log' per la diagnosi.")


if __name__ == "__main__":
    main()
