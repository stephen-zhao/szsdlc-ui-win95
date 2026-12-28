// Text typed and not saved counts as unsaved work (WI-0091), driven by
// tests/test_frontend.py against two projects. Fails on any page or console error.
const { chromium } = require('playwright');

(async () => {
  const base = process.argv[2];
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1366, height: 860 } });
  page.setDefaultTimeout(15000);
  const errors = [];
  let prompts = 0;
  page.on('pageerror', (e) => errors.push(e.message));
  page.on('console', (m) => m.type() === 'error' && errors.push(m.text()));
  page.on('dialog', (d) => { prompts += 1; return d.dismiss(); });
  await page.addInitScript(() => { try { localStorage.setItem('szv:welcome', '0'); localStorage.setItem('szv:autoRefresh', '0'); } catch { /* ignore */ } });
  const step = async (name, fn) => { try { await fn(); } catch (e) { throw new Error(`${name}: ${e.message}`); } };
  const same = (got, want) => { if (got !== want) throw new Error(`"${got}", not "${want}"`); };
  const [first, second] = await (await fetch(base + 'api/projects')).json();
  const W = '.window.active';
  const editor = '.window:has(.editor-text)';
  const shutDown = async () => { await page.click('#start'); await page.click('.menu button[data-label^="Shut down"]'); await page.waitForSelector('.window.dialog:has-text("Shut Down")'); return page.textContent('.window.dialog'); };
  const closeBox = (label) => page.click(`.window.dialog button:text-is("${label}")`);
  const switchTo = async (p) => { await page.click('#switcher'); await page.click(`.menu button[data-label*="${p.name}"]:not([data-label^="Refresh"])`); await page.waitForSelector(`#switcher:has-text("${p.name}")`); };

  await page.goto(`${base}#${first.id}--WI-0002`);
  await page.waitForSelector(`${W} .item-page h2:has-text("Draw the graph")`);

  await step('nothing typed is nothing unsaved', async () => {
    await page.evaluate(() => document.activeElement?.blur());
    await page.keyboard.press('Alt+KeyI');
    await page.waitForSelector(`${editor} .editor-text`);
    if (await page.isVisible('#tray-unsent')) throw new Error('an empty editor counts');
    if (!/Nothing unsent/.test(await shutDown())) throw new Error('Shut down counts an empty editor');
    await closeBox('OK');
  });
  await step('a typed draft shows in the tray, the title and Shut down', async () => {
    await page.fill('.editor-text', 'half a thought');
    await page.waitForSelector('#tray-unsent[title^="1 draft not saved yet"]:not([hidden])');
    if (!(await page.title()).startsWith('* ')) throw new Error(`page title is "${await page.title()}"`);
    const said = await shutDown();
    if (!/1 draft not saved yet/.test(said) || /Nothing unsent/.test(said) || !said.includes(first.name)) throw new Error(`Shut down says "${said}"`);
    await closeBox('Show draft');
    await page.waitForSelector(`${W} .editor-text:focus`);
  });
  await step('leaving the page asks first', async () => {
    await page.reload({ timeout: 3000 }).catch(() => {});  // dismissed, so the page stays
    same(prompts, 1);
    same(await page.inputValue('.editor-text'), 'half a thought');
  });
  await step('switching project says the draft is hidden, and Show brings it back', async () => {
    await switchTo(second);
    await page.waitForSelector(`${W} .statusbar:has-text("1 draft in ${first.name} is hidden.")`);
    await page.waitForSelector(`#switcher[title*="1 draft in ${first.name}"] .drafts-away`);
    if (await page.isVisible('#tray-unsent')) throw new Error('the tray counts the other project\'s draft');
    if (!/1 draft not saved yet/.test(await shutDown())) throw new Error('Shut down forgets the other project');
    await closeBox('Not now');
    await page.reload({ timeout: 3000 }).catch(() => {});  // leaving asks for a hidden draft too
    same(prompts, 2);
    await page.click('#switcher');
    await page.waitForSelector(`.menu button[data-label$="${first.name} (1 draft)"]`);
    await page.keyboard.press('Escape');
    await page.click(`.statusbar button:text-is("Show")`);
    await page.waitForSelector(`${W} .editor-text:focus`);
    if (await page.$('#switcher .drafts-away')) throw new Error('the switcher marks the project on screen');
  });
  await step('discarding it leaves nothing unsaved', async () => {
    await page.click(`${editor} button:has-text("Cancel")`);
    await closeBox('Discard');
    await page.waitForSelector('#tray-unsent', { state: 'hidden' });
    if ((await page.title()).startsWith('* ')) throw new Error('the title still says unsaved');
  });
  await step('a tag being typed counts, and is kept when it loses focus', async () => {
    await page.click(`${W} .item-page .chip.add`);
    await page.fill('.tag-field', 'ap');
    await page.click(`${W} .item-page h2`);
    await page.waitForTimeout(300);  // longer than the close on blur
    same(await page.inputValue('.tag-field'), 'ap');
    await page.click('#tray-unsent');
    await page.click('.menu button[data-label="New tag on WI-0002"]');
    await page.waitForSelector('.tag-field:focus');
    await page.keyboard.press('Escape');
    await page.waitForSelector('#tray-unsent', { state: 'hidden' });
    await page.click(`${W} .item-page .chip.add`);  // left empty, it closes itself
    await page.click(`${W} .item-page h2`);
    await page.waitForSelector('.tag-field', { state: 'detached' });
  });
  await step('a field and a forced move\'s reason count', async () => {
    await page.click(`${W} .item-page button[aria-label="Edit Opened"]`);
    if (await page.isVisible('#tray-unsent')) throw new Error('an untouched field counts');
    await page.fill(`${W} .item-page dd.editable input[type=date]`, '2026-01-02');
    await page.waitForSelector('#tray-unsent[title^="1 draft"]:not([hidden])');
    await page.click(`${W} .item-page .pill.pick`);
    await page.click('.menu button[data-label="Other…"]');
    await page.fill('.window.dialog textarea', 'because');
    await page.waitForSelector('#tray-unsent[title^="2 drafts"]');
    await closeBox('Cancel');
    await page.waitForSelector('#tray-unsent[title^="1 draft"]');
    await page.click(`${W} .item-page dd.editable button:has-text("Cancel")`);
    await page.waitForSelector('#tray-unsent', { state: 'hidden' });
  });
  await step('a refresh that waited for a draft does not undo what was saved since', async () => {
    // A background refresh on arrival, with changes: it waits while the field holds text.
    await page.route(`**/api/p/${first.id}/refresh`, async (route) => {
      const r = await route.fetch();
      await route.fulfill({ response: r, json: { ...(await r.json()), arrived: true } });
    });
    await page.click(`${W} .item-page button[aria-label="Edit Opened"]`);
    await page.fill(`${W} .item-page dd.editable input[type=date]`, '2026-01-03');
    await switchTo(second);
    const reread = page.waitForResponse(async (r) => r.url().includes(`/api/p/${first.id}/refresh`));
    await switchTo(first);
    await reread;
    await page.waitForTimeout(1500);  // read, and waiting to be drawn
    await page.evaluate(() => document.activeElement?.blur());
    await page.keyboard.press('Alt+KeyI');
    await page.fill('.editor-text', 'Saved while a refresh waited');
    await page.click(`${editor} button:has-text("Save")`);
    await page.waitForSelector('.editor-text', { state: 'detached' });
    await page.waitForTimeout(1000);
    await page.mouse.click(5, 400);  // idle again: whatever still waits is drawn now
    await page.waitForTimeout(1000);
    await page.click(`${W} .tree >> text="Inbox"`);
    await page.waitForSelector(`${W} td:has-text("maybe a dark scheme")`);  // the list is drawn
    if (!(await page.$(`${W} td:has-text("Saved while a refresh waited")`))) throw new Error('the saved idea is gone from the Inbox');
    await page.unroute(`**/api/p/${first.id}/refresh`);
  });
  await step('a refine being filled in counts', async () => {
    const idea = (await (await fetch(`${base}api/p/${first.id}/entities`)).json()).find((r) => r.title === 'maybe a dark scheme');
    await page.evaluate(([p, id]) => { location.hash = `#${p}--${id}`; }, [first.id, idea.id]);
    await page.click(`${W} .item-page .head-actions button:has-text("Refine…")`);
    await page.waitForSelector('.refine');
    if (await page.isVisible('#tray-unsent')) throw new Error('an untouched Refine… counts');
    await page.fill('.refine input[aria-label="Title"]', 'A dark scheme');
    await page.waitForSelector(`#tray-unsent[title^="1 draft"]:not([hidden])`);
    await page.click('.window.dialog button:has-text("Cancel")');
    await page.waitForSelector('#tray-unsent', { state: 'hidden' });
  });
  await browser.close();
  if (errors.length) { console.error(errors.join('\n')); process.exit(1); }
  console.log('draft smoke ok');
})().catch((e) => { console.error(e.message); process.exit(1); });
