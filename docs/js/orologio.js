// Battito affidabile anche con la scheda in background: un Web Worker non subisce
// il rallentamento "intensivo" dei timer che i browser applicano alle schede nascoste.
export function avviaOrologio(cb, ms = 500) {
  try {
    const src = `setInterval(()=>postMessage(0),${ms})`;
    const w = new Worker(URL.createObjectURL(new Blob([src], {type: "text/javascript"})));
    w.onmessage = cb;
    return () => w.terminate();
  } catch {
    const id = setInterval(cb, ms);
    return () => clearInterval(id);
  }
}
