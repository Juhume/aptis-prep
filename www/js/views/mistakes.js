// Tus errores más repetidos (de las correcciones de Writing/Speaking): tipo, cuántas veces y un ejemplo tuyo.
// Sale en la Guía (frases, la víspera), en Evolución y, al practicar Writing, en «Antes de enviar».
import { html, useState, useEffect, api } from '../lib.js';

export function Mistakes({ c, n = 5 }) {
  const [m, setM] = useState(null);
  useEffect(() => { api.get('mistakes' + (c ? '?c=' + c : '')).then(setM).catch(() => setM({ top: [] })); }, [c]);
  if (!m || !m.top.length) return null;
  return html`<div>${m.top.slice(0, n).map((x) => html`<div class="fb-item bad">
    <div class="row"><b style="flex:1">${x.label}</b><span class="small faint num">×${x.n}</span></div>
    ${x.examples.slice(0, 2).map((e) => html`<div class="fix small"><del>${e.original}</del> → <ins>${e.corrected}</ins></div>`)}
  </div>`)}</div>`;
}
