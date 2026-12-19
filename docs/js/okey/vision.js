// Lettura della finestra "Gioco di carte Okey": porting di okey_vision.py. Solo analisi di immagini.
// Geometria (scala 1:1): ancora = parola "Punti"; slot mano i = (px-145+59*i, py-216), carta 38x51;
// riquadro X mazzo = (px-72, py-4, 24x17); riquadro punteggio = (px+34, py-4, 89x17).
export const SLOT_DX = -145, SLOT_DY = -216, SLOT_PASSO = 59, CARTA_W = 38, CARTA_H = 51;
export const BOX_MAZZO = [-72, -4, 24, 17], BOX_PUNTI = [34, -4, 89, 17];
export const SOGLIA_ANCORA = 0.90;
// area attorno all'ancora che serve leggere (per catturare solo un rettangolo piccolo)
export const MARGINI_ROI = {sx: 185, su: 245, dx: 150, giu: 45};

const GLIFI_TXT = {
  "0": [".##.", "#..#", "#..#", "#..#", "#..#", "#..#", ".##."], "1": [".#.", "##.", ".#.", ".#.", ".#.", ".#.", "###"],
  "2": ["###.", "...#", "...#", "..#.", ".#..", "#...", "####"], "3": ["###.", "...#", "...#", ".##.", "...#", "...#", "###."],
  "4": ["...#.", "..##.", ".#.#.", "#..#.", "#####", "...#.", "...#."], "5": ["####", "#...", "#...", "###.", "...#", "...#", "###."],
  "6": [".##.", "#...", "#...", "###.", "#..#", "#..#", ".##."], "7": ["####", "...#", "..#.", "..#.", ".#..", ".#..", "#..."],
  "8": [".##.", "#..#", "#..#", ".##.", "#..#", "#..#", ".##."], "9": [".##.", "#..#", "#..#", ".###", "...#", "...#", ".##."],
};
const GLIFI = Object.entries(GLIFI_TXT).map(([k, v]) => [k, v.map(r => [...r].map(c => c === "#"))]);
const SOGLIA_CIFRA = 110, DIST_MAX_CIFRA = 2;

// --- utilita' su ImageData ({data: RGBA, width, height}) ---------------------
const px = (img, x, y) => (y * img.width + x) * 4;

/** Componenti connesse su una matrice booleana (array di righe). Restituisce {lab, n, stat[]} con stat = {area,w,h}. */
function componenti(m, W, H, conn8) {
  const lab = new Int32Array(W * H), stat = [null]; let n = 0; const pila = [];
  for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) {
    if (!m[y * W + x] || lab[y * W + x]) continue;
    n++; let area = 0, x0 = x, x1 = x, y0 = y, y1 = y; pila.push(y * W + x); lab[y * W + x] = n;
    while (pila.length) {
      const p = pila.pop(), cx = p % W, cy = (p / W) | 0; area++;
      if (cx < x0) x0 = cx; if (cx > x1) x1 = cx; if (cy < y0) y0 = cy; if (cy > y1) y1 = cy;
      for (let dy = -1; dy <= 1; dy++) for (let dx = -1; dx <= 1; dx++) {
        if ((!dx && !dy) || (!conn8 && dx && dy)) continue;
        const nx = cx + dx, ny = cy + dy; if (nx < 0 || ny < 0 || nx >= W || ny >= H) continue;
        const q = ny * W + nx; if (m[q] && !lab[q]) { lab[q] = n; pila.push(q); }
      }
    }
    stat.push({area, w: x1 - x0 + 1, h: y1 - y0 + 1});
  }
  return {lab, n, stat};
}

/** Numero scritto col carattere a pixel; null se qualcosa non torna. */
const AREA_MIN_CIFRA = 5;     // pixel: sotto e' rumore
export function leggiCifre(img, x0, y0, w, h) {
  if (x0 < 0 || y0 < 0) return null;
  w = Math.min(w, img.width - x0); h = Math.min(h, img.height - y0); if (w <= 0 || h <= 0) return null;
  const ac = new Uint8Array(w * h);
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
    if (x < 2 || x >= w - 2) continue; const i = px(img, x0 + x, y0 + y);
    ac[y * w + x] = Math.max(img.data[i], img.data[i + 1], img.data[i + 2]) > SOGLIA_CIFRA ? 1 : 0;
  }
  const {lab, n, stat} = componenti(ac, w, h, true);
  // via i pezzi troppo grandi (bordi, decorazioni) e i puntini isolati (neve/scintille): la cifra "1" ha 9 pixel
  for (let k = 1; k <= n; k++) if (stat[k].h > 7 || stat[k].w > 30 || stat[k].area < AREA_MIN_CIFRA) for (let i = 0; i < ac.length; i++) if (lab[i] === k) ac[i] = 0;
  let rmin = h, rmax = -1; for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) if (ac[y * w + x]) { if (y < rmin) rmin = y; if (y > rmax) rmax = y; }
  if (rmax < 0 || rmax - rmin + 1 > 7) return null;
  const A = []; for (let r = 0; r < 7; r++) { const row = new Array(w).fill(false); if (rmin + r < h) for (let x = 0; x < w; x++) row[x] = !!ac[(rmin + r) * w + x]; A.push(row); }
  const colonne = Array.from({length: w}, (_, x) => A.some(r => r[x]));
  let pos = 0, out = "";
  for (;;) {
    while (pos < w && !colonne[pos]) pos++;
    if (pos >= w) break;
    if (out.length >= 4) return null;
    const punt = [];
    for (const [cifra, t] of GLIFI) {
      const wt = t[0].length; if (pos + wt > w) continue;
      let d = 0; for (let r = 0; r < 7; r++) for (let c = 0; c < wt; c++) if (t[r][c] !== A[r][pos + c]) d++;
      punt.push([d, cifra, wt]);
    }
    if (!punt.length) return null;
    punt.sort((a, b) => a[0] - b[0] || (a[1] < b[1] ? -1 : 1));
    const [d, cifra, wt] = punt[0];
    if (d > DIST_MAX_CIFRA || (punt.length > 1 && punt[1][0] - d < 2)) return null;
    out += cifra; pos += wt;
  }
  return out || null;
}

// --- carte -------------------------------------------------------------------
/** ridimensiona un glifo booleano a 24x32 come cv2.resize: INTER_AREA se si riduce, altrimenti bilineare; poi > 127 */
function norm(g) {
  const sh = g.length, sw = g[0].length, W = 24, H = 32, sx = sw / W, sy = sh / H, out = new Uint8Array(W * H);
  const val = (y, x) => g[y][x] ? 255 : 0;
  if (sx >= 1 && sy >= 1) {                                    // riduzione: media pesata sull'area
    for (let j = 0; j < H; j++) for (let i = 0; i < W; i++) {
      const xa = i * sx, xb = (i + 1) * sx, ya = j * sy, yb = (j + 1) * sy; let s = 0, wt = 0;
      for (let y = Math.floor(ya); y < Math.ceil(yb); y++) for (let x = Math.floor(xa); x < Math.ceil(xb); x++) {
        const w = (Math.min(xb, x + 1) - Math.max(xa, x)) * (Math.min(yb, y + 1) - Math.max(ya, y)); s += w * val(Math.min(y, sh - 1), Math.min(x, sw - 1)); wt += w;
      }
      out[j * W + i] = s / wt > 127 ? 1 : 0;
    }
  } else {                                                      // ingrandimento: bilineare coi centri dei pixel
    for (let j = 0; j < H; j++) for (let i = 0; i < W; i++) {
      let fy = (j + 0.5) * sy - 0.5, fx = (i + 0.5) * sx - 0.5; fy = Math.max(0, Math.min(sh - 1, fy)); fx = Math.max(0, Math.min(sw - 1, fx));
      const y0 = Math.floor(fy), x0 = Math.floor(fx), y1 = Math.min(sh - 1, y0 + 1), x1 = Math.min(sw - 1, x0 + 1), ty = fy - y0, tx = fx - x0;
      const v = (val(y0, x0) * (1 - tx) + val(y0, x1) * tx) * (1 - ty) + (val(y1, x0) * (1 - tx) + val(y1, x1) * tx) * ty;
      out[j * W + i] = v > 127 ? 1 : 0;
    }
  }
  return out;
}
function iou(a, b) { let i = 0, u = 0; for (let k = 0; k < a.length; k++) { if (a[k] && b[k]) i++; if (a[k] || b[k]) u++; } return i / Math.max(1, u); }
/** numero di buchi (aree chiuse di almeno 6 pixel) del glifo */
function buchi(g) {
  const H = g.length + 2, W = g[0].length + 2, m = new Uint8Array(W * H).fill(1);
  for (let y = 0; y < g.length; y++) for (let x = 0; x < g[0].length; x++) m[(y + 1) * W + x + 1] = g[y][x] ? 0 : 1;
  const {lab, n, stat} = componenti(m, W, H, false), est = lab[0]; let c = 0;
  for (let k = 1; k <= n; k++) if (k !== est && stat[k].area >= 6) c++;
  return c;
}

export function rgbHsv(r, g, b) {            // come OpenCV 8 bit: H 0..179, S e V 0..255
  const v = Math.max(r, g, b), mn = Math.min(r, g, b), d = v - mn; if (!v) return [0, 0, 0];
  const s = 255 * d / v; let h = 0;
  if (d) { if (v === r) h = 60 * (g - b) / d; else if (v === g) h = 120 + 60 * (b - r) / d; else h = 240 + 60 * (r - g) / d; if (h < 0) h += 360; }
  return [Math.round(h / 2) % 180, s, v];
}

export class LettoreCarte {
  constructor(modelli) {                     // modelli: {"3": [[righe di '.'/'#'], ...], ...}
    this.modelli = {}; this.norme = {};
    for (const [c, lst] of Object.entries(modelli)) {
      this.modelli[+c] = lst.map(g => g.map(r => [...r].map(ch => ch === "#")));
      this.norme[+c] = this.modelli[+c].map(norm);
    }
  }
  /** (colore 0 blu/1 rosso/2 giallo) oppure null se lo slot e' vuoto (dorso scuro) */
  colore(img, x0, y0, w, h) {
    let b = 0, r = 0, y = 0; const n = w * h;
    for (let j = 0; j < h; j++) for (let i = 0; i < w; i++) {
      const p = px(img, x0 + i, y0 + j), [H, S, V] = rgbHsv(img.data[p], img.data[p + 1], img.data[p + 2]);
      if (S > 130 && V > 110) { if (H >= 98 && H <= 125) b++; if (H <= 8 || H >= 170) r++; if (H >= 18 && H <= 36) y++; }
    }
    const fr = [b / n, r / n, y / n], k = fr.indexOf(Math.max(...fr));
    return fr[k] > 0.30 ? k : null;
  }
  glifo(img, x0, y0, w, h, soglia = 90) {
    let ymin = 1e9, ymax = -1, xmin = 1e9, xmax = -1, cnt = 0; const m = new Uint8Array(w * h);
    for (let j = 8; j < Math.min(h, 44); j++) for (let i = 5; i < Math.min(w, 35); i++) {
      const p = px(img, x0 + i, y0 + j);
      if (Math.max(img.data[p], img.data[p + 1], img.data[p + 2]) < soglia) { m[j * w + i] = 1; cnt++; if (j < ymin) ymin = j; if (j > ymax) ymax = j; if (i < xmin) xmin = i; if (i > xmax) xmax = i; }
    }
    if (cnt < 20) return null;
    const g = []; for (let j = ymin; j <= ymax; j++) { const row = []; for (let i = xmin; i <= xmax; i++) row.push(!!m[j * w + i]); g.push(row); }
    return g;
  }
  /** {cifra, aff:'sicura'|'dedotta'} oppure null. Con tutte le cifre note accetta anche letture meno nitide
   *  (somiglianza >= 0.60 e distacco >= 0.10 dalla seconda cifra) segnandole come incerte. */
  numero(g) {
    const gn = norm(g), per = [];
    for (const [c, lst] of Object.entries(this.norme)) per.push([Math.max(...lst.map(t => iou(gn, t))), +c]);
    per.sort((a, b) => b[0] - a[0]);
    const [sim, migl] = per[0], secondo = per.length > 1 ? per[1][0] : 0;
    if (sim >= 0.80) return {num: migl, aff: "sicura"};
    if (sim >= 0.60 && sim - secondo >= 0.10) return {num: migl, aff: "dedotta"};
    const b = buchi(g), manca = [1, 2, 3, 4, 5, 6, 7, 8].filter(c => !(c in this.modelli));
    if (b === 2 && manca.includes(8)) return {num: 8, aff: "dedotta"};
    if (b === 0 && manca.includes(5) && sim < 0.60) return {num: 5, aff: "dedotta"};
    return null;
  }
  /** null (vuoto) | {num,col,aff} | "ignota". Soglie del glifo: severa, poi tolleranti (immagine sfocata/compressa). */
  leggiSlot(img, x0, y0) {
    const k = this.colore(img, x0, y0, 39, 52); if (k === null) return null;
    let prima = null;
    for (const soglia of [90, 110, 130]) {
      const g = this.glifo(img, x0, y0, 39, 52, soglia); if (!g) continue;
      const n = this.numero(g); if (!n) continue;
      if (n.aff === "sicura") return {num: n.num, col: k, aff: n.aff};
      if (!prima) prima = {num: n.num, col: k, aff: n.aff};
    }
    return prima || "ignota";
  }
}

// --- ricerca dell'ancora ("Punti") ------------------------------------------------
export class Ancora {
  constructor(tmpl) {                        // tmpl: ImageData dell'ancora
    this.t = tmpl; const {width: w, height: h} = tmpl, N = w * h; this.w = w; this.h = h;
    this.mean = [0, 0, 0]; for (let i = 0; i < N; i++) for (let c = 0; c < 3; c++) this.mean[c] += tmpl.data[i * 4 + c] / N;
    this.tn = new Float64Array(N * 3); let ss = 0;
    for (let i = 0; i < N; i++) for (let c = 0; c < 3; c++) { const v = tmpl.data[i * 4 + c] - this.mean[c]; this.tn[i * 3 + c] = v; ss += v * v; }
    this.den = Math.sqrt(ss);
    // pochi punti "firma": quelli piu' lontani dal colore dominante, per scartare in fretta quasi tutte le posizioni
    const lum = i => (tmpl.data[i * 4] + tmpl.data[i * 4 + 1] + tmpl.data[i * 4 + 2]) / 3, cand = [];
    const ls = Array.from({length: N}, (_, i) => lum(i)).sort((a, b) => a - b), med = ls[N >> 1];
    for (let i = 0; i < N; i++) cand.push([Math.abs(lum(i) - med), i]);
    cand.sort((a, b) => b[0] - a[0]); this.firma = [];
    for (const [, i] of cand) { const x = i % w, y = (i / w) | 0; if (this.firma.every(([fx, fy]) => Math.abs(fx - x) + Math.abs(fy - y) >= 3)) this.firma.push([x, y, tmpl.data[i * 4], tmpl.data[i * 4 + 1], tmpl.data[i * 4 + 2]]); if (this.firma.length >= 10) break; }
  }
  /** TM_CCOEFF_NORMED in (x,y); -1 se fuori immagine */
  ncc(img, x, y) {
    const {w, h} = this; if (x < 0 || y < 0 || x + w > img.width || y + h > img.height) return -1;
    const N = w * h, s = [0, 0, 0], q = [0, 0, 0]; let num = 0;
    for (let j = 0; j < h; j++) for (let i = 0; i < w; i++) {
      const p = px(img, x + i, y + j), k = (j * w + i) * 3;
      for (let c = 0; c < 3; c++) { const v = img.data[p + c]; s[c] += v; q[c] += v * v; num += this.tn[k + c] * v; }
    }
    let varr = 0; for (let c = 0; c < 3; c++) varr += q[c] - s[c] * s[c] / N;
    const den = this.den * Math.sqrt(varr); return den > 1e-9 ? num / den : 0;
  }
  /** vicino a (x,y) entro `r` pixel: migliore {x,y,s} */
  locale(img, x, y, r = 6) {
    let best = null; for (let j = y - r; j <= y + r; j++) for (let i = x - r; i <= x + r; i++) { const s = this.ncc(img, i, j); if (!best || s > best.s) best = {x: i, y: j, s}; }
    return best;
  }
  /** ricerca su tutta l'immagine (prefiltro rapido sui punti firma, poi correlazione completa sui candidati) */
  globale(img) {
    const {w, h} = this, W = img.width, H = img.height, d = img.data, f = this.firma, tol = 60; let best = null;
    for (let y = 0; y + h <= H; y++) for (let x = 0; x + w <= W; x++) {
      let ok = true;
      for (let k = 0; k < f.length; k++) {
        const p = ((y + f[k][1]) * W + x + f[k][0]) * 4;
        if (Math.abs(d[p] - f[k][2]) + Math.abs(d[p + 1] - f[k][3]) + Math.abs(d[p + 2] - f[k][4]) > tol) { ok = false; break; }
      }
      if (!ok) continue; const s = this.ncc(img, x, y); if (!best || s > best.s) best = {x, y, s};
    }
    return best;
  }
}

export class Visione {
  constructor(ancoraImg, modelli) { this.ancora = new Ancora(ancoraImg); this.lettore = new LettoreCarte(modelli); this.ultimaConfidenza = 0; }
  /** pos = {x,y} atteso (dalla lettura precedente) oppure null per cercare su tutta l'immagine */
  trova(img, atteso) {
    if (atteso) { const r = this.ancora.locale(img, atteso.x, atteso.y, 6); this.ultimaConfidenza = r ? r.s : 0; if (r && r.s >= SOGLIA_ANCORA) return {x: r.x, y: r.y}; }
    const g = this.ancora.globale(img); this.ultimaConfidenza = g ? g.s : 0;
    return g && g.s >= SOGLIA_ANCORA ? {x: g.x, y: g.y} : null;
  }
  /** null se la finestra non c'e'; altrimenti {origine, mano[5], mazzo, punti} */
  leggi(img, atteso) {
    const pos = this.trova(img, atteso); if (!pos) return null;
    const {x: X, y: Y} = pos, mano = [];
    for (let i = 0; i < 5; i++) {
      const x = X + SLOT_DX + SLOT_PASSO * i, y = Y + SLOT_DY;
      if (x < 0 || y < 0 || x + 39 > img.width || y + 52 > img.height) { mano.push("ignota"); continue; }
      mano.push(this.lettore.leggiSlot(img, x, y));
    }
    const mz = leggiCifre(img, X + BOX_MAZZO[0], Y + BOX_MAZZO[1], BOX_MAZZO[2], BOX_MAZZO[3]);
    const pt = leggiCifre(img, X + BOX_PUNTI[0], Y + BOX_PUNTI[1], BOX_PUNTI[2], BOX_PUNTI[3]);
    return {origine: pos, mano, mazzo: mz !== null && +mz <= 24 ? +mz : null, punti: pt !== null ? +pt : null};
  }
}
