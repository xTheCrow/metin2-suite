// Calcolo del consiglio (porting di calcola_consiglio in okey_overlay.py).
import * as E from "./engine.js";
export const SIMULAZIONI = 1500;

export function calcolaConsiglio(p, target, soglia = 0.20) {
  const mano = [...p.mano], deck = p.mazzoIgnoto;
  const res = E.evaluate(mano, deck, p.punti, {sims: SIMULAZIONI, deckLen: p.mazzoX});
  if (!res.length) return null;
  if (target === 0) target = Math.max(...res.map(r => r.p400)) > soglia ? 400 : 300;       // dinamico: decide a ogni mossa
  const rk = E.rankMoves(res, SIMULAZIONI, target), ord = rk.sorted, best = ord[0], nxt = ord.length > 1 ? ord[1] : null, crit = rk.criterion, tol = rk.tol;
  const maxDisp = p.punti + E.maxRemaining(E.maskOf(mano) | E.maskOf(deck));
  const oroAperto = p.punti >= 400 || maxDisp >= 400, argAperto = p.punti >= 300 || maxDisp >= 300;
  let avviso = "";
  if (target >= 400 && !oroAperto) avviso = `Oro non più raggiungibile (max ${maxDisp}): ottimizzo l'argento.`;
  else if (target >= 300 && !argAperto) avviso = `Argento non più raggiungibile (max ${maxDisp}): ottimizzo il punteggio.`;
  const lungo = c => `${E.num(c)} ${E.COL_NAME[E.col(c)]}`;
  const etich = m => (m.type === "play" ? "Gioca " : "Scarta ") + m.cards.map(lungo).join(" · ");
  let perche;
  if (!nxt) perche = "Unica mossa disponibile.";
  else if (crit === "mean") perche = `Batte "${etich(nxt).toLowerCase()}" di ${Math.round(best.mean - nxt.mean)} punti di media.`;
  else {
    const gap = best[crit] - nxt[crit], cosa = crit === "p400" ? "sull'oro" : "sull'argento";
    perche = gap <= tol ? `Alla pari con "${etich(nxt).toLowerCase()}" ${cosa}: decide il punteggio medio.`
                        : `Preferita a "${etich(nxt).toLowerCase()}" di ${(gap * 100).toFixed(1)} pp ${cosa}.`;
  }
  if (best.type === "play") perche += ` Vale +${best.pts} pt (${E.tripleKind(best.cards)}).`;
  return {
    mossa: best, titolo: etich(best), perche, avviso,
    alternative: ord.slice(1, 4).map(m => ({nome: (m.type === "play" ? "Gioca " : "Scarta ") + m.cards.map(E.cname).join(" "), pts: m.pts, p400: m.p400, p300: m.p300})),
    p400: best.p400, p300: best.p300, oroAperto, argAperto, targetEff: target,
  };
}
