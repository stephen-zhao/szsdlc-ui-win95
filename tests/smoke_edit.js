// Editing, end to end, driven by tests/test_frontend.py against a project kept in git,
// so unsent changes and Send changes are real. Fails on any page or console error.
const { chromium } = require('playwright');

(async () => {
  const base = process.argv[2];
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1366, height: 860 } });
  const errors = [];
  page.on('pageerror', (e) => errors.push(e.message));
  page.on('dialog', (d) => d.accept());  // the beforeunload prompt for unsent changes
  // A refusal is a 4xx the page handles; only other console errors count.
  page.on('console', (m) => m.type() === 'error' && !/status of (409|422|400)/.test(m.text()) && errors.push(m.text()));
  await page.addInitScript(() => { try { localStorage.setItem('szv:welcome', '0'); localStorage.setItem('szv:autoRefresh', '0'); } catch { /* ignore */ } });
  const W = '.window.active';
  const step = async (name, fn) => { try { await fn(); } catch (e) { throw new Error(`${name}: ${e.message}`); } };
  const pill = `${W} .item-page .pill.pick`;
  const move = async (to) => {
    await page.click(pill);
    await page.click(`.menu button[data-label^="${to}"]`);
  };
  const pillIs = (status) => page.waitForSelector(`${pill}:has-text("${status}")`);

  // Tags the item without the page knowing, as another reader of the project would.
  const behind = async (tag) => page.evaluate(async ([p, token, added]) => {
    const d = await (await fetch(`/api/p/${p}/entities/WI-0002`)).json();
    await fetch(`/api/p/${p}/entities/WI-0002/tag`, { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Viewer-Token': token },
      body: JSON.stringify({ expect: d.hash, tags: [added] }) });
  }, [pid, await page.getAttribute('meta[name="viewer-token"]', 'content'), tag]);

  const pid = (await (await fetch(base + 'api/projects')).json())[0].id;
  await page.goto(`${base}#${pid}--WI-0002`);
  await page.waitForSelector(`${W} .item-page h2:has-text("Draw the graph")`);

  await step('status moves through the workflow', async () => {
    await move('groomed'); await pillIs('groomed');
    if (await page.$(`${W} .item-page .left`)) throw new Error('findings show on an item that has none');
    await page.click(pill);  // the menu says what the move will leave, and still offers it
    await page.waitForSelector('.menu button[data-label="ready — needs a roadmap slot"]:not(:disabled)');
    await page.keyboard.press('Escape');
    await move('ready'); await pillIs('ready');
  });
  await step('what a move left shows on the item, with its next step', async () => {
    await page.waitForSelector(`${W} .item-page .left:has-text("This change left something to finish"):has-text("appears on no roadmap") button:has-text("Schedule…")`);
    await move('planning'); await pillIs('planning');
    // The same finding, only reworded by the move: still shown, not called new.
    await page.waitForSelector(`${W} .item-page .left:has-text("is planning but appears on no roadmap")`);
    if (await page.$(`${W} .item-page .left:has-text("This change left")`)) throw new Error('an old finding is called new');
  });
  await step('a gate refuses with its remedy', async () => {
    await page.click(pill);
    const label = await page.getAttribute('.menu button[data-label^="planned"]', 'data-label');
    if (!/needs plan\.md/.test(label)) throw new Error(`the menu does not name the gate: "${label}"`);
    await page.click('.menu button[data-label^="planned"]');
    await page.waitForSelector('.window.dialog:has-text("plan.md")');
    await page.click('.window.dialog button:has-text("OK")');
    await pillIs('planning');  // nothing changed
  });
  await step('unsent changes show in the tray and the title', async () => {
    await page.waitForSelector('#tray-unsent:not([hidden])');
    const title = await page.getAttribute('#tray-unsent', 'title');
    if (!/^3 unsent changes/.test(title)) throw new Error(`tray says "${title}"`);
    if (!(await page.title()).startsWith('* ')) throw new Error(`page title is "${await page.title()}"`);
  });
  await step('a tag is added and removed', async () => {
    await page.click(`${W} .item-page .chip.add`);
    await page.fill(`${W} .item-page .tag-field`, 'api');
    await page.keyboard.press('Enter');
    await page.waitForSelector(`${W} .item-page .tagged:has-text("#api")`);
    await page.click(`${W} .item-page .untag[aria-label="Remove tag api"]`);
    await page.waitForSelector(`${W} .item-page .tagged:has-text("#api")`, { state: 'detached' });
  });
  await step('a field is edited inline', async () => {
    await page.click(`${W} .item-page button[aria-label="Edit Opened"]`);
    await page.fill(`${W} .item-page dd.editable input[type=date]`, '2026-01-02');
    await page.keyboard.press('Enter');
    await page.waitForSelector(`${W} .item-page dd.editable:has-text("2026-01-02")`);
  });
  await step('the tray lists the edits and sends them', async () => {
    await page.click('#tray-unsent');
    const m = await page.$eval('.menu', (el) => { const r = el.getBoundingClientRect(); return { left: r.left, right: r.right, bottom: r.bottom, screen: innerWidth, bar: document.getElementById('taskbar').getBoundingClientRect().top }; });
    if (m.left < 0 || m.right > m.screen || m.bottom > m.bar + 8) throw new Error(`the tray menu is cut off: ${JSON.stringify(m)}`);
    await page.waitForSelector('.menu button[data-label="WI-0002: status idea → groomed"]');
    await page.click('.menu button[data-label="Send changes"]');
    // The error that goes with them is named first; it does not stop them.
    const box = '.window.dialog:has-text("Send changes"):has-text("errors"):has-text("WI-0002 is planning but appears on no roadmap")';
    await page.waitForSelector(box);
    const [height, room] = await page.$eval(`${box} .left-list`, (ul) => { for (let i = 0; i < 60; i++) ul.append(ul.firstChild.cloneNode(true)); return [ul.closest('.window').offsetHeight, innerHeight]; });
    if (height > room) throw new Error('a long list pushes Send off the screen');
    if (!/^WI-0002/.test(await page.textContent(`${box} .left-list li`))) throw new Error('the changed item is not first');
    await page.click(`${box} button:has-text("Not now")`);
    if (!(await page.isVisible('#tray-unsent'))) throw new Error('Not now sent the changes');
    await page.click('#tray-unsent');
    await page.click('.menu button[data-label="Send changes"]');
    await page.click(`${box} button:text-is("Send")`);
    await page.waitForSelector('#tray-unsent', { state: 'hidden' });
    if ((await page.title()).startsWith('* ')) throw new Error('the title still says unsent');
    await page.waitForSelector(`${W} .statusbar:has-text("Sent")`);
  });
  await step('Schedule… finishes it', async () => {
    await page.click(`${W} .item-page .left button:has-text("Schedule…")`);
    await page.selectOption('.window.dialog .schedule select >> nth=0', 'now');
    await page.selectOption('.window.dialog .schedule select >> nth=1', 'top');
    await page.click('.window.dialog button:text-is("Schedule")');
    await page.waitForSelector('.schedule', { state: 'detached' });
    await page.waitForSelector(`${W} .item-page .left`, { state: 'detached' });
    await page.waitForSelector(`${W} .item-page .meta .chip:has-text("Now #1")`);
  });
  await step('a change made behind the page is never overwritten', async () => {
    await behind('behind');
    await move('dropped');
    await page.waitForSelector('.window.dialog:has-text("This item changed on disk. Reload?")');
    await page.click('.window.dialog button:has-text("Yes")');
    await page.waitForSelector(`${W} .item-page .tagged:has-text("#behind")`);
    await pillIs('planning');
  });
  await step('Other… forces a move, with a reason', async () => {
    await move('Other…');
    await page.selectOption('.window.dialog select', 'idea');
    if (!(await page.isDisabled('.window.dialog button:has-text("Move")'))) throw new Error('Move is enabled without a reason');
    // Refused, or changed elsewhere: it stays open, with what was typed.
    const box = '.window.dialog', kept = async (status) => {
      const now = [await page.inputValue(`${box} select`), await page.inputValue(`${box} textarea`)];
      if (now[0] !== status || now[1] !== 'replanned from scratch') throw new Error(`the dialog lost what was typed: ${now}`);
    };
    await page.fill(`${box} textarea`, 'replanned from scratch');
    await page.selectOption(`${box} select`, 'planned');
    await page.click(`${box} button:has-text("Move")`);
    await page.waitForSelector(`${box} .editor-msg:has-text("plan.md"):has-text("Fix:")`);
    await kept('planned');
    await page.selectOption(`${box} select`, 'idea');
    await behind('elsewhere');
    await page.click(`${box} button:has-text("Move")`);
    await page.waitForSelector(`${box} .editor-msg:has-text("was changed elsewhere"):has-text("press Move again")`);
    await kept('idea');
    await page.click(`${box} button:has-text("Move")`);
    await page.waitForSelector(box, { state: 'detached' });
    await pillIs('idea');
  });
  await step('Alt+I captures an idea; an empty one is refused inside the editor', async () => {
    await page.evaluate(() => document.activeElement?.blur());  // not in a text field
    await page.keyboard.press('Alt+KeyI');
    const editor = '.window.active:has(.editor-text)';
    await page.waitForSelector(`${editor} .editor-text`);
    await page.click(`${editor} button:has-text("Save")`);
    await page.waitForSelector(`${editor} .editor-msg:has-text("nothing to capture")`);  // szsdlc's own refusal, in the window
    await page.fill(`${editor} .editor-text`, 'Captured in the smoke test\nWith a second line.');
    await page.keyboard.press('Control+Enter');
    await page.waitForSelector('.editor-text', { state: 'detached' });
    await page.waitForSelector('.statusbar:has-text("captured")');
    await page.click('#tray-unsent');  // it is one of the unsent changes
    await page.waitForSelector('.menu button[data-label$="captured: Captured in the smoke test"]');
    await page.keyboard.press('Escape');
  });
  await step('a draft survives a reload, and closing asks before discarding it', async () => {
    await page.click('#start');
    await page.click('.menu button[data-label^="Capture idea"]');
    await page.fill('.window.active .editor-text', 'half a thought');
    await page.reload();  // the unsent capture's beforeunload prompt is accepted below
    await page.waitForSelector('.window.active .toolbar');
    await page.evaluate(() => document.activeElement?.blur());  // not in a text field
    await page.keyboard.press('Alt+KeyI');
    await page.waitForSelector('.window.active .editor-text');
    if ((await page.inputValue('.window.active .editor-text')) !== 'half a thought') throw new Error('the draft was not offered back');
    await page.waitForSelector('.window.active .statusbar:has-text("Draft restored")');
    await page.click('.window.active:has(.editor-text) button:has-text("Cancel")');
    await page.waitForSelector('.window.dialog:has-text("Discard this text?")');
    await page.click('.window.dialog button:has-text("Discard")');
    await page.waitForSelector('.editor-text', { state: 'detached' });
    await page.evaluate(() => document.activeElement?.blur());  // not in a text field
    await page.keyboard.press('Alt+KeyI');
    if ((await page.inputValue('.window.active .editor-text')) !== '') throw new Error('a discarded draft came back');
    await page.click('.window.active:has(.editor-text) button:has-text("Cancel")');  // nothing typed: closes at once
    await page.waitForSelector('.editor-text', { state: 'detached' });
  });
  await step('New… on the Inbox toolbar captures into it, and Send changes sends it', async () => {
    await page.evaluate((p) => { location.hash = `#${p}--inbox`; }, pid);
    await page.click(`${W} .viewbar .tbtn.new`);
    await page.fill('.window.active .editor-text', 'From the Inbox toolbar');
    await page.click('.window.active:has(.editor-text) button:has-text("Save")');
    await page.waitForSelector('.editor-text', { state: 'detached' });
    await page.waitForSelector(`${W} .lv td:has-text("From the Inbox toolbar")`);
    await page.click('#tray-unsent');
    await page.click('.menu button[data-label="Send changes"]');
    await page.click('.window.dialog:has-text("1 error,") button:text-is("Send")');  // the project's own broken link
    await page.waitForSelector('#tray-unsent', { state: 'hidden' });
  });
  await step('Refine… turns an idea into work with a parent', async () => {
    const idea = (await (await fetch(`${base}api/p/${pid}/entities`)).json()).find((r) => r.title === 'From the Inbox toolbar');
    await page.evaluate(([p, id]) => { location.hash = `#${p}--${id}`; }, [pid, idea.id]);
    if (await page.$(`${W} .item-page button:has-text("✦")`)) throw new Error('✦ is offered by a viewer with no agent');
    await page.click(`${W} .item-page .head-actions button:has-text("Refine…")`);
    const dlg = '.window.active:has(.refine)';
    await page.waitForSelector(`${dlg} .refine-parent:not([hidden])`);
    await page.fill(`${dlg} .refine-parent input`, 'EPIC-0001');
    await page.selectOption(`${dlg} .refine-parent select`, 'EPIC-0001');
    await page.click(`${dlg} button:has-text("OK")`);
    await page.waitForSelector('.refine', { state: 'detached' });
    await page.waitForSelector(`${W} .item-page .item-parent:has-text("EPIC-0001")`);  // the new entity, under its parent
    await page.click('#tray-unsent');
    await page.waitForSelector(`.menu button[data-label="${idea.id}: refined into"], .menu button[data-label^="${idea.id}: refined into"]`);
    await page.keyboard.press('Escape');
  });
  await step('a refused parent link says how to fix it, in words', async () => {
    // The picker offers only what the relation allows, so choose what became wrong after it was drawn.
    await page.evaluate(() => document.activeElement?.blur());
    await page.keyboard.press('Alt+KeyI');
    await page.fill('.editor-text', 'Its parent goes away');
    await page.click('.window.active:has(.editor-text) button:has-text("Save")');
    await page.waitForSelector('.editor-text', { state: 'detached' });
    const idea = (await (await fetch(`${base}api/p/${pid}/entities`)).json()).find((r) => r.title === 'Its parent goes away');
    await page.evaluate(([p, id]) => { location.hash = `#${p}--${id}`; }, [pid, idea.id]);
    await page.click(`${W} .item-page .head-actions button:has-text("Refine…")`);
    const dlg = '.window.active:has(.refine)';
    await page.waitForSelector(`${dlg} .refine-parent:not([hidden])`);
    await page.$eval(`${dlg} .refine-parent select`, (s) => { s.append(new Option('REQ-0001', 'REQ-0001')); s.value = 'REQ-0001'; });
    await page.click(`${dlg} button:has-text("OK")`);
    const box = '.window.dialog:has-text("refused the link")';
    await page.waitForSelector(box);
    const said = await page.textContent(`${box} .wbody`);
    if (!/Fix: szsdlc /.test(said) || said.includes('[object')) throw new Error(`the box says "${said}"`);
    await page.click(`${box} button:has-text("OK")`);
  });
  await step('Drop… is not offered where the workflow has no move to the abandoned status', async () => {
    const refined = (await (await fetch(`${base}api/p/${pid}/entities`)).json()).find((r) => r.title === 'From the Inbox toolbar');
    await page.evaluate(([p, id]) => { location.hash = `#${p}--${id}`; }, [pid, refined.id]);
    await page.waitForSelector(`${W} .item-page .head-actions button:has-text("New window")`);
    if (await page.$(`${W} .item-page .head-actions button:has-text("Drop…")`)) throw new Error(`Drop… is offered on ${refined.id}, which is ${refined.status}`);
  });
  await step('Drop… abandons an idea with a reason; an empty reason cannot be sent', async () => {
    const idea = (await (await fetch(`${base}api/p/${pid}/entities`)).json()).find((r) => r.title === 'Captured in the smoke test');
    await page.evaluate(([p, id]) => { location.hash = `#${p}--${id}`; }, [pid, idea.id]);
    await page.click(`${W} .item-page .head-actions button:has-text("Drop…")`);
    const dlg = `.window.active:has(.drop-what)`;
    await page.waitForSelector(`${dlg} button:has-text("Drop"):disabled`);  // no reason yet
    await page.fill(`${dlg} .editor-text`, 'covered by the Inbox toolbar idea');
    await page.click(`${dlg} button:has-text("Drop"):not(:disabled)`);
    await page.waitForSelector('.drop-what', { state: 'detached' });
    await page.waitForSelector(`${W} .item-page:has-text("covered by the Inbox toolbar idea")`);  // the reason shows
    if (await page.$(`${W} .item-page .head-actions button:has-text("Drop…")`)) throw new Error('Drop… is still offered on a dropped item');
    await page.click('#tray-unsent');
    await page.waitForSelector(`.menu button[data-label^="${idea.id}: dropped: covered by"]`);
    await page.keyboard.press('Escape');
  });
  await step('findings open from the File menu', async () => {
    await page.click(`${W} .menubar button:has-text("File")`);
    await page.click('.menu button:has-text("Findings…")');
    await page.waitForSelector('.window.active:has-text("Findings") .lv table');
  });
  await browser.close();
  if (errors.length) { console.error(errors.join('\n')); process.exit(1); }
  console.log('edit smoke ok');
})().catch((e) => { console.error(e.message); process.exit(1); });
