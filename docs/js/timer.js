import {chiave} from "./dati.js";

export const fmt = s => { s = Math.max(0, Math.floor(s + 0.999)); const h = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60), x = s % 60;
  return (h ? `${h}:${String(m).padStart(2, "0")}` : `${m}`) + `:${String(x).padStart(2, "0")}`; };
export const fmtDur = s => { const h = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60); return (h ? `${h}h ` : "") + (m ? `${m}m` : (h ? "" : "—")); };
export function parseTempo(t) {
  const p = String(t || "").trim().split(":").map(x => x.trim());
  if (!p.length || p.some(x => !/^\d+$/.test(x))) return null;
  const n = p.map(Number);
  return n.length === 1 ? n[0] * 60 : n.length === 2 ? n[0] * 60 + n[1] : n.length === 3 ? n[0] * 3600 + n[1] * 60 + n[2] : null;
}
const el = (tag, cls, txt) => { const e = document.createElement(tag); if (cls) e.className = cls; if (txt != null) e.textContent = txt; return e; };

export class Timer {
  constructor(radice, dati, {salva, avviso}) {
    this.root = radice; this.d = dati; this.salva = salva; this.avviso = avviso;
    this.tiles = {}; this.avvisati = new Set();
    this.costruisci();
  }
  nomeCol(did) { return (this.d.cols.find(c => c.id === did) || {}).nome || did; }

  costruisci() {
    const d = this.d, t = this.root; t.replaceChildren(); this.tiles = {};
    t.style.gridTemplateColumns = `minmax(140px,170px) repeat(${d.cols.length}, minmax(150px,1fr))`;
    t.appendChild(el("div", "intest"));
    for (const col of d.cols) {
      const h = el("div", "intest");
      const n = el("input", "nome-col"); n.type = "text"; n.value = col.nome; n.maxLength = 24;
      n.onchange = () => { col.nome = n.value.trim() || col.nome; n.value = col.nome; this.salva(); };
      const dur = el("div", "dur"); const cur = d.dur[col.id] || 0;
      const hh = el("input"); hh.type = "number"; hh.min = 0; hh.max = 999; hh.value = Math.floor(cur / 3600); hh.title = "ore";
      const mm = el("input"); mm.type = "number"; mm.min = 0; mm.max = 59; mm.value = Math.floor(cur % 3600 / 60); mm.title = "minuti";
      const ch = () => { const v = Math.max(0, (parseInt(hh.value) || 0)) * 3600 + Math.max(0, Math.min(59, parseInt(mm.value) || 0)) * 60;
        if (v !== d.dur[col.id]) { d.dur[col.id] = v; this.salva(); } };
      hh.onchange = mm.onchange = ch;
      const x = el("button", "x", "✕"); x.title = "Rimuovi colonna"; x.onclick = () => this.rimuoviCol(col);
      dur.append(hh, el("span", null, "h"), mm, el("span", null, "m"), x);
      h.append(n, dur); t.appendChild(h);
    }
    for (const pg of d.chars) {
      const r = el("div", "pg"); const n = el("input"); n.type = "text"; n.value = pg.nome; n.maxLength = 24;
      n.onchange = () => { pg.nome = n.value.trim() || pg.nome; n.value = pg.nome; this.salva(); };
      const x = el("button", "x", "✕"); x.title = "Rimuovi personaggio"; x.onclick = () => this.rimuoviPg(pg);
      r.append(n, x); t.appendChild(r);
      for (const col of d.cols) t.appendChild(this.creaTile(pg, col));
    }
  }

  creaTile(pg, col) {
    const k = chiave(pg.id, col.id);
    const tile = el("div", "tile nodur"), tt = el("div", "t"), s = el("div", "s"), bar = el("div", "bar"), fill = el("i"), b = el("button", "b");
    bar.appendChild(fill); tile.append(tt, s, bar, b);
    b.onclick = () => this.azione(k);
    tt.onclick = () => { if (tile.classList.contains("run") || tile.classList.contains("soon")) this.correggi(k); };
    tt.title = "Clic per correggere il tempo rimasto";
    this.tiles[k] = {tile, tt, s, fill, b, pg, col};
    return tile;
  }

  azione(k) {
    const did = k.split("|")[1], now = Date.now() / 1000;
    if (this.d.end[k] > now) delete this.d.end[k]; else this.d.end[k] = now + (this.d.dur[did] || 0);
    this.salva(); this.tick(true);
  }
  correggi(k) {
    if (!(this.d.end[k] > Date.now() / 1000)) return;
    const t = prompt("Tempo rimasto (mm, mm:ss oppure hh:mm:ss):");
    const s = t ? parseTempo(t) : null;
    if (s != null) { this.d.end[k] = Date.now() / 1000 + s; this.salva(); this.tick(true); }
  }
  aggiungiPg() { this.d.chars.push({id: this.d.nid, nome: `PG ${this.d.chars.length + 1}`}); this.d.nid++; this.salva(); this.costruisci(); this.tick(true); }
  rimuoviPg(pg) {
    if (!confirm(`Rimuovere ${pg.nome}?`)) return;
    this.d.chars = this.d.chars.filter(c => c !== pg);
    for (const c of this.d.cols) delete this.d.end[chiave(pg.id, c.id)];
    this.salva(); this.costruisci(); this.tick(true);
  }
  aggiungiCol() {
    const nome = (prompt("Nome del nuovo timer (es. Dungeon, Boss, Evento):") || "").trim(); if (!nome) return;
    this.d.ncol++; let id = `c${this.d.ncol}`; while (this.d.cols.some(c => c.id === id)) { this.d.ncol++; id = `c${this.d.ncol}`; }
    this.d.cols.push({id, nome}); this.d.dur[id] = 0; this.salva(); this.costruisci(); this.tick(true);
  }
  rimuoviCol(col) {
    if (this.d.cols.length <= 1) return alert("Serve almeno una colonna.");
    if (!confirm(`Rimuovere la colonna «${col.nome}»?`)) return;
    this.d.cols = this.d.cols.filter(c => c !== col); delete this.d.dur[col.id];
    for (const pg of this.d.chars) delete this.d.end[chiave(pg.id, col.id)];
    this.salva(); this.costruisci(); this.tick(true);
  }

  // Segnala (una volta sola) cio' che e' scaduto mentre la pagina era chiusa.
  scadutiAPaginaChiusa() {
    const now = Date.now() / 1000, v = [];
    for (const pg of this.d.chars) for (const c of this.d.cols) {
      const k = chiave(pg.id, c.id), e = this.d.end[k];
      if (e && e <= now) { this.avvisati.add(k + "@" + e); v.push(`${pg.nome} ${c.nome}`); }
    }
    return v;
  }

  tick(soloUi = false) {
    const now = Date.now() / 1000; let prossimo = null; const pronti = [];
    for (const [k, o] of Object.entries(this.tiles)) {
      const did = o.col.id, end = this.d.end[k], dur = this.d.dur[did] || 0;
      if (end && end > now) {
        const rim = end - now, soon = this.d.pre > 0 && rim <= this.d.pre * 60;
        o.tile.className = "tile " + (soon ? "soon" : "run");
        o.tt.textContent = fmt(rim);
        o.s.textContent = "pronto alle " + new Date(end * 1000).toLocaleTimeString("it-IT", {hour: "2-digit", minute: "2-digit"});
        o.b.textContent = "Annulla"; o.fill.style.width = (dur ? Math.max(0, Math.min(100, (1 - rim / dur) * 100)) : 0) + "%";
        if (!prossimo || end < prossimo[0]) prossimo = [end, o.pg.nome, o.col.nome];
        const kk = "p" + k + "@" + end;
        if (soon && !soloUi && !this.avvisati.has(kk)) { this.avvisati.add(kk); this.avviso(`${o.pg.nome}: ${o.col.nome} tra ${this.d.pre} min`, "TRA POCO"); }
      } else {
        const kk = k + "@" + end;
        if (end && !soloUi && !this.avvisati.has(kk)) { this.avvisati.add(kk); if (now - end < 30) this.avviso(`${o.pg.nome}: ${o.col.nome} è pronto!`, "DUNGEON PRONTO"); }
        o.fill.style.width = "0";
        if (dur <= 0) { o.tile.className = "tile nodur"; o.tt.textContent = "imposta la durata"; o.s.textContent = ""; }
        else { o.tile.className = "tile ready"; o.tt.textContent = "PRONTO"; o.s.textContent = "cooldown " + fmtDur(dur); o.b.textContent = "Avvia  " + fmtDur(dur); pronti.push(`${o.pg.nome} ${o.col.nome}`); }
      }
    }
    return {prossimo, pronti, now};
  }
}
