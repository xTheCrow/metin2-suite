"""
Calcolo ESATTO dell'Okey per il finale di partita (mazzo piccolo).

Invece di simulare partite con una strategia approssimata, considera TUTTE le pescate possibili e
per ognuna la giocata migliore (expectimax): le probabilita' che escono sono quelle del gioco perfetto,
senza rumore statistico.

Stato: mano H, carte non viste S (bitmask), k carte nel mazzo, need = punti che mancano al target.
- Ogni carta pescata e' uniforme fra le non viste: vale anche quando k < |S| (carte uscite senza essere
  viste), perche' il mazzo vero e' un sottoinsieme casuale delle non viste.
- Carte "morte" (non possono piu' entrare in nessuna combinazione con le carte rimaste): sono tutte
  equivalenti, quindi lo stato tiene solo QUANTE ce ne sono in mano (dh) e fra le non viste (ds).
  Con una carta morta in mano conviene sempre scartare quella (non serve a niente e occupa un posto).

Il costo cresce molto con il mazzo: si usa fino a MAZZO_MAX carte e con un tetto di stati (BUDGET);
oltre il tetto si rinuncia (Troppo) e si torna alle simulazioni.
"""
from functools import lru_cache
from itertools import combinations
from math import comb

import okey_engine as E

MAZZO_MAX = 9            # sopra questo mazzo il calcolo esatto e' troppo lento in Python
NON_VISTE_MAX = 10       # carte non viste al massimo (se ne sono uscite senza vederle, gli stati crescono)
BUDGET = 200_000         # stati nuovi al massimo per una chiamata (mazzo 9: di solito 40-80 mila)


def fattibile(deck_len, n_non_viste):
    return deck_len <= MAZZO_MAX and n_non_viste <= NON_VISTE_MAX

_TRIS = [(int(E.TR_PTS[i]), int(E.TR_MASK[i])) for i in range(E.NT)]     # per punti decrescenti


class Troppo(Exception):
    """Il calcolo esatto supererebbe il tetto di stati: usare le simulazioni."""


@lru_cache(maxsize=None)
def _vive(A):
    """Unione delle combinazioni interamente contenute in A: le carte fuori sono morte."""
    L = 0
    for _, tm in _TRIS:
        if A & tm == tm:
            L |= tm
    return L


def _bits(m):
    out = []
    while m:
        b = m & -m
        out.append(b.bit_length() - 1)
        m ^= b
    return out


def _pop(m):
    return bin(m).count("1")


class Esatto:
    """Memoria condivisa per tutta la partita: le posizioni successive sono sottoproblemi gia' risolti."""

    def __init__(self):
        self.p = {}          # stato + need -> probabilita' di fare almeno `need` punti con gioco perfetto
        self.m = {}          # stato        -> punti medi in piu' con il gioco che massimizza i punti
        self.u = {}          # (peso oro, stato, punti) -> valore atteso (modalita' dinamica)
        self._nuovi = 0
        self._tetto = BUDGET

    def svuota(self):
        self.p.clear()
        self.m.clear()
        self.u.clear()

    def _conta(self):
        self._nuovi += 1
        if self._nuovi > self._tetto:
            raise Troppo()

    @staticmethod
    def _norm(H, dh, S, ds):
        L = _vive(H | S)
        return H & L, dh + _pop(H & ~L), S & L, ds + _pop(S & ~L)

    @staticmethod
    def _pescate(H, dh, S, ds, d):
        """Pescando d carte: [(probabilita', H, dh, S, ds)]."""
        sl = _bits(S)
        tot = comb(len(sl) + ds, d)
        out = []
        for j in range(0, min(d, ds) + 1):          # j carte morte fra le pescate
            w = comb(ds, j) / tot
            for sub in combinations(sl, d - j):
                sm = 0
                for c in sub:
                    sm |= 1 << c
                out.append((w, H | sm, dh + j, S & ~sm, ds - j))
        return out

    def _figli(self, H, dh, S, ds, k):
        """Mosse possibili: [(punti, [(prob, stato figlio...)])]. Le giocate prima (per punti decrescenti)."""
        out = []
        for pts, tm in _TRIS:
            if H & tm == tm:
                d = min(3, k)
                fig = [(1.0, H & ~tm, dh, S, ds)] if d == 0 else self._pescate(H & ~tm, dh, S, ds, d)
                out.append((pts, k - d, fig))
        if k > 0:
            for c in ([None] if dh else _bits(H)):
                h2, d2 = (H, dh - 1) if c is None else (H & ~(1 << c), dh)
                out.append((0, k - 1, self._pescate(h2, d2, S, ds, 1)))
        return out

    # ---- probabilita' di arrivare al target --------------------------------------------------
    def P(self, H, dh, S, ds, k, need):
        if need <= 0:
            return 1.0
        H, dh, S, ds = self._norm(H, dh, S, ds)
        if E.max_remaining(H | S) < need:
            return 0.0
        key = (H, dh, S, ds, k, need)
        v = self.p.get(key)
        if v is not None:
            return v
        self._conta()
        best = 0.0
        for pts, k2, fig in self._figli(H, dh, S, ds, k):
            v = sum(w * self.P(h, a, s, b, k2, need - pts) for w, h, a, s, b in fig)
            if v > best:
                best = v
                if best >= 1.0:
                    break
        self.p[key] = best
        return best

    # ---- punti medi (per spareggi e per quando nessun target e' raggiungibile) --------------
    def M(self, H, dh, S, ds, k):
        H, dh, S, ds = self._norm(H, dh, S, ds)
        key = (H, dh, S, ds, k)
        v = self.m.get(key)
        if v is not None:
            return v
        self._conta()
        best = 0.0
        for pts, k2, fig in self._figli(H, dh, S, ds, k):
            v = pts + sum(w * self.M(h, a, s, b, k2) for w, h, a, s, b in fig)
            if v > best:
                best = v
        self.m[key] = best
        return best

    # ---- valore atteso (modalita' dinamica) ------------------------------------------------
    def U(self, H, dh, S, ds, k, score, w):
        """Valore atteso con gioco perfetto per questo obiettivo: bronzo 0, argento 1, oro w.
        Una sola regola coerente per tutta la partita: niente cambi oro/argento a meta' strada."""
        if score >= 400:
            return w
        Hn, dhn, Sn, dsn = self._norm(H, dh, S, ds)
        mr = E.max_remaining(Hn | Sn)
        if score + mr < 300:
            return 0.0
        if score >= 300:                       # argento gia' fatto: conta solo l'oro
            return 1.0 + (w - 1.0) * self.P(Hn, dhn, Sn, dsn, k, 400 - score)
        if score + mr < 400:                   # oro impossibile: conta solo l'argento
            return self.P(Hn, dhn, Sn, dsn, k, 300 - score)
        key = (w, Hn, dhn, Sn, dsn, k, score)
        v = self.u.get(key)
        if v is not None:
            return v
        self._conta()
        best = 0.0
        for pts, k2, fig in self._figli(Hn, dhn, Sn, dsn, k):
            v = sum(q * self.U(h, a, s, b, k2, score + pts, w) for q, h, a, s, b in fig)
            if v > best:
                best = v
        self.u[key] = best
        return best

    # ---- tutte le mosse, nello stesso formato di okey_engine.evaluate ---------------------
    def valuta(self, hand, unseen, score, deck_len, budget=BUDGET, peso_oro=None):
        """-> lista di mosse con p400, p300, mean (esatti) e, se peso_oro e' dato, util = valore atteso
        (argento 1, oro peso_oro) con gioco perfetto. Solleva Troppo se servono troppi stati."""
        k = max(0, min(deck_len, len(unseen)))
        self._nuovi, self._tetto = 0, budget
        H, S = E.mask_of(hand), E.mask_of(unseen)
        out = []
        for mv in E.legal_moves(hand, k):
            h2 = H & ~E.mask_of(mv["cards"])
            if mv["type"] == "play":
                d = min(3, k)
                fig = [(1.0, h2, 0, S, 0)] if d == 0 else self._pescate(h2, 0, S, 0, d)
            else:
                d = 1
                fig = self._pescate(h2, 0, S, 0, 1)
            r = {}
            for t, nome in ((300, "p300"), (400, "p400")):
                need = t - score - mv["pts"]
                r[nome] = sum(w * self.P(h, a, s, b, k - d, need) for w, h, a, s, b in fig)
            extra = sum(w * self.M(h, a, s, b, k - d) for w, h, a, s, b in fig)
            # arrotondo: valori uguali in teoria non devono differire per errori di virgola mobile
            mossa = {**mv, "p400": round(r["p400"], 9), "p300": round(r["p300"], 9),
                     "mean": round(score + mv["pts"] + extra, 6), "best": None, "esatto": True}
            if peso_oro is not None:
                mossa["util"] = round(sum(w * self.U(h, a, s, b, k - d, score + mv["pts"], peso_oro)
                                          for w, h, a, s, b in fig), 9)
            out.append(mossa)
        return out


def rank_esatto(res, target):
    """Come okey_engine.rank_moves ma senza tolleranze statistiche (i valori sono esatti)."""
    return E.rank_moves(res, 10 ** 12, target)


def peso_da_soglia(soglia):
    """Soglia dinamica s -> peso dell'oro: con s = 20% l'oro vale 5 volte l'argento, cosi' fra
    «argento sicuro» e «oro con probabilita' g, se no bronzo» si sceglie l'oro esattamente quando g > s."""
    return 1.0 / max(0.01, min(0.99, soglia))


def rank_util(res, sims=None):
    """Ordina per valore atteso (campo util). sims=None: valori esatti, nessuna tolleranza.
    Con le simulazioni: alla pari se entro 2 errori standard (calcolati dalle % della mossa migliore)."""
    best = max(res, key=lambda r: r["util"])
    if sims:
        w = best.get("peso", 5.0)
        p3, p4 = best["p300"], best["p400"]
        var = max(0.0, (p3 - p4) + w * w * p4 - best["util"] ** 2)
        tol = max(2 * (var / sims) ** 0.5, 1 / sims)
    else:
        tol = 1e-9
    safe = [r for r in res if r["util"] >= best["util"] - tol]
    srt = sorted(safe, key=lambda r: (-r["p400"], -r["p300"], -r["mean"]))     # alla pari: piu' oro, poi argento
    excl = sorted([r for r in res if r not in safe], key=lambda r: (-r["util"], -r["mean"]))
    return {"sorted": srt + excl, "criterion": "util", "tol": tol}
