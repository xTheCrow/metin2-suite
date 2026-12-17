"""
Metin2 Suite — Okey · Yutnori · Pesca · Alerts · Timer dungeon.  Creato da xTheCrow.

Una sola finestra con quattro schede (Pesca e' nascosta per ora):
  Timer    un timer per ogni personaggio e per ogni colonna (Nemere, Razador, Meley e tutte
           quelle che aggiungi tu con il nome che vuoi). Chiudendo la finestra il programma
           resta attivo vicino all'orologio e continua a contare.
  Okey     overlay che legge lo schermo e consiglia la mossa (priorita' argento/oro/dinamico)
  Yutnori  overlay che legge lo schermo e consiglia il tiro
  Pesca    overlay che legge lo schermo e consiglia pesca/Deluxe e dove piazzare il pezzo
  Alerts   il sito metin2alerts.com in una finestra dedicata (wiki bauli, mostri, NPC, mappe)

Gli helper si avviano dalla loro scheda e girano in un processo a parte: non inviano mai
input al client, leggono solo lo schermo (Alerts e Timer non leggono niente).
Per chiudere davvero tutto: icona vicino all'orologio -> Esci.
"""
import json
import os
import queue
import socket
import subprocess
import sys
import threading
import time
import tkinter as tk
import tkinter.font as tkfont
import aggiorna as AGG
from tkinter import messagebox, simpledialog, ttk

try:
    import pystray
    from PIL import Image, ImageDraw
except Exception:                       # senza icona nel tray si riduce a icona
    pystray = None

try:
    import winsound
except ImportError:
    winsound = None

try:
    import winreg
except ImportError:
    winreg = None

if sys.platform == "win32":             # testo nitido sugli schermi con scala > 100%
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass

VERSIONE = "1.6.0"
NOME_APP = "Metin2Suite"
QUI = os.path.dirname(os.path.abspath(__file__))
COLONNE_BASE = [{"id": "nemere", "nome": "Nemere"}, {"id": "razador", "nome": "Razador"},
                {"id": "meley", "nome": "Meley"}]
PORTA = 47653                            # una sola istanza alla volta

# --- temi -------------------------------------------------------------------
# chiavi: BG sfondo · SURF carta · SURF2 carta in evidenza/hover · LINE bordi
#         ACC accento (arancio) · ACC_HOVER · ACC_TXT testo sull'accento
#         TXT testo · MUTED secondario · DIM terziario · BADGE_BG fondo etichette
#         OK/OK_BG/OK_HOVER/OK_TXT "pronto" · WARN/WARN_BG "in scadenza" · RED azioni distruttive
TEMI = {
    "Perla & Arancio": dict(
        BG="#f4efe9", SURF="#fcfaf7", SURF2="#f6efe6", LINE="#e3d8ca",
        ACC="#f07a1a", ACC_HOVER="#d96a0f", ACC_TXT="#ffffff",
        TXT="#3a2b22", MUTED="#8a7765", DIM="#b3a493", BADGE_BG="#ffffff",
        OK="#2f9e6e", OK_BG="#e4f3ea", OK_HOVER="#25885c", OK_TXT="#ffffff",
        WARN="#e0452b", WARN_BG="#fde9e3", RED="#d93a2b", BANNER_TXT="#8a3b0a"),
    "Perla fredda & Mandarino": dict(
        BG="#eceff3", SURF="#fafbfc", SURF2="#f1f3f7", LINE="#d6dce5",
        ACC="#ff7a1a", ACC_HOVER="#e8680c", ACC_TXT="#ffffff",
        TXT="#262f3f", MUTED="#74809a", DIM="#a9b2c4", BADGE_BG="#ffffff",
        OK="#1f9d8a", OK_BG="#e0f4f0", OK_HOVER="#198675", OK_TXT="#ffffff",
        WARN="#e5484d", WARN_BG="#fdeaea", RED="#d63a3f", BANNER_TXT="#8a3b0a"),
    "Perla & Pesca": dict(
        BG="#f7f1ec", SURF="#fffdfb", SURF2="#fbf0e8", LINE="#ead9cc",
        ACC="#ff8d5c", ACC_HOVER="#f27a45", ACC_TXT="#ffffff",
        TXT="#4a3733", MUTED="#9a8078", DIM="#c4ada4", BADGE_BG="#ffffff",
        OK="#5aa17f", OK_BG="#e8f3ec", OK_HOVER="#488b6a", OK_TXT="#ffffff",
        WARN="#d9534f", WARN_BG="#fbe9e6", RED="#d9534f", BANNER_TXT="#92421a"),
}
TEMA_DEFAULT = "Perla & Arancio"


def applica_tema(nome):
    """Imposta i colori globali (BG, SURF, ACC, ...) dal tema scelto."""
    if nome not in TEMI:
        nome = TEMA_DEFAULT
    globals().update(TEMI[nome])
    return nome


applica_tema(TEMA_DEFAULT)

def cartella_dati():
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    p = os.path.join(base, NOME_APP)
    os.makedirs(p, exist_ok=True)
    return p


FILE_DATI = os.path.join(cartella_dati(), "dati.json")
# dati del vecchio "Dungeon Timer" (programma separato): li riprendo se questa e' la prima volta
FILE_DATI_VECCHIO = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"),
                                 "Metin2DungeonTimer", "dati.json")


def fmt(s):
    s = max(0, int(s + 0.999))
    h, m, x = s // 3600, s % 3600 // 60, s % 60
    return (f"{h}:{m:02d}" if h else f"{m}") + f":{x:02d}"


def fmt_dur(s):
    h, m = s // 3600, s % 3600 // 60
    return (f"{h}h " if h else "") + (f"{m}m" if m else ("" if h else "—"))


def parse_tempo(t):
    """'25' -> 25 minuti, '25:30' -> mm:ss, '1:30:00' -> hh:mm:ss. None se non valido."""
    try:
        p = [int(x) for x in t.strip().split(":")]
    except ValueError:
        return None
    if len(p) == 1:
        return p[0] * 60
    if len(p) == 2:
        return p[0] * 60 + p[1]
    if len(p) == 3:
        return p[0] * 3600 + p[1] * 60 + p[2]
    return None


# ---------------------------------------------------------------------------
class Dati:
    def __init__(self):
        self.chars = [{"id": 1, "nome": "PG 1"}]
        self.cols = [dict(c) for c in COLONNE_BASE]      # colonne timer (nome modificabile)
        self.ncol = 1                                    # contatore per gli id delle colonne nuove
        self.dur = {c["id"]: 0 for c in self.cols}
        self.okey_target = "argento"
        self.okey_soglia = 20                            # % per la modalita' dinamica
        self.repo = ""                                   # "utente/repo" GitHub da cui aggiornare
        self.ventaglio_angolo = "alto-sx"                # da quale angolo parte il ventaglio
        self.ventaglio_margine = [0, 0]                  # distanza dal bordo dello schermo (x, y)
        self.ventaglio_passo = [45, 50]                  # spostamento tra un client e il successivo
        self.client_exe = ""                             # nome del processo dei client Metin2
        self.client_layout, self.client_ordine, self.client_scarto = "Griglia", "Apertura", 44
        self.end = {}                    # "id|dungeon" -> timestamp di scadenza
        self.suono = True
        self.pre = 0                     # minuti di preavviso
        self.nid = 2
        self.tema = TEMA_DEFAULT
        self.carica()

    def carica(self):
        try:
            percorso = FILE_DATI if os.path.exists(FILE_DATI) else FILE_DATI_VECCHIO
            with open(percorso, encoding="utf-8") as f:
                d = json.load(f)
            self.chars = d.get("chars", self.chars)
            self.cols = d.get("cols", self.cols)
            self.ncol = int(d.get("ncol", 1))
            self.okey_target = d.get("okey_target", self.okey_target)
            try:
                self.okey_soglia = max(1, min(99, int(d.get("okey_soglia", 20))))
            except (TypeError, ValueError):
                self.okey_soglia = 20
            self.repo = d.get("repo", self.repo)
            if d.get("ventaglio_angolo") in ("alto-sx", "alto-dx", "basso-sx", "basso-dx"):
                self.ventaglio_angolo = d["ventaglio_angolo"]
            for chiave_v in ("ventaglio_margine", "ventaglio_passo"):
                try:
                    v = [max(0, min(2000, int(x))) for x in d.get(chiave_v, getattr(self, chiave_v))]
                    if len(v) == 2:
                        setattr(self, chiave_v, v)
                except (TypeError, ValueError):
                    pass
            self.client_exe = str(d.get("client_exe", self.client_exe))
            self.client_layout = d.get("client_layout", self.client_layout)
            self.client_ordine = d.get("client_ordine", self.client_ordine)
            try:
                self.client_scarto = max(0, min(200, int(d.get("client_scarto", 44))))
                if self.client_scarto == 32:               # vecchio valore predefinito: le barre del titolo si toccavano
                    self.client_scarto = 44
            except (TypeError, ValueError):
                self.client_scarto = 44
            self.dur.update(d.get("dur", {}))
            self.end = {k: float(v) for k, v in d.get("end", {}).items()}
            self.suono = bool(d.get("suono", True))
            self.pre = int(d.get("pre", 0))
            self.nid = int(d.get("nid", len(self.chars) + 1))
            self.tema = d.get("tema", TEMA_DEFAULT)
        except Exception:
            pass
        for c in self.cols:
            self.dur.setdefault(c["id"], 0)

    def salva(self):
        try:
            tmp = FILE_DATI + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"chars": self.chars, "dur": self.dur, "end": self.end,
                           "suono": self.suono, "pre": self.pre, "nid": self.nid,
                           "tema": self.tema, "cols": self.cols, "ncol": self.ncol,
                           "okey_target": self.okey_target, "okey_soglia": self.okey_soglia, "repo": self.repo,
                           "ventaglio_angolo": self.ventaglio_angolo, "ventaglio_margine": self.ventaglio_margine,
                           "ventaglio_passo": self.ventaglio_passo, "client_exe": self.client_exe, "client_layout": self.client_layout,
                           "client_ordine": self.client_ordine, "client_scarto": self.client_scarto}, f)
            os.replace(tmp, FILE_DATI)
        except Exception:
            pass


def chiave(cid, d):
    return f"{cid}|{d}"


# ---------------------------------------------------------------------------
def autoavvio_attivo():
    if winreg is None:
        return False
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Run") as k:
            winreg.QueryValueEx(k, NOME_APP)
            return True
    except OSError:
        return False


def imposta_autoavvio(on):
    if winreg is None:
        return False
    exe = sys.executable
    pw = os.path.join(os.path.dirname(exe), "pythonw.exe")
    if os.path.exists(pw):
        exe = pw
    if getattr(sys, "frozen", False):
        comando = f'"{sys.executable}" --nascosto'
    else:
        comando = f'"{exe}" "{os.path.join(QUI, "suite.py")}" --nascosto'
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Run", 0,
                            winreg.KEY_SET_VALUE) as k:
            if on:
                winreg.SetValueEx(k, NOME_APP, 0, winreg.REG_SZ, comando)
            else:
                try:
                    winreg.DeleteValue(k, NOME_APP)
                except OSError:
                    pass
        return True
    except OSError:
        return False


# ---------------------------------------------------------------------------
def arrotondato(c, x0, y0, x1, y1, r, **kw):
    """Rettangolo con angoli arrotondati su un Canvas."""
    r = min(r, (x1 - x0) / 2, (y1 - y0) / 2)
    p = [x0 + r, y0, x1 - r, y0, x1, y0, x1, y0 + r, x1, y1 - r, x1, y1, x1 - r, y1,
         x0 + r, y1, x0, y1, x0, y1 - r, x0, y0 + r, x0, y0]
    return c.create_polygon(p, smooth=True, **kw)


class Stepper(tk.Frame):
    """Campo numerico con - e + (al posto del Spinbox di sistema): stesso stile del resto."""

    def __init__(self, parent, app, valore, massimo, command=None, larghezza=2):
        k = app.k
        super().__init__(parent, bg=LINE, highlightthickness=0, bd=0)
        self.massimo, self.command = massimo, command
        corpo = tk.Frame(self, bg=SURF)
        corpo.pack(padx=1, pady=1)
        self._v = tk.StringVar(value=str(valore))
        self.m = self._tasto(corpo, "−", -1, app)
        self.e = tk.Entry(corpo, textvariable=self._v, width=larghezza, justify="center",
                          bg=SURF, fg=TXT, insertbackground=ACC, relief="flat", bd=0,
                          font=app.f_btn, highlightthickness=0, selectbackground=ACC,
                          selectforeground=ACC_TXT)
        self.p = self._tasto(corpo, "+", 1, app)
        self.m.pack(side="left", fill="y")
        self.e.pack(side="left", ipady=int(4 * k))
        self.p.pack(side="left", fill="y")
        self.e.bind("<FocusIn>", lambda _e: self.config(bg=ACC))
        self.e.bind("<FocusOut>", lambda _e: (self.config(bg=LINE), self._conferma()))
        self.e.bind("<Return>", lambda _e: self._conferma())
        for w in (self.e, self.m, self.p):
            w.bind("<MouseWheel>", lambda ev: self._passo(1 if ev.delta > 0 else -1))
            w.bind("<Button-4>", lambda ev: self._passo(1))
            w.bind("<Button-5>", lambda ev: self._passo(-1))

    def _tasto(self, parent, testo, d, app):
        b = tk.Label(parent, text=testo, bg=SURF, fg=MUTED, font=app.f_ui_b, cursor="hand2",
                     width=2, bd=0)
        b.bind("<Button-1>", lambda _e: self._passo(d))
        b.bind("<Enter>", lambda _e: b.config(fg=ACC_TXT, bg=ACC))
        b.bind("<Leave>", lambda _e: b.config(fg=MUTED, bg=SURF))
        return b

    def _valore(self):
        try:
            return max(0, min(self.massimo, int(self._v.get())))
        except ValueError:
            return 0

    def _passo(self, d):
        v = self._valore() + d
        self._v.set(str(max(0, min(self.massimo, v))))
        self._notifica()

    def _conferma(self):
        self._v.set(str(self._valore()))
        self._notifica()

    def _notifica(self):
        if self.command:
            self.command()

    def get(self):
        return str(self._valore())


class Tile(tk.Canvas):
    """Una carta: un dungeon di un personaggio."""

    def __init__(self, parent, app, k, did, nome_d):
        self.app = app
        self.k = app.k
        super().__init__(parent, width=int(190 * self.k), height=int(130 * self.k), bg=BG,
                         highlightthickness=0, bd=0)
        self.chiave, self.did, self.nome_d = k, did, nome_d
        self.st = {"modo": "nodur", "testo": "", "sub": "", "btn": "", "frac": 0.0}
        self._btn_box = self._tempo_box = None
        self._hover = False
        self.bind("<Configure>", lambda e: self.disegna())
        self.bind("<Button-1>", self._click)
        self.bind("<Motion>", self._muovi)
        self.bind("<Leave>", lambda e: self._set_hover(False))

    def aggiorna(self, st):
        if st != self.st:
            self.st = st
            self.disegna()

    def _dentro(self, box, e):
        return box and box[0] <= e.x <= box[2] and box[1] <= e.y <= box[3]

    def _set_hover(self, v):
        if v != self._hover:
            self._hover = v
            self.disegna()

    def _muovi(self, e):
        su_btn = self._dentro(self._btn_box, e)
        su_t = self._dentro(self._tempo_box, e) and self.st["modo"] in ("run", "soon")
        self.config(cursor="hand2" if (su_btn or su_t) else "")
        self._set_hover(bool(su_btn))

    def _click(self, e):
        if self._dentro(self._btn_box, e):
            self.app.azione(self.chiave, self.st["modo"])
        elif self._dentro(self._tempo_box, e) and self.st["modo"] in ("run", "soon"):
            self.app.correggi(self.chiave)

    def disegna(self):
        c, k, st = self, self.k, self.st
        c.delete("all")
        w, h = max(self.winfo_width(), 50), max(self.winfo_height(), 50)
        modo = st["modo"]
        tema = {"ready": (OK_BG, OK), "soon": (WARN_BG, WARN),
                "run": (SURF, ACC), "nodur": (SURF, LINE)}[modo]
        fondo, acc = tema
        arrotondato(c, 1, 1, w - 1, h - 1, 16 * k, fill=fondo,
                    outline=acc if modo in ("ready", "soon") else LINE, width=max(1, int(1.5 * k)))
        # nome del dungeon
        c.create_text(16 * k, 18 * k, text=self.nome_d.upper(), anchor="w", fill=MUTED,
                      font=self.app.f_cap)
        # badge di stato
        badge = {"ready": ("PRONTO", OK), "soon": ("TRA POCO", WARN),
                 "run": ("IN CORSO", ACC), "nodur": ("", DIM)}[modo]
        if badge[0]:
            tw = self.app.f_badge.measure(badge[0])
            x1, x0 = w - 14 * k, w - 14 * k - tw - 18 * k
            arrotondato(c, x0, 8 * k, x1, 28 * k, 10 * k, fill=BG, outline=badge[1])
            c.create_text((x0 + x1) / 2, 18 * k, text=badge[0], fill=badge[1], font=self.app.f_badge)
        # tempo
        col = {"ready": OK, "soon": WARN, "run": TXT, "nodur": DIM}[modo]
        if modo == "nodur":
            c.create_text(w / 2, 62 * k, text="imposta la durata", fill=DIM, font=self.app.f_sub)
            self._tempo_box = None
        else:
            tid = c.create_text(w / 2, 49 * k, text=st["testo"], fill=col, font=self.app.f_time)
            self._tempo_box = c.bbox(tid)
        if st["sub"]:
            c.create_text(w / 2, 74 * k, text=st["sub"], fill=MUTED, font=self.app.f_sub)
        # barra di avanzamento
        if modo in ("run", "soon"):
            x0, x1, y = 16 * k, w - 16 * k, h - 39 * k
            c.create_line(x0, y, x1, y, fill=LINE, width=int(4 * k), capstyle="round")
            fx = x0 + (x1 - x0) * max(0.0, min(1.0, st["frac"]))
            if fx > x0 + 1:
                c.create_line(x0, y, fx, y, fill=acc, width=int(4 * k), capstyle="round")
        # pulsante
        self._btn_box = None
        if st["btn"] and modo != "nodur":
            bw = max(self.app.f_btn.measure(st["btn"]) + 34 * k, 96 * k)
            x0, x1 = (w - bw) / 2, (w + bw) / 2
            y0, y1 = h - 30 * k, h - 9 * k
            self._btn_box = (x0, y0, x1, y1)
            if modo == "ready":
                fill, out, tc = (OK_HOVER if self._hover else OK), OK, OK_TXT
            else:
                fill, out, tc = (SURF if not self._hover else SURF2), LINE, MUTED if modo == "run" else WARN
                if self._hover:
                    out = RED if st["btn"] == "Annulla" else ACC
            arrotondato(c, x0, y0, x1, y1, 11 * k, fill=fill, outline=out)
            c.create_text(w / 2, (y0 + y1) / 2, text=st["btn"], fill=tc, font=self.app.f_btn)


class App:
    def __init__(self, nascosto=False):
        self.d = Dati()
        self.d.tema = applica_tema(self.d.tema)
        self.root = tk.Tk()
        self.root.title("Metin2 Suite")
        self.root.configure(bg=BG)
        self.k = max(1.0, self.root.winfo_fpixels("1i") / 96.0)
        self.root.minsize(int(760 * self.k), int(520 * self.k))
        self.root.protocol("WM_DELETE_WINDOW", self.chiudi_finestra)
        self._font()
        self.avvisati = set()
        self.icona = None
        self.tiles = {}
        self.uscita = False
        self.popups = []
        self.proc = {}                   # helper in esecuzione: nome -> subprocess.Popen
        self.coda = queue.Queue()        # risultati dei thread (aggiornamenti) verso l'interfaccia
        self.nuova_versione = None       # info di version.json se c'e' un aggiornamento
        self.pagina = "Timer"

        self._shell()
        self._costruisci()
        self.ricostruisci()
        self.root.update_idletasks()
        altezza = self.root.winfo_reqheight() - self.cv.winfo_reqheight() + self.zona.winfo_reqheight() + 4
        altezza = min(max(altezza, int(720 * self.k)), int(self.root.winfo_screenheight() * 0.9))
        self.root.geometry(f"{int(1020 * self.k)}x{max(altezza, int(720 * self.k))}")
        self._tray()
        self._ascolta_istanze()
        self._scaduti_a_programma_chiuso()
        if nascosto and self.icona:
            self.root.withdraw()
        self.root.after(300, self.tick)
        self.root.after(200, self._pompa)
        if self.d.repo and not getattr(sys, "frozen", False):
            self.root.after(6000, lambda: self.controlla_aggiornamenti(silenzioso=True))

    # -- font ----------------------------------------------------------------
    def _font(self):
        fam = set(tkfont.families(self.root))
        pick = lambda *c: next((x for x in c if x in fam), "TkDefaultFont")
        ui = pick("Segoe UI Variable Text", "Segoe UI", "Fira Sans", "Noto Sans", "DejaVu Sans")
        num = pick("Bahnschrift SemiBold", "Bahnschrift", "Segoe UI Semibold", "Fira Sans SemiBold", ui)
        F = lambda f, s, w="normal": tkfont.Font(root=self.root, family=f, size=s, weight=w)
        self.f_ui, self.f_ui_b = F(ui, 10), F(ui, 10, "bold")
        self.f_small = F(ui, 9)
        self.f_title = F(num, 21, "bold")
        self.f_name = F(ui, 12, "bold")
        self.f_cap = F(ui, 8, "bold")
        self.f_badge = F(ui, 8, "bold")
        self.f_time = F(num, 23, "bold")
        self.f_sub = F(ui, 9)
        self.f_btn = F(ui, 9, "bold")
        self.f_next = F(num, 15, "bold")
        self.ui_family = ui

    # -- interfaccia ---------------------------------------------------------
    def _check(self, parent, testo, var, cmd):
        return tk.Checkbutton(parent, text=testo, variable=var, command=cmd, bg=BG, fg=MUTED,
                              activebackground=BG, activeforeground=TXT, selectcolor=SURF,
                              font=self.f_small, bd=0, highlightthickness=0, cursor="hand2")

    def _chip(self, parent, testo, cmd, primario=False):
        b = tk.Label(parent, text=testo, bg=ACC if primario else SURF,
                     fg=ACC_TXT if primario else TXT, font=self.f_btn, cursor="hand2",
                     padx=int(14 * self.k), pady=int(6 * self.k), bd=0)
        b.bind("<Button-1>", lambda _e: cmd())
        hov = (ACC_HOVER, ACC) if primario else (SURF2, SURF)
        b.bind("<Enter>", lambda _e: b.config(bg=hov[0]))
        b.bind("<Leave>", lambda _e: b.config(bg=hov[1]))
        return b

    # -- guscio con le schede ---------------------------------------------------
    PAGINE = ("Timer", "Okey", "Yutnori", "Alerts", "Client", "Ventaglio")        # "Pesca" nascosta (lettura OCR da rifare)

    def _shell(self):
        k = self.k
        self.barra = tk.Frame(self.root, bg=BG)
        self.barra.pack(fill="x", padx=int(22 * k), pady=(int(14 * k), 0))
        self.tab_lbl = {}
        for nome in self.PAGINE:
            l = tk.Label(self.barra, text=nome, bg=BG, fg=MUTED, font=self.f_ui_b, cursor="hand2",
                         padx=int(16 * k), pady=int(7 * k))
            l.pack(side="left", padx=(0, int(4 * k)))
            l.bind("<Button-1>", lambda _e, n=nome: self.vai(n))
            self.tab_lbl[nome] = l
        self.btn_upd = self._chip(self.barra, "⟳  Update", lambda: self.aggiorna_click())
        self.btn_upd.pack(side="right")
        self.l_ver = tk.Label(self.barra, text=f"v{VERSIONE}", bg=BG, fg=DIM, font=self.f_small,
                              cursor="hand2", padx=int(10 * k))
        self.l_ver.pack(side="right")
        self.l_ver.bind("<Button-1>", self._menu_versione)
        self._aggiorna_chip()
        tk.Frame(self.root, bg=LINE, height=1).pack(fill="x", padx=int(22 * k))
        self.corpo = tk.Frame(self.root, bg=BG)
        self.corpo.pack(fill="both", expand=True)
        self.pag = {n: tk.Frame(self.corpo, bg=BG) for n in self.PAGINE}
        for n in ("Okey", "Yutnori", "Alerts"):
            self._pagina_helper(n)
        self._pagina_client()
        self._pagina_ventaglio()
        self.vai(self.pagina)

    def _pagina_client(self):
        import clienti_ui
        col = {n: globals()[n] for n in ("BG", "SURF", "SURF2", "LINE", "ACC", "ACC_TXT", "TXT", "MUTED", "DIM", "OK", "WARN")}
        try:
            self.scheda_client = clienti_ui.SchedaClient(self.pag["Client"], self, col, getattr(self, "backend_clienti", None))
        except Exception as ex:                      # la scheda non deve mai impedire l'avvio della suite
            tk.Label(self.pag["Client"], text=f"Scheda Client non disponibile: {ex}", bg=BG, fg=MUTED,
                     font=self.f_ui).pack(padx=22, pady=22)

    def _pagina_ventaglio(self):
        import ventaglio_ui
        col = {n: globals()[n] for n in ("BG", "SURF", "SURF2", "LINE", "ACC", "ACC_TXT", "TXT", "MUTED", "DIM", "OK", "WARN")}
        try:
            self.scheda_ventaglio = ventaglio_ui.SchedaVentaglio(self.pag["Ventaglio"], self, col,
                                                                 getattr(self, "backend_clienti", None))
        except Exception as ex:
            tk.Label(self.pag["Ventaglio"], text=f"Scheda Ventaglio non disponibile: {ex}", bg=BG, fg=MUTED,
                     font=self.f_ui).pack(padx=22, pady=22)

    def vai(self, nome):
        if getattr(self, "pagina", None) == "Ventaglio" and nome != "Ventaglio" and hasattr(self, "scheda_ventaglio"):
            self.scheda_ventaglio._cornice(None)             # niente cornice sullo schermo fuori dalla scheda
        self.pagina = nome
        if nome == "Ventaglio" and hasattr(self, "scheda_ventaglio") and getattr(self.scheda_ventaglio, "backend", None):
            self.scheda_ventaglio.aggiorna()
        for n, f in self.pag.items():
            f.pack_forget()
        self.pag[nome].pack(fill="both", expand=True)
        self._colora_schede()

    def _colora_schede(self):
        for n, l in self.tab_lbl.items():
            attivo = n == self.pagina
            on = n in self.proc and self.proc[n].poll() is None
            l.config(text=n + ("  ●" if on else ""), bg=ACC if attivo else BG,
                     fg=ACC_TXT if attivo else (OK if on else MUTED))

    def _costruisci(self):
        r, k = self.pag["Timer"], self.k
        px = int(22 * k)
        # intestazione
        top = tk.Frame(r, bg=BG)
        top.pack(fill="x", padx=px, pady=(int(18 * k), 0))
        lg = int(40 * k)
        logo = tk.Canvas(top, width=lg, height=lg, bg=BG, highlightthickness=0)
        logo.create_oval(2, 2, lg - 2, lg - 2, fill=ACC, outline="")
        cx = lg / 2
        logo.create_line(cx, cx, cx, 9 * k, fill=ACC_TXT, width=int(3 * k), capstyle="round")
        logo.create_line(cx, cx, lg - 10 * k, cx + 5 * k, fill=ACC_TXT, width=int(3 * k), capstyle="round")
        logo.pack(side="left")
        tt = tk.Frame(top, bg=BG)
        tt.pack(side="left", padx=(int(10 * k), 0))
        tk.Label(tt, text="TIMER", bg=BG, fg=TXT, font=self.f_title).pack(anchor="w")
        tk.Label(tt, text="un timer per ogni personaggio e per ogni colonna — aggiungi le tue",
                 bg=BG, fg=MUTED, font=self.f_small).pack(anchor="w")
        self._chip(top, "＋  Personaggio", self.aggiungi, primario=True).pack(side="right")
        self._chip(top, "＋  Colonna", self.aggiungi_colonna).pack(side="right", padx=(0, int(10 * k)))
        self._chip(top, "◐  " + self.d.tema, self.cambia_tema).pack(side="right", padx=(0, int(10 * k)))

        self.l_avviso = tk.Label(r, text="", bg=WARN_BG, fg=BANNER_TXT, wraplength=int(880 * k),
                                 justify="left", font=self.f_small, padx=int(14 * k), pady=int(9 * k))

        # carta "prossimo pronto"
        self.nx = tk.Frame(r, bg=SURF, highlightthickness=1, highlightbackground=LINE)
        self.nx.pack(fill="x", padx=px, pady=(int(16 * k), int(10 * k)))
        tk.Frame(self.nx, bg=ACC, width=int(4 * k)).pack(side="left", fill="y")
        nb = tk.Frame(self.nx, bg=SURF)
        nb.pack(side="left", fill="x", expand=True, padx=int(16 * k), pady=int(10 * k))
        tk.Label(nb, text="PROSSIMO PRONTO", bg=SURF, fg=MUTED, font=self.f_cap).pack(anchor="w")
        self.l_nx_nome = tk.Label(nb, text="", bg=SURF, fg=TXT, font=self.f_name)
        self.l_nx_nome.pack(anchor="w")
        self.l_nx_tempo = tk.Label(self.nx, text="", bg=SURF, fg=ACC, font=self.f_next)
        self.l_nx_tempo.pack(side="right", padx=int(20 * k))

        # opzioni
        barra = tk.Frame(r, bg=BG)
        barra.pack(fill="x", padx=px, pady=(0, int(6 * k)))
        self.v_suono = tk.BooleanVar(value=self.d.suono)
        self._check(barra, "Suono", self.v_suono, self._salva_opzioni).pack(side="left")
        tk.Label(barra, text="Avvisa", bg=BG, fg=MUTED, font=self.f_small).pack(
            side="left", padx=(int(14 * k), int(4 * k)))
        self.st_pre = Stepper(barra, self, self.d.pre, 60, command=self._salva_opzioni)
        self.st_pre.pack(side="left")
        tk.Label(barra, text="min prima", bg=BG, fg=MUTED, font=self.f_small).pack(
            side="left", padx=(int(4 * k), 0))
        if winreg is not None:
            self.v_auto = tk.BooleanVar(value=autoavvio_attivo())
            self._check(barra, "Avvia con Windows", self.v_auto, self._autoavvio).pack(side="right")

        # griglia
        piede = tk.Label(r, text="Clicca sul tempo per correggerlo (25 · 25:00 · 1:30:00).  "
                                 "Chiudendo la finestra il programma resta attivo vicino all'orologio.",
                         bg=BG, fg=DIM, font=self.f_small, wraplength=int(880 * k), justify="left")
        piede.pack(side="bottom", anchor="w", padx=px, pady=(int(4 * k), int(12 * k)))
        # griglia scorrevole (con molti personaggi)
        st = ttk.Style()
        st.theme_use("clam")
        for o in ("Vertical", "Horizontal"):
            st.configure(f"Dark.{o}.TScrollbar", background=LINE, troughcolor=BG, bordercolor=BG,
                         arrowcolor=MUTED, lightcolor=LINE, darkcolor=LINE, gripcount=0)
        cont = tk.Frame(r, bg=BG)
        cont.pack(fill="both", expand=True, padx=px)
        self._cont = cont
        self.cv = tk.Canvas(cont, bg=BG, highlightthickness=0, bd=0)
        vs = ttk.Scrollbar(cont, orient="vertical", command=self.cv.yview,
                           style="Dark.Vertical.TScrollbar")
        self.cv.configure(yscrollcommand=vs.set)
        hs = ttk.Scrollbar(r, orient="horizontal", command=self.cv.xview,
                           style="Dark.Horizontal.TScrollbar")
        self.cv.configure(xscrollcommand=hs.set)
        self.cv.pack(side="left", fill="both", expand=True)
        self.zona = tk.Frame(self.cv, bg=BG)
        self._zid = self.cv.create_window((0, 0), window=self.zona, anchor="nw")
        self._vs = vs

        def _regione(_e=None):
            larg = max(self.cv.winfo_width(), self.zona.winfo_reqwidth())
            self.cv.itemconfigure(self._zid, width=larg)
            self.cv.configure(scrollregion=(0, 0, larg, self.zona.winfo_reqheight()))
            serve = self.zona.winfo_reqheight() > self.cv.winfo_height() + 2
            if serve and not vs.winfo_ismapped():
                vs.pack(side="right", fill="y", before=self.cv)
            elif not serve and vs.winfo_ismapped():
                vs.pack_forget()
            serve_h = self.zona.winfo_reqwidth() > self.cv.winfo_width() + 2
            if serve_h and not hs.winfo_ismapped():
                hs.pack(side="bottom", fill="x", before=cont, padx=px)
            elif not serve_h and hs.winfo_ismapped():
                hs.pack_forget()
        self._regione = _regione
        self.zona.bind("<Configure>", _regione)
        self.cv.bind("<Configure>", _regione)
        r.bind_all("<MouseWheel>", lambda e: self.pagina == "Timer" and self.cv.yview_scroll(
            -1 if e.delta > 0 else 1, "units"))
        r.bind_all("<Shift-MouseWheel>", lambda e: self.pagina == "Timer" and self.cv.xview_scroll(
            -1 if e.delta > 0 else 1, "units"))
        r.bind_all("<Button-4>", lambda e: self.pagina == "Timer" and self.cv.yview_scroll(-1, "units"))
        r.bind_all("<Button-5>", lambda e: self.pagina == "Timer" and self.cv.yview_scroll(1, "units"))

    def _spin(self, parent, valore, massimo):
        return Stepper(parent, self, valore, massimo)

    def ricostruisci(self):
        for w in self.zona.winfo_children():
            w.destroy()
        self.tiles = {}
        z, k = self.zona, self.k
        for c in range(0, 40):
            z.grid_columnconfigure(c, minsize=0, weight=0, uniform="")
        z.grid_columnconfigure(0, minsize=int(150 * k))
        for c in range(1, len(self.d.cols) + 1):
            z.grid_columnconfigure(c, weight=1, uniform="col", minsize=int(200 * k))
        # intestazione colonne: nome (modificabile) + cooldown
        tk.Label(z, text="PERSONAGGIO", bg=BG, fg=DIM, font=self.f_cap).grid(
            row=0, column=0, sticky="w", pady=(int(6 * k), int(8 * k)))
        for i, col in enumerate(self.d.cols, start=1):
            did = col["id"]
            f = tk.Frame(z, bg=BG)
            f.grid(row=0, column=i, pady=(int(6 * k), int(8 * k)), padx=int(5 * k), sticky="ew")
            r1 = tk.Frame(f, bg=BG)
            r1.pack(fill="x")
            ef = tk.Entry(r1, bg=SURF, fg=TXT, insertbackground=TXT, relief="flat", font=self.f_ui_b,
                          width=12, highlightthickness=1, highlightbackground=LINE, highlightcolor=ACC)
            ef.insert(0, col["nome"])
            ef.pack(side="left", fill="x", expand=True, ipady=int(3 * k))
            ef.bind("<FocusOut>", lambda _e, c=col, w=ef: self._rinomina_col(c, w))
            ef.bind("<Return>", lambda _e, c=col, w=ef: self._rinomina_col(c, w))
            x = tk.Label(r1, text="✕", bg=BG, fg=DIM, font=self.f_small, cursor="hand2",
                         padx=int(6 * k))
            x.pack(side="left")
            x.bind("<Button-1>", lambda _e, c=col: self.rimuovi_colonna(c))
            x.bind("<Enter>", lambda _e, w=x: w.config(fg=RED))
            x.bind("<Leave>", lambda _e, w=x: w.config(fg=DIM))
            r2 = tk.Frame(f, bg=BG)
            r2.pack(pady=(int(6 * k), 0))
            tk.Label(r2, text="COOLDOWN", bg=BG, fg=DIM, font=self.f_cap).pack(
                side="left", padx=(0, int(8 * k)))
            sh = self._spin(r2, self.d.dur.get(did, 0) // 3600, 99)
            sm = self._spin(r2, self.d.dur.get(did, 0) % 3600 // 60, 59)
            sh.pack(side="left")
            tk.Label(r2, text="h", bg=BG, fg=DIM, font=self.f_small).pack(side="left", padx=(2, int(6 * k)))
            sm.pack(side="left")
            tk.Label(r2, text="m", bg=BG, fg=DIM, font=self.f_small).pack(side="left", padx=2)
            for w in (sh, sm):
                w.command = lambda d=did, a=sh, b=sm: self._durata(d, a, b)
        for riga, ch in enumerate(self.d.chars, start=1):
            nf = tk.Frame(z, bg=BG)
            nf.grid(row=riga, column=0, sticky="w", padx=(0, int(8 * k)), pady=int(5 * k))
            ef = tk.Entry(nf, bg=SURF, fg=TXT, insertbackground=TXT, relief="flat", font=self.f_name,
                          width=11, highlightthickness=1, highlightbackground=LINE, highlightcolor=ACC)
            ef.insert(0, ch["nome"])
            ef.pack(ipady=int(6 * k))
            ef.bind("<FocusOut>", lambda _e, c=ch, w=ef: self._rinomina(c, w))
            ef.bind("<Return>", lambda _e, c=ch, w=ef: self._rinomina(c, w))
            x = tk.Label(nf, text="rimuovi", bg=BG, fg=DIM, font=self.f_cap, cursor="hand2")
            x.pack(anchor="w", pady=(2, 0))
            x.bind("<Button-1>", lambda _e, c=ch: self.rimuovi(c))
            x.bind("<Enter>", lambda _e, w=x: w.config(fg=RED))
            x.bind("<Leave>", lambda _e, w=x: w.config(fg=DIM))
            for i, col in enumerate(self.d.cols, start=1):
                t = Tile(z, self, chiave(ch["id"], col["id"]), col["id"], col["nome"])
                t.grid(row=riga, column=i, sticky="nsew", padx=int(5 * k), pady=int(5 * k))
                self.tiles[t.chiave] = (t, ch)
        self._banner()
        self.root.after(50, lambda: self._regione())

    # -- colonne personalizzate -------------------------------------------------
    def nome_col(self, did):
        return next((c["nome"] for c in self.d.cols if c["id"] == did), did)

    def aggiungi_colonna(self):
        nome = simpledialog.askstring("Nuova colonna", "Nome del timer (es. Boss, Compito, Nemere hard):",
                                      parent=self.root)
        nome = (nome or "").strip()
        if not nome:
            return
        while f"c{self.d.ncol}" in self.d.dur:
            self.d.ncol += 1
        cid = f"c{self.d.ncol}"
        self.d.ncol += 1
        self.d.cols.append({"id": cid, "nome": nome})
        self.d.dur[cid] = 0
        self.d.salva()
        self.ricostruisci()

    def rimuovi_colonna(self, col):
        if len(self.d.cols) <= 1:
            messagebox.showinfo("Colonne", "Deve restare almeno una colonna.")
            return
        if messagebox.askyesno("Rimuovi colonna", f"Rimuovere la colonna «{col['nome']}» con tutti i suoi timer?"):
            self.d.cols = [c for c in self.d.cols if c is not col]
            self.d.dur.pop(col["id"], None)
            for ch in self.d.chars:
                self.d.end.pop(chiave(ch["id"], col["id"]), None)
            self.d.salva()
            self.ricostruisci()

    def _rinomina_col(self, col, w):
        n = w.get().strip()
        if n and n != col["nome"]:
            col["nome"] = n
            self.d.salva()
            for t, _ in self.tiles.values():
                if t.did == col["id"]:
                    t.nome_d = n
                    t.disegna()
        elif not n:
            w.insert(0, col["nome"])

    def _banner(self):
        if all(self.d.dur.get(c["id"], 0) > 0 for c in self.d.cols):
            self.l_avviso.pack_forget()
        else:
            self.l_avviso.config(text="⚠️  Imposta il cooldown di ogni colonna (ore e minuti nella riga in alto). "
                                      "Non ho trovato valori ufficiali verificati, quindi non li ho precompilati.")
            self.l_avviso.pack(fill="x", padx=int(22 * self.k), pady=(int(14 * self.k), 0), before=self.nx)

    # -- aggiornamenti --------------------------------------------------------------
    def _pompa(self):
        try:
            while True:
                self.coda.get_nowait()()
        except queue.Empty:
            pass
        if not self.uscita:
            self.root.after(200, self._pompa)

    def _aggiorna_chip(self):
        """Il pulsante diventa evidente quando c'e' una versione nuova."""
        try:
            if self.nuova_versione:
                self.btn_upd.config(text=f"⟳  Aggiorna a v{self.nuova_versione['versione']}",
                                    bg=OK, fg=OK_TXT)
                self.btn_upd.bind("<Enter>", lambda _e: self.btn_upd.config(bg=OK_HOVER))
                self.btn_upd.bind("<Leave>", lambda _e: self.btn_upd.config(bg=OK))
            else:
                self.btn_upd.config(text="⟳  Update", bg=SURF, fg=TXT)
                self.btn_upd.bind("<Enter>", lambda _e: self.btn_upd.config(bg=SURF2))
                self.btn_upd.bind("<Leave>", lambda _e: self.btn_upd.config(bg=SURF))
        except tk.TclError:
            pass

    def _menu_versione(self, e=None):
        m = tk.Menu(self.root, tearoff=0)
        m.add_command(label=f"Metin2 Suite v{VERSIONE}", state="disabled")
        m.add_separator()
        m.add_command(label="Cerca aggiornamenti", command=self.aggiorna_click)
        m.add_command(label=f"Repository: {self.d.repo or 'non impostato'}  (cambia…)",
                      command=self.imposta_repo)
        m.add_command(label="Torna alla versione precedente", command=self.torna_indietro)
        m.tk_popup(self.root.winfo_pointerx(), self.root.winfo_pointery())

    def imposta_repo(self):
        t = simpledialog.askstring(
            "Repository degli aggiornamenti",
            "Indirizzo del repository GitHub pubblico\n(es. https://github.com/utente/repo  oppure  utente/repo):",
            initialvalue=self.d.repo, parent=self.root)
        if t is None:
            return False
        r = AGG.normalizza_repo(t)
        if not r:
            messagebox.showwarning("Repository", "Indirizzo non valido. Esempio: https://github.com/utente/repo")
            return False
        self.d.repo = r
        self.nuova_versione = None
        self.d.salva()
        self._aggiorna_chip()
        return True

    def aggiorna_click(self):
        if getattr(sys, "frozen", False):
            messagebox.showinfo("Aggiornamento", "Con la versione .exe l'aggiornamento automatico non è disponibile: "
                                                 "scarica la nuova cartella e sostituiscila.")
            return
        if not self.d.repo and not self.imposta_repo():
            return
        if self.nuova_versione:
            self._conferma_installa(self.nuova_versione)
        else:
            self.controlla_aggiornamenti(silenzioso=False)

    def controlla_aggiornamenti(self, silenzioso):
        repo = self.d.repo
        if not repo:
            return
        if not silenzioso:
            self.btn_upd.config(text="⟳  Controllo…")

        def lavoro():
            try:
                info = AGG.leggi_remoto(repo)
                esito = (info, None)
            except Exception as e:                           # noqa
                esito = (None, str(e))
            self.coda.put(lambda: self._dopo_controllo(esito, silenzioso))
        threading.Thread(target=lavoro, daemon=True).start()

    def _dopo_controllo(self, esito, silenzioso):
        info, errore = esito
        if errore:
            self._aggiorna_chip()
            if not silenzioso:
                messagebox.showwarning("Aggiornamento", f"Non riesco a controllare gli aggiornamenti:\n{errore}")
            return
        if AGG.piu_nuova(info, VERSIONE):
            self.nuova_versione = info
            self._aggiorna_chip()
            if not silenzioso:
                self._conferma_installa(info)
        else:
            self.nuova_versione = None
            self._aggiorna_chip()
            if not silenzioso:
                messagebox.showinfo("Aggiornamento", f"Sei già all'ultima versione (v{VERSIONE}).")

    def _conferma_installa(self, info):
        novita = "\n".join("• " + x for x in info.get("novita", [])[:12]) or "(nessuna nota)"
        extra = ("\n\n⚠️ Questa versione richiede nuove librerie: dopo l'aggiornamento esegui installa.bat."
                 if info.get("richiede_installa") else "")
        if not messagebox.askyesno(
                "Aggiorna",
                f"Versione disponibile: v{info['versione']}   (la tua: v{VERSIONE})\n\n{novita}{extra}\n\n"
                "Installo e riavvio il programma? I tuoi dati (timer, storico) non vengono toccati.\n"
                "Gli helper aperti verranno chiusi.", parent=self.root):
            return
        self.btn_upd.config(text="⟳  Aggiorno…")

        def lavoro():
            try:
                AGG.installa(self.d.repo, info, QUI, VERSIONE,
                             progresso=lambda t: self.coda.put(lambda: self.btn_upd.config(text="⟳  " + t)))
                esito = None
            except Exception as e:                           # noqa
                esito = str(e)
            self.coda.put(lambda: self._dopo_installa(esito))
        threading.Thread(target=lavoro, daemon=True).start()

    def _dopo_installa(self, errore):
        if errore:
            self._aggiorna_chip()
            messagebox.showerror("Aggiornamento", f"Aggiornamento non riuscito:\n{errore}\n\n"
                                                  "Il programma è rimasto alla versione precedente.")
            return
        self._riavvia()

    def torna_indietro(self):
        cart = os.path.join(QUI, "_backup")
        try:
            voci = sorted(d for d in os.listdir(cart) if os.path.isdir(os.path.join(cart, d)))
        except OSError:
            voci = []
        if not voci:
            messagebox.showinfo("Versione precedente", "Non ci sono copie di sicurezza.")
            return
        ultimo = voci[-1]
        if not messagebox.askyesno("Versione precedente", f"Rimetto i file di «{ultimo}» e riavvio?"):
            return
        try:
            AGG.ripristina(os.path.join(cart, ultimo), QUI)
        except Exception as e:                               # noqa
            messagebox.showerror("Versione precedente", str(e))
            return
        self._riavvia()

    def _riavvia(self):
        if getattr(sys, "frozen", False):
            cmd = [sys.executable, "--dopo-aggiornamento"]
        else:
            exe = sys.executable
            pw = os.path.join(os.path.dirname(exe), "pythonw.exe")
            if os.path.exists(pw):
                exe = pw
            cmd = [exe, os.path.join(QUI, "suite.py"), "--dopo-aggiornamento"]
        try:
            subprocess.Popen(cmd, cwd=QUI, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except Exception as e:                               # noqa
            messagebox.showerror("Riavvio", f"Aggiornato, ma non riesco a riavviare da solo ({e}). "
                                            "Riapri il programma con avvia.bat.")
            return
        self.uscita = True
        self._ferma_helper_tutti()
        self.d.salva()
        if self.icona:
            try:
                self.icona.stop()
            except Exception:
                pass
        self.root.destroy()

    # -- schede helper ------------------------------------------------------------
    INFO_HELPER = {
        "Okey": dict(
            titolo="OKEY CONSIGLIERE",
            sotto="Gioco di carte Okey · legge lo schermo e consiglia la mossa",
            punti=["Apri il gioco con la finestra Okey visibile (scala Windows 100%, non coperta).",
                   "L'overlay riconosce da solo carte, mazzo e punteggio e dice: Scarta X oppure Gioca X·Y·Z.",
                   "Tasti nell'overlay: O oro · A argento · D dinamico · Esc chiude. Si trascina col mouse.",
                   "Non invia mai input al gioco: cattura solo immagini dello schermo."]),
        "Yutnori": dict(
            titolo="YUTNORI CONSIGLIERE",
            sotto="Gioco Yutnori · legge lo schermo e consiglia il tiro da selezionare",
            punti=["Apri il gioco con la partita visibile (scala Windows 100%, non coperta).",
                   "L'overlay legge pedine e punteggio e mostra il tiro consigliato con la tabella delle probabilità.",
                   "Tasti nell'overlay: S pedine sovrapposte · T tabella · D diagnostica · Esc chiude.",
                   "Non invia mai input al gioco: cattura solo immagini dello schermo."]),
        "Pesca": dict(
            titolo="PESCA CONSIGLIERE",
            sotto="Puzzle Pesca (Fishing Jigsaw) · strategia ottima per il baule più grande",
            punti=["Apri «Il Puzzle dei pesci» (client italiano, scala Windows 100%, finestra non coperta).",
                   "L'overlay legge da solo celle piene, pezzo che tieni col mouse (dal colore), Deluxe e mosse fatte.",
                   "A griglia ferma ti dice se pescare dal baule normale o usare un Deluxe; col pezzo in mano "
                   "dove piazzarlo (celle verdi) o se scartarlo.",
                   "Calcolo esatto: massimizza la probabilità di chiudere la griglia entro 10 mosse (baule L).",
                   "Non invia mai input al gioco. Senza lettura automatica c'è la modalità manuale (casella nell'overlay).",
                   "❓ Da verificare dal vivo: la lettura del pezzo mentre lo trascini, se la «Quantità» conta già il "
                   "pezzo in mano (casella nell'overlay) e quanti Deluxe hai (+/− nell'overlay se ne hai più di uno)."]),
        "Alerts": dict(
            titolo="METIN2 ALERTS",
            sotto="Il sito metin2alerts.com dentro la suite",
            punti=["«Avvia» apre il sito in una finestra dedicata (Edge WebView2 su Windows, già presente in Windows 10/11).",
                   "Accessi, cookie e preferiti restano salvati: la volta dopo ritrovi tutto.",
                   "Wiki del sito: bauli e drop, mostri, NPC, mappe.",
                   "È il sito vero, sempre aggiornato dal suo autore; la suite non ne copia i contenuti.",
                   "Se manca la libreria pywebview (esegui installa.bat) il sito si apre nel browser predefinito."]),
    }
    STAT_OKEY = [("Priorità oro", "8,6%", "54,3%", "45,7%"),
                 ("Priorità argento", "5,7%", "69,7%", "30,3%"),
                 ("Dinamico (oro se > 20%)", "6,3%", "69,7%", "30,3%")]

    def _pagina_helper(self, nome):
        k, p, info = self.k, self.pag[nome], self.INFO_HELPER[nome]
        px = int(22 * k)
        top = tk.Frame(p, bg=BG)
        top.pack(fill="x", padx=px, pady=(int(18 * k), 0))
        tt = tk.Frame(top, bg=BG)
        tt.pack(side="left")
        tk.Label(tt, text=info["titolo"], bg=BG, fg=TXT, font=self.f_title).pack(anchor="w")
        tk.Label(tt, text=info["sotto"], bg=BG, fg=MUTED, font=self.f_small).pack(anchor="w")
        btn = self._chip(top, "▶  Avvia", lambda n=nome: self.toggla_helper(n), primario=True)
        btn.pack(side="right")
        stato = tk.Label(top, text="", bg=BG, fg=MUTED, font=self.f_small)
        stato.pack(side="right", padx=(0, int(14 * k)))
        self.h_btn = getattr(self, "h_btn", {})
        self.h_stato = getattr(self, "h_stato", {})
        self.h_btn[nome], self.h_stato[nome] = btn, stato

        carta = tk.Frame(p, bg=SURF, highlightthickness=1, highlightbackground=LINE)
        carta.pack(fill="x", padx=px, pady=(int(18 * k), 0))
        tk.Frame(carta, bg=ACC, width=int(4 * k)).pack(side="left", fill="y")
        corpo = tk.Frame(carta, bg=SURF)
        corpo.pack(side="left", fill="x", expand=True, padx=int(16 * k), pady=int(12 * k))
        tk.Label(corpo, text="COME SI USA", bg=SURF, fg=MUTED, font=self.f_cap).pack(anchor="w")
        for riga in info["punti"]:
            tk.Label(corpo, text="•  " + riga, bg=SURF, fg=TXT, font=self.f_ui, justify="left",
                     wraplength=int(880 * k), anchor="w").pack(anchor="w", pady=(int(4 * k), 0))

        if nome == "Okey":
            self._okey_opzioni(p, px)

        pie = tk.Frame(p, bg=BG)
        pie.pack(fill="x", padx=px, pady=(int(16 * k), 0))
        l = tk.Label(pie, text="Apri la cartella con log e storico", bg=BG, fg=DIM, font=self.f_small,
                     cursor="hand2")
        l.pack(side="left")
        l.bind("<Button-1>", lambda _e: self._apri_cartella())
        l.bind("<Enter>", lambda _e, w=l: w.config(fg=ACC))
        l.bind("<Leave>", lambda _e, w=l: w.config(fg=DIM))

    def _okey_opzioni(self, p, px):
        k = self.k
        tk.Label(p, text="PRIORITÀ DELL'OVERLAY", bg=BG, fg=DIM, font=self.f_cap).pack(
            anchor="w", padx=px, pady=(int(18 * k), int(6 * k)))
        riga = tk.Frame(p, bg=BG)
        riga.pack(anchor="w", padx=px)
        self.okey_chip = {}
        for val, testo in (("argento", "Argento"), ("oro", "Oro"), ("dinamico", "Dinamico")):
            c = tk.Label(riga, text=testo, font=self.f_btn, cursor="hand2", bd=0,
                         padx=int(16 * k), pady=int(7 * k))
            c.pack(side="left", padx=(0, int(8 * k)))
            c.bind("<Button-1>", lambda _e, v=val: self._okey_target(v))
            self.okey_chip[val] = c
        rs = tk.Frame(p, bg=BG)
        rs.pack(anchor="w", padx=px, pady=(int(10 * k), 0))
        tk.Label(rs, text="Dinamico: punta all'oro se la miglior mossa ha più di", bg=BG, fg=MUTED,
                 font=self.f_small).pack(side="left")
        self.okey_soglia_var = tk.StringVar(value=str(self.d.okey_soglia))
        sp = tk.Spinbox(rs, from_=1, to=99, width=3, textvariable=self.okey_soglia_var, font=self.f_ui_b,
                        bg=SURF, fg=TXT, insertbackground=TXT, buttonbackground=SURF, relief="flat",
                        justify="center", command=self._okey_soglia)
        sp.pack(side="left", padx=int(6 * k))
        sp.bind("<FocusOut>", lambda _e: self._okey_soglia())
        sp.bind("<Return>", lambda _e: self._okey_soglia())
        tk.Label(rs, text="% di probabilità di 400+, altrimenti all'argento.", bg=BG, fg=MUTED,
                 font=self.f_small).pack(side="left")
        tk.Label(p, text="Priorità e % valgono al prossimo avvio dell'overlay; la priorità si cambia anche "
                         "nell'overlay con i tasti O / A / D. Default consigliato: 20.",
                 bg=BG, fg=MUTED, font=self.f_small, wraplength=int(900 * k), justify="left").pack(
            anchor="w", padx=px, pady=(int(4 * k), 0))
        # statistiche simulate
        tk.Label(p, text="STATISTICHE SIMULATE  ·  350 PARTITE INTERE PER MODALITÀ, STESSI MAZZI",
                 bg=BG, fg=DIM, font=self.f_cap).pack(anchor="w", padx=px, pady=(int(18 * k), int(6 * k)))
        tab = tk.Frame(p, bg=SURF, highlightthickness=1, highlightbackground=LINE)
        tab.pack(anchor="w", padx=px)
        intest = ("Modalità", "Oro (≥400)", "Argento o meglio (≥300)", "Bronzo")
        for c, t in enumerate(intest):
            tk.Label(tab, text=t, bg=SURF, fg=MUTED, font=self.f_cap, anchor="w", padx=int(14 * k),
                     pady=int(6 * k)).grid(row=0, column=c, sticky="w")
        for r, riga_s in enumerate(self.STAT_OKEY, start=1):
            for c, t in enumerate(riga_s):
                tk.Label(tab, text=t, bg=SURF, fg=TXT if c else ACC, font=self.f_ui_b if c == 2 else self.f_ui,
                         anchor="w", padx=int(14 * k), pady=int(4 * k)).grid(row=r, column=c, sticky="w")
        tk.Label(p, text="Margine d'errore circa ±1–3 punti percentuali. L'oro è raro in tutte le modalità; "
                         "puntare all'oro fa perdere circa 18 punti di argento. Il dinamico coincide quasi "
                         "sempre con l'argento. Simulazioni col mazzo noto: nel gioco reale i valori possono "
                         "differire.", bg=BG, fg=DIM, font=self.f_small, wraplength=int(900 * k),
                 justify="left").pack(anchor="w", padx=px, pady=(int(6 * k), 0))
        self._okey_colora()

    def _okey_target(self, v):
        self.d.okey_target = v
        self.d.salva()
        self._okey_colora()
        if self._helper_attivo("Okey"):
            self.h_stato["Okey"].config(
                text="Il cambio vale al prossimo avvio (o con i tasti O/A/D nell'overlay)")

    def _okey_soglia(self):
        try:
            v = max(1, min(99, int(self.okey_soglia_var.get())))
        except ValueError:
            v = self.d.okey_soglia
        self.okey_soglia_var.set(str(v))
        if v != self.d.okey_soglia:
            self.d.okey_soglia = v
            self.d.salva()
            if self._helper_attivo("Okey"):
                self.h_stato["Okey"].config(text="La nuova % vale al prossimo avvio dell'overlay")

    def _okey_colora(self):
        for v, c in self.okey_chip.items():
            on = v == self.d.okey_target
            c.config(bg=ACC if on else SURF, fg=ACC_TXT if on else TXT)

    def _apri_cartella(self):
        p = cartella_dati()
        try:
            if sys.platform == "win32":
                os.startfile(p)                                    # noqa
            else:
                subprocess.Popen(["xdg-open", p])
        except Exception:
            messagebox.showinfo("Cartella dati", p)

    # -- processi degli helper ------------------------------------------------------
    def _helper_attivo(self, nome):
        p = self.proc.get(nome)
        return p is not None and p.poll() is None

    def _comando_helper(self, nome):
        extra = ["--target", self.d.okey_target, "--soglia", str(self.d.okey_soglia)] if nome == "Okey" else []
        if getattr(sys, "frozen", False):
            base = [sys.executable]
        else:
            exe = sys.executable
            pw = os.path.join(os.path.dirname(exe), "pythonw.exe")
            if os.path.exists(pw):
                exe = pw
            base = [exe, os.path.join(QUI, "suite.py")]
        return base + ["--helper", nome.lower()] + extra

    def toggla_helper(self, nome):
        if self._helper_attivo(nome):
            try:
                self.proc[nome].terminate()
            except Exception:
                pass
        else:
            env = dict(os.environ, M2S_DATA=cartella_dati())
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            try:
                self.proc[nome] = subprocess.Popen(self._comando_helper(nome), cwd=QUI, env=env,
                                                   creationflags=flags)
            except Exception as e:
                messagebox.showerror(nome, f"Non riesco ad avviare l'helper:\n{e}")
        self.root.after(400, self._aggiorna_helper)

    def _aggiorna_helper(self):
        for nome, btn in self.h_btn.items():
            on = self._helper_attivo(nome)
            btn.config(text="■  Ferma" if on else "▶  Avvia")
            p = self.proc.get(nome)
            if on:
                self.h_stato[nome].config(text="● in esecuzione", fg=OK)
            elif p is not None and p.poll() not in (None, 0, 1, -9, -15):
                self.h_stato[nome].config(text=f"chiuso con errore (codice {p.poll()}) — vedi log", fg=WARN)
            else:
                self.h_stato[nome].config(text="spento", fg=MUTED)
        self._colora_schede()

    def _ferma_helper_tutti(self):
        for p in self.proc.values():
            try:
                if p.poll() is None:
                    p.terminate()
            except Exception:
                pass

    # -- azioni --------------------------------------------------------------
    def cambia_tema(self):
        nomi = list(TEMI)
        self.d.tema = applica_tema(nomi[(nomi.index(self.d.tema) + 1) % len(nomi)])
        self._pagina_attuale = self.pagina
        self.d.salva()
        for w in self.root.winfo_children():
            w.destroy()
        self.root.configure(bg=BG)
        self.tiles = {}
        self._shell()
        self._costruisci()
        self.ricostruisci()
        self.tick(solo_ui=True)

    def _salva_opzioni(self):
        self.d.suono = bool(self.v_suono.get())
        try:
            self.d.pre = max(0, min(60, int(self.st_pre.get())))
        except ValueError:
            self.d.pre = 0
        self.d.salva()

    def _autoavvio(self):
        if not imposta_autoavvio(bool(self.v_auto.get())):
            messagebox.showwarning("Avvio con Windows", "Non sono riuscito a modificare l'avvio automatico.")
            self.v_auto.set(autoavvio_attivo())

    def _durata(self, did, sh, sm):
        try:
            h = max(0, int(sh.get()))
            m = max(0, min(59, int(sm.get())))
        except ValueError:
            return
        nuovo = h * 3600 + m * 60
        if nuovo != self.d.dur[did]:
            self.d.dur[did] = nuovo
            self.d.salva()
            self._banner()

    def _rinomina(self, ch, w):
        n = w.get().strip()
        if n and n != ch["nome"]:
            ch["nome"] = n
            self.d.salva()

    def aggiungi(self):
        self.d.chars.append({"id": self.d.nid, "nome": f"PG {len(self.d.chars) + 1}"})
        self.d.nid += 1
        self.d.salva()
        self.ricostruisci()

    def rimuovi(self, ch):
        if messagebox.askyesno("Rimuovi", f"Rimuovere {ch['nome']}?"):
            self.d.chars = [c for c in self.d.chars if c is not ch]
            for col in self.d.cols:
                self.d.end.pop(chiave(ch["id"], col["id"]), None)
            self.d.salva()
            self.ricostruisci()

    def azione(self, k, modo):
        if modo == "ready":
            did = k.split("|")[1]
            self.d.end[k] = time.time() + self.d.dur.get(did, 0)
        else:
            self.d.end.pop(k, None)
        self.d.salva()
        self.tick(solo_ui=True)

    def correggi(self, k):
        if not (self.d.end.get(k, 0) > time.time()):
            return
        t = simpledialog.askstring("Correggi tempo", "Tempo rimasto (mm, mm:ss oppure hh:mm:ss):",
                                   parent=self.root)
        s = parse_tempo(t) if t else None
        if s is not None:
            self.d.end[k] = time.time() + s
            self.d.salva()
            self.tick(solo_ui=True)

    # -- ciclo ---------------------------------------------------------------
    def tick(self, solo_ui=False):
        now = time.time()
        prossimo = None
        nomi = {c["id"]: c["nome"] for c in self.d.cols}
        for k, (tile, ch) in self.tiles.items():
            did = tile.did
            end = self.d.end.get(k)
            dur = self.d.dur.get(did, 0)
            if end and end > now:
                rim = end - now
                soon = self.d.pre > 0 and rim <= self.d.pre * 60
                tile.aggiorna({"modo": "soon" if soon else "run", "testo": fmt(rim),
                               "sub": "pronto alle " + time.strftime("%H:%M", time.localtime(end)),
                               "btn": "Annulla", "frac": (1 - rim / dur) if dur else 0.0})
                if prossimo is None or end < prossimo[0]:
                    prossimo = (end, ch["nome"], nomi[did])
                if soon and not solo_ui and ("p", k, end) not in self.avvisati:
                    self.avvisati.add(("p", k, end))
                    self.avviso(f"{ch['nome']}: {nomi[did]} tra {self.d.pre} min", titolo="TRA POCO")
            else:
                if end and not solo_ui and (k, end) not in self.avvisati:
                    self.avvisati.add((k, end))
                    if now - end < 30:
                        self.avviso(f"{ch['nome']}: {nomi[did]} è pronto!")
                if dur <= 0:
                    tile.aggiorna({"modo": "nodur", "testo": "", "sub": "", "btn": "", "frac": 0.0})
                else:
                    tile.aggiorna({"modo": "ready", "testo": "PRONTO", "sub": f"cooldown {fmt_dur(dur)}",
                                   "btn": f"Avvia  {fmt_dur(dur)}", "frac": 0.0})
        if prossimo:
            self.l_nx_nome.config(text=f"{prossimo[1]}  ·  {prossimo[2]}")
            self.l_nx_tempo.config(text=fmt(prossimo[0] - now), fg=ACC)
        else:
            pronti = [f"{ch['nome']} {nomi[t.did]}" for k, (t, ch) in self.tiles.items()
                      if self.d.dur.get(t.did, 0) > 0 and not (self.d.end.get(k, 0) > now)]
            if pronti:
                self.l_nx_nome.config(text="Nessun timer attivo — pronti: " + " · ".join(pronti[:4])
                                      + (" …" if len(pronti) > 4 else ""))
                self.l_nx_tempo.config(text=f"{len(pronti)} pronti", fg=OK)
            else:
                self.l_nx_nome.config(text="Nessun timer attivo")
                self.l_nx_tempo.config(text="—", fg=DIM)
        if self.icona:
            try:
                self.icona.title = ("Metin2 Suite — prossimo: %s %s tra %s" %
                                    (prossimo[1], prossimo[2], fmt(prossimo[0] - now))
                                    if prossimo else "Metin2 Suite")
            except Exception:
                pass
        self._aggiorna_helper()
        if not solo_ui and not self.uscita:
            self.root.after(500, self.tick)

    def _scaduti_a_programma_chiuso(self):
        """Segnala cio' che e' scaduto mentre il programma non girava (senza ripetere avvisi)."""
        now = time.time()
        scaduti = []
        for ch in self.d.chars:
            for col in self.d.cols:
                did, nome = col["id"], col["nome"]
                k = chiave(ch["id"], did)
                e = self.d.end.get(k)
                if e and e <= now:
                    self.avvisati.add((k, e))
                    scaduti.append(f"{ch['nome']} {nome}")
        if scaduti:
            self.root.after(800, lambda: self.avviso(", ".join(scaduti[:8]), suono=False,
                                                     titolo="SCADUTI A PROGRAMMA CHIUSO"))

    # -- avvisi --------------------------------------------------------------
    def suona(self):
        if not self.d.suono:
            return

        def _b():
            try:
                if winsound:
                    for f, ms in ((784, 160), (988, 160), (1319, 320)):
                        winsound.Beep(f, ms)
                else:
                    self.root.bell()
            except Exception:
                pass
        threading.Thread(target=_b, daemon=True).start()

    def avviso(self, testo, suono=True, titolo="DUNGEON PRONTO"):
        if suono:
            self.suona()
        if self.icona:
            try:
                self.icona.notify(testo, "Metin2 Suite")
            except Exception:
                pass
        k = self.k
        p = tk.Toplevel(self.root)
        p.overrideredirect(True)
        p.attributes("-topmost", True)
        p.configure(bg=ACC)
        corpo = tk.Frame(p, bg=SURF)
        corpo.pack(padx=1, pady=1)
        tk.Frame(corpo, bg=ACC, width=int(5 * k)).pack(side="left", fill="y")
        cc = tk.Frame(corpo, bg=SURF)
        cc.pack(side="left", padx=int(18 * k), pady=int(14 * k))
        tk.Label(cc, text="●  " + titolo, bg=SURF, fg=ACC, font=self.f_cap).pack(anchor="w")
        tk.Label(cc, text=testo.replace(" è pronto!", ""), bg=SURF, fg=TXT, font=self.f_name,
                 wraplength=int(340 * k), justify="left").pack(anchor="w", pady=(int(4 * k), int(8 * k)))
        self._chip(cc, "OK", p.destroy, primario=True).pack(anchor="w")
        p.update_idletasks()
        w, h = p.winfo_reqwidth(), p.winfo_reqheight()
        self.popups = [q for q in self.popups if q.winfo_exists()]
        x = self.root.winfo_screenwidth() - w - int(28 * k)
        y = self.root.winfo_screenheight() - h - int(80 * k) - len(self.popups) * (h + int(10 * k))
        p.geometry(f"+{x}+{max(10, y)}")
        self.popups.append(p)
        p.after(20000, lambda: p.winfo_exists() and p.destroy())

    # -- tray / finestra -----------------------------------------------------
    def _tray(self):
        if pystray is None:
            return
        img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
        dr = ImageDraw.Draw(img)
        dr.ellipse((4, 4, 60, 60), fill=(32, 21, 7, 255), outline=(240, 192, 48, 255), width=4)
        dr.line((32, 32, 32, 14), fill=(240, 208, 128, 255), width=4)
        dr.line((32, 32, 46, 38), fill=(240, 208, 128, 255), width=4)
        voci = [pystray.MenuItem("Apri", lambda *_: self.root.after(0, self.mostra), default=True)]
        for n in ("Okey", "Yutnori", "Alerts"):
            voci.append(pystray.MenuItem(
                lambda item, n=n: ("Ferma " if self._helper_attivo(n) else "Avvia ") + n,
                lambda *_, n=n: self.root.after(0, lambda: self.toggla_helper(n))))
        voci.append(pystray.MenuItem("Esci", lambda *_: self.root.after(0, self.esci)))
        menu = pystray.Menu(*voci)
        self.icona = pystray.Icon(NOME_APP, img, "Metin2 Suite", menu)
        try:
            self.icona.run_detached()
        except Exception:
            self.icona = None

    def mostra(self):
        self.root.deiconify()
        self.root.lift()
        self.root.attributes("-topmost", True)
        self.root.after(300, lambda: self.root.attributes("-topmost", False))

    def chiudi_finestra(self):
        if self.icona:
            self.root.withdraw()          # resta attivo nel tray
        else:
            self.root.iconify()           # senza tray: riduci a icona (non chiudere)

    def esci(self):
        if any(e > time.time() for e in self.d.end.values()):
            if not messagebox.askyesno("Esci", "Ci sono timer attivi: se esci non ti avviso più "
                                               "alla loro scadenza. Uscire davvero?"):
                return
        self.uscita = True
        self._ferma_helper_tutti()
        self.d.salva()
        if self.icona:
            try:
                self.icona.stop()
            except Exception:
                pass
        self.root.destroy()

    def _ascolta_istanze(self):
        try:
            s = socket.socket()
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            s.bind(("127.0.0.1", PORTA))
            s.listen(2)
        except OSError:
            return

        def _loop():
            while True:
                try:
                    c, _ = s.accept()
                    c.recv(8)
                    c.close()
                    self.root.after(0, self.mostra)
                except Exception:
                    return
        threading.Thread(target=_loop, daemon=True).start()

    def avvia_loop(self):
        self.root.mainloop()


def altra_istanza():
    """Se il programma gira gia', gli chiede di mostrarsi ed esce."""
    try:
        s = socket.create_connection(("127.0.0.1", PORTA), timeout=0.5)
        s.sendall(b"show")
        s.close()
        return True
    except OSError:
        return False


if __name__ == "__main__":
    if altra_istanza():
        sys.exit(0)
    App(nascosto="--nascosto" in sys.argv).avvia_loop()
