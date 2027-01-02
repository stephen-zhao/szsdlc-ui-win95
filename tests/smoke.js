// End-to-end smoke test, driven by tests/test_frontend.py when node playwright is present.
// Walks the main surfaces against a live server and fails on any page or console error.
const { chromium } = require('playwright');

(async () => {
  const base = process.argv[2];
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1366, height: 860 } });
  await page.context().grantPermissions(['clipboard-read', 'clipboard-write']).catch(() => {});
  const errors = [];
  page.on('pageerror', (e) => errors.push(e.message));
  page.on('console', (m) => m.type() === 'error' && errors.push(m.text()));
  await page.addInitScript(() => { try { localStorage.setItem('szv:welcome', '0'); } catch { /* ignore */ } });
  const W = '.window.active';
  const step = async (name, fn) => { try { await fn(); } catch (e) { throw new Error(`${name}: ${e.message}`); } };

  await step('open item by link', async () => {
    await page.goto(base + '#proj--WI-0001');
    await page.waitForSelector(`${W} .item-page h2:has-text("Render the tree")`);
  });
  await step('checklist tab', async () => {
    await page.click(`${W} .item-page .tab:has-text("Plan")`);
    const done = await page.textContent(`${W} .cl-summary b.big`);
    if (!/2 of 3 done/.test(done)) throw new Error(`checklist says "${done}"`);
    await page.waitForSelector(`${W} .cl-summary label:has-text("Hide closed")`);
  });
  await step('relations graph', async () => {
    await page.click(`${W} .item-page .tab:has-text("Relations")`);
    await page.waitForSelector(`${W} .graph svg .gnode.center`);
  });
  await step('out-of-tree document', async () => {
    await page.click(`${W} .item-page .tab:has-text("Documents")`);
    await page.dblclick(`${W} .item-page .lv tr:has-text("docs/guide.md")`);
    await page.waitForSelector('.window:has-text("guide.md - Document Viewer") .md h1:has-text("Guide")');
    const badge = (await page.textContent('.window:has-text("guide.md - Document Viewer") .addr .badge')).trim();
    if (badge !== 'Assets') throw new Error(`a document from the asset root is badged "${badge}"`);
    await page.click('.window:has-text("guide.md - Document Viewer") .tb-btn.close');
  });
  await step('parent keeps the path', async () => {
    await page.click(`${W} .crumb-fill`);
    await page.fill(`${W} .crumb-edit`, 'proj/Epics/EPIC-0001');
    await page.keyboard.press('Enter');
    await page.waitForSelector(`${W} .item-page .tab:has-text("Children")`);
    await page.dblclick(`${W} .item-page .lv tr:has-text("WI-0002")`);
    await page.waitForSelector(`${W} .item-page h2:has-text("Draw the graph")`);
    const crumbs = await page.$$eval(`${W} .crumb`, (cs) => cs.map((c) => c.textContent));
    if (crumbs.join('/') !== 'proj/Epics/EPIC-0001/WI-0002') throw new Error(`crumbs: ${crumbs.join('/')}`);
  });
  await step('an item page names its parent once, in the project\'s word for it (WI-0096)', async () => {
    const head = (p) => p.$$eval(`${W} .item-page .item-id > *`, (els) => els.map((e) => [...e.childNodes].map((n) => n.textContent).join(' ')).join(' | '));
    const same = (got, want) => { if (got !== want) throw new Error(`the header says "${got}", not "${want}"`); };
    same(await head(page), 'WI-0002 | Parent EPIC-0001 Ship the viewer');
    const other = await page.context().browser().newPage();
    await other.route(/\/api\//, async (route) => {
      const res = await route.fetch();
      await route.fulfill({ response: res, body: (await res.text()).replace(/("parent_relation":\s*)"parent"/, '$1"part_of"') });
    });
    await other.goto(`${new URL(page.url()).origin}/#proj--WI-0002`);
    await other.waitForSelector(`${W} .item-page .item-parent`);
    same(await head(other), 'WI-0002 | Part of EPIC-0001 Ship the viewer');
    await other.close();
    await page.click(`${W} .item-page .item-parent button`);
    await page.waitForSelector(`${W} .item-page h2:has-text("Ship the viewer")`);
    same(await head(page), 'EPIC-0001');
  });
  await step('board and hide closed', async () => {
    await page.click(`${W} .crumb:has-text("proj")`);
    await page.locator(`${W} .tree .node:visible`, { hasText: 'Work items' }).first().click();
    await page.waitForSelector(`${W} .board .bcol`);
    const label = (await page.textContent(`${W} .check-tb`)).trim();
    if (label !== 'Hide closed') throw new Error(`toolbar toggle says "${label}"`);
    await page.click(`${W} .check-tb`);
    await page.waitForSelector(`${W} .board .card`);
  });
  await step('an Explorer window is named for the place it shows, everywhere alike (WI-0113)', async () => {
    const names = () => page.evaluate(() => {
      const el = document.querySelector('.window.active'), b = document.querySelector('#tasks > button.on');
      return [el.querySelector('.titlebar .t').textContent, el.getAttribute('aria-label'), b.textContent, b.title];
    });
    const go = async (address, name) => {
      await page.click(`${W} .crumb-fill`);
      await page.fill(`${W} .crumb-edit`, address);
      await page.keyboard.press('Enter');
      await page.waitForFunction((n) => document.querySelector('.window.active .titlebar .t').textContent === n, name, { timeout: 5000 })
        .catch(() => {});
      const found = await names();
      if (!found.every((n) => n === name)) throw new Error(`at ${address}: ${JSON.stringify(found)}, not "${name}"`);
    };
    await go('proj/Epics/EPIC-0001/WI-0002', 'WI-0002');
    await go('proj/Inbox', 'Inbox');
    await go('proj', 'proj');
    await go('proj/Work items', 'Work items');
  });
  await step('counts read as words, and a search that finds nothing says so', async () => {
    const search = page.locator(`${W} input[type="search"]`), says = (sel, text) => page.waitForSelector(`${W} ${sel}:text-is("${text}")`);
    const go = (name) => page.locator(`${W} .tree .node:visible`, { hasText: name }).first().click();
    await search.fill('WI-0002');
    await says('.viewbar .muted', '1 item');
    await page.waitForSelector(`${W} .statusbar :text-matches("^1 item( \\\\(|$)")`);
    await search.fill(' zzz ');  // Hide closed is on, and nothing closed matches either
    for (const view of ['Details', 'Board', 'Graph']) {
      await page.click(`${W} .viewbar .tbtn:has-text("${view}")`);
      await says('.no-match p', "No items match 'zzz'.");
    }
    await says('.viewbar .muted', '0 items');
    await page.waitForSelector(`${W} .statusbar :text-is("0 items")`);  // not "(1 closed hidden)": it is the search
    await page.click(`${W} .viewbar .tbtn:has-text("Board")`);
    await page.click(`${W} .no-match button:text-is("Clear")`);
    await page.waitForSelector(`${W} .board .card`);
    if (await search.inputValue() !== '') throw new Error('Clear left the search');
    if (!await search.evaluate((e) => e === document.activeElement)) throw new Error('Clear lost the keyboard focus');
    await go('Tags');
    await search.fill('zzz');
    await says('.lv .no-match p', "No tags match 'zzz'.");
    await page.click(`${W} .no-match button`);
  });
  await step('the type is named with the right article', async () => {
    for (const [id, want] of [['IDEA-0001', 'What an idea can do'], ['REQ-0001', 'What a requirement can do']]) {
      await page.goto(`${base}#proj--${id}`);
      await page.waitForSelector(`${W} .item-page .traits summary:text-is("${want}")`, { state: 'attached' });
    }
  });
  await step('roadmap', async () => {
    await page.locator(`${W} .tree .node:visible`, { hasText: 'Roadmap' }).first().click();
    await page.waitForSelector(`${W} .board .bcol header b:has-text("Now")`);
  });
  await step('refresh redraws in place', async () => {
    await page.click(`${W} .menubar button:has-text("View")`);
    await page.click('.menu button:has-text("Refresh")');
    await page.waitForSelector(`${W} .statusbar:has-text("Refreshed: nothing new")`);
    await page.waitForSelector(`${W} .board .bcol header b:has-text("Now")`);  // still where it was
    await page.keyboard.press('F5');  // the shortcut refreshes too, without reloading the page
    await page.waitForSelector(`${W} .statusbar:has-text("Refreshed: nothing new")`);
  });
  await step('refresh button on the toolbar', async () => {
    await page.click(`${W} .toolbar button[aria-label="Refresh (F5)"]`);
    await page.waitForSelector(`${W} .statusbar:has-text("Refreshed: nothing new")`);
    await page.waitForSelector(`${W} .toolbar button[aria-label="Refresh (F5)"]:not([disabled])`);  // enabled again
  });
  await step('the Refresh button says when the project was last refreshed (WI-0120)', async () => {
    const REFRESH = `${W} .toolbar button[aria-label="Refresh (F5)"]`;
    const title = () => page.getAttribute(REFRESH, 'title');
    if (!/^Refresh \(F5\)\. Last refreshed \d{1,2}:\d\d/.test(await title())) throw new Error(`it says "${await title()}"`);
    const ago = async (days) => {
      const at = new Date(); at.setDate(at.getDate() - days); at.setHours(12, 4, 0, 0);
      await page.route('**/refresh', async (route) => {
        const response = await route.fetch(), body = await response.json();
        body.project.last_refreshed = at.toISOString();
        await route.fulfill({ response, json: body });
      });
      const said = page.waitForResponse('**/refresh');
      await page.click(REFRESH);
      await said;
      await page.waitForSelector(`${REFRESH}:not([disabled])`);
      await page.unroute('**/refresh');
      return title();
    };
    const today = await ago(0), before = await ago(1);
    if (!/refreshed 12:04/.test(today)) throw new Error(`today: "${today}"`);
    if (!/12:04/.test(before) || /refreshed 12:04/.test(before)) throw new Error(`yesterday, without its day: "${before}"`);
  });
  await step('the interval is set from the ▾ beside Refresh, the same in every Explorer', async () => {
    const IV = `${W} .toolbar .tbtn.interval`;
    if ((await page.textContent(IV)).trim() !== '1m▾') throw new Error(`default label is "${(await page.textContent(IV)).trim()}"`);
    await page.click(IV);
    if (!(await page.isVisible('.menu button:has-text("● Every minute")'))) throw new Error('the current interval is not marked');
    await page.click('.menu button:has-text("Every 30 seconds")');
    if ((await page.textContent(IV)).trim() !== '30s▾') throw new Error('label did not follow the choice');
    // A second Explorer agrees.
    await page.click(`${W} .menubar button:has-text("File")`);
    await page.click('.menu button:has-text("New window")');
    await page.waitForFunction(() => document.querySelectorAll('.toolbar .tbtn.interval').length >= 2);
    const labels = await page.$$eval('.toolbar .tbtn.interval', (bs) => bs.map((b) => b.textContent.trim()));
    if (!labels.every((l) => l === '30s▾')) throw new Error(`Explorers disagree: ${labels}`);
    // Keyboard: Enter opens it, and Off turns it off.
    await page.focus(IV);
    await page.keyboard.press('Enter');
    await page.click('.menu button:has-text("Off")');
    if (await page.evaluate(() => localStorage.getItem('szv:autoRefresh')) !== '0') throw new Error('Off did not store 0');
    const off = await page.$$eval('.toolbar .tbtn.interval', (bs) => bs.map((b) => b.textContent.trim()));
    if (!off.every((l) => l === '▾')) throw new Error(`Off still shows a label: ${off}`);
    // Display settings no longer has an interval.
    await page.click('#start');
    await page.click('.menu button:has-text("Display settings")');
    if (await page.isVisible('.window.active legend:has-text("Update automatically")')) throw new Error('Display settings still sets the interval');
    await page.click('.window.active button:has-text("OK")');
  });
  await step('Refresh and its ▾ are one control, and the address bar follows the buttons', async () => {
    const measure = () => page.$eval(W, (win) => {
      const box = (el) => el.getBoundingClientRect();
      const refreshBtn = win.querySelector('.toolbar button[aria-label="Refresh (F5)"]');
      const groupEl = refreshBtn.parentElement;
      const group = box(groupEl);
      const [refresh, interval] = [refreshBtn, groupEl.querySelector('.interval')].map(box);
      const sep = box(groupEl.nextElementSibling);
      const crumbs = box(win.querySelector('.toolbar .crumbbar'));
      return { group: group.width, buttons: refresh.width + interval.width, gap: interval.left - refresh.right,
        after: crumbs.left - sep.right };
    });
    for (const label of ['normal', 'maximized']) {
      const m = await measure();
      if (Math.abs(m.group - m.buttons) > 1) throw new Error(`${label}: the group is ${m.group}px for ${m.buttons}px of buttons`);
      if (Math.abs(m.gap) > 0.5) throw new Error(`${label}: ${m.gap}px between Refresh and its ▾`);
      if (m.after > 8) throw new Error(`${label}: the address bar starts ${m.after}px after the buttons`);
      if (label === 'normal') await page.dblclick(`${W} .titlebar .t`);  // maximize: a wider toolbar
    }
    await page.dblclick(`${W} .titlebar .t`);
  });
  await step('an old doc:code: link still opens the document (WI-0069)', async () => {
    await page.evaluate(() => { location.hash = '#proj--doc:code:docs/guide.md'; });
    await page.waitForSelector('.window:has-text("guide.md - Document Viewer") .md h1:has-text("Guide")');
    await page.click('.window:has-text("guide.md - Document Viewer") .tb-btn.close');
  });
  await step('context menu: View as ▸ from a tree folder', async () => {
    await page.locator(`${W} .tree .node:visible`, { hasText: 'Work items' }).first().click({ button: 'right' });
    await page.waitForSelector('.menu button.default:has-text("Open")');
    await page.hover('.menu button:has-text("View as")');
    await page.click('.menu.submenu button:has-text("Details")');
    await page.waitForSelector(`${W} .lv tr[data-ref="WI-0001"]`);
  });
  await step('context menu: item row → Properties', async () => {
    await page.click(`${W} .lv tr[data-ref="WI-0001"]`, { button: 'right' });
    await page.click('.menu button:has-text("Properties")');
    await page.waitForSelector('.window.dialog:has-text("WI-0001 Properties") dd:has-text("Render the tree")');
    await page.keyboard.press('Escape');
    if (await page.isVisible('.window.dialog')) throw new Error('Escape did not close Properties');
  });
  await step('context menu: tree folder → Open in new window', async () => {
    const before = await page.$$eval('.window', (ws) => ws.length);
    await page.locator(`${W} .tree .node:visible`, { hasText: 'Roadmap' }).first().click({ button: 'right' });
    await page.click('.menu button:has-text("Open in new window")');
    await page.waitForFunction((n) => document.querySelectorAll('.window').length === n + 1, before);
    await page.waitForSelector(`${W} .board .bcol header b:has-text("Now")`);
  });
  await step('context menu: graph node → Copy ID', async () => {
    await page.evaluate(() => { location.hash = '#proj--WI-0001'; });
    await page.waitForSelector(`${W} .item-page h2:has-text("Render the tree")`);
    await page.click(`${W} .item-page .tab:has-text("Relations")`);
    await page.click(`${W} .graph .gnode.center`, { button: 'right' });
    await page.click('.menu button:has-text("Copy ID")');
    await page.waitForSelector(`${W} .statusbar:has-text("Copied: WI-0001")`);
  });
  await step('context menu: Shift+F10 opens it, Escape returns focus', async () => {
    await page.locator(`${W} .tree .node:visible`, { hasText: 'Work items' }).first().focus();
    await page.keyboard.press('Shift+F10');
    await page.waitForSelector('.menu button.default:has-text("Open")');
    if (!(await page.evaluate(() => !!document.activeElement.closest('.menu')))) throw new Error('the menu did not take focus');
    await page.keyboard.press('ArrowDown');
    if ((await page.evaluate(() => document.activeElement.dataset.label)) !== 'Open in new window') throw new Error('ArrowDown did not move');
    await page.keyboard.press('Escape');
    if (await page.isVisible('.menu')) throw new Error('Escape did not close the menu');
    if (!(await page.evaluate(() => document.activeElement.classList.contains('node')))) throw new Error('focus did not return');
  });
  await step('context menu: a text field keeps the browser menu', async () => {
    const prevented = (sel) => page.$eval(sel, (el) => { const e = new MouseEvent('contextmenu', { bubbles: true, cancelable: true }); el.dispatchEvent(e); return e.defaultPrevented; });
    if (await prevented(`${W} input[type=search]`)) throw new Error('the search box lost the browser menu');
    if (await page.isVisible('.menu')) throw new Error('a menu opened over a text field');
    if (!(await prevented(`${W} .tree .node`))) throw new Error('a tree node showed the browser menu');
    await page.keyboard.press('Escape');
  });
  await step('context menu: title bar → Minimize', async () => {
    await page.$eval(W, (el) => { el.dataset.probe = '1'; });
    await page.click(`${W} .titlebar .t`, { button: 'right' });
    await page.click('.menu button:has-text("Minimize")');
    await page.waitForSelector('.window[data-probe="1"].minimized', { state: 'attached' });
  });
  await step('windows come back on screen when the browser shrinks, and return when it grows', async () => {
    const rects = () => page.$$eval('.window:not(.minimized)', (ws) => ws.map((w) => { const r = w.getBoundingClientRect(); return [r.left, r.top, r.right, r.bottom].map(Math.round).join(); }));
    const fits = async (width, height) => {
      const off = (await rects()).filter((r) => { const [l, t, rt, b] = r.split(',').map(Number); return l < 0 || t < 0 || rt > width || b > height - 30; });
      if (off.length) throw new Error(`off a ${width}x${height} screen: ${off.join(' | ')}`);
    };
    for (let i = 0; i < 3; i++) { await page.click(`${W} .menubar button:has-text("File")`); await page.click('.menu button:has-text("New window")'); }
    const before = await rects();
    await page.click(`${W} .tb-btn.min`);  // laid out while hidden, too
    await page.setViewportSize({ width: 900, height: 600 });
    await page.click('#tasks button >> nth=-1');
    await fits(900, 600);
    await page.setViewportSize({ width: 1366, height: 860 });
    await page.waitForFunction((n) => document.querySelector('.window.active').getBoundingClientRect().right > n, 900);
    const after = await rects();
    if (after.join(' ') !== before.join(' ')) throw new Error(`moved from ${before.join(' ')} to ${after.join(' ')}`);
  });
  await step('a window left partly off the screen by a drag is pulled in by a resize', async () => {
    const bar = await page.locator(`${W} .titlebar .t`).boundingBox();
    await page.mouse.move(bar.x + 20, bar.y + 5); await page.mouse.down();
    await page.mouse.move(bar.x + 620, bar.y + 105, { steps: 4 }); await page.mouse.up();
    const right = () => page.$eval(W, (el) => Math.round(el.getBoundingClientRect().right));
    if ((await right()) <= 1366) throw new Error('the drag did not leave it partly off the screen');
    await page.setViewportSize({ width: 1300, height: 860 });
    await page.waitForFunction(() => document.querySelector('.window.active').getBoundingClientRect().right <= 1300);
  });
  await step('new windows never pile up, and stay on the screen (WI-0131)', async () => {
    const fresh = await page.context().browser().newPage({ viewport: { width: 1366, height: 860 } });
    await fresh.addInitScript(() => localStorage.setItem('szv:welcome', '0'));
    await fresh.goto(new URL(page.url()).origin);
    await fresh.waitForSelector(`${W} .menubar`);
    const places = () => fresh.$$eval('.window', (ws) => ws.map((w) => { const r = w.getBoundingClientRect(); return [r.left, r.top, r.right, r.bottom].map(Math.round); }));
    const open = async () => { const n = (await places()).length; await fresh.click(`${W} .menubar button:has-text("File")`); await fresh.click('.menu button:has-text("New window")'); await fresh.waitForFunction((m) => document.querySelectorAll('.window').length > m, n); };
    for (let i = 1; i < 7; i++) await open();
    const seven = await places();
    if (seven.length !== 7 || new Set(seven.map((r) => r.slice(0, 2).join())).size !== 7) throw new Error(`not seven places: ${seven.join(' | ')}`);
    const off = seven.filter(([l, t, r, b]) => l < 0 || t < 0 || r > 1366 || b > 830);
    if (off.length) throw new Error(`off the screen: ${off.join(' | ')}`);
    await fresh.click(`${W} .tb-btn.close`);
    await open();
    if ((await places()).at(-1).join() !== seven[6].join()) throw new Error('the place of a closed window was not used again');
    for (let i = 0; i < 12; i++) await open();  // more than there are places
    const many = (await places()).map((r) => r.slice(0, 2).join()), most = Math.max(...many.map((p) => many.filter((q) => q === p).length));
    if (most > Math.ceil(many.length / new Set(many).size)) throw new Error(`piled up: ${many.join(' | ')}`);
    await fresh.setViewportSize({ width: 1280, height: 720 });
    await fresh.reload();
    await fresh.waitForSelector(`${W} .menubar`);
    for (let i = (await places()).length; i < 4; i++) await open();
    const small = await places();
    if (new Set(small.map((r) => r.slice(0, 2).join())).size !== 4 || small.some(([l, t, r, b]) => l < 0 || t < 0 || r > 1280 || b > 690)) throw new Error(`four windows at 1280x720: ${small.join(' | ')}`);
    await fresh.close();
  });
  await step('the Start menu stays on a short screen, and scrolls', async () => {
    await page.setViewportSize({ width: 900, height: 220 });
    await page.click('#start');
    const m = await page.$eval('.menu', (el) => { const r = el.getBoundingClientRect(); return { top: r.top, bottom: r.bottom, scrolls: el.scrollHeight > el.clientHeight }; });
    if (m.top < 0 || m.bottom > 220 || !m.scrolls) throw new Error(JSON.stringify(m));
    await page.keyboard.press('Escape');
  });
  await browser.close();
  if (errors.length) { console.error(errors.join('\n')); process.exit(1); }
  console.log('smoke ok');
})().catch((e) => { console.error(e.message); process.exit(1); });
