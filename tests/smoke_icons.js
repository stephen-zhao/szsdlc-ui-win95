// Every icon can be made out in the dark scheme, on everything an icon lies on:
// what stands out from the window there reaches as far as it does in the light one.
// Usage: node tests/smoke_icons.js <the static folder>
const { chromium } = require('playwright');
const { readFileSync } = require('fs');

const dir = process.argv[2];
const app = readFileSync(`${dir}/app.js`, 'utf8'), css = readFileSync(`${dir}/win95.css`, 'utf8');
const cut = (from, to) => { const a = app.indexOf(from), b = app.indexOf(to, a); if (a < 0 || b < 0) throw new Error(`no ${from} in app.js`); return app.slice(a, b); };
const ICONS = new Function(`${cut('  const PAGE =', '  function icon(')}; return ICONS;`)();
const names = Object.keys(ICONS), UNDER = ['--win', '--face', '--desk', '--title'], CELL = 24, AT = 4, STANDS_OUT = 2.5;

(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: CELL * names.length, height: CELL * UNDER.length } });
  const reach = async (theme) => {
    const cell = (under, n) => `<i style="background:var(${under})"><svg width="16" height="16" viewBox="0 0 16 16" shape-rendering="crispEdges">${ICONS[n]()}</svg></i>`;
    await page.setContent(`<!doctype html><html data-theme="${theme}"><style>${css}</style>
      <style>i { float: left; width: ${CELL}px; height: ${CELL}px; padding: ${AT}px; } svg { display: block; }</style>
      <body style="display: block">${UNDER.map((u) => names.map((n) => cell(u, n)).join('')).join('')}</body></html>`);
    const set = await page.evaluate(() => [...document.styleSheets].flatMap((s) => [...s.cssRules]).flatMap((r) => [...(r.style || [])]).filter((k) => k.startsWith('--ico-'))
      .filter((k, i, all) => all.indexOf(k) === i && getComputedStyle(document.documentElement).getPropertyValue(k)));
    const shot = `data:image/png;base64,${(await page.screenshot()).toString('base64')}`;
    const boxes = await page.evaluate(async ({ shot, across, down, CELL, STANDS_OUT }) => {
      const img = new Image(); img.src = shot; await img.decode();
      const c = new OffscreenCanvas(img.width, img.height).getContext('2d'); c.drawImage(img, 0, 0);
      const light = (d, i) => [0.2126, 0.7152, 0.0722].reduce((sum, k, j) => { const v = d[i + j] / 255; return sum + k * (v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4); }, 0);
      const box = (col, row) => {
        const d = c.getImageData(col * CELL, row * CELL, CELL, CELL).data, under = light(d, 0), b = [CELL, CELL, -1, -1];
        for (let y = 0; y < CELL; y++) for (let x = 0; x < CELL; x++) {
          const l = light(d, 4 * (y * CELL + x));
          if ((Math.max(l, under) + 0.05) / (Math.min(l, under) + 0.05) < STANDS_OUT) continue;
          b[0] = Math.min(b[0], x); b[1] = Math.min(b[1], y); b[2] = Math.max(b[2], x); b[3] = Math.max(b[3], y);
        }
        return b;
      };
      return Array.from({ length: down }, (_, row) => Array.from({ length: across }, (_, col) => box(col, row)));
    }, { shot, across: names.length, down: UNDER.length, CELL, STANDS_OUT });
    return { set, boxes };
  };
  const light = await reach('light'), dark = await reach('dark');
  const bad = [];
  if (light.set.length) bad.push(`the light scheme sets ${light.set}, so its icons are not drawn in their own colors`);
  if (!dark.set.length) bad.push('the dark scheme sets no --ico-* color');
  // On white every icon shows all of itself. Its dark outline may be lost, and the
  // tip of a corner with it: two pixels.
  UNDER.forEach((under, row) => names.forEach((n, col) => {
    const want = light.boxes[0][col], got = dark.boxes[row][col];
    if (got[0] > want[0] + 2 || got[1] > want[1] + 2 || got[2] < want[2] - 2 || got[3] < want[3] - 2) bad.push(`${n} on ${under}: seen in ${got}, not ${want}`);
  }));
  await browser.close();
  if (bad.length) { console.error(bad.join('\n')); process.exit(1); }
  console.log(`icons ok: ${names.length}`);
})().catch((e) => { console.error(e.message); process.exit(1); });
