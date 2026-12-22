// Scheda Okey: cattura dello schermo (condivisione del browser), pannello dei consigli, pannello flottante.
import * as E from "./engine.js";
import {MARGINI_ROI, SLOT_DX, SLOT_DY, SLOT_PASSO, BOX_MAZZO, BOX_PUNTI} from "./vision.js";
import {avviaOrologio} from "../orologio.js";
import {MAZZO_MAX} from "./esatto.js";

const $ = s => document.querySelector(s);
const COL_CARTE = ["#2a7fd0", "#d03030", "#e0b820"];
const FILE_STORICO = "metin2suite.okey.storico";
const BASE = new URL("../../", import.meta.url).href;

export function avviaOkey(dati, salvaTutto) {
  const log = []; const tlog = (t) => { const r = `${new Date().toTimeString().slice(0, 8)}  ${t}`; log.push(r); if (log.length > 3000) log.shift(); };
  let storico = {oro: 0, argento: 0, bronzo: 0};
  try { storico = {...storico, ...JSON.parse(localStorage.getItem(FILE_STORICO))}; } catch {}
  const salvaStorico = () => { try { localStorage.setItem(FILE_STORICO, JSON.stringify(storico)); } catch {} };

  let worker = null, pronto = false, occupato = false, idFrame = 0, ultimoOk = 0;
  let stream = null, video = null, fermaClock = null;
  let roi = null, atteso = null, ultimaPos = null;        // roi = {x,y,w,h} nel frame del video
  const cv = document.createElement("canvas"), cx = cv.getContext("2d", {willReadFrequently: true});
  let ultimo = {dati: null, lettura: null};

  // --- obiettivo ----------------------------------------------------------
  const targetNum = () => ({oro: 400, argento: 300, dinamico: 0})[dati.okey_target];
  function mostraTarget() {
    for (const b of document.querySelectorAll("#ok-target button")) b.classList.toggle("attiva", b.dataset.t === dati.okey_target);
    disegna();
  }
  for (const b of document.querySelectorAll("#ok-target button")) b.onclick = () => { dati.okey_target = b.dataset.t; salvaTutto(); mostraTarget(); };
  $("#ok-soglia").value = dati.okey_soglia;
  $("#ok-soglia").onchange = () => { dati.okey_soglia = Math.max(1, Math.min(99, parseInt($("#ok-soglia").value) || 20)); $("#ok-soglia").value = dati.okey_soglia; salvaTutto(); };

  // --- worker -------------------------------------------------------------
  function avviaWorker() {
    worker = new Worker(new URL("./worker.js", import.meta.url), {type: "module"});
    worker.onerror = e => { tlog("ERRORE worker: " + (e.message || e)); stato("errore nel motore di lettura (vedi log)", "no"); };
    worker.onmessage = ev => {
      const m = ev.data;
      if (m.t === "pronto") { pronto = true; return; }
      if (m.t !== "out") return;
      occupato = false;
      for (const l of m.log) tlog(l);
      if (m.fine) { storico[m.fine]++; salvaStorico(); }
      ultimo = {dati: m.dati, lettura: m.lettura, conf: m.conf, ms: m.ms};
      if (m.dati) ultimo.dati = conConsiglio(m.dati);
      if (m.lettura) {
        ultimoOk = performance.now();
        const o = m.lettura.origine;
        if (!roi) {                                         // trovata sul fotogramma intero: da ora catturo solo la zona utile
          const vw = video.videoWidth, vh = video.videoHeight, g = MARGINI_ROI;
          const x = Math.max(0, o.x - g.sx), y = Math.max(0, o.y - g.su), x2 = Math.min(vw, o.x + g.dx), y2 = Math.min(vh, o.y + g.giu);
          roi = {x, y, w: x2 - x, h: y2 - y}; tlog(`FINESTRA TROVATA in (${o.x},${o.y}) conf=${m.conf.toFixed(3)} -> cattura ridotta ${roi.w}x${roi.h}`);
          atteso = {x: o.x - roi.x, y: o.y - roi.y};
        } else atteso = {x: o.x, y: o.y};
        stato(`● finestra trovata · ${Math.round(m.ms)} ms`, "ok");
      } else if (roi) { roi = null; atteso = null; tlog("finestra persa: ricerca su tutto il fotogramma"); }
      if (!m.lettura) stato(`○ finestra Okey non trovata (confidenza ${(m.conf || 0).toFixed(2)})`, "no");
      disegna(); anteprima();
    };
    worker.postMessage({t: "init", base: BASE});
    calc = new Worker(new URL("./calcolo.js", import.meta.url), {type: "module"});
    calc.onerror = e => tlog("ERRORE calcolo: " + (e.message || e));
    calc.onmessage = ev => {
      const r = ev.data; calcInCorso = null;
      if (r.errore) tlog("ERRORE calcolo consiglio: " + r.errore);
      calcRisultato = {chiave: r.chiave, consiglio: r.consiglio};
      if (r.ms > 800) tlog(`calcolo lungo: ${Math.round(r.ms)} ms`);
      if (calcAttesa && calcAttesa.chiave !== r.chiave) { const q = calcAttesa; calcAttesa = null; chiediCalcolo(q); } else calcAttesa = null;
      disegna();
    };
  }
  // --- consiglio: un calcolo alla volta; se nel frattempo lo stato cambia, si calcola solo l'ultimo -------------
  let calc = null, calcInCorso = null, calcAttesa = null, calcRisultato = {chiave: null, consiglio: null};
  function chiediCalcolo(req) {
    if (calcInCorso === req.chiave || calcRisultato.chiave === req.chiave) return;
    if (calcInCorso) { calcAttesa = req; return; }
    calcInCorso = req.chiave; calc.postMessage({t: "calcola", ...req});
  }
  function conConsiglio(d) {        // aggiunge ai dati della lettura il consiglio, se e' gia' pronto per QUESTO stato
    if (!d || !d.richiesta) return d;
    const chiave = JSON.stringify([d.richiesta.chiave, targetNum(), dati.okey_soglia]);
    chiediCalcolo({...d.richiesta, chiave, target: targetNum(), soglia: dati.okey_soglia / 100});
    return calcRisultato.chiave === chiave ? {...d, consiglio: calcRisultato.consiglio} : d;
  }

  // --- cattura ------------------------------------------------------------
  async function condividi() {
    try {
      stream = await navigator.mediaDevices.getDisplayMedia({video: {frameRate: 30}, audio: false});
    } catch (e) { stato("condivisione annullata", "no"); return; }
    video = document.createElement("video"); video.muted = true; video.srcObject = stream; await video.play();
    stream.getVideoTracks()[0].onended = ferma;
    if (!worker) avviaWorker(); else worker.postMessage({t: "reset"});
    roi = null; atteso = null; occupato = false;
    $("#ok-condividi").hidden = true; $("#ok-ferma").hidden = false; stato("in ascolto…", "");
    tlog(`AVVIO condivisione ${video.videoWidth}x${video.videoHeight}`);
    fermaClock = avviaOrologio(tick, 80);        // finestra trovata: una lettura ogni ~0,08 s (il worker ci mette pochi ms)
  }
  function ferma() {
    if (fermaClock) fermaClock(); fermaClock = null;
    if (stream) stream.getTracks().forEach(t => t.stop()); stream = null; video = null; roi = null; atteso = null; occupato = false;
    $("#ok-condividi").hidden = false; $("#ok-ferma").hidden = true; stato("non attivo", ""); tlog("STOP");
  }
  let ultimaRicerca = 0;
  function tick() {
    if (!stream || !pronto || occupato || !video || video.readyState < 2 || !video.videoWidth) return;
    const now = performance.now();
    if (!roi && now - ultimaRicerca < 900) return;          // finestra non trovata: cerco piano (la ricerca a tutto schermo e' la parte pesante)
    if (!roi) ultimaRicerca = now;
    const r = roi || {x: 0, y: 0, w: video.videoWidth, h: video.videoHeight};
    cv.width = r.w; cv.height = r.h;
    cx.drawImage(video, r.x, r.y, r.w, r.h, 0, 0, r.w, r.h);
    const id = cx.getImageData(0, 0, r.w, r.h);
    // il worker ragiona in coordinate del rettangolo; l'origine globale la ricostruisco qui
    occupato = true;
    worker.postMessage({t: "frame", id: ++idFrame, buf: id.data.buffer, w: r.w, h: r.h, atteso, target: targetNum(), soglia: dati.okey_soglia / 100}, [id.data.buffer]);
    ultimaPos = {x: r.x, y: r.y};
  }

  function stato(t, cls) { const e = $("#ok-stato"); e.textContent = t; e.className = "stato-ok " + cls; }
  $("#ok-condividi").onclick = condividi; $("#ok-ferma").onclick = ferma;
  if (!navigator.mediaDevices || !navigator.mediaDevices.getDisplayMedia) { $("#ok-condividi").disabled = true; stato("questo browser non può condividere lo schermo: usa Chrome o Edge", "no"); }

  // --- pannello -------------------------------------------------------------
  const man = $("#ok-mano"), mx = man.getContext("2d");
  function disegnaMano(slot, evid, inferite, colEv = "#7CFC00") {
    mx.clearRect(0, 0, man.width, man.height);
    for (let i = 0; i < 5; i++) {
      const x0 = 4 + i * 62, y0 = 6, w = 54, h = 66, s = slot[i];
      if (s && s !== "ignota") {
        const c = E.cid(s.num, s.col);
        mx.fillStyle = COL_CARTE[s.col]; mx.fillRect(x0, y0, w, h);
        mx.strokeStyle = evid.has(c) ? colEv : "#1a1108"; mx.lineWidth = evid.has(c) ? 3 : 1; mx.strokeRect(x0, y0, w, h);
        mx.fillStyle = "#fff"; mx.font = "bold 30px Segoe UI, sans-serif"; mx.textAlign = "center"; mx.fillText(String(s.num), x0 + w / 2, y0 + 44);
        if (inferite.has(c)) { mx.font = "bold 12px sans-serif"; mx.fillText("?", x0 + w - 8, y0 + 12); }
        if (evid.has(c)) { mx.fillStyle = colEv; mx.font = "12px sans-serif"; mx.fillText("▲", x0 + w / 2, y0 + h + 10); }
      } else {
        mx.fillStyle = "#10201a"; mx.fillRect(x0, y0, w, h); mx.setLineDash([3, 3]); mx.strokeStyle = "#2a4a3a"; mx.strokeRect(x0, y0, w, h); mx.setLineDash([]);
        if (s === "ignota") { mx.fillStyle = "#c03020"; mx.font = "bold 24px sans-serif"; mx.textAlign = "center"; mx.fillText("?", x0 + w / 2, y0 + 44); }
      }
    }
  }
  const pct = p => (p * 100).toFixed(1).replace(".0", "") + "%";
  function disegna() {
    if (ultimo.dati) ultimo.dati = conConsiglio(ultimo.dati);
    const d = ultimo.dati, fresco = performance.now() - ultimoOk < 3000;
    // dinamico = valore atteso con l'oro che vale 1/soglia volte l'argento: una regola sola, niente «→ oro/argento» a ogni mossa
    const argFatto = d && d.punti >= 300, peso = +(100 / Math.max(1, Math.min(99, dati.okey_soglia))).toFixed(2);
    $("#ok-tgt").textContent = dati.okey_target === "oro" ? "PUNTA ALL'ORO" : dati.okey_target === "argento" ? "PUNTA ALL'ARGENTO" : (argFatto ? "DINAMICO → ORO (argento fatto)" : `DINAMICO (ORO ×${peso})`);
    $("#ok-storico").textContent = `Storico:  oro ${storico.oro}  ·  argento ${storico.argento}  ·  bronzo ${storico.bronzo}`;
    const set = (id, t) => $(id).textContent = t;
    if (!d || !fresco) {
      $("#ok-bronzo").hidden = true; set("#ok-titolo", "In attesa…"); set("#ok-sotto", ""); set("#ok-perche", stream ? "Apri il Gioco di carte Okey nel gioco." : "Premi «Condividi la finestra del gioco».");
      set("#ok-alt", ""); set("#ok-avviso", ""); set("#ok-metodo", ""); for (const i of ["#ok-p400", "#ok-p300", "#ok-punti", "#ok-mazzo"]) set(i, "—");
      disegnaMano([null, null, null, null, null], new Set(), new Set()); disegnaMatrice(null); return;
    }
    disegnaMatrice(d);
    const cons = d.consiglio, evid = new Set(cons && !cons.termina ? cons.mossa.cards : []);
    const gioca = cons && cons.mossa.type === "play", colEv = gioca ? "#7CFC00" : "#ff5040";
    disegnaMano(d.slot, evid, new Set(d.inferite), colEv);
    const pos = cons ? d.slot.flatMap((s, i) => s && s !== "ignota" && evid.has(E.cid(s.num, s.col)) ? [i + 1] : []).join(" · ") : "";
    set("#ok-punti", String(d.punti)); set("#ok-mazzo", d.mazzo === null ? "—" : String(d.mazzo));
    const av = [];
    if (d.slot.some(s => s === "ignota")) av.push("⚠️ una carta non è leggibile (vedi Diagnostica)");
    if (d.inferite.length) av.push("❓ carta riconosciuta per deduzione (5/8 mai visti): " + d.inferite.map(E.cname).join(", "));
    if (d.mancanti > 0) av.push(`⚠️ ${d.mancanti} carte pescate non viste: mazzo stimato`);
    if (cons && cons.avviso) av.push(cons.avviso);
    set("#ok-avviso", av.join("\n")); $("#ok-avviso").style.whiteSpace = "pre-wrap";
    if (d.fase !== "consiglio" || !cons) set("#ok-metodo", "");
    const br = $("#ok-bronzo"), cons2 = d.fase === "consiglio" ? cons : null;
    br.className = "pn-bronzo";
    if (cons2 && cons2.termina) { br.hidden = false; br.classList.add(cons2.termina === "oro" ? "oro" : "argento"); br.textContent = cons2.termina === "oro" ? "ORO RAGGIUNTO — termina partita" : "ARGENTO ASSICURATO — termina partita (oro impossibile)"; }
    else if (cons2 && cons2.p400 === 0 && cons2.p300 === 0) { br.hidden = false; br.textContent = "BRONZO ASSICURATO — termina partita" + (cons2.argAperto && !cons2.esatto ? "  (0% nelle simulazioni)" : ""); } else br.hidden = true;
    const verde = "#5a9a35", oro = "#f0c030", muto = "#8a7040", sotto = $("#ok-sotto");
    if (d.fase === "lettura") { set("#ok-titolo", "Non leggo il mazzo"); set("#ok-sotto", "consiglio sospeso finché il contatore X non si legge"); sotto.style.color = "#ff8070"; set("#ok-perche", "Le carte sono cambiate ma il numero del mazzo (X) non si legge: non mostro il consiglio della mano precedente. Se resta così, copia il log della Diagnostica."); set("#ok-alt", ""); set("#ok-p400", "—"); set("#ok-p300", "—"); }
    else if (d.fase === "pesca") { const n = d.daPescare; set("#ok-titolo", `Pesca ${n} cart${n === 1 ? "a" : "e"}`); set("#ok-sotto", "clicca il mazzo nel gioco"); sotto.style.color = muto; set("#ok-perche", ""); set("#ok-alt", ""); set("#ok-p400", "—"); set("#ok-p300", "—"); }
    else if (d.fase === "fine") { set("#ok-titolo", `Finita: ${d.esito}`); set("#ok-sotto", "ritira la ricompensa"); sotto.style.color = verde; set("#ok-perche", "Mazzo finito e nessuna combinazione possibile."); set("#ok-alt", ""); set("#ok-p400", "—"); set("#ok-p300", "—"); }
    else if (!cons) { set("#ok-titolo", d.fase === "attesa" ? "In attesa…" : "Calcolo…"); set("#ok-sotto", ""); set("#ok-perche", ""); }
    else if (cons.termina) {
      set("#ok-titolo", "Termina la partita"); set("#ok-sotto", (cons.termina === "oro" ? "Oro" : "Argento") + " assicurato: clicca «Termina» nel gioco"); sotto.style.color = verde;
      set("#ok-perche", cons.terminaPerche); set("#ok-p400", pct(cons.p400)); set("#ok-p300", "100%"); set("#ok-metodo", ""); set("#ok-alt", "");
    }
    else {
      set("#ok-titolo", cons.titolo); set("#ok-sotto", gioca ? (pos ? `Gioca le carte n. ${pos} (da sinistra)` : "Gioca la combinazione") : (pos ? `Scarta la carta n. ${pos} (tasto destro)` : "Scarta questa carta (tasto destro)")); sotto.style.color = gioca ? verde : "#ff8070";
      set("#ok-perche", cons.perche); set("#ok-p400", pct(cons.p400)); set("#ok-p300", pct(cons.p300));
      set("#ok-metodo", cons.esatto ? "% esatte: tutte le pescate possibili, giocando al meglio"
        : `% stimate con simulazioni: più basse del reale (a inizio partita circa la metà); esatte da mazzo ≤ ${MAZZO_MAX}`);
      $("#ok-metodo").classList.toggle("esatto", !!cons.esatto);
      set("#ok-alt", cons.alternative.length ? "Alternative:\n" + cons.alternative.map(a => `${a.nome.padEnd(16)} ${a.pts ? "+" + a.pts + " " : "   "}oro ${pct(a.p400).padStart(6)} arg ${pct(a.p300).padStart(6)}`).join("\n") : "");
    }
  }

  // --- matrice delle 24 carte: in mano, uscite, ancora da uscire -------------
  let chiaveMatrice = null;
  try { const v = localStorage.getItem("metin2suite.okey.matrice"); if (v !== null) $("#ok-carte").open = v === "1"; } catch {}
  $("#ok-carte").addEventListener("toggle", () => { try { localStorage.setItem("metin2suite.okey.matrice", $("#ok-carte").open ? "1" : "0"); } catch {} });
  function disegnaMatrice(d) {
    const set = (id, t) => $(id).textContent = t;
    const attivo = !!d && d.fase !== "attesa";
    const mano = new Set(attivo ? d.mano : []), usate = new Set(attivo ? (d.usate || []) : []), inf = new Set(attivo ? d.inferite : []);
    const mancanti = attivo ? (d.mancanti || 0) : 0, mazzo = attivo ? d.mazzo : null;
    const chiave = JSON.stringify([attivo, [...mano].sort(), [...usate], [...inf], mancanti, mazzo]);
    if (chiave === chiaveMatrice) return;
    chiaveMatrice = chiave;
    const COL = ["#2a7fd0", "#d03030", "#e0b820"];
    let h = '<span></span>' + [1, 2, 3, 4, 5, 6, 7, 8].map(n => `<span class="mh">${n}</span>`).join(""), daUscire = 0;
    for (let col = 0; col < 3; col++) {
      h += `<span class="mr" style="color:${COL[col]}">${E.COL_NAME[col]}</span>`;
      for (let n = 1; n <= 8; n++) {
        const c = E.cid(n, col), u = usate.has(c), m = mano.has(c);
        if (!u && !m) daUscire++;
        h += `<span class="mc c${col}${u ? " uscita" : ""}${m ? " mano" : ""}" title="${n} ${E.COL_NAME[col]}: ${u ? "già uscita" : m ? "in mano" : "ancora da uscire"}">${n}${inf.has(c) ? '<span class="q">?</span>' : ""}</span>`;
      }
    }
    $("#ok-matrice").innerHTML = h;
    set("#ok-mat-info", attivo ? `In mano ${mano.size} · uscite ${usate.size} · ancora da uscire ${daUscire} · mazzo letto (X): ${mazzo ?? "—"}` : "In attesa del gioco…");
    set("#ok-mat-avv", mancanti > 0 ? `⚠️ ${mancanti} ${mancanti === 1 ? "carta è uscita" : "carte sono uscite"} senza che le vedessi: non so quali, quindi fra le «ancora da uscire» ${mancanti === 1 ? "ce n'è una che in realtà non c'è più" : `ce ne sono ${mancanti} che in realtà non ci sono più`}. Le % tengono conto di questa incertezza.` : "");
  }

  // --- diagnostica ----------------------------------------------------------
  function anteprima() {
    if (!$("#ok-diag").open) return;
    const c = $("#ok-anteprima"); if (!roi && !ultimaPos) return;
    const r = roi || {x: 0, y: 0, w: cv.width, h: cv.height};
    c.width = cv.width; c.height = cv.height; c.getContext("2d").drawImage(cv, 0, 0);
    const o = ultimo.lettura && ultimo.lettura.origine, g = c.getContext("2d");
    if (o) {
      g.strokeStyle = "#0f0"; g.lineWidth = 1;
      for (let i = 0; i < 5; i++) g.strokeRect(o.x + SLOT_DX + SLOT_PASSO * i + .5, o.y + SLOT_DY + .5, 38, 51);
      g.strokeStyle = "#0ff"; g.strokeRect(o.x + BOX_MAZZO[0] + .5, o.y + BOX_MAZZO[1] + .5, BOX_MAZZO[2], BOX_MAZZO[3]); g.strokeRect(o.x + BOX_PUNTI[0] + .5, o.y + BOX_PUNTI[1] + .5, BOX_PUNTI[2], BOX_PUNTI[3]);
    }
    const l = ultimo.lettura;
    $("#ok-letto").textContent = l ? `mano: ${l.mano.map(s => s === null ? "·" : s === "ignota" ? "?" : E.cname(E.cid(s.num, s.col))).join(" ")} · mazzo ${l.mazzo ?? "?"} · punti ${l.punti ?? "?"}` : "nessuna lettura";
  }
  function scarica(nome, blob) { const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = nome; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 2000); }
  $("#ok-salva-log").onclick = () => scarica(`okey_${new Date().toISOString().replace(/[:.]/g, "-")}.log`, new Blob([log.join("\n")], {type: "text/plain"}));
  $("#ok-salva-img").onclick = () => { if (cv.width > 1) cv.toBlob(b => scarica(`okey_${Date.now()}.png`, b)); };
  $("#ok-diag").ontoggle = anteprima;

  // --- pannello flottante (Picture-in-Picture di documento) ------------------
  if ("documentPictureInPicture" in window) $("#ok-pip").hidden = false;
  $("#ok-pip").onclick = async () => {
    try {
      const pip = await documentPictureInPicture.requestWindow({width: 380, height: 560}), pn = $("#ok-pannello"), casa = pn.parentNode, next = pn.nextSibling;
      for (const l of document.querySelectorAll('link[rel="stylesheet"]')) { const n = pip.document.createElement("link"); n.rel = "stylesheet"; n.href = l.href; pip.document.head.appendChild(n); }
      pip.document.body.style.cssText = "margin:0;background:#231808"; pn.style.width = "100%"; pn.style.border = "0"; pn.style.borderRadius = "0";
      pip.document.body.appendChild(pn);
      pip.addEventListener("pagehide", () => { pn.style.width = ""; pn.style.border = ""; pn.style.borderRadius = ""; casa.insertBefore(pn, next); });
    } catch (e) { stato("pannello flottante non disponibile: " + e.message, "no"); }
  };

  mostraTarget(); disegna();
  setInterval(disegna, 1000);
  return {ferma, log, stato: () => ultimo};
}
