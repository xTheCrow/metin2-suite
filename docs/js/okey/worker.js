// Worker dell'Okey: lettura dello schermo + memoria di partita + calcolo del consiglio, fuori dal thread dell'interfaccia.
import {Visione} from "./vision.js";
import {Partita} from "./partita.js";
import {calcolaConsiglio} from "./consiglio.js";
import * as E from "./engine.js";

let visione = null, partita = new Partita(), cache = {chiave: null, target: null, soglia: null, consiglio: null};
let fineRegistrata = false, mancante = false, bloccataLoggata = false, nVista = 0, registrata = false;

async function immagine(url) {
  const bmp = await createImageBitmap(await (await fetch(url)).blob());
  const c = new OffscreenCanvas(bmp.width, bmp.height), x = c.getContext("2d", {willReadFrequently: true}); x.drawImage(bmp, 0, 0);
  return x.getImageData(0, 0, bmp.width, bmp.height);
}

onmessage = async ev => {
  const m = ev.data;
  if (m.t === "init") {
    const base = m.base; visione = new Visione(await immagine(base + "okey_assets/anchor_punti.png"), await (await fetch(base + "okey_assets/cifre_carte.json")).json());
    postMessage({t: "pronto"});
  } else if (m.t === "reset") {
    partita = new Partita(); cache = {chiave: null, target: null, soglia: null, consiglio: null}; fineRegistrata = false; mancante = false; nVista = 0; registrata = false;
  } else if (m.t === "frame") {
    const log = [], t0 = performance.now();
    const img = {data: new Uint8ClampedArray(m.buf), width: m.w, height: m.h};
    const lettura = visione.leggi(img, m.atteso);
    let dati = null, nuovaFine = null;
    if (!lettura) {
      if (!mancante) { log.push(`FINESTRA NON TROVATA confidenza_max=${visione.ultimaConfidenza.toFixed(3)} (serve >= 0.90)`); mancante = true; }
    } else {
      mancante = false;
      const prima = [partita.mano.slice(), partita.mazzoX, partita.punti];
      const cambiato = partita.aggiorna(lettura);
      if (partita.nPartita !== nVista) {
        // nuova partita: se la precedente e' stata chiusa con «Termina» prima della fine, va contata adesso
        const pp = partita.puntiPrecedente;
        if (!registrata && pp) { nuovaFine = pp >= 400 ? "oro" : pp >= 300 ? "argento" : "bronzo"; log.push(`PARTITA TERMINATA PRIMA DELLA FINE punti=${pp} -> ${nuovaFine}`); }
        nVista = partita.nPartita; registrata = false;
      }
      while (partita.rettifiche.length) log.push("RETTIFICA " + partita.rettifiche.shift());
      if (cambiato) log.push(`STATO mano=[${partita.mano.map(E.cname)}] X=${partita.mazzoX} punti=${partita.punti} usate=${partita.usate.size} mancanti=${partita.mancanti}`
        + (JSON.stringify(prima[0]) !== JSON.stringify(partita.mano) ? ` (prima [${prima[0].map(E.cname)}])` : ""));
      let fase = partita.fase(), consiglio = null;
      if (partita.bloccata) {           // carte cambiate ma contatore X illeggibile: niente consiglio vecchio
        fase = "lettura";
        if (!bloccataLoggata) { bloccataLoggata = true; log.push(`MAZZO ILLEGGIBILE carte lette [${lettura.mano.filter(s => s && s !== "ignota").map(s => E.cname(E.cid(s.num, s.col)))}] mano memorizzata [${partita.mano.map(E.cname)}]`); }
      } else bloccataLoggata = false;
      if (fase === "consiglio") {
        const chiave = partita.statoChiave();
        if (cache.chiave === chiave && cache.target === m.target && cache.soglia === m.soglia) consiglio = cache.consiglio;
        else { try { consiglio = calcolaConsiglio(partita, m.target, m.soglia); } catch (e) { log.push("ERRORE calcolo consiglio: " + e); } cache = {chiave, target: m.target, soglia: m.soglia, consiglio}; }
      }
      if (fase === "fine" && !fineRegistrata && partita.punti) { fineRegistrata = registrata = true; nuovaFine = partita.esito().toLowerCase(); log.push(`FINE PARTITA punti=${partita.punti} -> ${nuovaFine}`); }
      if (fase !== "fine") fineRegistrata = false;
      dati = {fase, mano: partita.mano, slot: lettura.mano, punti: partita.punti, mazzo: partita.mazzoX, mancanti: partita.mancanti,
              daPescare: partita.daPescare(), inferite: [...partita.inferite].sort((a, b) => a - b), usate: [...partita.usate].sort((a, b) => a - b), consiglio, esito: partita.esito()};
    }
    postMessage({t: "out", id: m.id, lettura, dati, conf: visione.ultimaConfidenza, log, fine: nuovaFine, ms: performance.now() - t0});
  }
};
