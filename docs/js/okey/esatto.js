// Calcolo ESATTO dell'Okey per il finale di partita (porting di okey_esatto.py della suite desktop).
// Considera TUTTE le pescate possibili e per ognuna la giocata migliore (expectimax): le probabilita' sono
// quelle del gioco perfetto, senza rumore statistico.
// Stato: mano H, carte non viste S (bitmask), k carte nel mazzo, need = punti che mancano al target.
// - ogni carta pescata e' uniforme fra le non viste (vale anche se alcune sono uscite senza essere viste);
// - le carte "morte" (non possono piu' entrare in nessuna combinazione) sono equivalenti: si conta solo quante
//   ce ne sono in mano (dh) e fra le non viste (ds); con una morta in mano conviene sempre scartare quella.
import * as E from "./engine.js";

export const MAZZO_MAX = 10;        // JavaScript e' piu' veloce di Python: qui si arriva a mazzo 10
export const NON_VISTE_MAX = 11;
const BUDGET = 450000;              // stati nuovi al massimo per una chiamata (mazzo 10: di solito 150-400 mila): oltre si torna alle simulazioni

export const fattibile = (k, nNonViste) => k <= MAZZO_MAX && nNonViste <= NON_VISTE_MAX;
export class Troppo extends Error {}

const TRIS = [];                    // [punti, maschera] per punti decrescenti
for (let a = 0; a < 24; a++) for (let b = a + 1; b < 24; b++) for (let c = b + 1; c < 24; c++) {
  const p = E.tripleScore(a, b, c); if (p > 0) TRIS.push([p, (1 << a) | (1 << b) | (1 << c)]);
}
TRIS.sort((x, y) => y[0] - x[0]);

const viveMemo = new Map();
function vive(A) {                  // unione delle combinazioni interamente contenute in A
  let L = viveMemo.get(A);
  if (L !== undefined) return L;
  L = 0; for (const [, tm] of TRIS) if ((A & tm) === tm) L |= tm;
  viveMemo.set(A, L); return L;
}
function bits(m) { const out = []; while (m) { const b = m & -m; out.push(31 - Math.clz32(b)); m ^= b; } return out; }
function pop(m) { let n = 0; while (m) { m &= m - 1; n++; } return n; }
function comb(n, r) { if (r < 0 || r > n) return 0; let x = 1; for (let i = 0; i < r; i++) x = x * (n - i) / (i + 1); return Math.round(x); }
function sottoinsiemi(sl, d) {      // maschere di tutti i sottoinsiemi di d carte
  const out = [];
  const rec = (i, d, m) => { if (d === 0) { out.push(m); return; } for (let j = i; j <= sl.length - d; j++) rec(j + 1, d - 1, m | (1 << sl[j])); };
  rec(0, d, 0); return out;
}
// chiave in due livelli: (H,S) a 48 bit e (dh, ds, k, need) in un intero piccolo
const kHS = (H, S) => H * 16777216 + S;
const kRest = (dh, ds, k, need) => dh | (ds << 3) | (k << 8) | (need << 13);

export class Esatto {
  constructor() { this.p = new Map(); this.m = new Map(); this.n = 0; this.nuovi = 0; this.tetto = BUDGET; }
  svuota() { this.p.clear(); this.m.clear(); this.n = 0; }
  conta() { this.n++; if (++this.nuovi > this.tetto) throw new Troppo(); }

  static norm(H, dh, S, ds) { const L = vive(H | S); return [H & L, dh + pop(H & ~L), S & L, ds + pop(S & ~L)]; }
  static pescate(H, dh, S, ds, d) {   // [[probabilita', H, dh, S, ds]] pescando d carte
    const sl = bits(S), tot = comb(sl.length + ds, d), out = [];
    for (let j = 0; j <= Math.min(d, ds); j++) {
      const w = comb(ds, j) / tot;
      for (const sm of sottoinsiemi(sl, d - j)) out.push([w, H | sm, dh + j, S & ~sm, ds - j]);
    }
    return out;
  }
  static figli(H, dh, S, ds, k) {     // [[punti, k dopo, pescate]]: giocate prima (per punti decrescenti), poi scarti
    const out = [];
    for (const [pts, tm] of TRIS) if ((H & tm) === tm) {
      const d = Math.min(3, k);
      out.push([pts, k - d, d === 0 ? [[1, H & ~tm, dh, S, ds]] : Esatto.pescate(H & ~tm, dh, S, ds, d)]);
    }
    if (k > 0) for (const c of (dh ? [-1] : bits(H))) {
      const h2 = c < 0 ? H : H & ~(1 << c), d2 = c < 0 ? dh - 1 : dh;
      out.push([0, k - 1, Esatto.pescate(h2, d2, S, ds, 1)]);
    }
    return out;
  }

  P(H0, dh0, S0, ds0, k, need) {      // probabilita' di fare almeno `need` punti con gioco perfetto
    if (need <= 0) return 1;
    const [H, dh, S, ds] = Esatto.norm(H0, dh0, S0, ds0);
    if (E.maxRemaining(H | S) < need) return 0;
    const a = kHS(H, S), b = kRest(dh, ds, k, need / 10);
    let inner = this.p.get(a);
    if (inner) { const v = inner.get(b); if (v !== undefined) return v; } else { inner = new Map(); this.p.set(a, inner); }
    this.conta();
    let best = 0;
    for (const [pts, k2, fig] of Esatto.figli(H, dh, S, ds, k)) {
      let v = 0; for (const [w, h, x, s, y] of fig) v += w * this.P(h, x, s, y, k2, need - pts);
      if (v > best) { best = v; if (best >= 1) break; }
    }
    inner.set(b, best); return best;
  }

  M(H0, dh0, S0, ds0, k) {            // punti medi in piu' giocando per fare piu' punti possibile
    const [H, dh, S, ds] = Esatto.norm(H0, dh0, S0, ds0);
    const a = kHS(H, S), b = kRest(dh, ds, k, 0);
    let inner = this.m.get(a);
    if (inner) { const v = inner.get(b); if (v !== undefined) return v; } else { inner = new Map(); this.m.set(a, inner); }
    this.conta();
    let best = 0;
    for (const [pts, k2, fig] of Esatto.figli(H, dh, S, ds, k)) {
      let v = pts; for (const [w, h, x, s, y] of fig) v += w * this.M(h, x, s, y, k2);
      if (v > best) best = v;
    }
    inner.set(b, best); return best;
  }

  // tutte le mosse, nello stesso formato di engine.evaluate (p400, p300, mean esatti). Lancia Troppo oltre il tetto.
  valuta(hand, unseen, score, deckLen, budget = BUDGET) {
    const k = Math.max(0, Math.min(deckLen, unseen.length));
    this.nuovi = 0; this.tetto = budget;
    const H = E.maskOf(hand), S = E.maskOf(unseen);
    return E.legalMoves(hand, k).map(mv => {
      const h2 = H & ~E.maskOf(mv.cards);
      const d = mv.type === "play" ? Math.min(3, k) : 1;
      const fig = d === 0 ? [[1, h2, 0, S, 0]] : Esatto.pescate(h2, 0, S, 0, d);
      const r = {};
      for (const [t, nome] of [[300, "p300"], [400, "p400"]]) {
        let v = 0; for (const [w, h, x, s, y] of fig) v += w * this.P(h, x, s, y, k - d, t - score - mv.pts);
        r[nome] = Math.round(v * 1e9) / 1e9;          // valori uguali non devono differire per la virgola mobile
      }
      let extra = 0; for (const [w, h, x, s, y] of fig) extra += w * this.M(h, x, s, y, k - d);
      return {...mv, p400: r.p400, p300: r.p300, mean: Math.round((score + mv.pts + extra) * 1e6) / 1e6, best: null, esatto: true};
    });
  }
}

// come engine.rankMoves ma senza tolleranze statistiche (i valori sono esatti)
export const rankEsatto = (res, target) => E.rankMoves(res, 1e12, target);
