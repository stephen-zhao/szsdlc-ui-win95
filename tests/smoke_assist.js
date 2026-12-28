// ✦ Refine…, end to end, driven by tests/test_frontend.py against a project kept in git.
// The agent is tests/stub_claude.py: `!fail`, `!talk` and `!slow` say how a turn goes, and
// what it was last sent is in the file named second. Fails on any page or console error.
const { readFileSync } = require('fs');
const { chromium } = require('playwright');

(async () => {
  const [base, logFile] = process.argv.slice(2);
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1366, height: 860 } });
  const errors = [];
  page.on('pageerror', (e) => errors.push(e.message));
  page.on('dialog', (d) => d.accept());  // the beforeunload prompt for unsent changes
  // 502 is an agent that did not answer, and 409 an idea that changed: the page handles both.
  page.on('console', (m) => m.type() === 'error' && !/status of (502|409)/.test(m.text()) && errors.push(m.text()));
  await page.addInitScript(() => { try { localStorage.setItem('szv:welcome', '0'); localStorage.setItem('szv:autoRefresh', '0'); } catch { /* ignore */ } });
  const step = async (name, fn) => { try { await fn(); } catch (e) { throw new Error(`${name}: ${e.message}`); } };
  const same = (what, got, want) => { if (JSON.stringify(got) !== JSON.stringify(want)) throw new Error(`${what}: ${JSON.stringify(got)}, not ${JSON.stringify(want)}`); };
  const IDEA = 'IDEA-0001';
  const W = '.window:has(.assist)';
  const say = `${W} .assist-say textarea`;
  const field = (label) => `${W} .assist-item label.row:has(> span:text-is("${label}:")) .field`;
  const button = (text) => `${W} button:text-is("${text}")`;
  const open = () => page.click('.window.active .item-page .head-actions button:has-text("✦ Refine…")');
  const pid = (await (await fetch(base + 'api/projects')).json())[0].id;
  const rows = async () => (await fetch(`${base}api/p/${pid}/entities`)).json();
  const before = (await rows()).length;
  const unsent = async () => (await (await fetch(`${base}api/p/${pid}/changes`)).json()).edits.length;

  await page.goto(`${base}#${pid}--${IDEA}`);
  await step('it opens from the header, once per idea', async () => {
    await open();
    await page.waitForSelector(`${W} .assist-log:has-text("${IDEA}")`);
    same('Apply before a draft', await page.isVisible(button('Apply')), false);
    await page.evaluate(() => [...document.querySelectorAll('.item-page .head-actions button')].find((b) => b.textContent.startsWith('✦')).click());
    same('windows', await page.locator(W).count(), 1);
  });
  await step('a failed turn says why and keeps what was typed', async () => {
    await page.fill(say, '!fail Not logged in');
    await page.click(button('✦ Draft'));
    await page.waitForSelector(`${W} .editor-msg:has-text("Not logged in"):has-text("Fix:")`);
    same('the text', await page.inputValue(say), '!fail Not logged in');
  });
  await step('a turn can be stopped', async () => {
    await page.fill(say, '!slow');
    await page.keyboard.press('Control+Enter');
    await page.waitForSelector(`${W} .assist-wait:not([hidden]) :text("Drafting")`);
    same('the reply box while it works', await page.isDisabled(say), true);
    await page.click(button('Stop'));
    await page.waitForSelector(`${W} .assist-wait`, { state: 'hidden' });
    same('the text', await page.inputValue(say), '!slow');
    same('items', await page.locator(`${W} .assist-item`).count(), 0);
  });
  await step('a draft shows as an editable item, and writes nothing', async () => {
    await page.fill(say, 'Keep it small');
    await page.click(button('✦ Draft'));
    await page.waitForSelector(`${W} .assist-item .assist-read h2:has-text("Done when")`);  // rendered
    same('title', await page.inputValue(field('Title')), 'Refine with an agent');
    await page.waitForSelector(`${W} .assist-log .mine:has-text("Keep it small")`);
    await page.waitForSelector(`${W} .assist-log .theirs:has-text("Proposed: Refine with an agent")`);
    same('items in the project', (await rows()).length, before);
    same('unsent edits', await unsent(), 0);
    await page.click('#tray-unsent');  // it counts as unsaved work
    await page.click(`.menu button[data-label="✦ Refine ${IDEA}"]`);
  });
  await step('the draft is edited; a type that takes no parent shows none', async () => {
    await page.selectOption(field('Parent'), 'EPIC-0001');
    await page.selectOption(field('Type'), { label: 'Requirement' });
    same('Parent on a requirement', await page.locator(field('Parent')).count(), 0);
    await page.selectOption(field('Type'), { label: 'Work item' });
    same('a parent that was dropped', await page.inputValue(field('Parent')), '');
    await page.fill(field('Title'), 'My own title');
    await page.click(button('Source'));
    await page.fill(`${W} .assist-source`, 'My own **words**.');
    await page.click(button('Rendered'));
    await page.waitForSelector(`${W} .assist-read strong:has-text("words")`);
  });
  await step('a reload keeps the draft', async () => {
    await page.reload();
    await open();
    await page.waitForSelector(`${W} .assist-item`);
    same('title', await page.inputValue(field('Title')), 'My own title');
    same('text', await page.inputValue(`${W} .assist-source`), 'My own **words**.');
    await page.waitForSelector(`${W} .assist-log .mine:has-text("Keep it small")`);
  });
  await step('an answer that only talks leaves the draft alone', async () => {
    await page.fill(say, '!talk Because it is one piece of work.');
    await page.click(button('✦ Reply'));
    await page.waitForSelector(`${W} .assist-log .theirs:has-text("one piece of work")`);
    same('title', await page.inputValue(field('Title')), 'My own title');
    const sent = JSON.parse(readFileSync(logFile, 'utf8'));
    if (!sent.user.includes('My own title') || !sent.user.includes('My own **words**.')) throw new Error(`the edits were not sent: ${sent.user}`);
    if (!sent.argv.join(' ').includes('--resume')) throw new Error('it is not the same conversation');
  });
  await step('a reply changes the draft', async () => {
    await page.fill(say, 'Another title');
    await page.click(button('✦ Reply'));
    await page.waitForSelector(`${W} .assist-log .theirs:has-text("Retitled after the reply")`);
    same('title', await page.inputValue(field('Title')), 'Retitled after the reply');
  });
  await step('nothing is made from an idea that changed since', async () => {
    await page.evaluate(async ([p, id]) => {
      const token = document.querySelector('meta[name="viewer-token"]').content;
      const d = await (await fetch(`/api/p/${p}/entities/${id}`)).json();
      await fetch(`/api/p/${p}/entities/${id}/tag`, { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Viewer-Token': token },
        body: JSON.stringify({ expect: d.hash, tags: ['later'] }) });
    }, [pid, IDEA]);
    await page.click(button('Apply'));
    await page.waitForSelector(`${W} .editor-msg:has-text("changed since this was drafted, so nothing was made")`);
    same('items in the project', (await rows()).length, before);
    await page.fill(say, 'Look again');
    await page.click(button('✦ Reply'));
    await page.waitForSelector(`${W} .assist-log .mine:has-text("Look again")`);
  });
  await step('Apply makes what is on screen, and logs it', async () => {
    await page.selectOption(field('Parent'), 'EPIC-0001');
    await page.fill(field('Tags'), 'ui, #night');
    await page.fill(field('Title'), 'Refined with ✦');
    await page.click(button('Apply'));
    await page.waitForSelector(W, { state: 'detached' });
    await page.waitForSelector('.window.active .item-page h2:has-text("Refined with ✦")');
    await page.waitForSelector('.window.active .item-page .crumbs:has-text("EPIC-0001")');
    await page.waitForSelector('.window.active .item-page h2:has-text("Done when")');
    const made = (await rows()).filter((r) => r.title === 'Refined with ✦');
    same('made', made.map((r) => [r.parent, r.tags]), [['EPIC-0001', ['ui', 'night']]]);
    same('the idea', (await rows()).find((r) => r.id === IDEA).status, 'refined');
    await page.click('#tray-unsent');
    await page.waitForSelector(`.menu button[data-label="${IDEA}: refined into ${made[0].id}"]`);
    await page.waitForSelector(`.menu button[data-label^="${made[0].id}: text replaced"]`);
    await page.keyboard.press('Escape');
  });
  await step('it opens from the right-click menu; closing asks only when there is something to lose', async () => {
    await page.evaluate((p) => { location.hash = `#${p}--inbox`; }, pid);
    const menu = async () => {
      await page.click(`.window.active .lv td:has-text("${IDEA}")`, { button: 'right' });
      await page.click('.menu button[data-label="✦ Refine…"]');
      await page.waitForSelector(W);
    };
    await menu();
    same('the applied draft', await page.locator(`${W} .assist-item`).count(), 0);  // it does not come back
    await page.keyboard.press('Escape');
    await page.waitForSelector(W, { state: 'detached' });
    await menu();
    await page.click(button('✦ Draft'));  // a note is optional
    await page.waitForSelector(`${W} .assist-item`);
    await page.click(button('Cancel'));
    await page.click('.window.dialog:has-text("Discard this draft?") button:has-text("Keep editing")');
    await page.click(button('Cancel'));
    await page.click('.window.dialog:has-text("Discard this draft?") button:has-text("Discard")');
    await page.waitForSelector(W, { state: 'detached' });
    await page.click('#tray-unsent');
    same('the discarded draft in the tray', await page.locator('.menu button[data-label^="✦"]').count(), 0);
    await page.keyboard.press('Escape');
    await menu();
    same('a discarded draft', await page.locator(`${W} .assist-item`).count(), 0);
  });
  await browser.close();
  if (errors.length) { console.error(errors.join('\n')); process.exit(1); }
  console.log('assist smoke ok');
})().catch((e) => { console.error(e.message); process.exit(1); });
