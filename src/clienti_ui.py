"""Scheda «Client» della suite: elenco dei client Metin2 aperti, terminazione, disposizione delle finestre."""
import tkinter as tk
from tkinter import messagebox, ttk

import clienti as C

AGGIORNA_MS = 2000


class SchedaClient:
    def __init__(self, parent, app, col, backend=None):
        """col: dict con i colori del tema (BG, SURF, SURF2, LINE, ACC, ACC_TXT, TXT, MUTED, DIM, OK, WARN)."""
        self.app, self.c, self.k = app, col, app.k
        self.root = app.root
        self.backend = backend if backend is not None else C.crea_backend()
        self.clienti = []
        self.monitor = []
        self.esclusi = set()          # PID dei client esclusi dalla disposizione (restano dove li metti tu)
        k, c = self.k, col
        px = int(22 * k)
        self.p = parent

        top = tk.Frame(parent, bg=c["BG"])
        top.pack(fill="x", padx=px, pady=(int(18 * k), 0))
        tt = tk.Frame(top, bg=c["BG"])
        tt.pack(side="left")
        tk.Label(tt, text="Client Metin2", bg=c["BG"], fg=c["TXT"], font=app.f_title).pack(anchor="w")
        tk.Label(tt, text="Trova i client aperti, chiudi quelli bloccati e mettili in ordine sullo schermo",
                 bg=c["BG"], fg=c["MUTED"], font=app.f_small).pack(anchor="w")
        self.l_stato = tk.Label(top, text="", bg=c["BG"], fg=c["MUTED"], font=app.f_small)
        self.l_stato.pack(side="right")

        if self.backend is None:
            tk.Label(parent, text="Questa funzione è disponibile solo su Windows.", bg=c["BG"], fg=c["MUTED"],
                     font=app.f_ui).pack(anchor="w", padx=px, pady=int(24 * k))
            return

        # -- riconoscimento -------------------------------------------------------------
        rr = tk.Frame(parent, bg=c["BG"])
        rr.pack(fill="x", padx=px, pady=(int(14 * k), 0))
        tk.Label(rr, text="Processo del client:", bg=c["BG"], fg=c["TXT"], font=app.f_ui_b).pack(side="left")
        self.v_exe = tk.StringVar(value=app.d.client_exe)
        e = tk.Entry(rr, textvariable=self.v_exe, width=22, font=app.f_ui, bg=c["SURF"], fg=c["TXT"],
                     insertbackground=c["TXT"], relief="flat", highlightthickness=1, highlightbackground=c["LINE"])
        e.pack(side="left", padx=int(8 * k), ipady=int(3 * k))
        e.bind("<Return>", lambda _e: self._cambia_exe())
        e.bind("<FocusOut>", lambda _e: self._cambia_exe())
        app._chip(rr, "Rileva dalla finestra METIN2", self.rileva).pack(side="left")
        self.v_tutte = tk.BooleanVar(value=False)
        self.b_tutte = tk.Label(rr, text="", bg=c["BG"], fg=c["MUTED"], font=app.f_small, cursor="hand2")
        self.b_tutte.pack(side="left", padx=int(14 * k))
        self.b_tutte.bind("<Button-1>", lambda _e: self._toggla_tutte())
        self._colora_tutte()

        # -- elenco ---------------------------------------------------------------------
        st = ttk.Style()
        st.configure("Cl.Treeview", background=c["SURF"], fieldbackground=c["SURF"], foreground=c["TXT"],
                     rowheight=int(24 * k), borderwidth=0, font=app.f_ui)
        st.configure("Cl.Treeview.Heading", background=c["SURF2"], foreground=c["MUTED"], font=app.f_cap,
                     relief="flat")
        st.map("Cl.Treeview", background=[("selected", c["ACC"])], foreground=[("selected", c["ACC_TXT"])])
        box = tk.Frame(parent, bg=c["SURF"], highlightthickness=1, highlightbackground=c["LINE"])
        box.pack(fill="both", expand=True, padx=px, pady=(int(12 * k), 0))
        cols = ("n", "ord", "pid", "proc", "titolo", "dim", "pos", "stato")
        self.tv = ttk.Treeview(box, columns=cols, show="headings", style="Cl.Treeview", selectmode="extended",
                               height=9)
        for cid, nome, w, anc in (("n", "#", 40, "center"), ("ord", "In ordine", 80, "center"), ("pid", "PID", 70, "center"),
                                  ("proc", "Processo", 150, "w"), ("titolo", "Finestra", 200, "w"), ("dim", "Dimensione", 110, "center"),
                                  ("pos", "Posizione", 110, "center"), ("stato", "Stato", 140, "w")):
            self.tv.heading(cid, text=nome)
            self.tv.column(cid, width=int(w * k), anchor=anc, stretch=(cid == "titolo"))
        self.tv.tag_configure("hung", foreground=c["WARN"])
        self.tv.tag_configure("min", foreground=c["DIM"])
        vs = ttk.Scrollbar(box, orient="vertical", command=self.tv.yview)
        self.tv.configure(yscrollcommand=vs.set)
        self.tv.pack(side="left", fill="both", expand=True)
        vs.pack(side="right", fill="y")
        self.tv.bind("<Double-1>", lambda _e: self.primo_piano())
        self.tv.bind("<Button-1>", self._clic_riga, add="+")

        # -- azioni sui client ----------------------------------------------------------
        ra = tk.Frame(parent, bg=c["BG"])
        ra.pack(fill="x", padx=px, pady=(int(10 * k), 0))
        for testo, cmd in (("⟳  Aggiorna", self.aggiorna), ("Porta in primo piano", self.primo_piano),
                           ("Escludi / includi dall'ordine", self.escludi_selezionati),
                           ("Minimizza tutti", self.minimizza_tutti), ("Ripristina tutti", self.ripristina_tutti)):
            app._chip(ra, testo, cmd).pack(side="left", padx=(0, int(6 * k)))
        b = app._chip(ra, "✕  Termina selezionati", self.termina)
        b.config(fg=c["WARN"])
        b.pack(side="right")

        # -- disposizione ---------------------------------------------------------------
        carta = tk.Frame(parent, bg=c["SURF"], highlightthickness=1, highlightbackground=c["LINE"])
        carta.pack(fill="x", padx=px, pady=(int(12 * k), int(14 * k)))
        tk.Frame(carta, bg=c["ACC"], width=int(4 * k)).pack(side="left", fill="y")
        cc = tk.Frame(carta, bg=c["SURF"])
        cc.pack(side="left", fill="x", expand=True, padx=int(16 * k), pady=int(10 * k))
        tk.Label(cc, text="METTI IN ORDINE", bg=c["SURF"], fg=c["MUTED"], font=app.f_cap).pack(anchor="w")
        r1 = tk.Frame(cc, bg=c["SURF"])
        r1.pack(fill="x", pady=(int(6 * k), 0))
        self.v_lay = tk.StringVar(value=app.d.client_layout if app.d.client_layout in C.LAYOUT else "Griglia")
        self.v_ord = tk.StringVar(value=app.d.client_ordine)
        self.v_mon = tk.StringVar()
        self.v_scarto = tk.StringVar(value=str(app.d.client_scarto))
        self._combo(r1, "Disposizione", self.v_lay, list(C.LAYOUT))
        self._combo(r1, "Ordine", self.v_ord, ["Apertura", "PID", "Posizione"])
        self.cb_mon = self._combo(r1, "Schermo", self.v_mon, [], larghezza=22)
        tk.Label(r1, text="Scarto cascata", bg=c["SURF"], fg=c["MUTED"], font=app.f_small).pack(side="left", padx=(int(8 * k), 4))
        sp = tk.Spinbox(r1, from_=0, to=200, width=4, textvariable=self.v_scarto, font=app.f_ui_b, bg=c["SURF"],
                        fg=c["TXT"], buttonbackground=c["SURF"], relief="flat", justify="center")
        sp.pack(side="left")
        sp.bind("<FocusOut>", lambda _e: self._salva_opz())
        r2 = tk.Frame(cc, bg=c["SURF"])
        r2.pack(fill="x", pady=(int(8 * k), 0))
        self.b_disponi = app._chip(r2, "▦  Disponi", self.disponi, primario=True)
        self.b_disponi.pack(side="left")
        self.l_nota = tk.Label(r2, text="", bg=c["SURF"], fg=c["MUTED"], font=app.f_small, justify="left",
                               wraplength=int(640 * k))
        self.l_nota.pack(side="left", padx=int(12 * k))

        self.aggiorna()
        self._tick()

    # -- utilita' ------------------------------------------------------------------------
    def _combo(self, parent, etichetta, var, valori, larghezza=11):
        c, app = self.c, self.app
        tk.Label(parent, text=etichetta, bg=c["SURF"], fg=c["MUTED"], font=app.f_small).pack(
            side="left", padx=(0, 4))
        cb = ttk.Combobox(parent, textvariable=var, values=valori, state="readonly", width=larghezza, font=app.f_ui)
        cb.pack(side="left", padx=(0, int(10 * self.k)))
        cb.bind("<<ComboboxSelected>>", lambda _e: self._salva_opz())
        return cb

    def _colora_tutte(self):
        on = self.v_tutte.get()
        self.b_tutte.config(text=("☑  " if on else "☐  ") + "Mostra tutte le finestre (solo diagnostica)",
                            fg=self.c["WARN"] if on else self.c["MUTED"])

    def _toggla_tutte(self):
        self.v_tutte.set(not self.v_tutte.get())
        self._colora_tutte()
        self.aggiorna()

    def _salva_opz(self):
        d = self.app.d
        d.client_layout, d.client_ordine = self.v_lay.get(), self.v_ord.get()
        try:
            d.client_scarto = max(0, min(200, int(self.v_scarto.get())))
        except ValueError:
            pass
        self.v_scarto.set(str(d.client_scarto))
        d.salva()

    def _cambia_exe(self):
        v = self.v_exe.get().strip()
        if v != self.app.d.client_exe:
            self.app.d.client_exe = v
            self.app.d.salva()
            self.aggiorna()

    def _tick(self):
        """Ogni 400 ms: se la finestra attiva e' un client, lo seleziona nell'elenco (cosi' sai quale PID e').
        Ogni 2 s aggiorna l'elenco (solo se la scheda e' visibile)."""
        try:
            self._n_tick = getattr(self, "_n_tick", 0) + 1
            if self.app.pagina == "Client" and self._n_tick % 5 == 0:
                self.aggiorna(silenzioso=True)
            self._segui_finestra_attiva()
        except Exception:
            pass
        finally:
            self.root.after(400, self._tick)

    def _segui_finestra_attiva(self):
        att = getattr(self.backend, "finestra_attiva", lambda: 0)()
        if not att or att == getattr(self, "_att_prec", None):
            return
        self._att_prec = att
        for i, c in enumerate(self.clienti):
            if c.hwnd == att:
                self.tv.selection_set(str(i))
                self.tv.see(str(i))
                self.l_stato.config(text=f"Client attivo: n. {i + 1}  ·  PID {c.pid}")
                return

    def _selezionati(self):
        sel = {int(i) for i in self.tv.selection()}
        return [c for i, c in enumerate(self.clienti) if i in sel]

    # -- azioni -------------------------------------------------------------------------
    def rileva(self):
        import os
        exe = C.rileva_exe(self.backend.elenco(), escludi_pid=os.getpid())
        if exe:
            self.v_exe.set(exe)
            self._cambia_exe()
            self.l_stato.config(text=f"Processo rilevato: {exe}")
        else:
            n = C.finestre_titolo(self.backend.elenco())
            nomi = sorted({c.processo or "(illeggibile)" for c in n})
            self.l_stato.config(text=("Trovate finestre «METIN2» ma con processi diversi o illeggibili: " + ", ".join(nomi)
                                      + " — scrivi il nome a mano") if n else "Nessuna finestra con «METIN2» nel titolo")

    def aggiorna(self, silenzioso=False):
        if self.backend is None:
            return
        try:
            tutte = self.backend.elenco()
            self.monitor = self.backend.monitor()
        except Exception as ex:
            self.l_stato.config(text=f"Errore nella lettura delle finestre: {ex}")
            return
        # mantiene la selezione (per handle) tra un aggiornamento e l'altro
        prima = {c.hwnd for c in self._selezionati()}
        self.n_titolo = C.finestre_titolo(tutte)
        if self.v_tutte.get():
            self.clienti = sorted(tutte, key=lambda c: (c.processo.lower(), c.pid))
        else:
            self.clienti = C.ordina(C.filtra(tutte, self.app.d.client_exe), self.v_ord.get())
        self.tv.delete(*self.tv.get_children())
        for i, cl in enumerate(self.clienti):
            stato = "Non risponde" if cl.non_risponde else ("Minimizzata" if cl.minimizzata else "OK")
            tag = ("hung",) if cl.non_risponde else (("min",) if cl.minimizzata else ())
            w, h = cl.dim
            self.tv.insert("", "end", iid=str(i), tags=tag,
                           values=(i + 1, "—  fuori" if cl.pid in self.esclusi else "✓", cl.pid, cl.processo or "(illeggibile)", cl.titolo, f"{w}×{h}", f"{cl.rect[0]}, {cl.rect[1]}", stato))
            if cl.hwnd in prima:
                self.tv.selection_add(str(i))
        if hasattr(self, "b_disponi"):
            n_in = sum(1 for c in self.clienti if c.pid not in self.esclusi)
            self.b_disponi.config(text=f"▦  Disponi {n_in} client" + (f"  ({len(self.clienti) - n_in} esclusi)" if n_in != len(self.clienti) else ""))
        nomi = [m.nome for m in self.monitor]
        self.cb_mon.config(values=nomi)
        if self.v_mon.get() not in nomi:
            self.v_mon.set(nomi[0] if nomi else "")
        self.l_stato.config(fg=self.c["MUTED"])
        if self.v_tutte.get():
            self.l_stato.config(text=f"{len(self.clienti)} finestre in totale — attenzione: «Termina» vale per qualsiasi riga selezionata")
        elif self.clienti and not self.backend.sono_admin() and any(c.elevato for c in self.clienti):
            n = sum(c.elevato for c in self.clienti)
            self.l_stato.config(text=f"⚠ {n} client avviati come amministratore: la suite non può muoverli né minimizzarli", fg=self.c["WARN"])
            if not getattr(self, "_avvisato", False):          # una volta sola: non cancellare i messaggi delle azioni
                self._avvisato = True
                self._avviso_permessi("Per spostare, minimizzare e terminare questi client serve la suite come amministratore.")
            return
        elif not self.clienti and self.n_titolo:
            nomi = sorted({c.processo or "(illeggibile)" for c in self.n_titolo})
            self.l_stato.config(text=f"Nessun client con processo «{self.app.d.client_exe or '—'}», ma {len(self.n_titolo)} "
                                     f"finestre «METIN2» con processo: {', '.join(nomi)}")
        elif not self.app.d.client_exe and not self.clienti:
            self.l_stato.config(text="Imposta il nome del processo (o premi «Rileva»)")
        else:
            bloccati = sum(c.non_risponde for c in self.clienti)
            self.l_stato.config(text=f"{len(self.clienti)} client" + (f"  ·  {bloccati} non risponde" if bloccati else ""))

    def _clic_riga(self, ev):
        """Un clic sulla colonna «In ordine» include / esclude quel client dalla disposizione."""
        if self.tv.identify_region(ev.x, ev.y) != "cell" or self.tv.identify_column(ev.x) != "#2":
            return
        riga = self.tv.identify_row(ev.y)
        if riga:
            self._toggla_esclusione([self.clienti[int(riga)]])
            return "break"

    def escludi_selezionati(self):
        sel = self._selezionati()
        if not sel:
            self.l_nota.config(text="Seleziona prima i client da escludere (o includere di nuovo) dall'ordine.")
            return
        self._toggla_esclusione(sel)

    def _toggla_esclusione(self, lista):
        # se almeno uno e' incluso li escludo tutti, altrimenti li includo tutti
        if any(c.pid not in self.esclusi for c in lista):
            self.esclusi.update(c.pid for c in lista)
        else:
            self.esclusi.difference_update(c.pid for c in lista)
        self.aggiorna()

    def primo_piano(self):
        sel = self._selezionati()
        if sel:
            self.backend.primo_piano(sel[0].hwnd)

    def minimizza_tutti(self):
        for c in self.clienti:
            self.backend.minimizza(c.hwnd)
        self.root.after(500, lambda: self._verifica_stato(True))

    def ripristina_tutti(self):
        for c in self.clienti:
            self.backend.ripristina(c.hwnd)
        self.root.after(500, lambda: self._verifica_stato(False))

    def _verifica_stato(self, minimizzate):
        gruppo = {c.hwnd for c in self.clienti}
        self.aggiorna()
        fallite = [c for c in self.clienti if c.hwnd in gruppo and c.minimizzata != minimizzate]
        if fallite:
            self._avviso_permessi(f"{len(fallite)} client su {len(gruppo)} non hanno risposto al comando.")

    def _avviso_permessi(self, testo):
        self.l_nota.config(text=testo + " Di solito succede se il gioco è avviato come amministratore e la suite no.")
        if not self.backend.sono_admin() and not getattr(self, "_btn_admin", None):
            self._btn_admin = self.app._chip(self.l_nota.master, "Riavvia la suite come amministratore",
                                             self.riavvia_admin)
            self._btn_admin.pack(side="left", padx=int(8 * self.k))

    def riavvia_admin(self):
        if not messagebox.askyesno("Amministratore", "La suite si chiude e si riapre con i permessi di amministratore "
                                   "(Windows chiederà conferma).\n\nProcedere?", parent=self.root):
            return
        if self.backend.riavvia_come_admin():
            import os
            self.root.after(400, lambda: os._exit(0))        # la nuova istanza (amministratore) prende il posto
        else:
            messagebox.showerror("Amministratore", "Richiesta annullata o non riuscita.", parent=self.root)

    def termina(self):
        sel = self._selezionati()
        if not sel:
            messagebox.showinfo("Termina", "Seleziona prima uno o più client dall'elenco.", parent=self.root)
            return
        righe = "\n".join(f"• PID {c.pid} — {c.processo} — «{c.titolo}»" + ("  (non risponde)" if c.non_risponde else "")
                          for c in sel)
        if not messagebox.askyesno("Termina processo",
                                   f"Terminare {'questo client' if len(sel) == 1 else f'questi {len(sel)} client'}?\n\n"
                                   f"{righe}\n\nIl processo viene chiuso subito, senza salvare.",
                                   icon="warning", parent=self.root):
            return
        falliti = [c for c in sel if not self.backend.termina(c.pid)]
        self.aggiorna()
        if falliti:
            messagebox.showerror("Termina", "Non sono riuscito a terminare: " +
                                 ", ".join(f"PID {c.pid}" for c in falliti) +
                                 "\n(se il gioco è avviato come amministratore, avvia anche la suite come amministratore)",
                                 parent=self.root)

    def disponi(self):
        self._salva_opz()
        gruppo = C.ordina([c for c in self.clienti if c.pid not in self.esclusi], self.v_ord.get())
        if not gruppo:
            self.l_nota.config(text="Nessun client da disporre (sono tutti esclusi?).")
            return
        mon = next((m for m in self.monitor if m.nome == self.v_mon.get()), None) or (self.monitor[0] if self.monitor else None)
        if mon is None:
            self.l_nota.config(text="Non riesco a leggere l'area dello schermo.")
            return
        esiti = C.disponi(self.backend, gruppo, self.v_lay.get(), mon.area, self.app.d.client_scarto)
        sov = self._sovrapposte(esiti)
        fuori = sum(1 for c in self.clienti if c.pid in self.esclusi)
        base = (f"{len(esiti)} finestre disposte ({self.v_lay.get()}, {mon.nome})."
                + (f" {fuori} escluse: non toccate." if fuori else "")
                + (" Alcune si sovrappongono: la dimensione dei client è fissa e non entrano tutte."
                   if sov and self.v_lay.get() == "Griglia" else ""))
        self.l_nota.config(text=base)
        self.root.after(500, lambda: self._verifica_posizioni(esiti, base))

    def _verifica_posizioni(self, esiti, base):
        """Rilegge le finestre e controlla che siano davvero dove dovevano andare."""
        try:
            ora = {c.hwnd: c for c in self.backend.elenco()}
        except Exception:
            return
        ko = [c for c, (x, y), _ok, _e in esiti
              if c.hwnd in ora and (abs(ora[c.hwnd].rect[0] - x) > 3 or abs(ora[c.hwnd].rect[1] - y) > 3)]
        self.aggiorna()
        if ko:
            codici = sorted({e for _c, _p, ok, e in esiti if not ok and e})
            extra = f" (codice Windows {', '.join(map(str, codici))})" if codici else ""
            self._avviso_permessi(f"{len(ko)} su {len(esiti)} finestre non si sono spostate{extra}.")
        else:
            self.l_nota.config(text=base + " ✓ posizioni verificate.")

    @staticmethod
    def _sovrapposte(esiti):
        r = [(p[0], p[1], p[0] + c.dim[0], p[1] + c.dim[1]) for c, p, *_ in esiti]
        for i in range(len(r)):
            for j in range(i + 1, len(r)):
                a, b = r[i], r[j]
                if a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]:
                    return True
        return False
