// A workflow whose steps have phases (WI-0139), driven by tests/test_frontend.py.
const { chromium } = require('playwright');

(async () => {
  const base = process.argv[2];
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1366, height: 860 } });
  const errors = [];
  page.on('pageerror', (e) => errors.push(e.message));
  await page.addInitScript(() => { try { localStorage.setItem('szv:welcome', '0'); } catch { /* ignore */ } });
  const W = '.window.active';
  const step = async (name, fn) => { try { await fn(); } catch (e) { throw new Error(`${name}: ${e.message}`); } };
  const same = (got, want) => { if (JSON.stringify(got) !== JSON.stringify(want)) throw new Error(`got ${JSON.stringify(got)}, not ${JSON.stringify(want)}`); };
  const texts = (sel) => page.$$eval(sel, (els) => els.map((e) => e.textContent.trim()));
  const menuOf = async (id) => {
    await page.goto(`${base}#phased--${id}`);
    await page.waitForSelector(`${W} .item-page .crumbs b:has-text("${id}")`);
    await page.click(`${W} .item-page .pill.pick`);
    const said = await texts('.menu [role="menuitem"]');
    await page.keyboard.press('Escape');
    return said;
  };

  await step('a column per step, a group per phase', async () => {
    await page.goto(base);
    await page.locator(`${W} .tree .node:visible`, { hasText: 'Work items' }).first().click();
    await page.waitForSelector(`${W} .board .bcol`);
    same(await texts(`${W} .bcol > header b`), ['groom', 'design', 'execute', 'review', 'revise', 'merge', 'done', 'dropped']);
    const groom = `${W} .bcol:has(> header b:text-is("groom"))`;
    same(await texts(`${groom} .bphase h3 .ellip`), ['To groom', 'grooming', 'groomed']);
    same(await texts(`${groom} .bphase:first-child .card b`), ['WI-0001']);
    same(await texts(`${W} .bcol:has(> header b:text-is("design")) .bphase h3 .ellip`), ['designing']);
  });
  await step('narrowed to a step, a phase, and both', async () => {
    const pick = (label, value) => page.getByLabel(label, { exact: true }).selectOption(value);
    await pick('Step', 'groom');
    same(await texts(`${W} .bcol > header b`), ['groom']);
    await pick('Phase', 'active');
    same(await texts(`${W} .board .card .card-top b`), ['WI-0002']);
    await pick('Step', '');
    same(await texts(`${W} .board .card .card-top b`), ['WI-0002', 'WI-0004', 'WI-0005']);
    await page.click(`${W} .viewbar .tbtn:has-text("Details")`);
    same(await texts(`${W} .lv tbody td:nth-child(3)`), ['grooming', 'designing', 'review · active']);
    await pick('Phase', '');
  });
  await step('search finds the label and the stored value', async () => {
    const search = page.locator(`${W} input[type="search"]`);
    for (const q of ['designing', 'design.active']) {
      await search.fill(q);
      await page.waitForFunction(() => document.querySelectorAll('.window.active .lv tbody tr').length === 1);
      same(await texts(`${W} .lv tbody td:first-child`), ['WI-0004']);
    }
    await search.fill('');
  });
  await step('flat types get no filter', async () => {
    await page.locator(`${W} .tree .node:visible`, { hasText: 'Epics' }).first().click();
    await page.waitForSelector(`${W} .viewbar:has-text("1 item(s)")`);
    same(await page.getByLabel('Phase', { exact: true }).count(), 0);
  });
  await step('the strip has a box per step', async () => {
    await page.goto(`${base}#phased--WI-0004`);
    await page.waitForSelector(`${W} .wf-step.on:text-is("designing")`);
    same(await texts(`${W} .wf-step`), ['groom', 'designing', 'execute', 'review', 'revise', 'merge', 'done', 'dropped']);
  });
  await step('moves are in words, with what they need', async () => {
    const groomed = await menuOf('WI-0003');
    if (!groomed.includes('Start designing… — schedule it first')) throw new Error(groomed.join(' | '));
    const design = await menuOf('WI-0004');
    if (!design.includes('Finish designing (needs design.md)')) throw new Error(design.join(' | '));
    const review = await menuOf('WI-0005');
    if (!review.includes('To merge (needs plan.md)') || !review.includes('dropped')) throw new Error(review.join(' | '));
  });

  await browser.close();
  if (errors.length) throw new Error(errors.join(' | '));
  console.log('steps ok');
})().catch((e) => { console.error(e.message); process.exit(1); });
