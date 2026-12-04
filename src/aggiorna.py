"""
Aggiornamento del programma dal repository GitHub pubblico.  Creato da xTheCrow.

Nel repository ci sono due file nella radice del ramo "main":
    version.json                  {"versione": "1.2.0", "zip": "metin2_suite_update.zip",
                                   "sha256": "...", "novita": ["..."], "richiede_installa": false}
    metin2_suite_update.zip       i file del programma (suite.py, app.py, okey/, ... nella radice)

Il pulsante Update confronta la versione, scarica lo zip, ne verifica l'impronta SHA-256 e la
sintassi dei file Python, fa una copia di sicurezza dei file attuali e li sostituisce. I dati
dell'utente (timer, storico, posizioni) stanno in %APPDATA%\\Metin2Suite e non vengono toccati.
Se qualcosa va storto i file vecchi vengono rimessi a posto.
"""
import hashlib
import io
import json
import os
import re
import shutil
import tempfile
import time
import urllib.request
import zipfile

HOST_AMMESSI = ("raw.githubusercontent.com",)
RAMO = "main"
MAX_ZIP = 60 * 1024 * 1024
MAX_DECOMPRESSO = 150 * 1024 * 1024
TIMEOUT = 20
# solo per i test in locale (variabile d'ambiente impostata a mano): non serve all'uso normale
BASE_TEST = os.environ.get("M2S_UPDATE_BASE", "")


class ErroreAggiornamento(Exception):
    pass


def normalizza_repo(testo):
    """'https://github.com/utente/repo(.git)' o 'utente/repo' -> 'utente/repo'; altrimenti None."""
    t = (testo or "").strip()
    t = re.sub(r"^https?://(www\.)?github\.com/", "", t, flags=re.I)
    t = re.sub(r"\.git$", "", t).strip("/")
    m = re.fullmatch(r"([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)", t)
    return f"{m.group(1)}/{m.group(2)}" if m else None


def url_base(repo):
    if BASE_TEST:
        return BASE_TEST.rstrip("/")
    return f"https://raw.githubusercontent.com/{repo}/{RAMO}"


def _scarica(url, massimo):
    if not BASE_TEST:
        host = re.match(r"https://([^/]+)/", url)
        if not host or host.group(1) not in HOST_AMMESSI:
            raise ErroreAggiornamento("indirizzo non consentito")
    req = urllib.request.Request(url, headers={"User-Agent": "Metin2Suite-updater",
                                               "Cache-Control": "no-cache"})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            dati = r.read(massimo + 1)
    except Exception as e:                                   # noqa
        raise ErroreAggiornamento(f"download non riuscito ({e})") from None
    if len(dati) > massimo:
        raise ErroreAggiornamento("file troppo grande")
    return dati


def versione_tuple(v):
    try:
        return tuple(int(x) for x in str(v).strip().lstrip("vV").split("."))
    except ValueError:
        raise ErroreAggiornamento(f"numero di versione non valido: {v!r}") from None


def leggi_remoto(repo):
    """Legge version.json dal repository. Restituisce il dizionario o solleva ErroreAggiornamento."""
    dati = _scarica(f"{url_base(repo)}/version.json?t={int(time.time())}", 200_000)
    try:
        info = json.loads(dati.decode("utf-8"))
        versione_tuple(info["versione"])
        info["zip"] = os.path.basename(info.get("zip") or "metin2_suite_update.zip")
        return info
    except ErroreAggiornamento:
        raise
    except Exception:
        raise ErroreAggiornamento("version.json non valido") from None


def piu_nuova(info, attuale):
    return versione_tuple(info["versione"]) > versione_tuple(attuale)


# ---------------------------------------------------------------------------
def _estrai_sicuro(zf, dest):
    totale = 0
    base = os.path.realpath(dest)
    for zi in zf.infolist():
        nome = zi.filename.replace("\\", "/")
        if zi.is_dir():
            continue
        if nome.startswith("/") or re.match(r"^[A-Za-z]:", nome) or ".." in nome.split("/"):
            raise ErroreAggiornamento(f"percorso non valido nello zip: {nome}")
        if (zi.external_attr >> 16) & 0o170000 == 0o120000:
            raise ErroreAggiornamento("lo zip contiene collegamenti simbolici")
        totale += zi.file_size
        if totale > MAX_DECOMPRESSO:
            raise ErroreAggiornamento("zip troppo grande una volta estratto")
        out = os.path.realpath(os.path.join(dest, nome))
        if not out.startswith(base + os.sep):
            raise ErroreAggiornamento(f"percorso non valido nello zip: {nome}")
        os.makedirs(os.path.dirname(out), exist_ok=True)
        with zf.open(zi) as src, open(out, "wb") as dst:
            shutil.copyfileobj(src, dst)


def _controlla_sintassi(cartella):
    for radice, _, files in os.walk(cartella):
        for f in files:
            if f.endswith(".py"):
                p = os.path.join(radice, f)
                with open(p, "rb") as fh:
                    try:
                        compile(fh.read(), p, "exec")
                    except SyntaxError as e:
                        raise ErroreAggiornamento(f"errore di sintassi in {f}: {e.msg}") from None


def _file_programma(cartella):
    """Elenco (relativo) dei file che fanno parte del programma in `cartella`."""
    out = []
    for radice, dirs, files in os.walk(cartella):
        dirs[:] = [d for d in dirs if d not in ("__pycache__", "_backup", "log", "dist", "build")]
        for f in files:
            if f.endswith((".pyc", ".log")):
                continue
            out.append(os.path.relpath(os.path.join(radice, f), cartella))
    return out


def installa(repo, info, cartella_prog, versione_attuale, progresso=lambda testo: None):
    """Scarica, verifica e sostituisce i file. Restituisce la cartella di backup."""
    progresso("Scarico il pacchetto…")
    dati = _scarica(f"{url_base(repo)}/{info['zip']}?t={int(time.time())}", MAX_ZIP)
    atteso = str(info.get("sha256", "")).lower().strip()
    if not re.fullmatch(r"[0-9a-f]{64}", atteso):
        raise ErroreAggiornamento("version.json non contiene l'impronta SHA-256 del pacchetto")
    if hashlib.sha256(dati).hexdigest() != atteso:
        raise ErroreAggiornamento("impronta SHA-256 diversa da quella attesa: pacchetto non valido")
    progresso("Controllo il pacchetto…")
    tmp = tempfile.mkdtemp(prefix="m2s_upd_")
    try:
        try:
            with zipfile.ZipFile(io.BytesIO(dati)) as zf:
                _estrai_sicuro(zf, tmp)
        except zipfile.BadZipFile:
            raise ErroreAggiornamento("lo zip e' danneggiato") from None
        for obbligatorio in ("suite.py", "app.py"):
            if not os.path.exists(os.path.join(tmp, obbligatorio)):
                raise ErroreAggiornamento(f"nello zip manca {obbligatorio}")
        _controlla_sintassi(tmp)

        progresso("Salvo i file attuali…")
        backup = os.path.join(cartella_prog, "_backup", f"v{versione_attuale}_{time.strftime('%Y%m%d_%H%M%S')}")
        vecchi = _file_programma(cartella_prog)
        for rel in vecchi:
            os.makedirs(os.path.dirname(os.path.join(backup, rel)), exist_ok=True)
            shutil.copy2(os.path.join(cartella_prog, rel), os.path.join(backup, rel))
        _pulisci_backup(os.path.join(cartella_prog, "_backup"))

        progresso("Installo i nuovi file…")
        nuovi = _file_programma(tmp)
        scritti = []
        try:
            for rel in nuovi:
                dest = os.path.join(cartella_prog, rel)
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                shutil.copy2(os.path.join(tmp, rel), dest)
                scritti.append(rel)
        except Exception as e:                               # noqa
            for rel in scritti:                              # rimette a posto
                b = os.path.join(backup, rel)
                d = os.path.join(cartella_prog, rel)
                if os.path.exists(b):
                    shutil.copy2(b, d)
                elif os.path.exists(d):
                    os.remove(d)
            raise ErroreAggiornamento(f"installazione fallita, ripristinata la versione precedente ({e})") from None
        return backup
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _pulisci_backup(cartella, tieni=3):
    try:
        voci = sorted(d for d in os.listdir(cartella) if os.path.isdir(os.path.join(cartella, d)))
        for d in voci[:-tieni]:
            shutil.rmtree(os.path.join(cartella, d), ignore_errors=True)
    except OSError:
        pass


def ripristina(backup, cartella_prog):
    """Rimette i file di un backup (usato dal pulsante 'torna alla versione precedente')."""
    for rel in _file_programma(backup):
        dest = os.path.join(cartella_prog, rel)
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        shutil.copy2(os.path.join(backup, rel), dest)
