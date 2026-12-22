// Memoria della partita Okey: trasforma le letture in uno stato stabile (mano, carte uscite, mazzo residuo,
// punteggio). Porting di okey_partita.py, compresa l'auto-correzione delle letture incoerenti.
import * as E from "./engine.js";

export class Partita {
  static CONFERME = 2;                                  // frame uguali di fila prima di accettare una lettura
  constructor() { this.nPartita = 0; this.puntiPrecedente = 0; this.reset(); }   // per lo storico: partite iniziate, punti della precedente
  reset() {
    this.mano = []; this.usate = new Set(); this.mazzoX = null; this.punti = 0; this.inferite = new Set();
    this.cand = null; this.nCand = 0; this.candPunti = null; this.nPunti = 0; this.iniziata = false;
    this.permanenza = new Map(); this.sospette = new Set(); this.rettifiche = [];
    this.disallineate = 0;   // frame di fila con carte diverse dalla mano memorizzata ma mazzo (X) illeggibile
  }
  static carte(lettura) {
    const ids = [], inf = new Set(); let ok = true;
    for (const s of lettura.mano) {
      if (s === null) continue;
      if (s === "ignota") { ok = false; continue; }
      const c = E.cid(s.num, s.col); ids.push(c); if (s.aff !== "sicura") inf.add(c);
    }
    if (new Set(ids).size !== ids.length) ok = false;   // stessa carta due volte: lettura sbagliata
    return {ids, inf, ok};
  }
  /** Integra un frame. true se lo stato stabile e' cambiato. */
  aggiorna(lettura) {
    const {ids, inf, ok} = Partita.carte(lettura), x = lettura.mazzo, punti = lettura.punti;
    if (!ok || x === null) {
      // carte cambiate ma contatore X illeggibile: lo stato memorizzato e' vecchio (vedi `bloccata`)
      const a = [...ids].sort((p, q) => p - q), b = [...this.mano].sort((p, q) => p - q);
      if (ok && x === null && JSON.stringify(a) !== JSON.stringify(b)) this.disallineate++;
      return false;
    }
    this.disallineate = 0;
    const chiave = JSON.stringify([[...ids].sort((a, b) => a - b), x]);
    if (chiave === this.cand) this.nCand++; else { this.cand = chiave; this.nCand = 1; }
    if (punti !== null) { if (punti === this.candPunti) this.nPunti++; else { this.candPunti = punti; this.nPunti = 1; } }
    if (this.nCand < Partita.CONFERME) return false;
    for (const c of ids) this.permanenza.set(c, (this.permanenza.get(c) || 0) + 1);
    for (const c of inf) this.sospette.add(c);

    let cambiato = false;
    const puntiPrima = this.punti;                 // per lo storico, prima che la nuova partita lo azzeri
    if (punti !== null && this.nPunti >= Partita.CONFERME && punti % 10 === 0 && punti !== this.punti && (punti > this.punti || (x === 24 && !ids.length) || this.nPunti >= 10)) { this.punti = punti; cambiato = true; }
    if ((x === 24 && !ids.length && (this.iniziata || this.mano.length || this.usate.size)) || (this.mazzoX !== null && x > this.mazzoX)) {   // nuova partita (o mazzo rimescolato)
      this.puntiPrecedente = puntiPrima; this.nPartita++;
      this.reset(); this.punti = (punti !== null && punti % 10 === 0 && punti < 300) ? punti : 0; this.cand = null; if (x === 24) this.mazzoX = 24; return true;
    }
    const stabile = [...ids].sort((a, b) => a - b);
    if (JSON.stringify(stabile) !== JSON.stringify([...this.mano].sort((a, b) => a - b)) || x !== this.mazzoX) {
      for (const c of this.mano) if (!stabile.includes(c)) this.usate.add(c);
      for (const c of stabile) this.usate.delete(c);       // una carta rimessa in mano torna 'viva'
      this.mano = stabile; this.mazzoX = x; this.inferite = inf; this.iniziata = this.iniziata || ids.length > 0; cambiato = true;
    }
    if (this._riconcilia()) cambiato = true;
    return cambiato;
  }
  /** Piu' carte viste di quelle pescate: tolgo dal conto le "fantasma" piu' sospette. */
  _riconcilia() {
    const eccesso = -this.mancanti; if (eccesso <= 0 || !this.usate.size) return false;
    const ordine = [...this.usate].sort((a, b) => (this.sospette.has(a) ? 0 : 1) - (this.sospette.has(b) ? 0 : 1)
      || (this.permanenza.get(a) || 0) - (this.permanenza.get(b) || 0) || a - b);
    const tolte = ordine.slice(0, eccesso); for (const c of tolte) this.usate.delete(c);
    this.rettifiche.push(`letture incoerenti: tolte dal conto [${tolte.map(E.cname)}] (eccesso ${eccesso}, X=${this.mazzoX}, mano=${this.mano.length})`);
    return true;
  }
  /** carte in gioco diverse da quelle memorizzate ma mazzo illeggibile: il consiglio sarebbe quello vecchio */
  get bloccata() { return this.disallineate >= 8; }       // ~1 s alla velocita' di cattura (circa 8-10 letture al secondo)
  get mazzoIgnoto() { return Array.from({length: 24}, (_, c) => c).filter(c => !this.usate.has(c) && !this.mano.includes(c)); }
  get mancanti() { return this.mazzoX === null ? 0 : (24 - this.mazzoX) - (this.usate.size + this.mano.length); }
  fase() {
    if (this.mazzoX === null || (!this.mano.length && !this.iniziata)) return this.mazzoX !== 24 ? "attesa" : "pesca";
    const x = this.mazzoX;
    if (x > 0 && this.mano.length < 5) return "pesca";
    if (x === 0) return E.handTriples(E.maskOf(this.mano)).length ? "consiglio" : "fine";
    return "consiglio";
  }
  daPescare() { return this.mazzoX === null ? 0 : Math.max(0, Math.min(5 - this.mano.length, this.mazzoX)); }
  statoChiave() { return JSON.stringify([[...this.mano].sort((a, b) => a - b), [...this.usate].sort((a, b) => a - b), this.punti, this.mazzoX]); }
  esito() { return this.punti >= 400 ? "ORO" : this.punti >= 300 ? "ARGENTO" : "BRONZO"; }
}
