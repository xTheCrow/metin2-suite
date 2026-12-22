// Dati dell'app: stesso formato del programma Windows (metin2_suite.json) per poterli importare.
export const VERSIONE = "2.0.0-alfa13";
const CHIAVE = "metin2suite.dati.v1";
export const COLONNE_BASE = [{id: "nemere", nome: "Nemere"}, {id: "razador", nome: "Razador"}, {id: "meley", nome: "Meley"}];

export const TEMI = {
  "Perla & Arancio": {BG:"#f4efe9",SURF:"#fcfaf7",SURF2:"#f6efe6",LINE:"#e3d8ca",ACC:"#f07a1a","ACC-H":"#d96a0f",TXT:"#3a2b22",MUTED:"#8a7765",DIM:"#b3a493",OK:"#2f9e6e","OK-BG":"#e4f3ea",WARN:"#e0452b","WARN-BG":"#fde9e3",RED:"#d93a2b",BAN:"#8a3b0a"},
  "Perla fredda & Mandarino": {BG:"#eceff3",SURF:"#fafbfc",SURF2:"#f1f3f7",LINE:"#d6dce5",ACC:"#ff7a1a","ACC-H":"#e8680c",TXT:"#262f3f",MUTED:"#74809a",DIM:"#a9b2c4",OK:"#1f9d8a","OK-BG":"#e0f4f0",WARN:"#e5484d","WARN-BG":"#fdeaea",RED:"#d63a3f",BAN:"#8a3b0a"},
  "Perla & Pesca": {BG:"#f7f1ec",SURF:"#fffdfb",SURF2:"#fbf0e8",LINE:"#ead9cc",ACC:"#ff8d5c","ACC-H":"#f27a45",TXT:"#4a3733",MUTED:"#9a8078",DIM:"#c4ada4",OK:"#5aa17f","OK-BG":"#e8f3ec",WARN:"#d9534f","WARN-BG":"#fbe9e6",RED:"#d9534f",BAN:"#92421a"},
  "Scuro": {BG:"#17141a",SURF:"#201c25",SURF2:"#2a2531",LINE:"#3a3342",ACC:"#ff8a2a","ACC-H":"#ff9d4d",TXT:"#efe9f3",MUTED:"#a79db3",DIM:"#6f6679",OK:"#4cc38a","OK-BG":"#1c3328",WARN:"#ff6b57","WARN-BG":"#3b2020",RED:"#ff6b57",BAN:"#ffb37a"},
};
export const TEMA_DEFAULT = "Perla & Arancio";

export function predefiniti() {
  return {chars: [{id: 1, nome: "PG 1"}], cols: COLONNE_BASE.map(c => ({...c})), ncol: 1,
          dur: Object.fromEntries(COLONNE_BASE.map(c => [c.id, 0])), end: {}, suono: true, pre: 0, nid: 2, tema: TEMA_DEFAULT, okey_target: "argento", okey_soglia: 20};
}

export function normalizza(d) {
  const p = predefiniti();
  const o = {...p, ...(d || {})};
  o.chars = Array.isArray(o.chars) && o.chars.length ? o.chars.map(c => ({id: Number(c.id), nome: String(c.nome)})) : p.chars;
  o.cols = Array.isArray(o.cols) && o.cols.length ? o.cols.map(c => ({id: String(c.id), nome: String(c.nome)})) : p.cols;
  o.dur = {...(d && d.dur || {})};
  for (const c of o.cols) o.dur[c.id] = Math.max(0, Number(o.dur[c.id]) || 0);
  o.end = Object.fromEntries(Object.entries((d && d.end) || {}).map(([k, v]) => [k, Number(v)]).filter(([, v]) => isFinite(v)));
  o.pre = Math.max(0, Math.min(120, parseInt(o.pre) || 0));
  o.suono = o.suono !== false;
  o.nid = Math.max(parseInt(o.nid) || 0, Math.max(...o.chars.map(c => c.id)) + 1);
  o.ncol = parseInt(o.ncol) || 1;
  if (!TEMI[o.tema]) o.tema = TEMA_DEFAULT;
  if (!["oro", "argento", "dinamico"].includes(o.okey_target)) o.okey_target = "argento";
  o.okey_soglia = Math.max(1, Math.min(99, parseInt(o.okey_soglia) || 20));
  return o;
}

export function carica() {
  try { return normalizza(JSON.parse(localStorage.getItem(CHIAVE))); } catch { return predefiniti(); }
}
export function salva(d) {
  try { localStorage.setItem(CHIAVE, JSON.stringify(d)); return true; } catch { return false; }
}
export function azzera() { try { localStorage.removeItem(CHIAVE); } catch {} }
export const chiave = (cid, did) => `${cid}|${did}`;
