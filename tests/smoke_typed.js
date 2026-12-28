// Text typed in an item page's editors survives whatever redraws the page (WI-0107).
// Driven by tests/test_frontend.py. Every case runs, each on a page of its own,
// and the failures are listed together. A page or console error fails its case.
//
//   node smoke_typed.js <viewer url> <project dir> <a python that has szsdlc>
const { chromium } = require('playwright');
const { execFileSync } = require('child_process');

const [, , base, dir, python] = process.argv;
// A change made outside the viewer, as an agent's CLI would.
const outside = (...args) => execFileSync(python, ['-c', 'import sys; from szsdlc.cli import main; sys.exit(main())', '-C', dir, ...args], { encoding: 'utf-8' });
const same = (got, want, what) => { if (got !== want) throw new Error(`${what} is ${JSON.stringify(got)}, not ${JSON.stringify(want)}`); };

// The two editors. Each works on an item of its own, so their cases never share one.
const EDITORS = {
  'a field': { ref: 'WI-0001', input: 'dd.editable input[aria-label="Forced reason"]', open: 'button[aria-label="Edit Forced reason"]', text: 'half a reason' },
  '+ Tag': { ref: 'WI-0002', input: '.tag-field', open: '.chip.add', text: 'half-a-tag' },
};

(async () => {
  const browser = await chromium.launch();
  const [{ id: pid }] = await (await fetch(base + 'api/projects')).json();
  const failed = [];

  async function run(name, ref, fn) {
    const context = await browser.newContext({ viewport: { width: 1366, height: 860 } });
    const page = await context.newPage();
    page.setDefaultTimeout(8000);
    const errors = [];
    page.on('pageerror', (e) => errors.push(e.message));
    page.on('console', (m) => m.type() === 'error' && errors.push(m.text()));
    await page.addInitScript(() => { try { localStorage.setItem('szv:welcome', '0'); localStorage.setItem('szv:autoRefresh', '0'); } catch { /* ignore */ } });
    try {
      await page.goto(`${base}#${pid}--${ref}`);
      // The first window opened keeps its place, whichever is in front.
      const first = page.locator('.window:has(.item-page)').first();
      await first.locator('.item-page h2').waitFor();
      await fn(page, first);
      if (errors.length) throw new Error(errors.join('; '));
    } catch (e) { failed.push(`${name}: ${e.message.split('\n')[0]}`); }
    await context.close();
  }
  const type = async (win, ed) => { await win.locator(ed.open).click(); await win.locator(ed.input).fill(ed.text); };
  // An edit is over once the page shows what it did; then the editor must still be there.
  const kept = async (win, ed) => {
    if (!(await win.locator(ed.input).count())) throw new Error('the editor is gone, and its text with it');
    same(await win.locator(ed.input).inputValue(), ed.text, 'the text');
  };

  for (const [what, ed] of Object.entries(EDITORS)) {
    outside('tag', ed.ref, 'one');
    await run(`${what}, after another edit on the same page`, ed.ref, async (page, win) => {
      await type(win, ed);
      await win.locator('button[aria-label="Remove tag one"]').click();
      await win.locator('button[aria-label="Remove tag one"]').waitFor({ state: 'detached' });
      await kept(win, ed);
    });
    await run(`${what}, after a status move in a second window`, ed.ref, async (page, win) => {
      await type(win, ed);
      await win.locator('.item-page button:has-text("New window")').click();
      const second = page.locator('.window.active');
      await page.waitForFunction(() => document.querySelectorAll('.window .item-page h2').length === 2);
      const was = (await win.locator('.pill.pick').innerText()).trim();
      await second.locator('.pill.pick').click();
      await page.locator('.menu button[role="menuitem"]:not(:disabled)').first().click();
      await page.waitForFunction((old) => { const p = document.querySelector('.window .item-page .pill.pick'); return p && p.innerText.trim() !== old; }, was);
      await kept(win, ed);
    });
    await run(`${what}, after F5 brings in a change made elsewhere`, ed.ref, async (page, win) => {
      await type(win, ed);
      outside('tag', ed.ref, 'elsewhere');
      await page.keyboard.press('F5');
      await win.locator('button[aria-label="Remove tag elsewhere"]').waitFor();
      await kept(win, ed);
    });
  }

  await browser.close();
  if (failed.length) { console.error(failed.join('\n')); process.exit(1); }
  console.log('typed text smoke ok');
})().catch((e) => { console.error(e.message); process.exit(1); });
