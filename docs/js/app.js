import {VERSIONE, TEMI, carica, salva, azzera, normalizza} from "./dati.js";
import {Timer, fmt} from "./timer.js";
import {avviaOrologio} from "./orologio.js";
import {avviaOkey} from "./okey/ui.js";

const $ = s => document.querySelector(s);
let dati = carica();
const salvaTutto = () => { if (!salva(dati)) toast("Impossibile salvare nel browser (spazio o permessi)."); };

// --- tema -----------------------------------------------------------------
function applicaTema(nome) {
  const t = TEMI[nome] || TEMI["Perla & Arancio"];
  for (const [k, v] of Object.entries(t)) document.documentElement.style.setProperty("--" + k, v);
  document.querySelector('meta[name="theme-color"]').content = t.ACC;
}
const selTema = $("#tema");
for (const n of Object.keys(TEMI)) selTema.add(new Option(n, n));
selTema.value = dati.tema; applicaTema(dati.tema);
selTema.onchange = () => { dati.tema = selTema.value; applicaTema(dati.tema); salvaTutto(); };
$("#versione").textContent = "v" + VERSIONE;

// --- schede ---------------------------------------------------------------
for (const b of document.querySelectorAll("#schede button")) b.onclick = () => vai(b.dataset.scheda);
function vai(n) {
  for (const b of document.querySelectorAll("#schede button")) b.classList.toggle("attiva", b.dataset.scheda === n);
  for (const s of document.querySelectorAll(".scheda")) s.classList.toggle("attiva", s.id === "scheda-" + n);
  history.replaceState(null, "", "#" + n);
}
if (location.hash) vai(location.hash.slice(1));

// --- avvisi (notifica del browser + suono) --------------------------------
let ctx = null;
function beep() {
  if (!dati.suono) return;
  try {
    ctx = ctx || new (window.AudioContext || window.webkitAudioContext)();
    if (ctx.state === "suspended") ctx.resume();
    [0, 0.22, 0.44].forEach((t, i) => {
      const o = ctx.createOscillator(), g = ctx.createGain();
      o.type = "sine"; o.frequency.value = i === 2 ? 1175 : 880; o.connect(g); g.connect(ctx.destination);
      const a = ctx.currentTime + t; g.gain.setValueAtTime(0.0001, a); g.gain.exponentialRampToValueAtTime(0.25, a + 0.02); g.gain.exponentialRampToValueAtTime(0.0001, a + 0.2);
      o.start(a); o.stop(a + 0.22);
    });
  } catch {}
}
function toast(t) { const e = $("#toast"); e.textContent = t; e.hidden = false; clearTimeout(toast.t); toast.t = setTimeout(() => e.hidden = true, 5000); }
function avviso(testo, titolo = "DUNGEON PRONTO") {
  beep(); toast(`${titolo}: ${testo}`);
  if ("Notification" in window && Notification.permission === "granted") {
    try { new Notification(titolo, {body: testo, icon: "icon.svg", tag: testo, requireInteraction: false}); } catch {}
  }
}
function statoNotifiche() {
  const b = $("#btn-notifiche");
  if (!("Notification" in window)) { b.textContent = "Notifiche non supportate"; b.disabled = true; return; }
  b.textContent = Notification.permission === "granted" ? "🔔 Notifiche attive" : Notification.permission === "denied" ? "🔕 Notifiche bloccate (sblocca dal lucchetto)" : "🔔 Abilita notifiche";
}
$("#btn-notifiche").onclick = async () => { if ("Notification" in window && Notification.permission === "default") await Notification.requestPermission(); statoNotifiche(); beep(); };
statoNotifiche();

// --- timer ----------------------------------------------------------------
const timer = new Timer($("#tabella"), dati, {salva: salvaTutto, avviso});
$("#btn-aggiungi-pg").onclick = () => timer.aggiungiPg();
$("#btn-aggiungi-col").onclick = () => timer.aggiungiCol();
$("#pre").value = dati.pre; $("#suono").checked = dati.suono;
$("#pre").onchange = () => { dati.pre = Math.max(0, Math.min(120, parseInt($("#pre").value) || 0)); $("#pre").value = dati.pre; salvaTutto(); };
$("#suono").onchange = () => { dati.suono = $("#suono").checked; salvaTutto(); if (dati.suono) beep(); };
$("#nota-bg").textContent = "Lascia questa scheda aperta (anche in background) per ricevere gli avvisi. Se chiudi la pagina i timer restano salvati: alla riapertura vedrai cosa è scaduto nel frattempo.";

function battito(soloUi) {
  const {prossimo, pronti, now} = timer.tick(soloUi);
  const n = $("#nx-nome"), t = $("#nx-tempo");
  if (prossimo) { n.textContent = `${prossimo[1]}  ·  ${prossimo[2]}`; t.textContent = fmt(prossimo[0] - now); t.className = "banner-tempo run"; document.title = `${fmt(prossimo[0] - now)} · ${prossimo[1]} ${prossimo[2]}`; }
  else if (pronti.length) { n.textContent = "Nessun timer attivo — pronti: " + pronti.slice(0, 4).join(" · ") + (pronti.length > 4 ? " …" : ""); t.textContent = `${pronti.length} pronti`; t.className = "banner-tempo ok"; document.title = "Metin2 Suite"; }
  else { n.textContent = "Nessun timer attivo"; t.textContent = "—"; t.className = "banner-tempo"; document.title = "Metin2 Suite"; }
}
const scaduti = timer.scadutiAPaginaChiusa();
if (scaduti.length) setTimeout(() => toast("Scaduti a pagina chiusa: " + scaduti.slice(0, 8).join(", ")), 600);
battito(true);
avviaOrologio(() => battito(false));

// --- dati: esporta / importa ----------------------------------------------
const dlg = $("#dlg-imp");
$("#btn-impostazioni").onclick = () => dlg.showModal();
$("#btn-esporta").onclick = () => {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([JSON.stringify(dati, null, 1)], {type: "application/json"}));
  a.download = "metin2_suite.json"; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 2000);
};
$("#file-imp").onchange = async e => {
  const f = e.target.files[0]; if (!f) return;
  try {
    const n = normalizza(JSON.parse(await f.text()));
    if (!confirm(`Importare ${n.chars.length} personaggi e ${n.cols.length} colonne? I dati attuali verranno sostituiti.`)) return;
    salva(n); location.reload();
  } catch { alert("File non valido."); }
};
$("#btn-azzera").onclick = () => { if (confirm("Cancellare TUTTI i dati salvati in questo browser?")) { azzera(); location.reload(); } };

// --- okey ------------------------------------------------------------------
window.okey = avviaOkey(dati, salvaTutto);

// --- installazione come app (PWA) -----------------------------------------
if ("serviceWorker" in navigator && location.protocol === "https:") navigator.serviceWorker.register("sw.js").catch(() => {});
