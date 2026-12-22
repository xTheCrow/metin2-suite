// Calcolo del consiglio (porting di calcola_consiglio in okey_overlay.py).
import * as E from "./engine.js";
import * as X from "./esatto.js";
export const SIMULAZIONI = 1500;

// memoria condivisa: i valori dipendono solo dallo stato, quindi valgono per tutta la partita (e oltre)
const ESATTO = new X.Esatto();

export function calcolaConsiglio(p, target, soglia = 0.20) {
  const mano = [...p.mano], deck = p.mazzoIgnoto;
  const k = p.mazzoX == null ? deck.length : Math.max(0, Math.min(p.mazzoX, deck.length));
  // dinamico: valore atteso con l'oro che vale 1/soglia volte l'argento (una regola coerente per tutta la partita).
  // Con l'argento gia' fatto resta solo l'oro: si usa direttamente la probabilita' di oro.
  const dinamico = target === 0, peso = dinamico && p.punti < 300 ? X.pesoDaSoglia(soglia) : null;
  let res = null, esatto = false;
  if (X.fattibile(k, deck.length)) {          // finale: calcolo esatto (tutte le pescate, gioco perfetto)
    try {
      if (ESATTO.n > 1500000) ESATTO.svuota();  // limite di memoria
      res = ESATTO.valuta(mano, deck, p.punti, k, undefined, peso); esatto = true;
    } catch (e) { if (!(e instanceof X.Troppo)) throw e; res = null; }
  }
  if (!res) {
    res = E.evaluate(mano, deck, p.punti, {sims: SIMULAZIONI, deckLen: p.mazzoX});
    if (peso !== null) for (const r of res) { r.util = r.p300 + (peso - 1) * r.p400; r.peso = peso; }
  }
  if (!res.length) return null;
  let rk;
  if (peso !== null) {
    rk = X.rankUtil(res, esatto ? null : SIMULAZIONI);
    const mx4 = Math.max(...res.map(r => r.p400)), tol4 = esatto ? 1e-9 : Math.max(2 * Math.sqrt(Math.max(mx4, 1 / SIMULAZIONI) * (1 - mx4) / SIMULAZIONI), 1 / SIMULAZIONI);
    target = mx4 > 0 && rk.sorted[0].p400 >= mx4 - tol4 ? 400 : 300;   // per i testi: verso l'oro o l'argento
  } else {
    if (target === 0 || p.punti >= 300) target = 400;               // argento gia' fatto: resta solo l'oro
    rk = esatto ? X.rankEsatto(res, target) : E.rankMoves(res, SIMULAZIONI, target);
  }
  const ord = rk.sorted, best = ord[0], nxt = ord.length > 1 ? ord[1] : null, crit = rk.criterion, tol = rk.tol;
  const maxDisp = p.punti + E.maxRemaining(E.maskOf(mano) | E.maskOf(deck));
  const oroAperto = p.punti >= 400 || maxDisp >= 400, argAperto = p.punti >= 300 || maxDisp >= 300;
  // Terminare conviene quando altri punti non possono piu' cambiare la ricompensa. Solo se e' CERTO: oro gia' fatto,
  // oppure argento fatto e oro impossibile (massimo teorico < 400, o 0% nel calcolo esatto). Lo 0% delle simulazioni
  // non basta (sottostimano). Controllo di sicurezza: il punteggio letto deve essere ottenibile con le carte uscite.
  const maxP400 = Math.max(...res.map(r => r.p400)), oroImpossibile = !oroAperto || (esatto && maxP400 === 0);
  const puntiCoerenti = p.punti <= E.maxRemaining(E.maskOf([...(p.usate || [])]));
  let termina = null, terminaPerche = "";
  if (puntiCoerenti && p.punti >= 400) { termina = "oro"; terminaPerche = `Hai ${p.punti} punti: l'oro è già tuo. Altri punti non cambiano la ricompensa.`; }
  else if (puntiCoerenti && p.punti >= 300 && oroImpossibile) {
    termina = "argento";
    terminaPerche = `Hai ${p.punti} punti: l'argento è già tuo. L'oro è impossibile: ` + (!oroAperto ? `anche usando tutte le carte rimaste arrivi al massimo a ${maxDisp}.` : "nessuna sequenza di pescate arriva a 400 (calcolo esatto).") + " Altri punti non cambiano la ricompensa.";
  }
  let avviso = "";
  if (!puntiCoerenti && p.punti >= 300) avviso = `Punteggio letto (${p.punti}) più alto di quello ottenibile con le carte uscite: non consiglio di terminare (lettura dubbia o pagina aperta a partita iniziata).`;
  else if (p.punti >= 300 && !termina && maxP400 === 0) avviso = `Argento già tuo. Oro 0% nelle simulazioni ma non impossibile (massimo teorico ${maxDisp}): continuare non ti fa perdere niente.`;
  else if (target >= 400 && !oroAperto) avviso = `Oro non più raggiungibile (max ${maxDisp}): ottimizzo l'argento.`;
  else if (target >= 300 && !argAperto) avviso = `Argento non più raggiungibile (max ${maxDisp}): ottimizzo il punteggio.`;
  const lungo = c => `${E.num(c)} ${E.COL_NAME[E.col(c)]}`;
  const etich = m => (m.type === "play" ? "Gioca " : "Scarta ") + m.cards.map(lungo).join(" · ");
  let perche;
  if (!nxt) perche = "Unica mossa disponibile.";
  else if (crit === "util") {
    const pc = x => (x * 100).toFixed(1).replace(/\.0$/, "") + "%";
    perche = best.util - nxt.util <= tol ? `Alla pari con "${etich(nxt).toLowerCase()}" sul valore${esatto ? " (identico)" : ""}: va bene anche quella; a parità scelgo più oro.`
      : `Meglio di "${etich(nxt).toLowerCase()}": oro ${pc(best.p400)} e argento ${pc(best.p300)} contro oro ${pc(nxt.p400)} e argento ${pc(nxt.p300)} (valore = argento + ${+(peso - 1).toFixed(2)}×oro).`;
  }
  else if (crit === "mean") perche = `Batte "${etich(nxt).toLowerCase()}" di ${Math.round(best.mean - nxt.mean)} punti di media.`;
  else {
    const gap = best[crit] - nxt[crit], cosa = crit === "p400" ? "sull'oro" : "sull'argento";
    perche = gap <= tol ? `Alla pari con "${etich(nxt).toLowerCase()}" ${cosa}${esatto ? " (stessa identica probabilità)" : ""}: va bene anche quella; a parità scelgo più punti medi.`
                        : `Preferita a "${etich(nxt).toLowerCase()}" di ${(gap * 100).toFixed(1)} pp ${cosa}.`;
  }
  if (best.type === "play") perche += ` Vale +${best.pts} pt (${E.tripleKind(best.cards)}).`;
  return {
    mossa: best, titolo: etich(best), perche, avviso,
    alternative: ord.slice(1, 4).map(m => ({nome: (m.type === "play" ? "Gioca " : "Scarta ") + m.cards.map(E.cname).join(" "), pts: m.pts, p400: m.p400, p300: m.p300})),
    p400: best.p400, p300: best.p300, oroAperto, argAperto, targetEff: target, esatto, termina, terminaPerche, maxDisp,
  };
}

// Preparazione in anticipo (tempi morti): risolve un pezzo del finale esatto di una posizione futura, entro `budget`
// stati nuovi. I risultati restano nella memoria condivisa. -> true se la posizione e' completa.
export const MAZZO_ESATTO = X.MAZZO_MAX;
export function riscalda(p, target, soglia, budget) {
  const deck = p.mazzoIgnoto, k = Math.max(0, Math.min(p.mazzoX, deck.length));
  if (!X.fattibile(k, deck.length)) return true;
  const peso = target === 0 && p.punti < 300 ? X.pesoDaSoglia(soglia) : null;
  try { ESATTO.valuta(p.mano, deck, p.punti, k, budget, peso); return true; }
  catch (e) { if (e instanceof X.Troppo) return false; throw e; }
}
