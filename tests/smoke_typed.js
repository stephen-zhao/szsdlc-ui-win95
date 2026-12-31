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

  // `refusals`: how many answers from szsdlc's side the case expects to be a refusal, which the browser logs.
  async function run(name, ref, fn, { refusals = 0 } = {}) {
    const context = await browser.newContext({ viewport: { width: 1366, height: 860 } });
    const page = await context.newPage();
    page.setDefaultTimeout(8000);
    const errors = [];
    page.on('pageerror', (e) => errors.push(e.message));
    let refused = 0;
    page.on('console', (m) => { if (m.type() === 'error' && !(/status of 4(00|09|22)/.test(m.text()) && ++refused <= refusals)) errors.push(m.text()); });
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

  // From here on: one field, a case of its own each time.
  const field = EDITORS['a field'], tag = EDITORS['+ Tag'];
  const F = field.input;
  const drafts = (page, n) => page.waitForSelector(n ? `#tray-unsent[title^="${n} draft"]:not([hidden])` : '#tray-unsent:not([title*="draft"])', { state: 'attached' });
  const setOutside = (value) => outside('set', 'WI-0001', `forced_reason=${value}`);
  const refreshed = async (page, win, mark) => { outside('tag', 'WI-0001', mark); await page.keyboard.press('F5'); await win.locator(`button[aria-label="Remove tag ${mark}"]`).waitFor(); };

  await run('the caret and the focus come back', field.ref, async (page, win) => {
    await type(win, field);
    for (let i = 0; i < 6; i += 1) await page.keyboard.press('ArrowLeft');
    await refreshed(page, win, 'caret');
    await page.keyboard.type('good ');
    same(await win.locator(F).inputValue(), 'half a good reason', 'the text');
  });
  await run('what is typed while the page is being read again is kept', field.ref, async (page, win) => {
    await type(win, field);
    let go; const gate = new Promise((r) => { go = r; });
    await page.route('**/entities/WI-0001', async (route) => { await gate; await route.continue(); });
    outside('tag', 'WI-0001', 'slow');
    const asked = page.waitForRequest('**/entities/WI-0001');
    await page.keyboard.press('F5');
    await asked;
    await page.keyboard.type(', and more');
    go();
    await win.locator('button[aria-label="Remove tag slow"]').waitFor();
    await page.keyboard.type('!');
    same(await win.locator(F).inputValue(), 'half a reason, and more!', 'the text');
  });
  await run('the focus is not taken from another window', field.ref, async (page, win) => {
    await type(win, field);
    await win.locator('.item-page button:has-text("New window")').click();
    const second = page.locator('.window.active');
    await page.waitForFunction(() => document.querySelectorAll('.window .item-page h2').length === 2);
    await second.locator('.chip.add').click();
    await second.locator('.tag-field').pressSequentially('he');
    await refreshed(page, win, 'two');
    await page.keyboard.type('re');
    same(await page.locator('.tag-field').inputValue(), 'here', 'the second window\'s tag');
    await kept(win, field);
    await drafts(page, 2);
  });
  await run('a save refused as stale keeps the text, before and after the reload', field.ref, async (page, win) => {
    await type(win, field);
    outside('tag', 'WI-0001', 'stale');
    await page.keyboard.press('Enter');
    await page.waitForSelector('.window.dialog:has-text("Changed on disk")');
    await kept(win, field);
    await page.click('.window.dialog button:text-is("Yes")');
    await win.locator('button[aria-label="Remove tag stale"]').waitFor();
    await kept(win, field);
  }, { refusals: 1 });
  await run('a tag szsdlc refuses is kept, to correct', tag.ref, async (page, win) => {
    await win.locator(tag.open).click();
    await win.locator(tag.input).fill('refused');
    await page.keyboard.press('Enter');
    await page.waitForSelector('.window.dialog');
    same(await win.locator(tag.input).inputValue(), 'refused', 'the tag');
    await drafts(page, 1);
  }, { refusals: 1 });
  for (const [what, ed] of Object.entries(EDITORS)) {
    await run(`${what}: Enter twice saves once`, ed.ref, async (page, win) => {
      let asked = 0, go; const gate = new Promise((r) => { go = r; });
      await page.route(/\/entities\/[^/]+\/(set|tag)$/, async (route) => { asked += 1; await gate; await route.continue(); });
      await win.locator(ed.open).click();
      await win.locator(ed.input).fill('entered-twice');
      await page.keyboard.press('Enter');
      await page.keyboard.press('Enter');
      await page.waitForTimeout(200);
      go();
      await win.locator(ed.input).waitFor({ state: 'detached' });
      await page.waitForTimeout(300);
      same(asked, 1, 'the number of saves');
      if (await page.locator('.window.dialog').count()) throw new Error(`it says "${await page.locator('.window.dialog').innerText()}"`);
      await win.locator('.item-page:has-text("entered-twice")').waitFor();
      await drafts(page, 0);
    });
  }
  await run('changed elsewhere: says to what, and OK saves over it', field.ref, async (page, win) => {
    await type(win, field);
    setOutside('theirs');
    await page.keyboard.press('F5');
    await win.locator('.changed-note:text-is("Changed elsewhere to theirs")').waitFor();
    await kept(win, field);
    await refreshed(page, win, 'again');  // and still says so after another redraw
    await win.locator('.changed-note').waitFor();
    await win.locator('dd.editable button:text-is("OK")').click();
    await win.locator(`dd.editable:has(button[aria-label="Edit Forced reason"]):has-text("${field.text}")`).waitFor();
    await drafts(page, 0);
  });
  await run('changed elsewhere: Cancel takes theirs', field.ref, async (page, win) => {
    setOutside('mine');
    await page.keyboard.press('F5');
    await win.locator('dd.editable:has-text("mine")').waitFor();
    await type(win, field);
    setOutside('theirs');
    await page.keyboard.press('F5');
    await win.locator('.changed-note').waitFor();
    await win.locator('dd.editable button:text-is("Cancel")').click();
    await win.locator('dd.editable:has(button[aria-label="Edit Forced reason"]):has-text("theirs")').waitFor();
    await drafts(page, 0);
  });
  await run('changed elsewhere to just what was typed: the editor closes', field.ref, async (page, win) => {
    await type(win, field);
    setOutside(field.text);
    await page.keyboard.press('F5');
    await win.locator(`dd.editable:has(button[aria-label="Edit Forced reason"]):has-text("${field.text}")`).waitFor();
    await drafts(page, 0);
    setOutside('something else');
  });
  await run('text left on another item still counts, and Show goes back to it', field.ref, async (page, win) => {
    await type(win, field);
    await page.evaluate((id) => { location.hash = `#${id}--WI-0002`; }, pid);
    await win.locator('.item-page[data-item="WI-0002"] h2').waitFor();
    await drafts(page, 1);
    await page.click('#tray-unsent');
    await page.click('.menu button[data-label="Forced reason of WI-0001"]');
    await page.waitForSelector(`${F}:focus`);
    await kept(win, field);
    await win.locator('dd.editable button:text-is("Cancel")').click();
    await drafts(page, 0);
  });
  await run('a field that is gone leaves its text on the page', field.ref, async (page, win) => {
    await type(win, field);
    await page.route('**/schema', async (route) => {
      const r = await route.fetch(); const schema = await r.json();
      for (const t of schema.types) t.fields = t.fields.filter((f) => f.name !== 'forced_reason');
      await route.fulfill({ response: r, json: schema });
    });
    await page.keyboard.press('F5');
    const left = win.locator('.typed-left');
    await left.locator(`:text("${field.text}")`).first().waitFor();
    await drafts(page, 1);
    await left.locator('button:text-is("Copy")').click();
    await left.locator('button:text-is("Discard")').click();
    await left.waitFor({ state: 'detached' });
    await drafts(page, 0);
  });
  await run('an item converted elsewhere leaves its text on the page', field.ref, async (page, win) => {
    await type(win, field);
    outside('convert', 'WI-0001', 'spike');  // the last case: the item is gone after it
    await page.keyboard.press('F5');
    await win.locator('.item-page:has-text("not in this project") .typed-left').waitFor();
    same((await win.locator('.typed-left li .grow').innerText()).trim(), `Forced reason of WI-0001: ${field.text}`, 'what is left');
  });

  await browser.close();
  if (failed.length) { console.error(failed.join('\n')); process.exit(1); }
  console.log('typed text smoke ok');
})().catch((e) => { console.error(e.message); process.exit(1); });
