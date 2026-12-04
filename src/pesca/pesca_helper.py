"""
Pesca Consigliere — aiuto per il Puzzle Pesca (Fishing Jigsaw) di Metin2.  Creato da xTheCrow.

Legge SOLO lo schermo (cattura immagini): non clicca, non scrive, non tocca la memoria del
gioco. Riconosce da solo le celle piene, il pezzo che stai tenendo col mouse (dal colore), i
Deluxe disponibili e le mosse fatte, e ti dice:
  * a griglia ferma:  pesca dal baule normale oppure usa un Deluxe;
  * col pezzo in mano: dove piazzarlo (celle verdi) oppure scartarlo.
Il calcolo e' esatto e punta al baule L (griglia piena in al massimo 10 mosse).

Avvio:  python pesca_helper.py             (lettura automatica)
        python pesca_helper.py --manuale   (solo inserimento a mano, senza leggere lo schermo)
"""
import datetime
import json
import os
import queue
import sys
import threading
import time
import tkinter as tk

import pesca_engine as P
import pesca_vision as V

try:
    import cv2
    import mss
    import numpy as np
except ImportError:                                  # modalita' manuale senza librerie di cattura
    mss = None

BASE = os.path.dirname(os.path.abspath(__file__))
DATI = os.environ.get("M2S_DATA", BASE)
CARTELLA_LOG = os.path.join(DATI, "log")
os.makedirs(CARTELLA_LOG, exist_ok=True)
FILE_LOG = os.path.join(CARTELLA_LOG, f"pesca_{datetime.datetime.now():%Y%m%d_%H%M%S}.log")
FILE_POS = os.path.join(DATI, "pesca_posizione.json")
FPS = 3

COL_BG, COL_PANEL, COL_RIM = "#1a1108", "#231808", "#6b4c1a"
COL_ORO, COL_TXT, COL_MUTO = "#f0c030", "#f0d080", "#8a7040"
COL_VUOTA, COL_BORDO = "#2a1f10", "#4a3818"
COL_OK, COL_DX = "#5aba45", "#c040e8"
COL_MANUALE = "#6a5a40"
COL_CLASSE = {"rosso": "#e8452a", "arancione": "#f09a1c", "giallo": "#f3dc2c", "verde": "#35d23a",
              "ciano": "#22d8e8", "blu": "#2a6ff0", "viola": "#c63ae6"}
NOMI_PEZZO = {"singolo": "Singolo (arancione)", "barra": "Barra (blu)", "elle": "L (verde)",
              "angolo": "Angolo (giallo)", "quadrato": "Quadrato (ciano)", "zeta": "Z (rossa)",
              "deluxe": "Deluxe (viola)"}
CELLA = 44


def log(testo):
    riga = f"{datetime.datetime.now():%H:%M:%S.%f}"[:-3] + "  " + testo
    try:
        with open(FILE_LOG, "a", encoding="utf-8") as f:
            f.write(riga + "\n")
    except Exception:
        pass
    print(riga)


def pct(p):
    return f"{p * 100:.1f}%".replace(".", ",")


# ---------------------------------------------------------------------------
class Cattura(threading.Thread):
    """Legge lo schermo a FPS fotogrammi al secondo e tiene aggiornata la Partita."""

    def __init__(self, immagine=None):
        super().__init__(daemon=True)
        from pesca_partita import Partita
        self.partita = Partita(log=log)
        self.visione = V.Visione()
        self.immagine = immagine
        self.lock = threading.Lock()
        self.attivo = True
        self.istantanea = None
        self.errore = None

    def run(self):
        sct = mss.mss() if (mss and not self.immagine) else None
        monitor = sct.monitors[0] if sct else None
        log(f"AVVIO sorgente={'immagine ' + self.immagine if self.immagine else monitor}")
        ultimo_stato = None
        try:
            while self.attivo:
                t0 = time.time()
                try:
                    if self.immagine:
                        schermo = cv2.imread(self.immagine)
                    else:
                        schermo = cv2.cvtColor(np.array(sct.grab(monitor)), cv2.COLOR_BGRA2BGR)
                    lett = self.visione.leggi(schermo, self.partita.noto())
                    self.partita.aggiorna(lett)
                    p = self.partita
                    with self.lock:
                        self.errore = None
                        self.istantanea = {
                            "visibile": p.visibile, "celle": dict(p.celle), "occ": p.occupazione(),
                            "pezzo": p.pezzo_in_mano(), "mosse": p.mosse, "deluxe": p.deluxe,
                            "ombra_valida": lett["ombra_valida"] if lett else None,
                        }
                    stato = (p.visibile, tuple(sorted(p.celle.items())), p.pezzo_in_mano(), p.mosse, p.deluxe)
                    if stato != ultimo_stato:
                        log(f"STATO visibile={p.visibile} celle={len(p.celle)} in_mano={p.pezzo_in_mano()} "
                            f"mosse={p.mosse} deluxe={p.deluxe}")
                        ultimo_stato = stato
                except Exception as e:                    # noqa
                    log(f"ERRORE ciclo: {e!r}")
                    with self.lock:
                        self.errore = str(e)
                time.sleep(max(0.0, 1.0 / FPS - (time.time() - t0)))
        finally:
            if sct:
                sct.close()


# ---------------------------------------------------------------------------
class App:
    def __init__(self, automatico=True, immagine=None):
        self.cfg = P.Config()
        self.primo = P.carica_primo_turno(self.cfg)
        self.root = tk.Tk()
        self.root.title("Pesca Consigliere")
        self.root.configure(bg=COL_BG)
        self.root.attributes("-topmost", True)
        self.root.bind("<Escape>", lambda e: self._chiudi())
        self.root.protocol("WM_DELETE_WINDOW", self._chiudi)
        self.cola = queue.Queue()
        self.auto = automatico and mss is not None
        self.v_auto = tk.BooleanVar(value=self.auto)
        self.v_top = tk.BooleanVar(value=True)
        self.v_conta = tk.BooleanVar(value=True)       # la Quantita' include gia' il pezzo in mano
        self.cattura = None
        self.immagine = immagine
        # stato manuale
        self.occ, self.colori, self.mosse, self.k_manuale, self.pezzo_man = 0, {}, 0, 0, None
        self.storia = []
        # stato effettivo + calcolo
        self.tab = None
        self.token = 0
        self.calcolo = None
        self.risultato = None
        self._chiave = None
        self.sel = 0
        self.k_corretto = None                          # Deluxe impostati a mano (letti: solo presente/assente)
        self._costruisci()
        pos = self._pos_salvata()
        if pos:
            self.root.geometry(f"+{pos[0]}+{pos[1]}")
        if self.auto:
            self._avvia_cattura()
        self._poll()

    # ------------------------------------------------------------ interfaccia
    def _costruisci(self):
        r, cfg = self.root, self.cfg
        F = lambda s, w="normal": ("Segoe UI", s, w)
        top = tk.Frame(r, bg=COL_PANEL, highlightbackground=COL_RIM, highlightthickness=1)
        top.pack(fill="x", padx=8, pady=(8, 4))
        tk.Label(top, text="PESCA · PUZZLE", bg=COL_PANEL, fg=COL_ORO, font=F(12, "bold")).pack(
            side="left", padx=10, pady=6)
        self.l_fonte = tk.Label(top, text="", bg=COL_PANEL, fg=COL_MUTO, font=F(8))
        self.l_fonte.pack(side="left")
        for testo, cmd in (("Nuova", self.nuova), ("↶", self.annulla)):
            tk.Button(top, text=testo, command=cmd, bg=COL_BORDO, fg=COL_TXT, bd=0,
                      activebackground=COL_RIM, font=F(9, "bold"), padx=8).pack(side="right", padx=3)

        info = tk.Frame(r, bg=COL_BG)
        info.pack(fill="x", padx=10)
        self.l_mosse = tk.Label(info, text="", bg=COL_BG, fg=COL_TXT, font=F(10, "bold"))
        self.l_mosse.pack(side="left")
        self._pm(info, lambda: self._mosse_delta(+1), lambda: self._mosse_delta(-1))
        self.l_dx = tk.Label(info, text="", bg=COL_BG, fg=COL_TXT, font=F(10, "bold"))
        self.l_dx.pack(side="left", padx=(12, 0))
        self._pm(info, lambda: self._dx_delta(+1), lambda: self._dx_delta(-1))
        self.l_prob = tk.Label(info, text="", bg=COL_BG, fg=COL_ORO, font=F(11, "bold"))
        self.l_prob.pack(side="right")

        self.cv = tk.Canvas(r, width=cfg.colonne * CELLA, height=cfg.righe * CELLA, bg=COL_BG,
                            highlightthickness=0)
        self.cv.pack(padx=10, pady=6)
        self.cv.bind("<Button-1>", self._click_griglia)

        self.fr_pezzi = tk.Frame(r, bg=COL_BG)
        self.fr_pezzi.pack(padx=8, pady=(0, 2))
        self.btn_pezzi = {}
        for k in cfg.nomi + ["deluxe"]:
            col = COL_CLASSE[V.CLASSI[[V.PEZZO_DI_CLASSE[c] for c in V.CLASSI].index(k)]]
            c = tk.Canvas(self.fr_pezzi, width=48, height=44, bg=COL_PANEL, highlightthickness=2,
                          highlightbackground=COL_BORDO, cursor="hand2")
            c.pack(side="left", padx=1)
            celle = cfg.deluxe if k == "deluxe" else cfg.celle[k]
            h = max(rr for rr, _ in celle) + 1
            w = max(cc for _, cc in celle) + 1
            s = min(10, 34 // max(h, w))
            x0, y0 = (48 - w * s) / 2, (44 - h * s) / 2
            for rr, cc in celle:
                c.create_rectangle(x0 + cc * s, y0 + rr * s, x0 + cc * s + s, y0 + rr * s + s,
                                   fill=col, outline=COL_BG)
            c.bind("<Button-1>", lambda e, k=k: self._scegli_manuale(k))
            self.btn_pezzi[k] = c

        self.l_titolo = tk.Label(r, text="", bg=COL_BG, fg=COL_ORO, font=F(13, "bold"),
                                 wraplength=380, justify="left")
        self.l_titolo.pack(anchor="w", padx=10, pady=(4, 0))
        self.fr_opz = tk.Frame(r, bg=COL_BG)
        self.fr_opz.pack(fill="x", padx=10, pady=2)
        self.fr_btn = tk.Frame(r, bg=COL_BG)
        self.fr_btn.pack(fill="x")
        self.btn_applica = tk.Button(self.fr_btn, text="Applica sulla griglia ▶", command=self.applica,
                                     bg=COL_OK, fg="#10200a", bd=0, activebackground="#74d05f",
                                     font=F(10, "bold"), pady=5, state="disabled")

        opz = tk.Frame(r, bg=COL_BG)
        opz.pack(fill="x", padx=8, pady=(4, 0))
        for testo, var, cmd in (("Lettura automatica dello schermo", self.v_auto, self._cambia_auto),
                                ("La «Quantità» del gioco conta già il pezzo in mano", self.v_conta, self._ricalcola),
                                ("Sempre in primo piano", self.v_top, self._topmost)):
            tk.Checkbutton(opz, text=testo, variable=var, command=cmd, bg=COL_BG, fg=COL_MUTO,
                           selectcolor=COL_PANEL, activebackground=COL_BG, activeforeground=COL_TXT,
                           font=F(8), bd=0, highlightthickness=0).pack(anchor="w")
        self.l_stato = tk.Label(r, text="", bg=COL_BG, fg="#a08850", font=F(8), wraplength=390,
                                justify="left")
        self.l_stato.pack(anchor="w", padx=10, pady=(4, 8))

    def _pm(self, padre, piu, meno):
        F = ("Segoe UI", 8, "bold")
        tk.Button(padre, text="−", command=meno, bg=COL_BORDO, fg=COL_TXT, bd=0, font=F, width=2).pack(
            side="left", padx=(4, 1))
        tk.Button(padre, text="+", command=piu, bg=COL_BORDO, fg=COL_TXT, bd=0, font=F, width=2).pack(
            side="left")

    # ------------------------------------------------------------ cattura / modalita'
    def _avvia_cattura(self):
        self.cattura = Cattura(self.immagine)
        self.cattura.start()

    def _cambia_auto(self):
        self.auto = bool(self.v_auto.get()) and mss is not None
        if self.v_auto.get() and mss is None:
            self.v_auto.set(False)
            self.l_stato.config(text="Mancano mss/opencv: installa con  pip install mss opencv-python numpy")
        if self.auto and self.cattura is None:
            self._avvia_cattura()
        self._ricalcola()

    def _topmost(self):
        self.root.attributes("-topmost", bool(self.v_top.get()))

    # ------------------------------------------------------------ stato effettivo
    def _stato(self):
        """(occ, colori, pezzo, mosse, k, finestra_ok) dalla lettura dello schermo o dall'inserimento manuale."""
        if self.auto and self.cattura:
            with self.cattura.lock:
                s = self.cattura.istantanea
            if s and s["visibile"]:
                colori = {r * self.cfg.colonne + c: COL_CLASSE[V.CLASSI[k]] for (r, c), k in s["celle"].items()}
                pezzo = self.pezzo_man if self.pezzo_man else s["pezzo"]
                mosse = self.mosse if self.mosse_forzate else s["mosse"]
                k = 0
                if s["deluxe"]:
                    k = max(1, self.k_manuale)
                return s["occ"], colori, pezzo, mosse, k, True
            return self.occ, self.colori, self.pezzo_man, self.mosse, self.k_manuale, False
        return self.occ, self.colori, self.pezzo_man, self.mosse, self.k_manuale, True

    mosse_forzate = False

    def _mosse_delta(self, d):
        base = self._stato()[3]
        self.mosse = max(0, (base or 0) + d)
        self.mosse_forzate = True
        self._ricalcola()
        self._aggiorna()

    def _dx_delta(self, d):
        self.k_manuale = max(0, min(P.MAX_DELUXE, self._stato()[4] + d))
        self._ricalcola()
        self._aggiorna()

    def _scegli_manuale(self, k):
        self.pezzo_man = None if self.pezzo_man == k else k
        self._ricalcola()
        self._aggiorna()

    def _click_griglia(self, e):
        if self.auto and self.cattura:
            return
        c, r = e.x // CELLA, e.y // CELLA
        if not (0 <= c < self.cfg.colonne and 0 <= r < self.cfg.righe):
            return
        b = r * self.cfg.colonne + c
        self._snap()
        self.occ ^= 1 << b
        if self.occ >> b & 1:
            self.colori[b] = COL_MANUALE
        else:
            self.colori.pop(b, None)
        self._ricalcola()
        self._aggiorna()

    def nuova(self):
        self.occ, self.colori, self.mosse, self.pezzo_man, self.storia = 0, {}, 0, None, []
        self.mosse_forzate = False
        self.tab = None
        self.token += 1
        self.risultato = None
        self._ricalcola()
        self._aggiorna()

    def _snap(self):
        self.storia.append((self.occ, dict(self.colori), self.mosse, self.k_manuale, self.pezzo_man))

    def annulla(self):
        if self.storia:
            self.occ, self.colori, self.mosse, self.k_manuale, self.pezzo_man = self.storia.pop()
            self._ricalcola()
            self._aggiorna()

    # ------------------------------------------------------------ calcolo
    def _ricalcola(self):
        self._chiave = None

    def _poll(self):
        try:
            while True:
                self.cola.get_nowait()()
        except queue.Empty:
            pass
        try:
            self._ciclo()
        except Exception as e:                           # noqa
            log(f"ERRORE interfaccia: {e!r}")
        self.root.after(250, self._poll)

    def _ciclo(self):
        occ, colori, pezzo, mosse, k, ok = self._stato()
        chiave = (occ, pezzo, mosse, k, bool(self.v_conta.get()), self.auto, ok)
        if chiave != self._chiave:
            self._chiave = chiave
            self.sel = 0
            self.risultato = self._consiglia(occ, pezzo, mosse, k, ok)
            self._aggiorna()

    def _tabella_ok(self, occ, t, k):
        tb = self.tab
        return tb is not None and tb.stato(occ) is not None and tb.T >= t and tb.D >= min(k, P.MAX_DELUXE)

    def _prepara(self, occ, T, k):
        self.token += 1
        tok = self.token
        self.calcolo = (0, T)

        def lavoro():
            def prog(i, n):
                self.cola.put(lambda: tok == self.token and self._progresso(i, n))
            try:
                tb = P.Tabelle(self.cfg, occ, T, D=min(k, P.MAX_DELUXE), costa=True, avanzamento=prog)
            except MemoryError:
                tb = None
            self.cola.put(lambda: self._pronta(tok, tb))
        threading.Thread(target=lavoro, daemon=True).start()

    def _progresso(self, i, n):
        self.calcolo = (i, n)
        self.l_stato.config(text=f"Calcolo la strategia ottima… {i}/{n}  (la prima volta per ogni puzzle ci mette un po')")

    def _pronta(self, tok, tb):
        if tok != self.token:
            return
        self.calcolo = None
        if tb is None:
            self.l_stato.config(text="Memoria insufficiente per questo calcolo.")
            return
        self.tab = tb
        self._chiave = None

    def _consiglia(self, occ, pezzo, mosse, k, ok):
        """Restituisce un dizionario descrittivo del consiglio (o None / 'calcolo')."""
        cfg = self.cfg
        if not ok:
            return {"tipo": "assente"}
        if occ == cfg.pieno:
            return {"tipo": "fine", "mosse": mosse}
        if mosse is None:
            return {"tipo": "mosse_ignote"}
        for tot in (P.SOGLIA_L, P.SOGLIA_M):
            res = self._per_tot(tot, occ, pezzo, mosse, k)
            if res == "calcolo":
                return {"tipo": "calcolo"}
            if res and (res["best"] > 0 or tot == P.SOGLIA_M):
                res["tot"] = tot
                return res
        return {"tipo": "nessuno"}

    def _per_tot(self, tot, occ, pezzo, mosse, k):
        cfg = self.cfg
        conta = bool(self.v_conta.get()) and self.auto
        if pezzo is None:
            t = tot - mosse                                   # mosse ancora disponibili
            if t < 1:
                return None
            if tot == P.SOGLIA_L and occ == 0 and mosse == 0 and self.primo:
                e = self.primo["k"][str(min(k, P.MAX_DELUXE))]
                opz = [{"tipo": "normale", "p": e["normale"]}]
                if k >= 1:
                    top = e["pezzo_deluxe"][0]
                    opz.append({"tipo": "deluxe", "p": e["deluxe"], "mask": top[1], "anc": self._anc(top[1], True)})
                opz.sort(key=lambda o: (-o["p"], 0 if o["tipo"] == "normale" else 1))
                return {"modo": "idle", "opzioni": opz, "best": opz[0]["p"]}
            if not self._tabella_ok(occ, t, k):
                self._prepara(occ, t, k)
                return "calcolo"
            opz = self.tab.idle(occ, t, k)
            return {"modo": "idle", "opzioni": opz, "best": opz[0]["p"]} if opz else None
        # pezzo in mano: mosse che restano DOPO questa
        t_dopo = tot - (mosse if conta else mosse + 1)
        if t_dopo < 0:
            return None
        if tot == P.SOGLIA_L and occ == 0 and t_dopo == P.SOGLIA_L - 1 and self.primo:
            e = self.primo["k"][str(min(k, P.MAX_DELUXE))]
            lista = e["pezzo_deluxe"] if pezzo == "deluxe" else e["pezzi"].get(pezzo)
            if lista:
                opz = [{"tipo": o[0], "mask": o[1], "p": o[2],
                        "anc": self._anc(o[1], pezzo == "deluxe")} for o in lista]
                opz.sort(key=lambda o: (-o["p"], 0 if o["tipo"] == "piazza" else 1))
                return {"modo": "pezzo", "pezzo": pezzo, "opzioni": opz, "best": opz[0]["p"]}
        if not self._tabella_ok(occ, max(t_dopo, 1), k):
            self._prepara(occ, max(tot - mosse, 1), k)
            return "calcolo"
        opz = self.tab.opzioni(occ, pezzo, t_dopo, k)
        return {"modo": "pezzo", "pezzo": pezzo, "opzioni": opz, "best": opz[0]["p"]} if opz else None

    def _anc(self, mask, deluxe=False):
        if not mask:
            return None
        for m, a in (self.cfg.pos_deluxe if deluxe else sum(self.cfg.pos.values(), [])):
            if m == mask:
                return a
        return None

    # ------------------------------------------------------------ azioni (solo modalita' manuale)
    def applica(self):
        res = self.risultato
        if not res or res.get("modo") not in ("pezzo", "idle") or self.auto and self.cattura:
            return
        if res["modo"] == "idle":
            o = res["opzioni"][self.sel]
            self._snap()
            if o["tipo"] == "deluxe":
                self.k_manuale = max(0, self._stato()[4] - 1)
                self.pezzo_man = "deluxe"
            self._ricalcola()
            self._aggiorna()
            return
        o = res["opzioni"][self.sel]
        self._snap()
        if o["tipo"] == "piazza":
            col = COL_CLASSE[V.CLASSI[[V.PEZZO_DI_CLASSE[c] for c in V.CLASSI].index(res["pezzo"])]]
            for b in range(self.cfg.n):
                if o["mask"] >> b & 1:
                    self.colori[b] = col
            self.occ |= o["mask"]
        self.mosse = (self.mosse or 0) + 1
        self.pezzo_man = None
        self._ricalcola()
        self._aggiorna()

    # ------------------------------------------------------------ disegno
    def _aggiorna(self):
        cfg, c = self.cfg, self.cv
        occ, colori, pezzo, mosse, k, ok = self._stato()
        res = self.risultato or {}
        c.delete("all")
        evid = {}
        if res.get("modo") in ("pezzo", "idle") and res.get("opzioni"):
            o = res["opzioni"][min(self.sel, len(res["opzioni"]) - 1)]
            if o["tipo"] in ("piazza", "deluxe") and o.get("mask"):
                for b in range(cfg.n):
                    if o["mask"] >> b & 1:
                        evid[b] = COL_DX if (o["tipo"] == "deluxe" or res.get("pezzo") == "deluxe") else COL_OK
        for b in range(cfg.n):
            r, cc = divmod(b, cfg.colonne)
            x, y = cc * CELLA, r * CELLA
            col = colori.get(b, COL_MANUALE) if occ >> b & 1 else COL_VUOTA
            c.create_rectangle(x + 2, y + 2, x + CELLA - 2, y + CELLA - 2, fill=col, outline=COL_BORDO)
            if b in evid:
                c.create_rectangle(x + 2, y + 2, x + CELLA - 2, y + CELLA - 2, fill=evid[b],
                                   outline=evid[b], stipple="gray50", width=3)
                c.create_rectangle(x + 5, y + 5, x + CELLA - 5, y + CELLA - 5, outline=evid[b], width=2)
        for kk, cv in self.btn_pezzi.items():
            cv.config(highlightbackground=COL_ORO if kk == pezzo else COL_BORDO)

        # intestazione
        if self.auto and self.cattura:
            self.l_fonte.config(text="● schermo" if ok else "○ finestra non trovata",
                                fg=COL_OK if ok else "#c05030")
        else:
            self.l_fonte.config(text="manuale", fg=COL_MUTO)
        self.l_mosse.config(text=f"Mosse: {'?' if mosse is None else mosse}")
        self.l_dx.config(text=f"Deluxe: {k}")

        for w in self.fr_opz.winfo_children():
            w.destroy()
        self.btn_applica.pack_forget()
        titolo, stato, prob = "", "", ""
        tipo = res.get("tipo")
        modo = res.get("modo")
        if tipo == "assente":
            titolo = "Apri la finestra «Il Puzzle dei pesci»"
            stato = "Non la trovo sullo schermo (scala Windows 100%, finestra non coperta, client italiano)."
        elif tipo == "fine":
            n = res.get("mosse")
            chest = "—" if n is None else ("L ★★★" if n <= 10 else "M ★★" if n <= 24 else "S ★")
            titolo = f"Griglia completa in {n if n is not None else '?'} mosse → baule {chest}"
        elif tipo == "mosse_ignote":
            titolo = "Non riesco a leggere le mosse"
            stato = "Imposta le «Mosse» fatte con + e − (di solito sono 0 a puzzle nuovo)."
        elif tipo == "calcolo":
            titolo = "Calcolo…"
            stato = self.l_stato.cget("text") if self.calcolo else ""
        elif tipo == "nessuno":
            titolo = "Nessuna mossa possibile"
        elif modo:
            prob = ("baule L " if res.get("tot") == P.SOGLIA_L else "baule M ") + pct(res["best"])
            opz = res["opzioni"]
            if modo == "idle":
                a = opz[0]
                titolo = "Pesca dal baule normale" if a["tipo"] == "normale" else "Usa un Deluxe (viola)"
                if len(opz) > 1 and abs(opz[0]["p"] - opz[1]["p"]) < 0.0005:
                    titolo += "  (alla pari)"
                for i, o in enumerate(opz):
                    nome = "Baule normale" if o["tipo"] == "normale" else "Deluxe (viola)"
                    self._riga(i, f"{nome}   {pct(o['p'])}")
                if self.pezzo_man is None and not (self.auto and self.cattura):
                    self.btn_applica.config(state="normal", text="Ho scelto questo ▶")
                    self.btn_applica.pack(fill="x", padx=10, pady=(4, 2))
            else:
                o = opz[min(self.sel, len(opz) - 1)]
                titolo = {"scarta": "Scarta il pezzo (tasto destro → Scarta)",
                          "piazza": "Piazzalo nelle caselle evidenziate"}[o["tipo"]]
                titolo = f"{NOMI_PEZZO.get(res['pezzo'], res['pezzo'])}: " + titolo
                for i, op in enumerate(opz[:6]):
                    if op["tipo"] == "scarta":
                        t = "Scarta"
                    else:
                        t = (f"Piazza · riga {op['anc'][0] + 1}, col {op['anc'][1] + 1}" if op.get("anc")
                             else "Piazza")
                    self._riga(i, f"{t}   {pct(op['p'])}")
                if not (self.auto and self.cattura):
                    self.btn_applica.config(state="normal", text="Applica sulla griglia ▶")
                    self.btn_applica.pack(fill="x", padx=10, pady=(4, 2))
            if res.get("tot") == P.SOGLIA_M:
                stato = "⚠️ Il baule L non è più raggiungibile: punto al baule M (≤ 24 mosse)."
        self.l_prob.config(text=prob)
        self.l_titolo.config(text=titolo)
        if tipo != "calcolo":
            self.l_stato.config(text=stato)

    def _riga(self, i, testo):
        sel = i == self.sel
        riga = tk.Label(self.fr_opz, text=("▶ " if sel else "   ") + testo, anchor="w",
                        bg=COL_PANEL if sel else COL_BG, fg=COL_TXT if sel else COL_MUTO,
                        font=("Consolas", 10), cursor="hand2", padx=6, pady=2)
        riga.pack(fill="x")
        riga.bind("<Button-1>", lambda e, i=i: self._sel(i))

    def _sel(self, i):
        self.sel = i
        self._aggiorna()

    # ------------------------------------------------------------ finestra
    def _pos_salvata(self):
        try:
            with open(FILE_POS) as f:
                x, y = json.load(f)
            return int(x), int(y)
        except Exception:
            return None

    def _chiudi(self):
        if self.cattura:
            self.cattura.attivo = False
        try:
            with open(FILE_POS, "w") as f:
                json.dump([self.root.winfo_x(), self.root.winfo_y()], f)
        except Exception:
            pass
        self.root.destroy()


def main():
    immagine = None
    if "--immagine" in sys.argv:
        immagine = sys.argv[sys.argv.index("--immagine") + 1]
    App(automatico="--manuale" not in sys.argv, immagine=immagine).root.mainloop()


if __name__ == "__main__":
    main()
