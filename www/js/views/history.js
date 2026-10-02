// Historial: lo hecho cada día, para revisarlo y rehacer solo lo que fallaste.
import { html, useState, useEffect, api, COMPONENTS, Spinner, Icon } from '../lib.js';

const DIAS = ['domingo', 'lunes', 'martes', 'miércoles', 'jueves', 'viernes', 'sábado'];
const fecha = (d) => { const x = new Date(d + 'T12:00:00'); return `${DIAS[x.getDay()]} ${x.getDate()}`; };

function Row({ a }) {
  const c = a.component;
  const wrong = (a.redo_wrong ?? a.detail?.wrong ?? []).length;
  const fixed = a.redo_wrong && !a.redo_wrong.length && (a.detail?.wrong || []).length > 0;
  const title = encodeURIComponent(`${COMPONENTS[c]?.name || c} · ${a.part ? `Part ${a.part}` : 'completo'}`);
  const prod = c === 'writing' || c === 'speaking';
  const base = (a.ref || '').replace(/-p\d$/, '');
  const back = `historial/${a.day}`;
  return html`<div class="card" data-c=${c} style="padding:14px 16px">
    <div class="row"><span class="dot"></span>
      <b style="flex:1">${COMPONENTS[c]?.name || c} · ${a.part ? `Part ${a.part}` : 'completo'}${(a.ref || '').includes('oficial') ? ' (oficial)' : ''}</b>
      <span class="num small">${a.scale != null ? html`<b>${a.scale}</b>${a.cefr ? ' ' + a.cefr : ''}` : a.max ? `${a.raw}/${a.max}` : ''}</span></div>
    ${a.mode === 'discarded' && html`<div class="small faint" style="margin-top:4px">no cuenta</div>`}
    <div class="row wrap" style="margin-top:10px;gap:8px">
      ${prod ? html`
        ${a.job && html`<a class="btn sm ghost" href=${`#/run/feedback?job=${a.job}&kind=${c}&title=${title}&back=${back}`}>Ver corrección</a>`}
        <a class="btn sm ghost" href=${`#/run/${c}${a.part ? '/' + a.part : ''}?ref=${base}&back=${back}`}><${Icon} name="replay" />Repetir</a>`
      : a.detail?.answers ? html`
        <a class="btn sm ghost" href=${`#/run/${c}?attempt=${a.id}&back=${back}`}>Revisar</a>
        ${wrong > 0 && html`<a class="btn sm tint" href=${`#/run/${c}?attempt=${a.id}&redo=1&back=${back}`}><${Icon} name="replay" />Rehacer ${wrong} ${wrong === 1 ? 'fallo' : 'fallos'}</a>`}
        ${fixed && html`<span class="pill ok">fallos corregidos</span>`}`
      : html`<span class="small faint">sin respuestas guardadas</span>`}
    </div>
  </div>`;
}

export function History({ day }) {
  const [att, setAtt] = useState(null);
  useEffect(() => { api.get('attempts?limit=1000').then(setAtt); }, []);
  if (!att) return html`<div style="padding:60px 0;display:grid;place-items:center"><${Spinner} /></div>`;
  const real = att.filter((a) => a.component !== 'srs');
  const days = [...new Set(real.map((a) => a.day))];
  const shown = day ? [day] : days;
  return html`<div>
    <div class="section" style="margin-top:8px"><h1>Historial</h1>${day && html`<a class="small faint" href="#/historial">todos los días</a>`}</div>
    ${!real.length && html`<div class="card"><p class="muted" style="margin:0">Todavía no has terminado ningún ejercicio.</p></div>`}
    ${shown.map((d) => {
      const rows = real.filter((a) => a.day === d);
      return html`<div class="section"><h2 style="font-size:18px">${fecha(d)}</h2><span class="small faint">${rows.length}</span></div>
        <div class="stack">${rows.length ? rows.map((a) => html`<${Row} a=${a} />`) : html`<p class="small faint">Ese día no hiciste ejercicios.</p>`}</div>`;
    })}
  </div>`;
}
