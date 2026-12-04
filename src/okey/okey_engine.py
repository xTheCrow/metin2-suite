"""
Motore dell'Okey Helper (porting in Python/numpy di okey-helper.html).

24 carte: numeri 1..8 x 3 colori (0=blu, 1=rosso, 2=giallo).
id carta = (numero-1)*3 + colore.

Combinazioni da 3 carte:
  tris         tre numeri uguali            10*(n+1)
  scala mista  n, n+1, n+2 colori misti     10*n
  scala pura   n, n+1, n+2 stesso colore    40 + 10*n

Oro >= 400, argento >= 300, altrimenti bronzo.
Le simulazioni sono vettorizzate su tutte le partite simulate insieme.
"""
import numpy as np
from functools import lru_cache

COL_NAME = ("blu", "rosso", "giallo")
COL_SHORT = ("B", "R", "G")


def num(c): return c // 3 + 1
def col(c): return c % 3
def cid(n, k): return (n - 1) * 3 + k
def cname(c): return f"{num(c)}{COL_SHORT[col(c)]}"
def mask_of(cards):
    m = 0
    for c in cards:
        m |= 1 << c
    return m


def triple_score(a, b, c):
    t = sorted((a, b, c), key=num)
    n1, n2, n3 = num(t[0]), num(t[1]), num(t[2])
    if n1 == n2 == n3:
        return 10 * (n1 + 1)
    if n2 == n1 + 1 and n3 == n1 + 2:
        pura = col(t[0]) == col(t[1]) == col(t[2])
        return 40 + 10 * n1 if pura else 10 * n1
    return 0


def triple_kind(cards):
    t = sorted(cards, key=num)
    if num(t[0]) == num(t[2]):
        return "tris"
    return "scala pura" if col(t[0]) == col(t[1]) == col(t[2]) else "scala mista"


# ---- tutte le combinazioni valide, ordinate per punti decrescenti (stabile)
_TR = []
for a in range(24):
    for b in range(a + 1, 24):
        for c in range(b + 1, 24):
            p = triple_score(a, b, c)
            if p > 0:
                _TR.append((p, (a, b, c), (1 << a) | (1 << b) | (1 << c)))
_TR.sort(key=lambda x: -x[0])
TR_PTS = np.array([t[0] for t in _TR], dtype=np.int32)
TR_MASK = np.array([t[2] for t in _TR], dtype=np.int64)
TR_CARDS = [t[1] for t in _TR]
NT = len(_TR)
BY_CARD = [np.array([i for i, t in enumerate(_TR) if c in t[1]], dtype=np.int64)
           for c in range(24)]
BIT = (1 << np.arange(24, dtype=np.int64))

# popcount di una maschera di 24 bit (lookup su 2 x 12 bit)
_POP12 = np.array([bin(i).count("1") for i in range(4096)], dtype=np.int8)
def popcount(x):
    return _POP12[x & 4095] + _POP12[(x >> 12) & 4095]

FAC = np.array([1.0, 0.55, 0.3025, 0.3025], dtype=np.float64)   # per carte mancanti 0,1,2,3
PLAY_FLOOR = 50


def hand_triples(hm):
    """Combinazioni completamente in mano (ordine per punti decrescenti)."""
    return [(int(TR_PTS[i]), list(TR_CARDS[i])) for i in range(NT)
            if (int(TR_MASK[i]) & hm) == int(TR_MASK[i])]


# ---- massimo teorico ancora ottenibile (limite superiore, ignora l'ordine)
_BY_CARD_PY = [[(_TR[i][0], _TR[i][2]) for i in BY_CARD[c]] for c in range(24)]

@lru_cache(maxsize=None)
def max_remaining(am):
    if am == 0:
        return 0
    i = (am & -am).bit_length() - 1
    best = max_remaining(am & ~(1 << i))
    for pts, m in _BY_CARD_PY[i]:
        if (m & am) == m:
            v = pts + max_remaining(am & ~m)
            if v > best:
                best = v
    return best


# ---- rollout vettorizzato
def _rollout(hm, order, pos, score):
    """
    hm    (S,) maschere delle mani
    order (S, L) ordine di pescata del mazzo residuo
    pos   (S,) prossima carta da pescare
    score (S,) punteggio corrente
    """
    S, L = order.shape
    idx = np.arange(S)
    hm = hm.copy(); pos = pos.copy(); score = score.copy()
    # maschera del mazzo residuo per simulazione
    bits = BIT[order]                                   # (S, L)
    dm = np.zeros(S, dtype=np.int64)
    pad = np.concatenate([bits, np.zeros((S, 1), dtype=np.int64)], axis=1)
    cum = np.cumsum(bits[:, ::-1], axis=1)[:, ::-1]      # somma suffissi (bit distinti)
    cum = np.concatenate([cum, np.zeros((S, 1), dtype=np.int64)], axis=1)
    dm = cum[idx, pos]
    active = np.ones(S, dtype=bool)

    for _ in range(40):
        if not active.any():
            break
        a = np.nonzero(active)[0]
        h = hm[a]
        full = (TR_MASK[None, :] & h[:, None]) == TR_MASK[None, :]     # (A, NT)
        has = full.any(axis=1)
        first = full.argmax(axis=1)                                     # piu' punti
        best_pts = np.where(has, TR_PTS[first], 0)
        best_mask = np.where(has, TR_MASK[first], 0)
        dl = L - pos[a]

        vuoto = dl <= 0
        # mazzo finito: gioca la migliore, se non c'e' la partita e' chiusa
        stop = vuoto & ~has
        active[a[stop]] = False

        gioca_fine = vuoto & has
        gioca = (~vuoto) & has & (best_pts >= PLAY_FLOOR)
        scarta = (~vuoto) & ~gioca

        # --- gioca (mazzo finito o combinazione buona): pesca 3 solo se c'e' mazzo
        g = gioca_fine | gioca
        if g.any():
            ig = a[g]
            score[ig] += best_pts[g]
            hm[ig] &= ~best_mask[g]
            # pesca fino a 3 carte (solo se non e' a mazzo finito)
            for _k in range(3):
                pg = pos[ig]
                ok = (~gioca_fine[g]) & (pg < L)
                if not ok.any():
                    break
                sel = ig[ok]
                c = order[sel, pos[sel]]
                hm[sel] |= BIT[c]
                dm[sel] &= ~BIT[c]
                pos[sel] += 1

        # --- scarta la carta peggiore e pesca 1
        if scarta.any():
            isc = a[scarta]
            h2 = hm[isc]
            am = h2 | dm[isc]
            ok = (TR_MASK[None, :] & am[:, None]) == TR_MASK[None, :]
            miss = popcount(TR_MASK[None, :] & ~h2[:, None])
            val = TR_PTS[None, :] * FAC[np.minimum(miss, 3)] * ok       # (B, NT)
            pot = np.empty((len(isc), 24))
            for c in range(24):
                pot[:, c] = val[:, BY_CARD[c]].max(axis=1)
            pot = np.where((h2[:, None] & BIT[None, :]) != 0, pot, np.inf)
            w = pot.argmin(axis=1)
            hm[isc] &= ~BIT[w]
            c = order[isc, pos[isc]]
            hm[isc] |= BIT[c]
            dm[isc] &= ~BIT[c]
            pos[isc] += 1
    return score


def make_orders(deck, sims, seed):
    rng = np.random.default_rng(seed)
    d = np.array(deck, dtype=np.int64)
    if len(d) == 0:
        return np.zeros((sims, 0), dtype=np.int64)
    return np.stack([rng.permutation(d) for _ in range(sims)])


def legal_moves(hand, deck_len):
    hm = mask_of(hand)
    mv = [{"type": "play", "cards": cs, "pts": p} for p, cs in hand_triples(hm)]
    if deck_len > 0:
        for c in hand:
            mv.append({"type": "discard", "cards": [c], "pts": 0})
    return mv


def eval_move(m, hand, orders, score):
    rest = [c for c in hand if c not in m["cards"]]
    draws = 3 if m["type"] == "play" else 1
    S, L = orders.shape
    take = min(draws, L)
    hm = np.full(S, mask_of(rest), dtype=np.int64)
    for k in range(take):
        hm |= BIT[orders[:, k]]
    s = _rollout(hm, orders, np.full(S, take, dtype=np.int64),
                 np.full(S, score + m["pts"], dtype=np.int64))
    return {**m, "p400": float((s >= 400).mean()), "p300": float((s >= 300).mean()),
            "mean": float(s.mean()), "best": int(s.max())}


def evaluate(hand, deck, score, sims=1500, seed=None, deck_len=None):
    """
    Valuta tutte le mosse legali. Restituisce la lista dei risultati.

    `deck` e' l'insieme delle carte non ancora viste. `deck_len` e' quante
    carte ci sono davvero nel mazzo (contatore X del gioco): se e' minore di
    len(deck) significa che qualche carta e' uscita senza essere stata vista, e
    si pesca a caso fra quelle non viste.
    """
    if deck_len is None:
        deck_len = len(deck)
    deck_len = max(0, min(deck_len, len(deck)))
    if seed is None:
        seed = (score * 7919 + len(hand) * 131 + (24 - deck_len)) & 0x7fffffff
    moves = legal_moves(hand, deck_len)
    orders = make_orders(deck, sims, seed)[:, :deck_len]
    orders = np.ascontiguousarray(orders)
    return [eval_move(m, hand, orders, score) for m in moves]


def rank_moves(res, sims, target=300):
    """Stessa priorita' dell'helper: oro se raggiungibile, altrimenti argento, poi media."""
    prim = "p400" if target >= 400 else "p300" if target >= 300 else "mean"
    sup = None if target >= 400 else "p400" if target >= 300 else "p300"

    def tol(p):
        return max(2 * (max(p, 1 / sims) * (1 - p) / sims) ** 0.5, 1 / sims)

    val = lambda r: r["mean"] if prim == "mean" else r[prim]
    best_prim = max(val(r) for r in res)
    prim_tol = 0 if prim == "mean" else tol(best_prim)
    safe = list(res) if prim == "mean" else [r for r in res if r[prim] >= best_prim - prim_tol]

    has_sup = sup is not None and any(r[sup] > 0 for r in safe)
    if has_sup:
        sup_best = max(r[sup] for r in safe)
        sup_tol = tol(sup_best)
        band = lambda r: int(r[sup] // sup_tol)
        srt = sorted(safe, key=lambda r: (-band(r), -val(r), -r["mean"]))
    else:
        srt = sorted(safe, key=lambda r: (-val(r), -r["mean"]))
    excl = sorted([r for r in res if r not in safe], key=lambda r: (-val(r), -r["mean"]))
    criterion = sup if has_sup else (prim if best_prim > 0 else "mean")
    return {"sorted": srt + excl, "criterion": criterion, "tol": prim_tol}


def gold_open(score, hand, deck):
    return score >= 400 or score + max_remaining(mask_of(hand) | mask_of(deck)) >= 400
