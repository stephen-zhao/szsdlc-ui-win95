// A link whose target is not there says so, on first load and when the address changes (WI-0125).
// Driven by tests/test_frontend.py. Every case runs, each on a page of its own, and the
// failures are listed together. A page error fails its case.
//
//   node smoke_links.js <viewer url>      with the projects `proj` and `phased`
const { chromium } = require('playwright');
const [, , base] = process.argv;

// The link, the title and the words its message has to have.
const MISSING = [
  ['proj--WI-9999', 'Item not found', ['WI-9999', 'proj']],
  ['proj--no such thing', 'Item not found', ['no such thing', 'proj']],
  ['WI-9999', 'Item not found', ['WI-9999', 'proj']],
  ['proj--type:NOPE', 'Folder not found', ['NOPE', 'proj']],
  ['proj--tag:nope', 'Tag not found', ['nope', 'proj']],
  ['proj--doc:sdlc:nope.md', 'Document not found', ['nope.md']],
  ['phased--WI-9999', 'Item not found', ['WI-9999', 'phased']],
  ['gone--WI-0001', 'Project not open', ['gone', 'WI-0001']],
  ['gone', 'Project not open', ['gone']],
  ['100%', 'Item not found', ['100%']],
];
// What opens, and the title of its window.
const THERE = [['proj--WI-0001', /WI-0001/], ['wi-1', /WI-0001/], ['proj--tag:ui', /ui/], ['roadmap', /roadmap/i], ['proj--roadmap', /roadmap/i], ['phased--WI-0001', /WI-0001/]];

(async () => {
  const browser = await chromium.launch();
  const failed = [];
  async function run(name, hash, fn) {
    const context = await browser.newContext({ viewport: { width: 1366, height: 860 } });
    const page = await context.newPage();
    page.setDefaultTimeout(8000);
    const errors = [];
    page.on('pageerror', (e) => errors.push(e.message));
    await page.addInitScript(() => { try { localStorage.setItem('szv:project', '"proj"'); } catch { /* ignore */ } });
    try {
      await page.goto(base + '#' + hash);
      await page.locator('.window.active').waitFor();
      await fn(page);
      if (errors.length) throw new Error(errors.join(' | '));
    } catch (e) { failed.push(`${name}: ${e.message.split('\n')[0]}`); }
    await context.close();
  }
  const go = (page, hash) => page.evaluate((to) => { location.hash = '#' + to; }, hash);
  const address = (page) => page.evaluate(() => decodeURI(location.hash));
  const ok = (is, what) => { if (!is) throw new Error(what); };
  const title = (page) => page.locator('.window.active .titlebar').innerText();

  async function saysSo(page, [, heading, words]) {
    const box = page.locator('.window.dialog', { hasText: heading });
    await box.waitFor();
    const text = await box.innerText();
    for (const word of words) ok(text.includes(word), `the message has no ${word}: ${text}`);
    ok(await page.locator('.window.dialog').count() === 1, 'more than the message opened');
    await box.locator('button', { hasText: /^(OK|Close)$/ }).click();
    await box.waitFor({ state: 'detached' });
  }

  for (const link of MISSING) {
    await run(`first load of #${link[0]}`, encodeURI(link[0]), async (page) => {
      await saysSo(page, link);
      ok(['#proj', '#phased'].includes(await address(page)), `the address is ${await address(page)}`);
    });
    await run(`address changed to #${link[0]}`, 'proj--WI-0002', async (page) => {
      await page.locator('.item-page h2').waitFor();
      await go(page, encodeURI(link[0]));
      await saysSo(page, link);
      const want = link[0].startsWith('phased') ? '#phased' : '#proj--WI-0002';
      ok(await address(page) === want, `the address is ${await address(page)}, not ${want}`);
    });
  }
  for (const [link, window] of THERE) {
    await run(`#${link} opens`, 'proj--WI-0002', async (page) => {
      await page.locator('.item-page h2').waitFor();
      await go(page, link);
      await page.waitForFunction((t) => new RegExp(t[0], t[1]).test(document.querySelector('.window.active .titlebar')?.innerText), [window.source, window.flags]);
      ok(!(await page.locator('.window.dialog').count()), `a message on top of ${await title(page)}`);
    });
  }
  await run('My Projects is offered', 'gone--WI-0001', async (page) => {
    await page.locator('.window.dialog button', { hasText: 'My Projects' }).click();
    await page.waitForFunction(() => /My Projects/.test(document.querySelector('.window.active .titlebar')?.innerText));
  });
  await run('a link that fails twice says so twice', 'proj--WI-0002', async (page) => {
    for (let i = 0; i < 2; i++) { await go(page, MISSING[0][0]); await saysSo(page, MISSING[0]); }
  });
  await browser.close();
  if (failed.length) { console.error(failed.join('\n')); process.exit(1); }
  console.log('links ok');
})().catch((e) => { console.error(e.message); process.exit(1); });
