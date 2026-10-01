// Prueba de extremo a extremo en Chromium headless (tamaño iPhone). Deja intentos en la BD: mejor contra un servidor
// con una BD de prueba (APTIS_DB=/tmp/prueba.sqlite APTIS_PORT=8934 …, y APTIS_BASE=http://127.0.0.1:8934 aquí).
//   node build/e2e.mjs [carpeta-para-capturas]
// Necesita playwright-core (`npm install` en la raíz del repo) y un Chromium o Chrome: el del sistema en CHROMIUM_PATH
// o el de `npx playwright-core install chromium`. Servidor en APTIS_BASE (por defecto http://127.0.0.1:8933).
const { chromium } = await import(process.env.PLAYWRIGHT_CORE || 'playwright-core');
const BASE = (process.env.APTIS_BASE || 'http://127.0.0.1:8933').replace(/\/$/, '');
const OUT = process.argv[2] || (await import('node:os')).tmpdir();
const B = BASE + '/#/';
const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH || undefined, args: ['--no-sandbox', '--autoplay-policy=no-user-gesture-required'] });
const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, isMobile: true, hasTouch: true });
const page = await ctx.newPage();
const errs = [];
page.on('pageerror', (e) => errs.push('pageerror: ' + e.message));
page.on('console', (m) => m.type() === 'error' && !m.text().includes('404') && errs.push('console: ' + m.text()));
page.on('dialog', (d) => d.accept());
const ok = (c, msg) => console.log((c ? '✓ ' : '✗ ') + msg);

// 1) Core completo en modo examen: contestar todo y terminar
await page.goto(B + 'run/core?ref=core-01&mode=exam');
await page.waitForSelector('.exam-foot');
ok(await page.locator('.timer').innerText().then((t) => /^2[45]:\d\d$/.test(t)), 'Core en examen muestra cuenta atrás de 25 min');
for (let i = 0; i < 30; i++) {
  const opts = page.locator('.exam-body .opt');
  if (await opts.count()) await opts.nth(i % 3).click();
  const sels = page.locator('.exam-body select');
  for (let k = 0; k < await sels.count(); k++) await sels.nth(k).selectOption({ index: 1 + ((i + k) % 9) });
  const label = await page.locator('.exam-foot .btn:last-child').innerText();
  await page.locator('.exam-foot .btn:last-child').click();
  if (label.includes('Terminar')) break;
}
await page.waitForSelector('.score-hero', { timeout: 5000 });
await page.waitForTimeout(1500); // el intento se guarda en segundo plano
const score = await page.locator('.score-hero').innerText();
ok(/\d/.test(score), 'Core termina y enseña nota: ' + score.replace(/\s+/g, ' '));
await page.screenshot({ path: OUT + '/e2e-core-result.png' });
const att = await (await fetch(BASE + '/api/attempts?c=core&limit=1')).json();
ok(att[0]?.ref === 'core-01' && att[0]?.scale != null, `intento guardado: ${att[0]?.raw}/${att[0]?.max} → escala ${att[0]?.scale}`);

// 2) Listening: el audio suena y gasta una escucha
await page.goto(B + 'run/listening/1?ref=listening-03&mode=exam');
await page.waitForSelector('.playbtn');
await page.locator('.playbtn').first().click();
await page.waitForTimeout(2500);
const t = await page.evaluate(() => document.querySelector('audio')?.currentTime || 0);
ok(t > 1, `Listening reproduce audio (t=${t.toFixed(1)} s)`);
ok(await page.locator('.plays i.used').count() === 1, 'se marca 1 de 2 escuchas');

// 3) Writing: tope duro de palabras (45 en la parte 2)
await page.goto(B + 'run/writing/2?ref=writing-05');
await page.waitForSelector('textarea.answer');
const ta = page.locator('textarea.answer');
await ta.click();
await page.keyboard.type(Array.from({ length: 60 }, (_, i) => 'word' + i).join(' '), { delay: 0 });
const wc = await page.locator('.wc span').innerText();
ok(/^45 \//.test(wc), 'Writing parte 2 se frena en 45 palabras: ' + wc);
await page.screenshot({ path: OUT + '/e2e-writing-cap.png' });

// 4) Simulacro: arranca y enseña los 5 componentes en el orden real
await page.goto(B + 'simulacro');
await page.locator('button.btn.block').click();
await page.waitForSelector('.today-list');
const order = await page.locator('.today-list .t-title').allInnerTexts();
ok(order.join(',') === 'Speaking,Listening,Core,Reading,Writing', 'orden del simulacro: ' + order.join(' → '));
await page.screenshot({ path: OUT + '/e2e-mock.png' });

// 4b) Un examen casi en blanco no cuenta
await page.goto(B + 'run/reading?ref=reading-02&mode=exam');
await page.waitForSelector('.exam-foot');
for (let i = 0; i < 6; i++) {
  const label = await page.locator('.exam-foot .btn:last-child').innerText();
  await page.locator('.exam-foot .btn:last-child').click();
  if (label.includes('Terminar')) break;
}
await page.waitForSelector('.score-hero');
ok(await page.locator('text=no cuenta para tu nivel').count() === 1, 'Reading en blanco: «no cuenta para tu nivel»');
await page.waitForTimeout(1200);
const ra = await (await fetch(BASE + '/api/attempts?c=reading&limit=1')).json();
ok(ra[0]?.mode === 'discarded', 'guardado como descartado');

// 4c) Revisar un intento antiguo (tus respuestas guardadas)
await page.goto(B + `run/core?attempt=${att[0].id}&back=progreso/core`);
await page.waitForSelector('.pill');
ok(await page.locator('.exam-bar .pill').innerText() === 'revisión', 'el intento de Core se abre en revisión');
await page.locator('.qcount').click();
ok(await page.locator('.qgrid button.wrong').count() > 0, 'la rejilla marca fallos en rojo');
await page.screenshot({ path: OUT + '/e2e-review-grid.png' });

// 4d) Ejercicio diario de Speaking P4
await page.goto(B + 'run/speaking/4?pool=p4');
await page.waitForSelector('.playbtn');
ok(await page.locator('.exam-bar .ttl b').innerText() !== '', 'el drill de P4 carga: ' + await page.locator('.exam-bar .ttl b').innerText());

// 5) Hoy refleja lo hecho
await page.goto(B);
await page.waitForSelector('.today-list');
await page.screenshot({ path: OUT + '/e2e-today.png', fullPage: true });
ok(await page.locator('.task.done').count() >= 1, 'Hoy marca como hecho el Core completo');

console.log(errs.length ? errs.join('\n') : 'sin errores de JavaScript');
await browser.close();
