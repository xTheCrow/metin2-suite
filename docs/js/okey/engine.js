// Motore dell'Okey: porting fedele di okey_engine.py (stesse regole, stesse euristiche di rollout).
// 24 carte: numeri 1..8 x 3 colori (0 blu, 1 rosso, 2 giallo). id = (numero-1)*3 + colore.
export const COL_NAME = ["blu", "rosso", "giallo"], COL_SHORT = ["B", "R", "G"];
export const num = c => Math.floor(c / 3) + 1;
export const col = c => c % 3;
export const cid = (n, k) => (n - 1) * 3 + k;
export const cname = c => `${num(c)}${COL_SHORT[col(c)]}`;
export const maskOf = cards => cards.reduce((m, c) => m | (1 << c), 0);

export function tripleScore(a, b, c) {
  const t = [a, b, c].sort((x, y) => num(x) - num(y));
  const n1 = num(t[0]), n2 = num(t[1]), n3 = num(t[2]);
  if (n1 === n2 && n2 === n3) return 10 * (n1 + 1);
  if (n2 === n1 + 1 && n3 === n1 + 2) return (col(t[0]) === col(t[1]) && col(t[1]) === col(t[2])) ? 40 + 10 * n1 : 10 * n1;
  return 0;
}
export function tripleKind(cards) {
  const t = [...cards].sort((x, y) => num(x) - num(y));
  if (num(t[0]) === num(t[2])) return "tris";
  return (col(t[0]) === col(t[1]) && col(t[1]) === col(t[2])) ? "scala pura" : "scala mista";
}

// tutte le combinazioni valide, per punti decrescenti (ordinamento stabile)
const TR = [];
for (let a = 0; a < 24; a++) for (let b = a + 1; b < 24; b++) for (let c = b + 1; c < 24; c++) {
  const p = tripleScore(a, b, c);
  if (p > 0) TR.push({p, cards: [a, b, c], mask: (1 << a) | (1 << b) | (1 << c)});
}
TR.sort((x, y) => y.p - x.p);
const NT = TR.length;
const TR_PTS = Int32Array.from(TR, t => t.p), TR_MASK = Int32Array.from(TR, t => t.mask);
const BY_CARD = Array.from({length: 24}, (_, c) => Int32Array.from(TR.flatMap((t, i) => t.cards.includes(c) ? [i] : [])));
const POP = new Uint8Array(4096); for (let i = 1; i < 4096; i++) POP[i] = POP[i >> 1] + (i & 1);
const popcount = x => POP[x & 4095] + POP[(x >> 12) & 4095];
const FAC = [1.0, 0.55, 0.3025, 0.3025];
const PLAY_FLOOR = 50;

export function handTriples(hm) {
  const o = []; for (let i = 0; i < NT; i++) if ((TR_MASK[i] & hm) === TR_MASK[i]) o.push([TR_PTS[i], [...TR[i].cards]]);
  return o;
}

// massimo teorico ancora ottenibile (limite superiore, ignora l'ordine)
const memo = new Map();
const BY_CARD_PM = BY_CARD.map(a => Array.from(a, i => [TR[i].p, TR[i].mask]));
export function maxRemaining(am) {
  if (am === 0) return 0;
  const m = memo.get(am); if (m !== undefined) return m;
  const low = am & -am, i = 31 - Math.clz32(low);
  let best = maxRemaining(am & ~(1 << i));
  for (const [pts, mk] of BY_CARD_PM[i]) if ((mk & am) === mk) { const v = pts + maxRemaining(am & ~mk); if (v > best) best = v; }
  memo.set(am, best); return best;
}

// generatore pseudo-casuale con seme (mulberry32)
function rng(seed) { let a = seed >>> 0; return () => { a = (a + 0x6D2B79F5) >>> 0; let t = a; t = Math.imul(t ^ (t >>> 15), t | 1); t ^= t + Math.imul(t ^ (t >>> 7), t | 61); return ((t ^ (t >>> 14)) >>> 0) / 4294967296; }; }
function makeOrders(deck, sims, seed) {
  const r = rng(seed), L = deck.length, out = new Int8Array(sims * L);
  for (let s = 0; s < sims; s++) {
    const a = Int8Array.from(deck);
    for (let i = L - 1; i > 0; i--) { const j = Math.floor(r() * (i + 1)); const t = a[i]; a[i] = a[j]; a[j] = t; }
    out.set(a, s * L);
  }
  return out;
}

// una simulazione completa; restituisce il punteggio finale
function rollout(hm, order, L, off, pos, score) {
  let dm = 0; for (let k = pos; k < L; k++) dm |= 1 << order[off + k];
  const pot = new Float64Array(24);
  for (let it = 0; it < 40; it++) {
    let first = -1; for (let i = 0; i < NT; i++) if ((TR_MASK[i] & hm) === TR_MASK[i]) { first = i; break; }
    const has = first >= 0, bp = has ? TR_PTS[first] : 0, bm = has ? TR_MASK[first] : 0, dl = L - pos;
    if (dl <= 0) { if (!has) break; score += bp; hm &= ~bm; continue; }       // mazzo finito: gioca se puo', altrimenti chiude
    if (has && bp >= PLAY_FLOOR) {
      score += bp; hm &= ~bm;
      for (let k = 0; k < 3 && pos < L; k++) { const c = order[off + pos]; hm |= 1 << c; dm &= ~(1 << c); pos++; }
      continue;
    }
    // scarta la carta peggiore e pesca 1
    const am = hm | dm; pot.fill(0);
    for (let c = 0; c < 24; c++) {
      if (!(hm >> c & 1)) { pot[c] = Infinity; continue; }
      let m = 0; const lst = BY_CARD[c];
      for (let q = 0; q < lst.length; q++) { const i = lst[q], mk = TR_MASK[i]; if ((mk & am) === mk) { const v = TR_PTS[i] * FAC[Math.min(popcount(mk & ~hm), 3)]; if (v > m) m = v; } }
      pot[c] = m;
    }
    let w = 0, wv = Infinity; for (let c = 0; c < 24; c++) if (pot[c] < wv) { wv = pot[c]; w = c; }
    hm &= ~(1 << w);
    const c = order[off + pos]; hm |= 1 << c; dm &= ~(1 << c); pos++;
  }
  return score;
}

export function legalMoves(hand, deckLen) {
  const mv = handTriples(maskOf(hand)).map(([p, cs]) => ({type: "play", cards: cs, pts: p}));
  if (deckLen > 0) for (const c of hand) mv.push({type: "discard", cards: [c], pts: 0});
  return mv;
}
function evalMove(m, hand, orders, S, L, score) {
  const rest = hand.filter(c => !m.cards.includes(c)), draws = m.type === "play" ? 3 : 1, take = Math.min(draws, L), base = maskOf(rest);
  let n400 = 0, n300 = 0, sum = 0, best = -Infinity;
  for (let s = 0; s < S; s++) {
    let hm = base; for (let k = 0; k < take; k++) hm |= 1 << orders[s * L + k];
    const sc = rollout(hm, orders, L, s * L, take, score + m.pts);
    if (sc >= 400) n400++; if (sc >= 300) n300++; sum += sc; if (sc > best) best = sc;
  }
  return {...m, p400: n400 / S, p300: n300 / S, mean: sum / S, best};
}
export function evaluate(hand, deck, score, {sims = 1500, seed = null, deckLen = null} = {}) {
  if (deckLen == null) deckLen = deck.length;
  deckLen = Math.max(0, Math.min(deckLen, deck.length));
  if (seed == null) seed = (score * 7919 + hand.length * 131 + (24 - deckLen)) & 0x7fffffff;
  const moves = legalMoves(hand, deckLen);
  const full = makeOrders(deck, sims, seed), L = deckLen;
  const orders = new Int8Array(sims * L);
  if (L > 0) for (let s = 0; s < sims; s++) for (let k = 0; k < L; k++) orders[s * L + k] = full[s * deck.length + k];
  return moves.map(m => evalMove(m, hand, orders, sims, L, score));
}

export function rankMoves(res, sims, target = 300) {
  const prim = target >= 400 ? "p400" : target >= 300 ? "p300" : "mean";
  const sup = target >= 400 ? null : target >= 300 ? "p400" : "p300";
  const tol = p => Math.max(2 * Math.sqrt(Math.max(p, 1 / sims) * (1 - p) / sims), 1 / sims);
  const val = r => r[prim];
  const bestPrim = Math.max(...res.map(val));
  const primTol = prim === "mean" ? 0 : tol(bestPrim);
  const safe = prim === "mean" ? [...res] : res.filter(r => r[prim] >= bestPrim - primTol);
  const hasSup = sup && safe.some(r => r[sup] > 0);
  let srt;
  if (hasSup) {
    const supTol = tol(Math.max(...safe.map(r => r[sup])));
    const band = r => Math.floor(r[sup] / supTol);
    srt = [...safe].sort((a, b) => band(b) - band(a) || val(b) - val(a) || b.mean - a.mean);
  } else srt = [...safe].sort((a, b) => val(b) - val(a) || b.mean - a.mean);
  const excl = res.filter(r => !safe.includes(r)).sort((a, b) => val(b) - val(a) || b.mean - a.mean);
  return {sorted: [...srt, ...excl], criterion: hasSup ? sup : (bestPrim > 0 ? prim : "mean"), tol: primTol};
}
