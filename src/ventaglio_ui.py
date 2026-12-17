"""Scheda «Ventaglio»: i client a scala da un angolo, uno dietro l'altro, con la barra in basso scoperta.
Logica di disposizione in ventaglio.py; qui solo l'interfaccia (spunte, ordine, schema, cornice sul client)."""
import json
import os
import sys
import tkinter as tk

import clienti as C
import ventaglio as V
import finestre_win as W

ANGOLI = (("alto-sx", "↖ alto sinistra"), ("alto-dx", "↗ alto destra"),
          ("basso-sx", "↙ basso sinistra"), ("basso-dx", "↘ basso destra"))
CORNICE_SPESSORE, CORNICE_COLORE = 4, "#ff8c1a"
QUI = os.path.dirname(os.path.abspath(__file__))


class SchedaVentaglio:
    def __init__(self, parent, app, col, backend=None, mod_finestre=None):
        self.app, self.c, self.k, self.root, self.p = app, col, app.k, app.root, parent
        self.backend = backend if backend is not None else C.crea_backend()
        self.W = mod_finestre or W
        self.client = []                       # [{"hwnd", "incluso", "rect"}] nell'ordine del ventaglio
        self._su = None
        c, k = col, self.k
        px = int(22 * k)
        top = tk.Frame(parent, bg=c["BG"])
        top.pack(fill="x", padx=px, pady=(int(18 * k), 0))
        tt = tk.Frame(top, bg=c["BG"])
        tt.pack(side="left")
        tk.Label(tt, text="Ventaglio", bg=c["BG"], fg=c["TXT"], font=app.f_title).pack(anchor="w")
        tk.Label(tt, text="dispone i client METIN2 a scala, uno dietro l'altro, lasciando scoperta la barra "
                          "della vita di ognuno", bg=c["BG"], fg=c["MUTED"], font=app.f_small).pack(anchor="w")
        if self.backend is None:
            tk.Label(parent, text="Questa funzione è disponibile solo su Windows.", bg=c["BG"], fg=c["MUTED"],
                     font=app.f_ui).pack(anchor="w", padx=px, pady=int(24 * k))
            return
        app._chip(top, "Disponi a ventaglio", lambda: self.esegui("disponi"), primario=True).pack(side="right")
        app._chip(top, "Ripristina posizioni", lambda: self.esegui("ripristina")).pack(side="right", padx=(0, int(10 * k)))

        tk.Label(parent, text="PARTI DALL'ANGOLO", bg=c["BG"], fg=c["DIM"], font=app.f_cap).pack(
            anchor="w", padx=px, pady=(int(16 * k), int(6 * k)))
        riga = tk.Frame(parent, bg=c["BG"])
        riga.pack(anchor="w", padx=px)
        self.chip = {}
        for val, testo in ANGOLI:
            ch = tk.Label(riga, text=testo, font=app.f_btn, cursor="hand2", bd=0, padx=int(14 * k), pady=int(7 * k))
            ch.pack(side="left", padx=(0, int(8 * k)))
            ch.bind("<Button-1>", lambda _e, v=val: self._angolo(v))
            self.chip[val] = ch
        self._colora()
        num = tk.Frame(parent, bg=c["BG"])
        num.pack(anchor="w", padx=px, pady=(int(10 * k), 0))
        self.var = {}
        for chiave, etichetta, valori in (("margine", "Distanza dal bordo", app.d.ventaglio_margine),
                                          ("passo", "Passo tra i client", app.d.ventaglio_passo)):
            tk.Label(num, text=etichetta, bg=c["BG"], fg=c["MUTED"], font=app.f_small).pack(side="left")
            for i, asse in enumerate(("x", "y")):
                v = tk.StringVar(value=str(valori[i]))
                sp = tk.Spinbox(num, from_=0, to=2000, width=4, textvariable=v, font=app.f_ui_b, bg=c["SURF"],
                                fg=c["TXT"], insertbackground=c["TXT"], buttonbackground=c["SURF"], relief="flat",
                                justify="center", command=self._numeri)
                tk.Label(num, text=asse, bg=c["BG"], fg=c["DIM"], font=app.f_small).pack(side="left", padx=(int(8 * k), 2))
                sp.pack(side="left")
                sp.bind("<FocusOut>", lambda _e: self._numeri())
                sp.bind("<Return>", lambda _e: self._numeri())
                self.var[(chiave, i)] = v
            tk.Label(num, text="px", bg=c["BG"], fg=c["DIM"], font=app.f_small).pack(side="left", padx=(2, int(24 * k)))

        intest = tk.Frame(parent, bg=c["BG"])
        intest.pack(fill="x", padx=px, pady=(int(18 * k), int(6 * k)))
        tk.Label(intest, text="CLIENT APERTI  ·  il primo va nell'angolo · togli la spunta per lasciarlo dov'è",
                 bg=c["BG"], fg=c["DIM"], font=app.f_cap).pack(side="left")
        app._chip(intest, "⟳  Aggiorna elenco", self.aggiorna).pack(side="right")
        corpo = tk.Frame(parent, bg=c["BG"])
        corpo.pack(fill="x", padx=px)
        self.lista = tk.Frame(corpo, bg=c["BG"])
        self.lista.pack(side="left", fill="both", expand=True, anchor="n")
        self.mappa = tk.Canvas(corpo, width=int(330 * k), height=int(190 * k), bg=c["SURF"], highlightthickness=1,
                               highlightbackground=c["LINE"])
        self.mappa.pack(side="right", anchor="n", padx=(int(16 * k), 0))
        self.stato = tk.Label(parent, text="", bg=c["BG"], fg=c["MUTED"], font=app.f_small, wraplength=int(900 * k),
                              justify="left")
        self.stato.pack(anchor="w", padx=px, pady=(int(12 * k), 0))
        tk.Label(parent, text="I client che girano come amministratore si possono spostare solo da un programma "
                              "amministratore: se la Suite non lo è, Windows ti chiede conferma ogni volta.",
                 bg=c["BG"], fg=c["DIM"], font=app.f_small, wraplength=int(900 * k), justify="left").pack(
            anchor="w", padx=px, pady=(int(8 * k), 0))
        self.aggiorna()

    # -- opzioni -------------------------------------------------------------------------
    def _colora(self):
        for v, ch in self.chip.items():
            on = v == self.app.d.ventaglio_angolo
            ch.config(bg=self.c["ACC"] if on else self.c["SURF"], fg=self.c["ACC_TXT"] if on else self.c["TXT"])

    def _angolo(self, v):
        self.app.d.ventaglio_angolo = v
        self.app.d.salva()
        self._colora()

    def _numeri(self):
        d = self.app.d
        for chiave in ("margine", "passo"):
            attuale = getattr(d, "ventaglio_" + chiave)
            nuovo = []
            for i in range(2):
                try:
                    nuovo.append(max(0, min(2000, int(self.var[(chiave, i)].get()))))
                except ValueError:
                    nuovo.append(attuale[i])
                self.var[(chiave, i)].set(str(nuovo[i]))
            setattr(d, "ventaglio_" + chiave, nuovo)
        d.salva()

    # -- elenco --------------------------------------------------------------------------
    def aggiorna(self):
        """Rilegge i client (stesso riconoscimento della scheda Client): tiene ordine e spunte di quelli noti,
        aggiunge i nuovi nell'ordine in cui stanno sullo schermo."""
        try:
            aperti = C.filtra(self.backend.elenco(), self.app.d.client_exe)
        except Exception:
            aperti = []
        rect = {c.hwnd: c.rect for c in aperti}
        noti = {c["hwnd"]: c for c in self.client}
        self.client = [noti[h] for h in [c["hwnd"] for c in self.client] if h in rect]
        self.client += [{"hwnd": c.hwnd, "incluso": True} for c in C.ordina(aperti, "Posizione") if c.hwnd not in noti]
        for c in self.client:
            c["rect"] = rect[c["hwnd"]]
        self._disegna()

    def _disegna(self, evidenzia=None):
        z, k, c0 = self.lista, self.k, self.c
        for w in z.winfo_children():
            w.destroy()
        if not self.client:
            msg = ("Nessun client trovato: imposta il nome del processo nella scheda Client."
                   if not self.app.d.client_exe else "Nessun client METIN2 aperto.")
            tk.Label(z, text=msg, bg=c0["BG"], fg=c0["MUTED"], font=self.app.f_ui).pack(anchor="w", pady=int(8 * k))
        for i, c in enumerate(self.client):
            r = c["rect"]
            bg = c0["SURF2"] if c["hwnd"] == evidenzia else c0["BG"]
            riga = tk.Frame(z, bg=bg)
            riga.pack(fill="x", pady=1)
            var = tk.BooleanVar(value=c["incluso"])
            tk.Checkbutton(riga, variable=var, bg=bg, activebackground=bg, selectcolor=c0["SURF"], bd=0,
                           highlightthickness=0, cursor="hand2",
                           command=lambda c=c, v=var: self._spunta(c, v)).pack(side="left")
            tk.Label(riga, text=f"Client {i + 1}", bg=bg, fg=c0["TXT"] if c["incluso"] else c0["DIM"],
                     font=self.app.f_ui_b, width=9, anchor="w").pack(side="left")
            tk.Label(riga, text=f"ora a ({r[0]}, {r[1]}) · {r[2] - r[0]}×{r[3] - r[1]}", bg=bg, fg=c0["MUTED"],
                     font=self.app.f_small).pack(side="left", padx=int(6 * k))
            self._link(riga, "mostra", lambda h=c["hwnd"]: self._mostra(h), bg).pack(side="right")
            self._link(riga, "▼", lambda i=i: self._sposta(i, 1), bg).pack(side="right")
            self._link(riga, "▲", lambda i=i: self._sposta(i, -1), bg).pack(side="right")
            for w in (riga,) + tuple(riga.winfo_children()):
                w.bind("<Enter>", lambda _e, h=c["hwnd"]: self._sopra(h), add="+")
                w.bind("<Leave>", lambda _e: self._sopra(None), add="+")
        self._mappa(evidenzia)
        self._cornice(None)

    def _link(self, parent, testo, cmd, bg):
        l = tk.Label(parent, text=testo, bg=bg, fg=self.c["DIM"], font=self.app.f_small, cursor="hand2",
                     padx=int(5 * self.k))
        l.bind("<Button-1>", lambda _e: cmd())
        l.bind("<Enter>", lambda _e: l.config(fg=self.c["ACC"]))
        l.bind("<Leave>", lambda _e: l.config(fg=self.c["DIM"]))
        return l

    def _spunta(self, c, var):
        c["incluso"] = bool(var.get())
        self._disegna()

    def _sposta(self, i, passo):
        j = max(0, min(len(self.client) - 1, i + passo))
        self.client.insert(j, self.client.pop(i))
        self._disegna()

    def _mostra(self, hwnd):
        """Porta il client davanti per riconoscerlo (non lo sposta)."""
        try:
            self.W.porta_davanti(hwnd)
        except Exception:
            pass
        self._mappa(hwnd)

    def _sopra(self, hwnd):
        """Mouse su una riga: evidenzia il client nello schema e con una cornice sullo schermo."""
        if getattr(self, "_via", None):
            self.root.after_cancel(self._via)
            self._via = None
        if hwnd is None:
            self._via = self.root.after(80, lambda: (self._mappa(), self._cornice(None)))
            return
        if self._su != hwnd:
            self._mappa(hwnd)
        self._cornice(hwnd)

    # -- schema dello schermo ----------------------------------------------------------------
    def _mappa(self, evidenzia=None):
        cv, c0 = self.mappa, self.c
        cv.delete("all")
        if not self.client:
            return
        mons = self.backend.monitor()
        if not mons:
            return
        vx = min(m.area[0] for m in mons)
        vy = min(m.area[1] for m in mons)
        vw = max(m.area[0] + m.area[2] for m in mons) - vx
        vh = max(m.area[1] + m.area[3] for m in mons) - vy
        cw, ch = int(cv["width"]), int(cv["height"])
        s = min((cw - 10) / max(1, vw), (ch - 10) / max(1, vh))
        ox, oy = (cw - vw * s) / 2, (ch - vh * s) / 2
        cv.create_rectangle(ox, oy, ox + vw * s, oy + vh * s, outline=c0["LINE"], fill=c0["BG"])
        for i in reversed(range(len(self.client))):             # il primo dell'elenco e' disegnato sopra
            c = self.client[i]
            r = c["rect"]
            x0, y0 = ox + (r[0] - vx) * s, oy + (r[1] - vy) * s
            x1, y1 = ox + (r[2] - vx) * s, oy + (r[3] - vy) * s
            if c["hwnd"] == evidenzia:
                col, riemp = c0["ACC"], c0["ACC"]
            elif c["incluso"]:
                col, riemp = c0["ACC"], c0["SURF2"]
            else:
                col, riemp = c0["DIM"], c0["SURF"]
            cv.create_rectangle(x0, y0, x1, y1, outline=col, fill=riemp, width=2 if c["hwnd"] == evidenzia else 1)
            cv.create_text(x0 + 4, y0 + 3, text=str(i + 1), anchor="nw", font=self.app.f_cap,
                           fill=c0["ACC_TXT"] if c["hwnd"] == evidenzia else (c0["TXT"] if c["incluso"] else c0["DIM"]))

    # -- cornice arancione sul client (finestrelle che il mouse attraversa) ------------------
    def _cornice(self, hwnd):
        self._su = hwnd
        barre = getattr(self, "_barre", None)
        if barre is None or not all(b.winfo_exists() for b in barre):
            barre = self._barre = []
            for _ in range(4):
                b = tk.Toplevel(self.root)
                b.overrideredirect(True)
                b.attributes("-topmost", True)
                b.configure(bg=CORNICE_COLORE)
                b.withdraw()
                b._pronta = False
                barre.append(b)
        r = None
        if hwnd is not None:
            try:
                r = self.W.bordi_visibili(hwnd) if self.W.esiste(hwnd) else None
            except Exception:
                r = None
        if r is None:
            for b in barre:
                b.withdraw()
            return
        x, y, w, h = r
        s = CORNICE_SPESSORE
        for b, (bx, by, bw, bh) in zip(barre, [(x, y, w, s), (x, y + h - s, w, s), (x, y + s, s, h - 2 * s),
                                               (x + w - s, y + s, s, h - 2 * s)]):
            b.geometry(f"{max(1, bw)}x{max(1, bh)}{bx:+d}{by:+d}")
            b.deiconify()
            if not b._pronta:
                self._passa_i_click(b)
                b._pronta = True
            b.attributes("-topmost", True)

    @staticmethod
    def _passa_i_click(w):
        """La finestrella non prende il focus e il mouse la attraversa."""
        try:
            import ctypes
            w.update_idletasks()
            u = ctypes.windll.user32
            hwnd = u.GetParent(w.winfo_id()) or w.winfo_id()
            u.SetWindowLongW(hwnd, -20, u.GetWindowLongW(hwnd, -20) | 0x00080000 | 0x20 | 0x08000000 | 0x80)
        except Exception:
            pass

    # -- esecuzione -------------------------------------------------------------------------------
    def _comando_suite(self, argomenti):
        if getattr(sys, "frozen", False):
            return [sys.executable] + argomenti
        exe = sys.executable
        pw = os.path.join(os.path.dirname(exe), "pythonw.exe")
        return [pw if os.path.exists(pw) else exe, os.path.join(QUI, "suite.py")] + argomenti

    def esegui(self, azione):
        self._numeri()
        self.aggiorna()
        hwnds = [c["hwnd"] for c in self.client if c["incluso"]]
        if azione == "disponi" and not hwnds:
            self.stato.config(text="Nessun client selezionato.", fg=self.c["WARN"])
            return
        d = self.app.d
        argomenti = ["--ventaglio", azione]
        if azione == "disponi":
            argomenti += ["--angolo", d.ventaglio_angolo, "--margine", *map(str, d.ventaglio_margine),
                          "--passo", *map(str, d.ventaglio_passo), "--hwnd", ",".join(map(str, hwnds))]
        try:
            serve_admin = not self.W.io_admin() and any(self.W.processo_elevato(c["hwnd"]) for c in self.client)
        except Exception:
            serve_admin = False
        if not serve_admin:
            esito = (V.disponi(hwnds, d.ventaglio_angolo, d.ventaglio_margine, d.ventaglio_passo, W=self.W)
                     if azione == "disponi" else V.ripristina(W=self.W))
            self._fine(esito)
            return
        try:
            os.remove(os.path.join(V.cartella_dati(), "ventaglio_esito.json"))
        except OSError:
            pass
        proc = self.W.avvia_elevato(self._comando_suite(argomenti), QUI)
        if proc is None:
            self.stato.config(text="Richiesta di Windows annullata: i client girano come amministratore, quindi per "
                                   "spostarli serve la conferma.", fg=self.c["WARN"])
            return
        self.stato.config(text="Sto disponendo i client…", fg=self.c["MUTED"])
        self._attendi(proc, 0)

    def _attendi(self, proc, giri):
        if proc.poll() is None and giri < 100:
            self.root.after(100, lambda: self._attendi(proc, giri + 1))
            return
        try:
            with open(os.path.join(V.cartella_dati(), "ventaglio_esito.json"), encoding="utf-8") as f:
                esito = json.load(f)
        except (OSError, ValueError):
            esito = {"ok": False, "messaggio": "Non ho ricevuto l'esito della disposizione."}
        self._fine(esito)

    def _fine(self, esito):
        self.stato.config(text=esito.get("messaggio", ""), fg=self.c["OK"] if esito.get("ok") else self.c["WARN"])
        self.root.after(300, self.aggiorna)
