"""Gestione dei client di Metin2 aperti (solo Windows): elenco da finestra -> PID/processo, terminazione,
disposizione (griglia, cascata, ventaglio), minimizza / ripristina.

Non invia mai input al gioco: usa solo le API di gestione delle finestre di Windows. Le dimensioni delle
finestre non vengono mai modificate (sono fisse nel client): le finestre vengono solo spostate.

La parte "logica" (calcolo delle posizioni) e' pura e verificabile su qualsiasi sistema; la parte Windows e'
isolata nella classe Win32, sostituibile da un finto backend per i test.
"""
import math
import os
import sys
from dataclasses import dataclass, field

# --------------------------------------------------------------------------------------
# Logica di disposizione (pura)
# --------------------------------------------------------------------------------------


def _passo(totale, dim, n):
    """Distanza tra l'inizio di due elementi consecutivi: dim se entrano tutti, altrimenti sovrapposti."""
    if n <= 1:
        return 0
    if n * dim <= totale:
        return dim
    return max(0, (totale - dim) / (n - 1))


def layout_griglia(sizes, area, forza_colonne=None):
    """Griglia con celle grandi quanto la finestra piu' grande. Se non entrano senza sovrapporsi, le righe e le
    colonne si sovrappongono quanto serve (l'ultima della riga / colonna resta sempre interamente visibile).
    sizes: [(w, h)], area: (x, y, w, h) -> [(x, y)] nello stesso ordine di sizes."""
    n = len(sizes)
    if n == 0:
        return []
    ax, ay, aw, ah = area
    W = max(s[0] for s in sizes)
    H = max(s[1] for s in sizes)
    migliore = None
    for cols in ([forza_colonne] if forza_colonne else range(1, n + 1)):
        rows = math.ceil(n / cols)
        ox = max(0.0, (cols * W - aw) / (cols * W))
        oy = max(0.0, (rows * H - ah) / (rows * H))
        chiave = (max(ox, oy), ox + oy, cols * rows - n, cols)
        if migliore is None or chiave < migliore[0]:
            migliore = (chiave, cols, rows)
    _, cols, rows = migliore
    sx, sy = _passo(aw, W, cols), _passo(ah, H, rows)
    blocco_w = (cols - 1) * sx + W
    blocco_h = (rows - 1) * sy + H
    x0 = ax + max(0, (aw - blocco_w) // 2)
    y0 = ay + max(0, (ah - blocco_h) // 2)
    return [(int(round(x0 + (i % cols) * sx)), int(round(y0 + (i // cols) * sy))) for i in range(n)]


def layout_cascata(sizes, area, angolo="alto-sx", margine=(0, 0), passo=(88, 29)):
    """Cascata da un angolo dello schermo, con margine e passo (x, y); il passo si riduce se non entrano tutte."""
    from ventaglio import calcola
    return calcola(sizes, area, angolo, margine, passo)[0]


def layout_ventaglio(sizes, area, arco=40):  # fila ad arco (le laterali piu' in basso)
    """Una fila orizzontale sovrapposta, con la finestra centrale piu' in alto e le laterali piu' in basso
    (come le carte in mano): si vede sempre una striscia di ognuna."""
    n = len(sizes)
    if n == 0:
        return []
    ax, ay, aw, ah = area
    W = max(s[0] for s in sizes)
    H = max(s[1] for s in sizes)
    sx = _passo(aw, W, n)
    blocco_w = (n - 1) * sx + W
    x0 = ax + max(0, (aw - blocco_w) // 2)
    arco = max(0, min(arco, ah - H))
    out = []
    for i in range(n):
        t = 0.5 if n == 1 else i / (n - 1)
        out.append((int(round(x0 + i * sx)), int(round(ay + ((2 * t - 1) ** 2) * arco))))
    return out


LAYOUT = {"Griglia": layout_griglia, "Cascata": layout_cascata, "Ventaglio": layout_ventaglio}


# --------------------------------------------------------------------------------------
# Dati e backend
# --------------------------------------------------------------------------------------

@dataclass
class Client:
    hwnd: int
    pid: int
    processo: str
    titolo: str
    rect: tuple = (0, 0, 0, 0)          # left, top, right, bottom
    minimizzata: bool = False
    non_risponde: bool = False
    avvio: float = 0.0                  # istante di creazione del processo (per ordinare per "apertura")
    elevato: bool = False               # processo avviato come amministratore (o con permessi che non possiamo leggere)

    @property
    def dim(self):
        return (self.rect[2] - self.rect[0], self.rect[3] - self.rect[1])


@dataclass
class Monitor:
    nome: str
    area: tuple                         # area di lavoro (x, y, w, h), senza barra delle applicazioni
    primario: bool = False


class Win32:
    """Backend reale (ctypes). Usabile solo su Windows."""

    SW_MINIMIZE, SW_RESTORE = 6, 9
    SWP_NOSIZE, SWP_NOZORDER, SWP_NOACTIVATE, SWP_SHOWWINDOW = 0x1, 0x4, 0x10, 0x40
    PROCESS_TERMINATE, PROCESS_QUERY_LIMITED = 0x1, 0x1000

    def __init__(self):
        import ctypes
        from ctypes import wintypes
        self.ct, self.wt = ctypes, wintypes
        self.u = ctypes.WinDLL("user32", use_last_error=True)
        self.k = ctypes.WinDLL("kernel32", use_last_error=True)
        u, k = self.u, self.k
        u.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        u.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
        u.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                   ctypes.c_int, wintypes.UINT]
        u.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        u.IsWindowVisible.argtypes = [wintypes.HWND]
        u.IsIconic.argtypes = [wintypes.HWND]
        u.IsHungAppWindow.argtypes = [wintypes.HWND]
        u.GetForegroundWindow.restype = wintypes.HWND
        u.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
        u.SetForegroundWindow.argtypes = [wintypes.HWND]
        u.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
        k.OpenProcess.restype = wintypes.HANDLE
        k.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        k.CloseHandle.argtypes = [wintypes.HANDLE]
        k.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
        k.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                                 ctypes.POINTER(wintypes.DWORD)]
        k.GetProcessTimes.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(wintypes.FILETIME)] * 4

    def elevato(self, pid):
        """True se il processo gira come amministratore. Se non riusciamo nemmeno ad aprirne il token
        (accesso negato) lo consideriamo elevato: significa che ha permessi piu' alti dei nostri."""
        ct, wt = self.ct, self.wt
        adv = ct.WinDLL("advapi32", use_last_error=True)
        adv.OpenProcessToken.argtypes = [wt.HANDLE, wt.DWORD, ct.POINTER(wt.HANDLE)]
        adv.GetTokenInformation.argtypes = [wt.HANDLE, ct.c_int, ct.c_void_p, wt.DWORD, ct.POINTER(wt.DWORD)]
        h = self.k.OpenProcess(self.PROCESS_QUERY_LIMITED, False, pid)
        if not h:
            return True
        try:
            tok = wt.HANDLE()
            if not adv.OpenProcessToken(h, 0x8, ct.byref(tok)):          # TOKEN_QUERY
                return True
            try:
                el, n = wt.DWORD(0), wt.DWORD(0)
                if adv.GetTokenInformation(tok, 20, ct.byref(el), ct.sizeof(el), ct.byref(n)):   # TokenElevation
                    return bool(el.value)
                return False
            finally:
                self.k.CloseHandle(tok)
        finally:
            self.k.CloseHandle(h)

    # -- finestre -----------------------------------------------------------------------
    def _nome_processo(self, pid):
        h = self.k.OpenProcess(self.PROCESS_QUERY_LIMITED, False, pid)
        if not h:
            return "", 0.0
        try:
            buf = self.ct.create_unicode_buffer(1024)
            n = self.wt.DWORD(1024)
            nome = os.path.basename(buf.value) if self.k.QueryFullProcessImageNameW(h, 0, buf, self.ct.byref(n)) else ""
            ft = [self.wt.FILETIME() for _ in range(4)]
            avvio = 0.0
            if self.k.GetProcessTimes(h, *[self.ct.byref(f) for f in ft]):
                avvio = ((ft[0].dwHighDateTime << 32) | ft[0].dwLowDateTime) / 1e7
            return nome, avvio
        finally:
            self.k.CloseHandle(h)

    def elenco(self):
        """Tutte le finestre principali visibili (senza proprietario) con titolo."""
        ct, wt, u = self.ct, self.wt, self.u
        trovate = []

        @ct.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
        def cb(hwnd, _l):
            if not u.IsWindowVisible(hwnd) and not u.IsIconic(hwnd):
                return True
            if u.GetWindow(hwnd, 4):                  # GW_OWNER: finestre secondarie escluse
                return True
            buf = ct.create_unicode_buffer(256)
            u.GetWindowTextW(hwnd, buf, 256)
            if not buf.value:
                return True
            pid = wt.DWORD()
            u.GetWindowThreadProcessId(hwnd, ct.byref(pid))
            r = wt.RECT()
            u.GetWindowRect(hwnd, ct.byref(r))
            trovate.append((hwnd, pid.value, buf.value, (r.left, r.top, r.right, r.bottom),
                            bool(u.IsIconic(hwnd)), bool(u.IsHungAppWindow(hwnd))))
            return True

        u.EnumWindows(cb, 0)
        cache = {}
        out = []
        for hwnd, pid, titolo, rect, ico, hung in trovate:
            if pid not in cache:
                cache[pid] = self._nome_processo(pid)
            nome, avvio = cache[pid]
            out.append(Client(hwnd, pid, nome, titolo, rect, ico, hung, avvio))
        # l'elevazione serve solo per i candidati client (evita centinaia di chiamate inutili)
        el = {}
        for c in out:
            if c.processo.lower().startswith("metin2") or not c.processo:
                if c.pid not in el:
                    try:
                        el[c.pid] = self.elevato(c.pid)
                    except Exception:
                        el[c.pid] = False
                c.elevato = el[c.pid]
        return out

    def monitor(self):
        ct, wt, u = self.ct, self.wt, self.u

        class MONITORINFO(ct.Structure):
            _fields_ = [("cbSize", wt.DWORD), ("rcMonitor", wt.RECT), ("rcWork", wt.RECT), ("dwFlags", wt.DWORD)]

        res = []

        @ct.WINFUNCTYPE(wt.BOOL, wt.HANDLE, wt.HDC, ct.POINTER(wt.RECT), wt.LPARAM)
        def cb(hmon, _hdc, _r, _l):
            mi = MONITORINFO()
            mi.cbSize = ct.sizeof(MONITORINFO)
            u.GetMonitorInfoW(hmon, ct.byref(mi))
            w = mi.rcWork
            res.append((bool(mi.dwFlags & 1), (w.left, w.top, w.right - w.left, w.bottom - w.top)))
            return True

        u.EnumDisplayMonitors(None, None, cb, 0)
        res.sort(key=lambda t: (not t[0], t[1][0], t[1][1]))
        return [Monitor(f"Schermo {i + 1}" + (" (principale)" if p else ""), a, p) for i, (p, a) in enumerate(res)]

    # -- azioni -------------------------------------------------------------------------
    # Ogni azione restituisce (ok, codice_errore_windows). Errore 5 = accesso negato: succede quando il client gira
    # come amministratore e la suite no (Windows non lascia una finestra normale comandare una "elevata").
    SW_FORCEMINIMIZE, SWP_ASYNCWINDOWPOS = 11, 0x4000

    def _esito(self, ok):
        return bool(ok), (0 if ok else self.ct.get_last_error())

    def prepara(self, hwnd):
        """Se la finestra e' minimizzata o massimizzata la riporta alla dimensione normale; restituisce il rettangolo."""
        self.u.IsZoomed.argtypes = [self.wt.HWND]
        if self.u.IsIconic(hwnd) or self.u.IsZoomed(hwnd):
            self.u.ShowWindow(hwnd, self.SW_RESTORE)
        r = self.wt.RECT()
        if self.u.GetWindowRect(hwnd, self.ct.byref(r)):
            return (r.left, r.top, r.right, r.bottom)
        return None

    def sposta(self, hwnd, x, y, in_primo_piano=True):
        flag = self.SWP_NOSIZE | self.SWP_NOACTIVATE | self.SWP_SHOWWINDOW | self.SWP_ASYNCWINDOWPOS
        if not in_primo_piano:
            flag |= self.SWP_NOZORDER
        self.ct.set_last_error(0)
        # HWND_TOP = 0: in cima; chiamando in ordine, le ultime restano sopra
        return self._esito(self.u.SetWindowPos(hwnd, 0, int(x), int(y), 0, 0, flag))

    def porta_in_cima(self, hwnd):
        """Alza la finestra in cima allo z-order, in modo sincrono (senza attivarla): chiamata in ordine sulle
        finestre, l'ultima resta sopra. Lo spostamento asincrono non garantisce l'ordine tra processi diversi."""
        flag = self.SWP_NOSIZE | 0x2 | self.SWP_NOACTIVATE            # SWP_NOMOVE = 0x2
        return self._esito(self.u.SetWindowPos(hwnd, 0, 0, 0, 0, 0, flag))

    def minimizza(self, hwnd):
        self.ct.set_last_error(0)
        self.u.ShowWindow(hwnd, self.SW_FORCEMINIMIZE)
        return self._esito(self.u.IsIconic(hwnd) or self.ct.get_last_error() == 0)

    def ripristina(self, hwnd):
        self.ct.set_last_error(0)
        self.u.ShowWindow(hwnd, self.SW_RESTORE)
        return self._esito(not self.u.IsIconic(hwnd))

    def primo_piano(self, hwnd):
        if self.u.IsIconic(hwnd):
            self.u.ShowWindow(hwnd, self.SW_RESTORE)
        self.u.SetForegroundWindow(hwnd)

    def bordi_visibili(self, hwnd):
        """Rettangolo (x, y, w, h) della finestra senza i bordi invisibili di Windows 10/11 (per disegnarvi una cornice)."""
        r = self.wt.RECT()
        try:
            if self.ct.windll.dwmapi.DwmGetWindowAttribute(self.wt.HWND(hwnd), 9, self.ct.byref(r), self.ct.sizeof(r)) == 0:
                return r.left, r.top, r.right - r.left, r.bottom - r.top
        except Exception:
            pass
        if self.u.GetWindowRect(hwnd, self.ct.byref(r)):
            return r.left, r.top, r.right - r.left, r.bottom - r.top
        return None

    def finestra_attiva(self):
        return self.u.GetForegroundWindow() or 0

    def termina(self, pid):
        """True se il processo e' stato terminato."""
        h = self.k.OpenProcess(self.PROCESS_TERMINATE, False, pid)
        if not h:
            return False
        try:
            return bool(self.k.TerminateProcess(h, 1))
        finally:
            self.k.CloseHandle(h)

    def sono_admin(self):
        try:
            return bool(self.ct.windll.shell32.IsUserAnAdmin())
        except Exception:
            return False

    def riavvia_come_admin(self):
        """Rilancia la suite con la richiesta UAC. True se la richiesta e' partita."""
        import sys as _s
        params = " ".join(f'"{a}"' for a in _s.argv)
        r = self.ct.windll.shell32.ShellExecuteW(None, "runas", _s.executable, params, None, 1)
        return r > 32


# --------------------------------------------------------------------------------------
# Operazioni di alto livello (indipendenti dal backend)
# --------------------------------------------------------------------------------------

def filtra(finestre, exe, titolo="METIN2"):
    """Le finestre del processo indicato (nome del file, senza distinzione maiuscole/minuscole).
    Se Windows non lascia leggere il nome del processo (client avviato come amministratore, protezioni anti-cheat),
    ripiega sul titolo della finestra, ma solo per le finestre di cui il nome del processo e' illeggibile:
    cosi' un browser con "metin2" nel titolo non viene mai scambiato per un client."""
    exe = (exe or "").strip().lower()
    titolo = (titolo or "").strip().lower()
    out = []
    for c in finestre:
        if exe and c.processo.lower() == exe:
            out.append(c)
        elif not c.processo and titolo and titolo in c.titolo.lower():
            out.append(c)
    return out


def rileva_exe(finestre, titolo="metin2", escludi_pid=None):
    """Nome del processo del client. Prima cerca le finestre il cui titolo e' ESATTAMENTE «METIN2» (cosi' non si
    confonde con la suite stessa, un browser o una guida con "Metin2" nel titolo); poi quelle che lo contengono.
    None se non c'e' o se resta ambiguo."""
    t = titolo.lower()
    for ok in (lambda c: c.titolo.strip().lower() == t, lambda c: t in c.titolo.lower()):
        nomi = {c.processo for c in finestre if ok(c) and c.processo and c.pid != escludi_pid}
        if len(nomi) == 1:
            return nomi.pop()
        if len(nomi) > 1 or any(ok(c) and not c.processo for c in finestre):
            return None            # ambiguo, oppure c'e' un client con processo illeggibile: non indovinare
    return None


def finestre_titolo(finestre, titolo="metin2"):
    return [c for c in finestre if titolo.lower() in c.titolo.lower()]


def ordina(clienti, chiave, manuale=()):
    if chiave == "Manuale":                        # l'ordine scelto con le frecce; i nuovi in coda per apertura
        pos = {h: i for i, h in enumerate(manuale)}
        return sorted(clienti, key=lambda c: (pos.get(c.hwnd, len(pos)), c.avvio, c.pid))
    if chiave == "Apertura":
        return sorted(clienti, key=lambda c: (c.avvio, c.pid))
    if chiave == "PID":
        return sorted(clienti, key=lambda c: c.pid)
    if chiave == "Posizione":                      # dall'alto in basso e da sinistra a destra
        return sorted(clienti, key=lambda c: (round(c.rect[1] / 50), c.rect[0]))
    return list(clienti)


def _ok(r):
    return r[0] if isinstance(r, tuple) else bool(r)


def _err(r):
    return r[1] if isinstance(r, tuple) else 0


def file_posizioni():
    base = os.environ.get("M2S_DATA") or os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "Metin2Suite")
    os.makedirs(base, exist_ok=True)
    return os.path.join(base, "ventaglio_prima.json")


def salva_posizioni(clienti):
    """Memorizza dove sono le finestre adesso, per poterle rimettere con ripristina_posizioni()."""
    import json
    try:
        with open(file_posizioni(), "w", encoding="utf-8") as f:
            json.dump({str(c.hwnd): [c.rect[0], c.rect[1]] for c in clienti}, f)
    except OSError:
        pass


def ripristina_posizioni(backend):
    """Rimette le finestre dove erano prima dell'ultima disposizione. Restituisce (rimesse, rifiutate, salvate)."""
    import json
    try:
        with open(file_posizioni(), encoding="utf-8") as f:
            prima = json.load(f)
    except (OSError, ValueError):
        return 0, 0, 0
    vive = {c.hwnd for c in backend.elenco()}
    rimesse = rifiutate = 0
    for h, (x, y) in prima.items():
        if int(h) not in vive:
            continue
        if _ok(backend.sposta(int(h), x, y, in_primo_piano=False)):
            rimesse += 1
        else:
            rifiutate += 1
    return rimesse, rifiutate, len(prima)


def disponi(backend, clienti, nome_layout, area, opz=None):
    """Sposta (senza ridimensionare) le finestre secondo il layout. Prima riporta a dimensione normale quelle
    minimizzate o massimizzate e rilegge la loro dimensione, e salva le posizioni di partenza (per Ripristina).
    opz: angolo, margine, passo (per la cascata) e davanti = "ultimo" | "primo" (quale finestra sta in cima:
    con "primo" restano scoperte le barre in basso, con "ultimo" quelle del titolo).
    Restituisce [(client, (x, y), ok, errore)]."""
    opz = opz or {}
    prepara = getattr(backend, "prepara", None)
    if prepara:
        for c in clienti:
            r = prepara(c.hwnd)
            if r:
                c.rect, c.minimizzata = r, False
    salva_posizioni(clienti)
    # Windows 10/11 aggiunge attorno alle finestre bordi invisibili di qualche pixel: calcolo la disposizione sui
    # bordi VISIBILI (margine 0 = finestra attaccata all'angolo, passo = distanza fra i bordi che si vedono) e poi
    # sposto il rettangolo vero della finestra della stessa differenza.
    vis = getattr(backend, "bordi_visibili", None)
    sizes, scarti = [], []
    for c in clienti:
        w, h = c.dim
        ox = oy = 0
        if vis:
            try:
                b = vis(c.hwnd)
            except Exception:                                # noqa
                b = None
            if b and b[2] > 0 and b[3] > 0:
                dx, dy = b[0] - c.rect[0], b[1] - c.rect[1]
                if 0 <= dx <= 20 and 0 <= dy <= 20:          # valori sensati: altrimenti ignoro
                    ox, oy, w, h = dx, dy, b[2], b[3]
        sizes.append((w, h))
        scarti.append((ox, oy))
    if nome_layout == "Cascata":
        pos = layout_cascata(sizes, area, opz.get("angolo", "alto-sx"), opz.get("margine", (0, 0)),
                             opz.get("passo", (88, 29)))
    else:
        pos = LAYOUT[nome_layout](sizes, area)
    esiti = []
    for c, (x, y), (ox, oy) in zip(clienti, pos, scarti):
        x, y = x - ox, y - oy
        r = backend.sposta(c.hwnd, x, y, in_primo_piano=False)
        esiti.append((c, (x, y), _ok(r), _err(r)))
    # seconda passata, a spostamenti finiti: ordine di sovrapposizione deterministico
    alza = getattr(backend, "porta_in_cima", None)
    if alza:
        import time
        time.sleep(0.25)
        ordine = [e[0] for e in esiti]
        if nome_layout == "Cascata" and opz.get("davanti") == "primo":
            ordine.reverse()                      # il primo (nell'angolo) resta davanti a tutti
        for c in ordine:
            if not c.non_risponde:
                alza(c.hwnd)
    return esiti


def crea_backend():
    return Win32() if sys.platform == "win32" else None
