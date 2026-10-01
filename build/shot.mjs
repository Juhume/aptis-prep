// Capturas de verificación con Chromium headless (tamaño iPhone). Uso:
//   node build/shot.mjs <ruta-hash> <salida.png> [--dark] [--wait ms] [--click "selector"]...
// Necesita playwright-core (`npm install` en la raíz del repo) y un Chromium o Chrome: el del sistema en CHROMIUM_PATH
// o el de `npx playwright-core install chromium`. Servidor en APTIS_BASE (por defecto http://127.0.0.1:8933).
const { chromium } = await import(process.env.PLAYWRIGHT_CORE || 'playwright-core');
const BASE = (process.env.APTIS_BASE || 'http://127.0.0.1:8933').replace(/\/$/, '');
const args = process.argv.slice(2);
const [route, out] = args;
const dark = args.includes('--dark');
const wait = Number(args[args.indexOf('--wait') + 1]) || 1200;
const clicks = args.flatMap((a, i) => (a === '--click' ? [args[i + 1]] : []));
const evals = args.flatMap((a, i) => (a === '--eval' ? [args[i + 1]] : []));
const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH || undefined, args: ['--no-sandbox', '--use-fake-ui-for-media-stream', '--use-fake-device-for-media-stream', '--autoplay-policy=no-user-gesture-required'] });
const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, colorScheme: dark ? 'dark' : 'light', isMobile: true, hasTouch: true, permissions: ['microphone'] });
const page = await ctx.newPage();
const logs = [];
page.on('console', (m) => (m.type() === 'error' || m.type() === 'warning') && logs.push(`[${m.type()}] ${m.text()}`));
page.on('pageerror', (e) => logs.push(`[pageerror] ${e.message}`));
page.on('dialog', (d) => d.accept());
await page.goto(BASE + '/#/' + (route || ''), { waitUntil: 'networkidle' });
await page.waitForTimeout(wait);
for (const c of clicks) { await page.click(c, { timeout: 5000 }).catch((e) => logs.push('click ' + c + ': ' + e.message)); await page.waitForTimeout(700); }
for (const e of evals) { await page.evaluate(e).catch((x) => logs.push('eval: ' + x.message)); await page.waitForTimeout(700); }
await page.screenshot({ path: out, fullPage: args.includes('--full') });
console.log(logs.join('\n') || 'sin errores de consola');
await browser.close();
