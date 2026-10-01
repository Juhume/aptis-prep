// Tipos de tarea de las partes de opción cerrada (Core, Reading, Listening): pintado y corrección.
// Cada tarea pinta sus ítems; la clave de respuesta de cada ítem es `${task.id}#${i}`.
import { html, useState, useEffect, useRef, shuffle, hashStr, Icon, api } from '../lib.js';

const L = 'ABC';
export const key = (task, i) => `${task.id}#${i}`;

// ---------- reproductor de examen: máximo 2 escuchas, sin rebobinar (como en Aptis) ----------
export function Player({ src, id, plays, setPlays, mode, free, autoFocus }) {
  const a = useRef(null);
  const [state, setState] = useState('idle');
  const [pct, setPct] = useState(0);
  const used = plays[id] || 0;
  // dos escuchas como en el examen también al practicar; escucha libre (con pausa) solo tras «Comprobar»,
  // para entender lo que se te escapó. Antes la práctica era ilimitada y no entrenaba la escucha real.
  const strict = mode === 'exam' || !free;
  const limit = strict ? 2 : Infinity;
  useEffect(() => () => a.current && a.current.pause(), []);
  useEffect(() => { setState('idle'); setPct(0); }, [src]);
  const play = () => {
    const el = a.current;
    if (!el || state === 'playing' || used >= limit) return;
    // libre: pausa de verdad (sigue donde lo dejaste); estricta: cada play empieza de cero y cuenta
    const resume = !strict && el.currentTime > 0 && !el.ended;
    if (!resume) el.currentTime = 0;
    el.play().then(() => { setState('playing'); if (!resume) setPlays({ ...plays, [id]: used + 1 }); })
      .catch(() => setState('error'));
  };
  // como en Aptis: se puede parar, pero esa escucha ya cuenta (la siguiente vuelve a empezar desde el principio)
  const stop = () => { if (a.current) { a.current.pause(); setState('idle'); } };
  return html`<div class="player" data-c="listening">
    <audio ref=${a} src=${src} preload="auto"
      onTimeUpdate=${(e) => setPct(e.target.duration ? (100 * e.target.currentTime) / e.target.duration : 0)}
      onEnded=${() => { setState('idle'); setPct(100); }} />
    <button class="playbtn" disabled=${used >= limit && state !== 'playing'}
      onClick=${state === 'playing' ? stop : play} aria-label=${state === 'playing' ? 'Parar' : 'Escuchar'}>
      <${Icon} name=${state === 'playing' ? (strict ? 'stop' : 'pause') : 'play'} fill />
    </button>
    <div class="bar"><i style=${`width:${pct}%`}></i></div>
    ${limit !== Infinity && html`<div class="plays" aria-label=${`${limit - used} escuchas`}>
      ${[0, 1].map((k) => html`<i class=${k < used ? 'used' : ''}></i>`)}</div>`}
    ${state === 'error' && html`<span class="small faint">sin audio</span>`}
  </div>`;
}

// ---------- opción múltiple (A/B/C) ----------
function Options({ options, value, onPick, reveal, answer, seed }) {
  return html`<div class="opts">${options.map((o, i) => {
    let cls = 'opt';
    if (reveal) { if (i === answer) cls += ' right'; else if (i === value) cls += ' wrong'; }
    else if (i === value) cls += ' sel';
    return html`<button class=${cls} disabled=${reveal} onClick=${() => onPick(i)}>
      <span class="k">${L[i]}</span><span>${o}</span></button>`;
  })}</div>`;
}

function Explain({ text, show }) {
  return show && text ? html`<div class="explain">${text}</div>` : null;
}

// Por qué TU respuesta no: se genera al fallar (Claude) y se guarda en el servidor para la próxima vez
const WHY = new Map();       // clave → respuesta
const PENDING = new Map();   // clave → promesa en vuelo (la pide quien llegue primero)
// como mucho 2 explicaciones en vuelo: el navegador abre ~6 conexiones con el servidor y lo importante
// (guardar intentos) no puede quedarse esperando detrás de las explicaciones
let inflight = 0;
const queue = [];
const slot = () => (inflight < 2 ? (inflight++, Promise.resolve()) : new Promise((r) => queue.push(r)).then(() => { inflight++; }));
const release = () => { inflight--; const n = queue.shift(); if (n) n(); };
function fetchWhy(k, ctx) {
  if (WHY.has(k)) return Promise.resolve(WHY.get(k));
  if (!PENDING.has(k)) {
    PENDING.set(k, slot().then(() => api.post('explain', { key: k, ctx }))
      .then((r) => { WHY.set(k, r); return r; }).finally(() => { release(); PENDING.delete(k); }));
  }
  return PENDING.get(k);
}
function WhyWrong({ k, ctx, show, warm }) {
  // TaskView no se remonta al cambiar de pantalla: el estado va atado a la clave o se pinta la explicación
  // de otra pregunta (la del primer fallo de la sesión se quedaba en todas las siguientes)
  const [got, setGot] = useState(null);     // { k, r }
  const [errK, setErrK] = useState(null);
  const res = (got && got.k === k ? got.r : null) || WHY.get(k) || null;
  const err = errK === k;
  // en práctica se pide en cuanto eliges una opción incorrecta (antes de «Comprobar»): suele estar lista al revelar
  useEffect(() => { if (warm && !show) fetchWhy(k, ctx).catch(() => {}); }, [warm, k]);
  useEffect(() => {
    if (!show || res) return;
    let alive = true;
    fetchWhy(k, ctx).then((r) => alive && setGot({ k, r })).catch(() => alive && setErrK(k));
    return () => { alive = false; };
  }, [show, k]);
  if (!show || err) return null;
  if (!res) return html`<div class="why loading"><span class="spinner" style="width:14px;height:14px;border-width:2px"></span> «${ctx.given}»…</div>`;
  return html`<div class="why">
    <div><b class="bad-t">«${ctx.given}»</b> ${res.why_wrong_es}</div>
    <div><b class="ok-t">«${ctx.answer}»</b> ${res.why_right_es}</div>
    ${res.tip_es && html`<div class="tip">${res.tip_es}</div>`}
  </div>`;
}

// stem con «___» → hueco visual
function Stem({ text }) {
  const lines = String(text).split('\n');
  return html`<div class="question">${lines.map((ln, j) => {
    const parts = ln.split(/_{2,}/);
    return html`<div>${parts.map((p, k) => html`${p}${k < parts.length - 1 && html`<span style="display:inline-block;min-width:70px;border-bottom:2px solid var(--c);margin:0 4px"> </span>`}`)}</div>`;
  })}</div>`;
}

// ---------- pintado de cada tipo ----------
export { fetchWhy };

// Al terminar un examen: pide en segundo plano las explicaciones de los fallos contestados (de 3 en 3)
export function prefetchWrong(screens, answers) {
  const jobs = [];
  for (const sc of screens) {
    const t = sc.task, A = (i) => answers[key(t, i)];
    const add = (i, ctx) => jobs.push([key(t, i) + '|' + A(i), ctx]);
    if (t.type === 'mcq') t.items.forEach((it, i) => A(i) !== undefined && A(i) !== it.answer && add(i, { question: it.stem, options: it.options, given: it.options[A(i)], answer: it.options[it.answer], key_explanation: it.explain, transcript: t.script }));
    if (t.type === 'gapselect') t.gaps.forEach((g, i) => A(i) !== undefined && A(i) !== g.answer && add(i, { text: t.text, gap: `{${i}}`, options: g.options, given: g.options[A(i)], answer: g.options[g.answer], key_explanation: g.explain }));
    if (t.type === 'vocab') t.items.forEach((it, i) => A(i) !== undefined && A(i) !== it.answer && add(i, { instruction: t.instr, prompt: it.prompt, word_bank: t.bank, given: A(i), answer: it.answer, key_explanation: it.explain }));
    if (t.type === 'opinions') t.items.forEach((it, i) => A(i) !== undefined && A(i) !== it.answer && add(i, { texts: t.people, statement: it.statement, given: t.people[A(i)]?.name, answer: t.people[it.answer].name, key_explanation: it.explain }));
    if (t.type === 'headings') t.answers.forEach((a, i) => A(i) !== undefined && A(i) !== a && add(i, { paragraph: t.paragraphs[i], headings: t.headings, given: t.headings[A(i)], answer: t.headings[a] }));
    if (t.type === 'lmatch') t.speakers.forEach((sp, i) => A(i) !== undefined && A(i) !== sp.answer && add(i, { speaker: sp.name, transcript: sp.script, options: t.options, given: t.options[A(i)], answer: t.options[sp.answer], key_explanation: sp.explain }));
    if (t.type === 'lopinion') { const who = ['Man', 'Woman', 'Both']; t.items.forEach((it, i) => A(i) !== undefined && A(i) !== it.answer && add(i, { transcript: t.script, statement: it.statement, given: who[A(i)], answer: who[it.answer], key_explanation: it.explain })); }
  }
  let next = 0;
  const worker = async () => { while (next < jobs.length) { const [k, ctx] = jobs[next++]; await fetchWhy(k, ctx).catch(() => {}); } };
  for (let w = 0; w < 3; w++) worker();
}

export function TaskView({ task, answers, setAnswer, reveal, mode, plays, setPlays, base }) {
  const A = (i) => answers[key(task, i)];
  const set = (i, v) => setAnswer(key(task, i), v);
  switch (task.type) {
    case 'mcq': // un ítem por pantalla (grammar) o varios (listening con un audio)
      return html`<div>
        ${task.audio && html`<${Player} src=${base + task.audio} id=${task.id} plays=${plays} setPlays=${setPlays} mode=${mode} free=${reveal} />`}
        ${task.context && html`<p class="muted" style="margin-top:12px">${task.context}</p>`}
        ${task.items.map((it, i) => html`<div style="margin-top:${i ? 26 : 8}px">
          <${Stem} text=${it.stem} />
          <${Options} options=${it.options} value=${A(i)} onPick=${(v) => set(i, v)} reveal=${reveal} answer=${it.answer} />
          <${Explain} text=${it.explain} show=${reveal} />
          <${WhyWrong} warm=${mode !== 'exam' && A(i) !== undefined && A(i) !== it.answer} show=${reveal && A(i) !== undefined && A(i) !== it.answer} k=${key(task, i) + '|' + A(i)}
            ctx=${{ question: it.stem, options: it.options, given: it.options[A(i)], answer: it.options[it.answer], key_explanation: it.explain, transcript: task.script }} />
        </div>`)}
        ${reveal && task.script && html`<${Script} text=${task.script} />`}
      </div>`;

    case 'gapselect': { // texto con huecos y desplegable de 3 opciones (Reading 1)
      let gi = 0;
      const segs = String(task.text).split(/(\{\d+\})/);
      return html`<div>
        ${task.intro && html`<p class="muted">${task.intro}</p>`}
        <div class="passage">${segs.map((s) => {
          const m = s.match(/^\{(\d+)\}$/);
          if (!m) return s.split('\n').map((ln, j, arr) => html`${ln}${j < arr.length - 1 && html`<br />`}`);
          const i = Number(m[1]);
          gi++;
          const g = task.gaps[i];
          const v = A(i);
          const cls = 'gap' + (reveal ? (v === g.answer ? ' right' : ' wrong') : '');
          return html`<select class=${cls} disabled=${reveal} value=${v ?? ''} onChange=${(e) => set(i, e.target.value === '' ? undefined : Number(e.target.value))}>
            <option value="">${' '}</option>${g.options.map((o, k) => html`<option value=${k}>${o}</option>`)}</select>${reveal && v !== g.answer && html` <b style="color:var(--ok)">${g.options[g.answer]}</b>`}`;
        })}</div>
        ${reveal && task.gaps.some((g) => g.explain) && html`<div style="margin-top:10px">${task.gaps.map((g, i) => g.explain && html`<div class="explain">${i + 1}. ${g.explain}</div>
          <${WhyWrong} show=${A(i) !== undefined && A(i) !== g.answer} k=${key(task, i) + '|' + A(i)}
            ctx=${{ text: task.text, gap: `{${i}}`, options: g.options, given: g.options[A(i)], answer: g.options[g.answer], key_explanation: g.explain }} />`)}</div>`}
      </div>`;
    }

    case 'vocab': { // 5 ítems con un banco de 10 palabras (Core vocabulary)
      const bank = shuffle(task.bank, hashStr(task.id));
      return html`<div>
        ${task.example && html`<p class="small faint">Ejemplo: ${task.example}</p>`}
        <div class="stack">${task.items.map((it, i) => {
          const v = A(i);
          const cls = 'full' + (v ? ' chosen' : '') + (reveal ? (v === it.answer ? ' right' : ' wrong') : '');
          return html`<div>
            <div class=${it.prompt.split(' ').length <= 3 ? 'vrow' : 'stack'}><b>${it.prompt}</b>
            <select class=${cls} disabled=${reveal} value=${v || ''} onChange=${(e) => set(i, e.target.value || undefined)}>
              <option value="">—</option>${bank.map((w) => html`<option value=${w}>${w}</option>`)}</select></div>
            ${reveal && v !== it.answer && html`<div class="small" style="color:var(--ok);margin-top:4px;text-align:right">✓ ${it.answer}</div>`}
            <${Explain} text=${it.explain} show=${reveal} />
            <${WhyWrong} warm=${mode !== 'exam' && v !== undefined && v !== it.answer} show=${reveal && v !== undefined && v !== it.answer} k=${key(task, i) + '|' + v}
              ctx=${{ instruction: task.instr, prompt: it.prompt, word_bank: task.bank, given: v, answer: it.answer, key_explanation: it.explain }} />
          </div>`;
        })}</div>
      </div>`;
    }

    case 'order': // tocar frases para colocarlas; la primera viene dada (Reading 2)
      return html`<${OrderTask} task=${task} value=${A(0)} onChange=${(v) => set(0, v)} reveal=${reveal} />`;

    case 'opinions': { // 4 personas, 7 afirmaciones (Reading 3)
      return html`<div>
        <div class="stack">${task.people.map((p) => html`<div class="passage"><b>${p.name}</b><div style="margin-top:4px">${p.text}</div></div>`)}</div>
        <div class="stack" style="margin-top:18px">${task.items.map((it, i) => {
          const v = A(i);
          const cls = 'full' + (v !== undefined ? ' chosen' : '') + (reveal ? (v === it.answer ? ' right' : ' wrong') : '');
          return html`<div>
            <div style="margin-bottom:6px">${i + 1}. ${it.statement}</div>
            <select class=${cls} disabled=${reveal} value=${v ?? ''} onChange=${(e) => set(i, e.target.value === '' ? undefined : Number(e.target.value))}>
              <option value="">—</option>${task.people.map((p, k) => html`<option value=${k}>${p.name}</option>`)}</select>
            ${reveal && v !== it.answer && html`<div class="small" style="color:var(--ok);margin-top:4px">✓ ${task.people[it.answer].name}</div>`}
            <${Explain} text=${it.explain} show=${reveal} />
            <${WhyWrong} warm=${mode !== 'exam' && v !== undefined && v !== it.answer} show=${reveal && v !== undefined && v !== it.answer} k=${key(task, i) + '|' + v}
              ctx=${{ texts: task.people, statement: it.statement, given: task.people[v]?.name, answer: task.people[it.answer].name, key_explanation: it.explain }} />
          </div>`;
        })}</div>
      </div>`;
    }

    case 'headings': { // 7 párrafos, 8 títulos (Reading 4)
      return html`<div>
        ${task.title && html`<h3 style="margin-bottom:10px">${task.title}</h3>`}
        <div class="stack">${task.paragraphs.map((p, i) => {
          const v = A(i);
          const cls = 'full' + (v !== undefined ? ' chosen' : '') + (reveal ? (v === task.answers[i] ? ' right' : ' wrong') : '');
          return html`<div>
            <select class=${cls} disabled=${reveal} value=${v ?? ''} style="margin-bottom:8px" onChange=${(e) => set(i, e.target.value === '' ? undefined : Number(e.target.value))}>
              <option value="">${i + 1}. —</option>${task.headings.map((h, k) => html`<option value=${k}>${h}</option>`)}</select>
            ${reveal && v !== task.answers[i] && html`<div class="small" style="color:var(--ok);margin:-4px 0 8px">✓ ${task.headings[task.answers[i]]}</div>`}
            <${WhyWrong} warm=${mode !== 'exam' && v !== undefined && v !== task.answers[i]} show=${reveal && v !== undefined && v !== task.answers[i]} k=${key(task, i) + '|' + v}
              ctx=${{ paragraph: p, headings: task.headings, given: task.headings[v], answer: task.headings[task.answers[i]] }} />
            <div class="passage">${p}</div>
          </div>`;
        })}</div>
        ${reveal && task.explain && html`<div class="explain" style="margin-top:12px">${task.explain}</div>`}
      </div>`;
    }

    case 'lmatch': { // 4 hablantes, 6 frases (Listening 2)
      return html`<div>
        ${task.audio && html`<${Player} src=${base + task.audio} id=${task.id} plays=${plays} setPlays=${setPlays} mode=${mode} free=${reveal} />`}
        <div class="stack" style="margin-top:16px">${task.speakers.map((s, i) => {
          const v = A(i);
          const cls = 'full' + (v !== undefined ? ' chosen' : '') + (reveal ? (v === s.answer ? ' right' : ' wrong') : '');
          return html`<div>
            <div class="row" style="margin-bottom:6px"><b>${s.name}</b></div>
            ${s.audio && html`<div style="margin-bottom:8px"><${Player} src=${base + s.audio} id=${task.id + ':' + i} plays=${plays} setPlays=${setPlays} mode=${mode} free=${reveal} /></div>`}
            <select class=${cls} disabled=${reveal} value=${v ?? ''} onChange=${(e) => set(i, e.target.value === '' ? undefined : Number(e.target.value))}>
              <option value="">—</option>${task.options.map((o, k) => html`<option value=${k}>${o}</option>`)}</select>
            ${reveal && v !== s.answer && html`<div class="small" style="color:var(--ok);margin-top:4px">✓ ${task.options[s.answer]}</div>`}
            <${WhyWrong} warm=${mode !== 'exam' && v !== undefined && v !== s.answer} show=${reveal && v !== undefined && v !== s.answer} k=${key(task, i) + '|' + v}
              ctx=${{ speaker: s.name, transcript: s.script, options: task.options, given: task.options[v], answer: task.options[s.answer], key_explanation: s.explain }} />
            <${Explain} text=${s.explain} show=${reveal} />
          </div>`;
        })}</div>
        ${reveal && html`<${Script} text=${task.script || task.speakers.map((s) => `${s.name}: ${s.script}`).join('\n\n')} />`}
      </div>`;
    }

    case 'lopinion': { // hombre / mujer / ambos (Listening 3)
      const who = ['Man', 'Woman', 'Both'];
      return html`<div>
        ${task.topic && html`<p class="muted" style="margin-top:-4px">${task.topic}</p>`}
        <${Player} src=${base + task.audio} id=${task.id} plays=${plays} setPlays=${setPlays} mode=${mode} free=${reveal} />
        <div class="stack" style="margin-top:16px">${task.items.map((it, i) => {
          const v = A(i);
          return html`<div>
            <div style="margin-bottom:6px">${it.statement}</div>
            <div class="row">${who.map((w, k) => {
              let cls = 'opt';
              if (reveal) { if (k === it.answer) cls += ' right'; else if (k === v) cls += ' wrong'; } else if (k === v) cls += ' sel';
              return html`<button class=${cls} style="justify-content:center;min-height:44px;padding:8px" disabled=${reveal} onClick=${() => set(i, k)}>${w}</button>`;
            })}</div>
            <${Explain} text=${it.explain} show=${reveal} />
            <${WhyWrong} warm=${mode !== 'exam' && v !== undefined && v !== it.answer} show=${reveal && v !== undefined && v !== it.answer} k=${key(task, i) + '|' + v}
              ctx=${{ transcript: task.script, statement: it.statement, given: who[v], answer: who[it.answer], key_explanation: it.explain }} />
          </div>`;
        })}</div>
        ${reveal && task.script && html`<${Script} text=${task.script} />`}
      </div>`;
    }
    default:
      return html`<p>Tipo de tarea desconocido: ${task.type}</p>`;
  }
}

function Script({ text }) {
  return html`<details class="more"><summary>Transcripción</summary>
    <div class="passage small" style="margin-top:8px;white-space:pre-wrap">${text}</div></details>`;
}

// ¿la frase colocada en la posición k va justo detrás de la anterior? (la 1.ª va tras la frase dada)
export function pairOk(v, k) {
  if (v[k] === null || v[k] === undefined) return false;
  return k === 0 ? v[0] === 0 : v[k - 1] !== null && v[k - 1] !== undefined && v[k] === v[k - 1] + 1;
}

function OrderTask({ task, value, onChange, reveal }) {
  // value = array de n posiciones (2.ª a última) con el índice de frase colocado o null (hueco);
  // task.sentences viene en el orden correcto, así que el acierto es value[k] === k
  const n = task.sentences.length;
  const placed = value || Array(n).fill(null);
  const pool = shuffle(task.sentences.map((s, i) => i), hashStr(task.id)).filter((i) => !placed.includes(i));
  const put = (i) => { const p = placed.slice(); const e = p.indexOf(null); if (e >= 0) { p[e] = i; onChange(p); } };
  const take = (k) => { const p = placed.slice(); p[k] = null; onChange(p.every((x) => x === null) ? undefined : p); };
  return html`<div>
    ${task.title && html`<h3 style="margin-bottom:10px">${task.title}</h3>`}
    <div class="order-slots">
      <div class="slot fixed"><span class="n">1</span><span>${task.first}</span></div>
      ${placed.map((s, k) => {
        let cls = 'slot' + (s !== null ? ' filled' : '');
        if (reveal) cls += pairOk(placed, k) ? ' right' : ' wrong';
        return html`<button class=${cls} disabled=${reveal || s === null} onClick=${() => take(k)}>
          <span class="n">${k + 2}</span><span>${s !== null ? task.sentences[s] : ''}</span></button>`;
      })}
    </div>
    ${!reveal && pool.length > 0 && html`<div class="pool">${pool.map((i) => html`<button class="chip-s" onClick=${() => put(i)}>${task.sentences[i]}</button>`)}</div>`}
    ${reveal && html`<details class="more" open><summary>Orden correcto</summary><ol class="small" style="margin:8px 0 0;padding-left:20px">
      <li>${task.first}</li>${task.sentences.map((s) => html`<li>${s}</li>`)}</ol>
      ${task.explain && html`<div class="explain">${task.explain}</div>`}</details>`}
  </div>`;
}

// ---------- corrección ----------
// Devuelve [{key, ok, given, answer}] por ítem puntuable.
export function scoreTask(task, answers) {
  const A = (i) => answers[key(task, i)];
  const out = [];
  const push = (i, ok, extra = {}) => out.push({ key: key(task, i), ok, ...extra });
  switch (task.type) {
    case 'mcq': task.items.forEach((it, i) => push(i, A(i) === it.answer)); break;
    case 'gapselect': task.gaps.forEach((g, i) => push(i, A(i) === g.answer)); break;
    case 'vocab': task.items.forEach((it, i) => push(i, A(i) === it.answer)); break;
    case 'opinions': task.items.forEach((it, i) => push(i, A(i) === it.answer)); break;
    case 'headings': task.answers.forEach((a, i) => push(i, A(i) === a)); break;
    case 'lmatch': task.speakers.forEach((s, i) => push(i, A(i) === s.answer)); break;
    case 'lopinion': task.items.forEach((it, i) => push(i, A(i) === it.answer)); break;
    case 'order': {
      // puntuación por parejas (como Aptis): un punto por cada frase que sigue a la que le toca
      const v = A(0) || [];
      task.sentences.forEach((s, k) => out.push({ key: `${key(task, 0)}.${k}`, ok: pairOk(v, k) }));
      break;
    }
    default: break;
  }
  return out;
}

export function answeredCount(task, answers) {
  const A = (i) => answers[key(task, i)];
  switch (task.type) {
    case 'mcq': return [task.items.filter((_, i) => A(i) !== undefined).length, task.items.length];
    case 'gapselect': return [task.gaps.filter((_, i) => A(i) !== undefined).length, task.gaps.length];
    case 'vocab': case 'opinions': case 'lopinion':
      return [task.items.filter((_, i) => A(i) !== undefined).length, task.items.length];
    case 'headings': return [task.answers.filter((_, i) => A(i) !== undefined).length, task.answers.length];
    case 'lmatch': return [task.speakers.filter((_, i) => A(i) !== undefined).length, task.speakers.length];
    case 'order': return [(A(0) || []).filter((x) => x !== null).length, task.sentences.length];
    default: return [0, 0];
  }
}

// Ficha de repaso para un ítem fallado (vuelve a preguntarse en «Repaso»)
export function srsCard(task, i, component) {
  const k = key(task, i);
  if (task.type === 'mcq' && !task.audio) {
    const it = task.items[i];
    return { card: `q:${k}`, kind: 'mcq', payload: { stem: it.stem, options: it.options, answer: it.answer, explain: it.explain, component } };
  }
  if (task.type === 'vocab') {
    const it = task.items[i];
    return { card: `q:${k}`, kind: 'vocab', payload: { instr: task.instr, prompt: it.prompt, answer: it.answer, bank: task.bank, explain: it.explain, component } };
  }
  return null;
}
