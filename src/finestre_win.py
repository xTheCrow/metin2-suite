"""Funzioni di Windows per spostare e ordinare le finestre dei client (scheda Ventaglio). Metin2 Suite.

Solo gestione delle finestre (posizione, ordine di sovrapposizione, finestra attiva, permessi): nessun input
verso il gioco. Su sistemi diversi da Windows le funzioni non sono disponibili (si importa senza errori,
ma user32 non esiste): i test usano un modulo finto con la stessa interfaccia.
"""
import ctypes
import subprocess
import sys
import time
from ctypes import wintypes

WIN = sys.platform == "win32"
SW_RESTORE = 9
SWP_NOSIZE, SWP_NOMOVE, SWP_NOZORDER, SWP_NOACTIVATE, SWP_NOOWNERZORDER = 0x1, 0x2, 0x4, 0x10, 0x200
HWND_TOP = 0
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
TOKEN_QUERY, TOKEN_ELEVATION = 0x8, 20

if WIN:
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    user32.IsWindow.argtypes = [wintypes.HWND]
    user32.IsIconic.argtypes = [wintypes.HWND]
    user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                    ctypes.c_int, wintypes.UINT]
    user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
    user32.MonitorFromWindow.restype = wintypes.HANDLE
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    user32.BringWindowToTop.argtypes = [wintypes.HWND]
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    user32.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    advapi32.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
    advapi32.GetTokenInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD,
                                             ctypes.POINTER(wintypes.DWORD)]


class _MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT),
                ("dwFlags", wintypes.DWORD)]


def esiste(hwnd):
    return bool(user32.IsWindow(hwnd))


def rettangolo_finestra(hwnd):
    """(x, y, w, h) della finestra intera (bordo e titolo compresi), o None."""
    r = wintypes.RECT()
    if not user32.GetWindowRect(hwnd, ctypes.byref(r)):
        return None
    return r.left, r.top, r.right - r.left, r.bottom - r.top


def bordi_visibili(hwnd):
    """Come rettangolo_finestra ma senza i bordi invisibili di Windows 10/11 (per disegnare una cornice)."""
    r = wintypes.RECT()
    try:
        if ctypes.windll.dwmapi.DwmGetWindowAttribute(wintypes.HWND(hwnd), 9, ctypes.byref(r), ctypes.sizeof(r)) == 0:
            return r.left, r.top, r.right - r.left, r.bottom - r.top
    except Exception:
        pass
    return rettangolo_finestra(hwnd)


def area_lavoro(hwnd):
    """(x, y, w, h) dello schermo su cui sta la finestra, esclusa la barra delle applicazioni."""
    mi = _MONITORINFO()
    mi.cbSize = ctypes.sizeof(_MONITORINFO)
    user32.GetMonitorInfoW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_MONITORINFO)]
    if not user32.GetMonitorInfoW(user32.MonitorFromWindow(hwnd, 2), ctypes.byref(mi)):  # 2 = il piu' vicino
        return 0, 0, user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)
    r = mi.rcWork
    return r.left, r.top, r.right - r.left, r.bottom - r.top


def sposta(hwnd, x, y):
    """Sposta la finestra senza cambiarne dimensione, ordine o finestra attiva. False se negato."""
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, SW_RESTORE)
    return bool(user32.SetWindowPos(hwnd, None, int(x), int(y), 0, 0,
                                    SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE | SWP_NOOWNERZORDER))


def metti_in_ordine(hwnds):
    """Impila le finestre: la prima davanti a tutte, poi le altre una dietro l'altra, senza cambiare la finestra
    attiva. Restituisce quante ne ha sistemate."""
    fatte, prima = 0, None
    for h in hwnds:
        dopo = HWND_TOP if prima is None else prima
        if user32.SetWindowPos(h, dopo, 0, 0, 0, 0, SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE | SWP_NOOWNERZORDER):
            fatte += 1
        prima = h
    return fatte


def ordine_per_altezza(hwnds):
    """Ordine del ventaglio: la finestra piu' in alto davanti (a parita', la piu' a sinistra): cosi' la barra in
    basso (vita/mana) di ogni client resta scoperta."""
    pos = {h: rettangolo_finestra(h) for h in hwnds}
    return sorted((h for h in hwnds if pos[h]), key=lambda h: (pos[h][1], pos[h][0]))


def porta_davanti(hwnd):
    """Porta una finestra in primo piano per riconoscerla (non la sposta). True se riuscito."""
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, SW_RESTORE)
        time.sleep(0.2)
    io = kernel32.GetCurrentThreadId()
    for _ in range(4):
        if user32.GetForegroundWindow() == hwnd:
            return True
        fg = user32.GetForegroundWindow()
        suo = user32.GetWindowThreadProcessId(fg, None) if fg else 0
        tgt = user32.GetWindowThreadProcessId(hwnd, None)
        a1 = bool(suo and suo != io and user32.AttachThreadInput(io, suo, True))
        a2 = bool(tgt and tgt != io and user32.AttachThreadInput(io, tgt, True))
        try:
            user32.BringWindowToTop(hwnd)
            user32.SetForegroundWindow(hwnd)
        finally:
            if a1:
                user32.AttachThreadInput(io, suo, False)
            if a2:
                user32.AttachThreadInput(io, tgt, False)
        time.sleep(0.15)
    return user32.GetForegroundWindow() == hwnd


# -- permessi -----------------------------------------------------------------------------
def io_admin():
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def processo_elevato(hwnd):
    """True se il processo della finestra gira come amministratore (None se non si sa)."""
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    hp = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
    if not hp:
        return None
    tok = wintypes.HANDLE()
    try:
        if not advapi32.OpenProcessToken(hp, TOKEN_QUERY, ctypes.byref(tok)):
            return None
        e, n = wintypes.DWORD(), wintypes.DWORD()
        if not advapi32.GetTokenInformation(tok, TOKEN_ELEVATION, ctypes.byref(e), 4, ctypes.byref(n)):
            return None
        return bool(e.value)
    finally:
        if tok:
            kernel32.CloseHandle(tok)
        kernel32.CloseHandle(hp)


class ProcessoElevato:
    """Programma avviato come amministratore (finestra UAC di Windows), con poll() come Popen."""

    def __init__(self, handle):
        self.h = handle

    def poll(self):
        r = ctypes.windll.kernel32.WaitForSingleObject(self.h, 0)
        if r == 0x102:                      # WAIT_TIMEOUT: ancora in corso
            return None
        ctypes.windll.kernel32.CloseHandle(self.h)
        return 0


def avvia_elevato(comando, cartella):
    """Avvia `comando` (lista) come amministratore. None se la richiesta UAC e' stata annullata."""
    class SEI(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("fMask", wintypes.ULONG), ("hwnd", wintypes.HWND),
                    ("lpVerb", wintypes.LPCWSTR), ("lpFile", wintypes.LPCWSTR),
                    ("lpParameters", wintypes.LPCWSTR), ("lpDirectory", wintypes.LPCWSTR),
                    ("nShow", ctypes.c_int), ("hInstApp", wintypes.HINSTANCE), ("lpIDList", ctypes.c_void_p),
                    ("lpClass", wintypes.LPCWSTR), ("hkeyClass", wintypes.HKEY), ("dwHotKey", wintypes.DWORD),
                    ("hIconOrMonitor", wintypes.HANDLE), ("hProcess", wintypes.HANDLE)]

    sei = SEI()
    sei.cbSize = ctypes.sizeof(SEI)
    sei.fMask = 0x00000040 | 0x00000100            # SEE_MASK_NOCLOSEPROCESS | SEE_MASK_NOASYNC
    sei.lpVerb, sei.lpFile = "runas", comando[0]
    sei.lpParameters = subprocess.list2cmdline(comando[1:])
    sei.lpDirectory, sei.nShow = cartella, 1
    f = ctypes.windll.shell32.ShellExecuteExW
    f.argtypes = [ctypes.POINTER(SEI)]
    if not f(ctypes.byref(sei)) or not sei.hProcess:
        return None
    return ProcessoElevato(sei.hProcess)
