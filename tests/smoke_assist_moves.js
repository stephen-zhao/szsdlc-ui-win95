// ✦ turned on, moved to another computer and turned off while the page is open, driven by
// tests/test_frontend.py. Each "do X" line this prints is done there before it answers "done".
// The page's own refresh is off, so only what is tested here tells it. Fails on any page or console error.
const { createInterface } = require('readline');
const { chromium } = require('playwright');

(async () => {
  const [base] = process.argv.slice(2);
  const lines = createInterface({ input: process.stdin })[Symbol.asyncIterator]();
  const outside = async (what) => { console.log(`do ${what}`); await lines.next(); };
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1366, height: 860 } });
  const errors = [];
  page.on('pageerror', (e) => errors.push(e.message));
  // 409 is a name that is out of date, and 404 a conversation on the other computer: the page handles both.
  page.on('console', (m) => m.type() === 'error' && !/status of (409|404)/.test(m.text()) && errors.push(m.text()));
  page.setDefaultTimeout(8000);
  await page.addInitScript(() => { try { localStorage.setItem('szv:welcome', '0'); localStorage.setItem('szv:autoRefresh', '0'); } catch { /* ignore */ } });
  const step = async (name, fn) => { try { await fn(); } catch (e) { throw new Error(`${name}: ${e.message}`); } };
  const W = '.window:has(.assist)', say = `${W} .assist-say textarea`;
  const offer = '.item-page .head-actions button:has-text("✦ Refine…")';
  const draft = `${W} button:text-is("✦ Draft")`;
  const runsOn = (name) => page.waitForSelector(`${W} .statusbar:has-text("Runs on ${name}")`);
  const back = () => page.evaluate(() => dispatchEvent(new Event('focus')));  // the person comes back to the page
  const pid = (await (await fetch(base + 'api/projects')).json())[0].id;

  await page.goto(`${base}#${pid}--IDEA-0001`);
  await step('it is not offered while it is being turned on', async () => {
    await page.waitForSelector('.item-page .head-actions');
    if (await page.locator(offer).count()) throw new Error('it is');
  });
  await step('it appears once it is on, with nothing pressed', async () => {
    await outside('turn on');
    await page.waitForSelector(offer);
  });
  await step('a window open when it moves sends nothing to a computer it does not name', async () => {
    await page.click(offer);
    await runsOn('old box');
    await page.fill(say, 'For the old box only');
    await outside('move');
    await page.click(draft);
    await page.waitForSelector(`${W} .editor-msg:has-text("now runs on new box, not on old box")`);
    await runsOn('new box');
    await page.waitForSelector(`${W} .assist-log:has-text("An agent on new box reads")`);
    if (await page.inputValue(say) !== 'For the old box only') throw new Error('what was typed is gone');
    await outside('check that nothing ran');
  });
  await step('and it drafts there when asked again', async () => {
    await page.click(draft);
    await page.waitForSelector(`${W} .assist-item`);
    await outside('check that it ran on the new box');
  });
  await step('a reply after another move is not sent either, and the draft stays', async () => {
    await outside('move back');
    await page.fill(say, 'Smaller');
    await page.click(`${W} button:text-is("✦ Reply")`);
    await page.waitForSelector(`${W} .editor-msg:has-text("now runs on old box, not on new box")`);
    await page.waitForSelector(`${W} .assist-item`);
    await outside('check that nothing more ran');
  });
  await step('coming back to the page is enough to see where it runs, and that it is off', async () => {
    await outside('move');
    await back();
    await runsOn('new box');
    await outside('turn off');
    await back();
    await page.waitForSelector(offer, { state: 'detached' });
  });
  await browser.close();
  if (errors.length) throw new Error(`page errors: ${errors.join('; ')}`);
  process.exit(0);
})().catch((e) => { console.error(e.message || e); process.exit(1); });
