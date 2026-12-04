"""
Prepara una nuova versione:   python rilascia.py 1.2.0 "novita 1" "novita 2" [--richiede-installa]
  - scrive VERSIONE in src/app.py
  - crea metin2_suite_update.zip (file del programma nella radice dello zip)
  - scrive version.json con versione, SHA-256 e novita'
Poi basta pubblicare (git push) version.json + metin2_suite_update.zip + src/.
"""
import hashlib, json, os, re, sys, zipfile

QUI = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(QUI, "src")
ESCLUDI_DIR = {"__pycache__", "_backup", "log", "dist", "build"}


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if not args or not re.fullmatch(r"\d+(\.\d+){1,3}", args[0]):
        raise SystemExit(__doc__)
    versione, novita = args[0], args[1:]
    p = os.path.join(SRC, "app.py")
    s = open(p, encoding="utf-8").read()
    s, n = re.subn(r'^VERSIONE = "[^"]*"', f'VERSIONE = "{versione}"', s, count=1, flags=re.M)
    assert n == 1, "VERSIONE non trovata in src/app.py"
    open(p, "w", encoding="utf-8").write(s)
    zpath = os.path.join(QUI, "metin2_suite_update.zip")
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        for radice, dirs, files in os.walk(SRC):
            dirs[:] = sorted(d for d in dirs if d not in ESCLUDI_DIR)
            for f in sorted(files):
                if f.endswith((".pyc", ".log")):
                    continue
                full = os.path.join(radice, f)
                z.write(full, os.path.relpath(full, SRC).replace(os.sep, "/"))
    sha = hashlib.sha256(open(zpath, "rb").read()).hexdigest()
    info = {"versione": versione, "zip": "metin2_suite_update.zip", "sha256": sha, "novita": novita,
            "richiede_installa": "--richiede-installa" in sys.argv}
    json.dump(info, open(os.path.join(QUI, "version.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print("versione", versione, "sha256", sha[:16], "…", os.path.getsize(zpath), "byte")


if __name__ == "__main__":
    main()
