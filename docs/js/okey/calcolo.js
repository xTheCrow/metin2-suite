// Worker del CALCOLO del consiglio (simulazioni / calcolo esatto), separato da quello che legge lo schermo:
// cosi' la lettura continua a girare anche mentre un calcolo lungo (finale esatto: fino a qualche secondo) e' in corso,
// e nessuna carta pescata in quel momento va persa.
// Nei tempi morti (mentre il giocatore decide) prepara in anticipo il finale esatto delle posizioni che possono
// venire dopo la mossa consigliata: quando ci si arriva, il consiglio esatto e' quasi immediato.
import {calcolaConsiglio, riscalda, MAZZO_ESATTO} from "./consiglio.js";

const PASSO = 20000;        // stati per ogni pezzetto di preparazione (~0,1 s): una richiesta nuova aspetta al massimo questo
let coda = [], timer = null;

function stato(mano, usate, mazzoX, punti) {
  const u = new Set(usate);
  return {mano, usate: u, mazzoX, punti, mazzoIgnoto: Array.from({length: 24}, (_, c) => c).filter(c => !u.has(c) && !mano.includes(c))};
}

function prepara(p, cons, target, soglia) {
  coda = [];
  const m = cons && cons.mossa;
  // solo se adesso si stima con le simulazioni e dopo lo scarto si entra nel calcolo esatto
  if (!m || cons.esatto || m.type !== "discard" || p.mazzoX - 1 > MAZZO_ESATTO || p.mazzoX < 1) return;
  const resto = p.mano.filter(c => !m.cards.includes(c)), usate = [...p.usate, ...m.cards];
  for (const x of p.mazzoIgnoto) coda.push({p: stato([...resto, x], usate, p.mazzoX - 1, p.punti), target, soglia});
  timer = setTimeout(passo, 0);
}
function passo() {
  timer = null;
  if (!coda.length) return;
  const t = coda[0];
  if (riscalda(t.p, t.target, t.soglia, PASSO)) coda.shift();
  timer = setTimeout(passo, 0);
}

onmessage = ev => {
  const m = ev.data;
  if (m.t !== "calcola") return;
  coda = []; if (timer) { clearTimeout(timer); timer = null; }      // la richiesta vera ha la precedenza
  const t0 = performance.now();
  const p = stato(m.mano, m.usate, m.mazzoX, m.punti);
  let consiglio = null, errore = null;
  try { consiglio = calcolaConsiglio(p, m.target, m.soglia); } catch (e) { errore = String(e); }
  postMessage({t: "consiglio", chiave: m.chiave, consiglio, errore, ms: performance.now() - t0});
  if (consiglio) prepara(p, consiglio, m.target, m.soglia);
};
