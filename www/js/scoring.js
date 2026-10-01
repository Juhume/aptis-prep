// Estimación de nota Aptis (0-50 por destreza) y CEFR. Cortes y pesos en data/scoring.json.
// Es una ESTIMACIÓN: el British Council no publica sus tablas de conversión ítem a ítem.
const SC = await fetch('data/scoring.json').then((r) => r.json()).catch(() => ({ cuts: {}, weights: {} }));

export const SCORING = SC;
// Nivel objetivo (scoring.json > target_level) y si cuenta la destreza más baja o el global (lowest_skill_counts)
export const LEVEL = ['A1', 'A2', 'B1', 'B2', 'C1'].includes(SC.target_level) ? SC.target_level : 'B2';
export const LOWEST = SC.lowest_skill_counts !== false;
export const MOCK_ORDER = SC.mock_order || ['core', 'reading', 'listening', 'writing', 'speaking'];
const ORDER = ['A0', 'A1', 'A2', 'B1', 'B2', 'C1'];

export function cefrOf(component, scale, cuts = SC.cuts) {
  const c = cuts?.[component];
  if (scale == null || !c) return null;
  let lv = 'A0';
  for (const k of ['A1', 'A2', 'B1', 'B2', 'C1']) if (c[k] != null && scale >= c[k]) lv = k;
  return lv;
}

// byPart: {1: {raw, max}, 2: …}. Cada parte pesa según su nivel (las partes altas valen más puntos).
export function estimate(component, byPart, { partial } = {}) {
  const w = SC.weights?.[component] || {};
  let got = 0, tot = 0;
  for (const [p, v] of Object.entries(byPart)) {
    const k = w[p] ?? 1;
    got += k * v.raw;
    tot += k * v.max;
  }
  if (!tot) return { scale: null, cefr: null };
  const scale = Math.round((50 * got) / tot);
  return {
    scale,
    cefr: component === 'core' ? null : cefrOf(component, scale),
    note: partial ? null : SC.note?.[component] || null,
  };
}

// CEFR global de un simulacro a partir de los cuatro niveles (regla de data/scoring.json)
export function overallCefr(done, cuts = SC.cuts) {
  const skills = ['reading', 'listening', 'writing', 'speaking'];
  if (!skills.every((s) => done[s]?.scale != null)) return { cefr: null, total: null };
  const lv = skills.map((s) => ORDER.indexOf(done[s].cefr || cefrOf(s, done[s].scale, cuts)));
  const mean = lv.reduce((a, b) => a + b, 0) / 4;
  const idx = SC.overall_rule === 'mean_floor' ? Math.floor(mean) : Math.floor(mean + 0.5);
  return { cefr: ORDER[idx], total: skills.reduce((s, k) => s + done[k].scale, 0) };
}
