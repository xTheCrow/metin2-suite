"""
Motore del Puzzle Pesca (Fishing Jigsaw) — soluzione ottima esatta.

Modello (da verificare con gli screenshot del gioco, vedi pezzi.json):
  * griglia 4 righe x 6 colonne = 24 celle;
  * ad ogni turno esce un pezzo a caso fra quelli elencati in pezzi.json (equiprobabili);
  * puoi piazzarlo dove vuoi (senza ruotarlo) oppure scartarlo; in entrambi i casi
    conta come 1 tentativo;
  * il baule dipende dai tentativi usati per riempire la griglia:
        <= 10 -> baule L,   11..24 -> baule M,   >= 25 -> baule S;
  * il Deluxe e' un secondo "baule": un clic ti da' il pezzo viola 2x3 (2 di altezza, 3 di
    lunghezza) che poi piazzi o scarti. Conta come una mossa (la "Quantita'" del gioco sale),
    verificato sugli screenshot: 32 pescate normali + 1 Deluxe = 33.

Il calcolo e' una programmazione dinamica esatta sugli stati (maschera delle celle
occupate) e sul numero k di Deluxe disponibili:
    W[k][t](stato) = probabilita' massima di riempire la griglia in al massimo t mosse.
A griglia ferma (nessun pezzo in mano) scegli fra pescare dal baule normale (pezzo a caso)
e usare un Deluxe (pezzo viola sicuro); con il pezzo in mano scegli dove piazzarlo o se scartarlo.
"""
import hashlib
import json
import os

import numpy as np

BASE = os.path.dirname(os.path.abspath(__file__))
FILE_PEZZI = os.path.join(BASE, "pezzi.json")
FILE_PRIMO = os.path.join(BASE, "primo_turno.json")
SOGLIA_L = 10          # tentativi massimi per il baule L
SOGLIA_M = 24          # tentativi massimi per il baule M


# ---------------------------------------------------------------------------
class Config:
    def __init__(self, path=FILE_PEZZI):
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        self.righe, self.colonne = d["griglia"]
        self.n = self.righe * self.colonne
        self.pieno = (1 << self.n) - 1
        self.nomi = list(d["pezzi"].keys())
        self.etichette = {k: d["pezzi"][k].get("etichetta", k) for k in self.nomi}
        self.celle = {k: [tuple(c) for c in d["pezzi"][k]["celle"]] for k in self.nomi}
        self.deluxe = [tuple(c) for c in d["deluxe"]["celle"]]
        self.hash = hashlib.sha1(json.dumps(
            [self.righe, self.colonne, self.celle, self.deluxe], sort_keys=True).encode()).hexdigest()[:12]
        self.pos = {k: self.posizioni(v) for k, v in self.celle.items()}
        self.pos_deluxe = self.posizioni(self.deluxe)

    def posizioni(self, celle):
        """Tutte le posizioni valide di una forma: lista di (maschera, (riga, colonna) di ancoraggio)."""
        h = max(r for r, _ in celle) + 1
        w = max(c for _, c in celle) + 1
        out = []
        for r0 in range(self.righe - h + 1):
            for c0 in range(self.colonne - w + 1):
                m = 0
                for r, c in celle:
                    m |= 1 << ((r0 + r) * self.colonne + (c0 + c))
                out.append((m, (r0, c0)))
        return out

    def celle_di(self, mask):
        return [(b // self.colonne, b % self.colonne) for b in range(self.n) if mask >> b & 1]


# ---------------------------------------------------------------------------
MAX_DELUXE = 4          # 4 Deluxe (6 celle) bastano gia' a riempire da soli le 24 celle


def _passo(prev, ids, pcs_per_pezzo, dtype):
    """Pescata normale: media sui pezzi del massimo fra scartare e piazzare."""
    new = np.zeros(prev.shape, dtype=np.float32)
    for pcs in pcs_per_pezzo:
        best = prev.copy()
        for pc in pcs:
            v = np.where((ids & pc) == 0, prev[ids | pc], 0)
            np.maximum(best, v, out=best)
        new += best
    new /= len(pcs_per_pezzo)
    return new.astype(dtype, copy=False)


def _passo_deluxe(src, ids, pcs_deluxe, dtype):
    """Uso di un Deluxe: piazzarlo ovunque (o scartarlo)."""
    best = src.copy()
    for pc in pcs_deluxe:
        v = np.where((ids & pc) == 0, src[ids | pc], 0)
        np.maximum(best, v, out=best)
    return best.astype(dtype, copy=False)


def _livello(prev_k, prev_km1, cur_km1, ids, pp, pd, dtype, costa):
    """Un livello t per un dato k. prev_k = W[k][t-1]; prev_km1/cur_km1 = W[k-1][t-1] / W[k-1][t]."""
    new = _passo(prev_k, ids, pp, dtype)
    if prev_km1 is not None:
        src = prev_km1 if costa else cur_km1
        np.maximum(new, _passo_deluxe(src, ids, pd, dtype), out=new)
    new[-1] = 1.0
    return new


class Tabelle:
    """W[k][t] per tutti gli stati che contengono le celle gia' occupate `occ`, per t <= T e
    k = 0..D Deluxe disponibili."""

    def __init__(self, cfg, occ, T, D=0, costa=True, avanzamento=None):
        self.cfg, self.occ, self.T, self.D, self.costa = cfg, occ, T, min(D, MAX_DELUXE), costa
        self.libere = [b for b in range(cfg.n) if not occ >> b & 1]
        self.m = len(self.libere)
        self.idx = {b: i for i, b in enumerate(self.libere)}
        libere_mask = cfg.pieno & ~occ
        self.pcs = {k: [comprimi(self, m) for m, a in cfg.pos[k] if m & ~libere_mask == 0]
                    for k in cfg.nomi}
        self.pcs_d = [comprimi(self, m) for m, a in cfg.pos_deluxe if m & ~libere_mask == 0]
        size = 1 << self.m
        dtype = np.float32 if self.m <= 21 else np.float16
        ids = np.arange(size, dtype=np.int32)
        pp = [self.pcs[k] for k in cfg.nomi]
        w0 = np.zeros(size, dtype=dtype)
        w0[-1] = 1
        self.W = [[w0] for _ in range(self.D + 1)]
        for t in range(1, T + 1):
            for k in range(self.D + 1):
                self.W[k].append(_livello(self.W[k][t - 1],
                                          self.W[k - 1][t - 1] if k else None,
                                          self.W[k - 1][t] if k else None,
                                          ids, pp, self.pcs_d, dtype, costa))
            if avanzamento:
                avanzamento(t, T)

    def stato(self, occ_ora):
        if occ_ora & self.occ != self.occ:
            return None
        return comprimi(self, occ_ora & ~self.occ)

    def _k(self, k):
        return min(k, self.D)

    def prob(self, occ_ora, t, k):
        """Probabilita' di riempire la griglia in al massimo t mosse a griglia ferma."""
        s = self.stato(occ_ora)
        if s is None or t > self.T:
            return None
        return float(self.W[self._k(k)][t][s])

    def idle(self, occ_ora, t, k):
        """A griglia ferma con t mosse ancora disponibili: pescare normale o usare un Deluxe?"""
        s = self.stato(occ_ora)
        k = self._k(k)
        if s is None or t < 1 or t > self.T:
            return None
        prev = self.W[k][t - 1]
        cfg = self.cfg
        norm = 0.0
        for nome in cfg.nomi:
            best = float(prev[s])
            for m, anc in cfg.pos[nome]:
                if m & occ_ora == 0:
                    best = max(best, float(prev[s | comprimi(self, m)]))
            norm += best / len(cfg.nomi)
        out = [{"tipo": "normale", "p": norm}]
        if k >= 1:
            src = self.W[k - 1][t - 1] if self.costa else self.W[k - 1][t]
            best, quale = float(src[s]), None
            for m, anc in cfg.pos_deluxe:
                if m & occ_ora == 0:
                    v = float(src[s | comprimi(self, m)])
                    if v > best + 1e-12:
                        best, quale = v, (m, anc)
            out.append({"tipo": "deluxe", "p": best, "mask": quale[0] if quale else 0,
                        "anc": quale[1] if quale else None})
        out.sort(key=lambda o: (-o["p"], 0 if o["tipo"] == "normale" else 1))
        return out

    def opzioni(self, occ_ora, pezzo, t_dopo, k):
        """Con il pezzo in mano: dove piazzarlo o se scartarlo. t_dopo = mosse che restano DOPO
        questa; k = Deluxe disponibili dopo questa. `pezzo` puo' essere 'deluxe'."""
        s = self.stato(occ_ora)
        k = self._k(k)
        if s is None or t_dopo < 0 or t_dopo > self.T:
            return None
        tab = self.W[k][t_dopo]
        cfg = self.cfg
        out = [{"tipo": "scarta", "mask": 0, "p": float(tab[s])}]
        lista = cfg.pos_deluxe if pezzo == "deluxe" else cfg.pos[pezzo]
        for mask_abs, anc in lista:
            if mask_abs & occ_ora:
                continue
            out.append({"tipo": "piazza", "mask": mask_abs,
                        "p": float(tab[s | comprimi(self, mask_abs)]), "anc": anc})
        out.sort(key=lambda o: (-o["p"], 0 if o["tipo"] == "piazza" else 1))
        return out


def comprimi(tab, mask):
    """Maschera assoluta -> maschera sulle sole celle libere della tabella."""
    r = 0
    for b, i in tab.idx.items():
        if mask >> b & 1:
            r |= 1 << i
    return r


# ---------------------------------------------------------------------------
# Primo turno (griglia vuota, 16,7 milioni di stati): precalcolato e salvato in primo_turno.json
def genera_primo_turno(cfg, T=SOGLIA_L, log=print):
    size = 1 << cfg.n
    ids = np.arange(size, dtype=np.int32)
    pp = [[m for m, _ in cfg.pos[k]] for k in cfg.nomi]
    pd = [m for m, _ in cfg.pos_deluxe]
    w0 = np.zeros(size, dtype=np.float32)
    w0[-1] = 1
    D = MAX_DELUXE
    prev = [w0 for _ in range(D + 1)]
    for t in range(1, T):                       # livelli 1..T-1; il decisivo e' W[k][T-1]
        new = []
        for k in range(D + 1):
            new.append(_livello(prev[k], prev[k - 1] if k else None, None, ids, pp, pd,
                                np.float32, True))
        prev = new
        log(f"livello {t}/{T - 1} pronto")
    # a questo punto prev[k] = W[k][T-1]
    ris = {}
    for k in range(D + 1):
        W = prev[k]
        norm = 0.0
        pezzi = {}
        for nome in cfg.nomi:
            opz = [["scarta", 0, float(W[0])]]
            for m, anc in cfg.pos[nome]:
                opz.append(["piazza", m, float(W[m])])
            opz.sort(key=lambda o: -o[2])
            pezzi[nome] = opz[:8]
            norm += opz[0][2] / len(cfg.nomi)
        entry = {"normale": norm, "pezzi": pezzi}
        if k >= 1:
            Wk = prev[k - 1]
            opz = [["scarta", 0, float(Wk[0])]]
            for m, anc in cfg.pos_deluxe:
                opz.append(["piazza", m, float(Wk[m])])
            opz.sort(key=lambda o: -o[2])
            entry["deluxe"] = opz[0][2]
            entry["pezzo_deluxe"] = opz[:8]
        ris[str(k)] = entry
    return {"hash": cfg.hash, "T": T, "costa": True, "k": ris}


def carica_primo_turno(cfg):
    try:
        with open(FILE_PRIMO, encoding="utf-8") as f:
            d = json.load(f)
        if d.get("hash") == cfg.hash and d.get("costa"):
            return d
    except Exception:
        pass
    return None


if __name__ == "__main__":
    import sys
    cfg = Config()
    if "--genera" in sys.argv:
        d = genera_primo_turno(cfg)
        with open(FILE_PRIMO, "w", encoding="utf-8") as f:
            json.dump(d, f)
        for k, x in d["k"].items():
            print("Deluxe", k, "normale %.4f" % x["normale"], "deluxe %.4f" % x.get("deluxe", float("nan")))
    else:
        print({k: len(v) for k, v in cfg.pos.items()}, len(cfg.pos_deluxe), cfg.hash)
