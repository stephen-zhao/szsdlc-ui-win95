// Assigning, starting, finishing and reviewing an item (WI-0140), driven by tests/test_frontend.py.
const fs = require('fs');
const path = require('path');
const { chromium } = require('playwright');

(async () => {
  const [, , base, plan] = process.argv;
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1366, height: 860 } });
  const errors = [];
  // Slow reads, as on a busy computer: a dialog may close only once the page is current.
  await page.route('**/api/p/**', async (route) => {
    if (route.request().method() === 'GET') await new Promise((done) => { setTimeout(done, 600); });
    await route.continue();
  });
  page.on('pageerror', (e) => errors.push(e.message));
  await page.addInitScript(() => { try { localStorage.setItem('szv:welcome', '0'); } catch { /* ignore */ } });
  const W = '.window.active', D = '.window.dialog';
  const step = async (name, fn) => { try { await fn(); } catch (e) { throw new Error(`${name}: ${e.message}`); } };
  const open = async (id) => {
    await page.goto('about:blank');
    await page.goto(`${base}#phased--${id}`);
    await page.waitForSelector(`${W} .item-page .item-id b:has-text("${id}")`);
  };
  const move = async (says) => {
    await page.click('.item-page .pill.pick');
    await page.locator('.menu [role="menuitem"]', { hasText: says }).first().click();
  };
  const pillIs = (label) => page.waitForSelector(`.item-page .pill.pick:has-text("${label}")`);
  const field = (label) => page.locator(`${D} label:has(> span:text-is("${label}")) :is(input, select, textarea)`);
  const ok = (label) => page.click(`${D} button.default:text-is("${label}")`);
  const gone = () => page.waitForSelector(D, { state: 'detached' });
  const box = (legend) => `.item-page fieldset:has(legend:text-is("${legend}"))`;
  const has = (legend, text) => page.waitForSelector(`${box(legend)}:has-text("${text}")`);
  const press = (legend, label) => page.click(`${box(legend)} button:text-is("${label}")`);
  const refusal = (text) => page.waitForSelector(`${D} .editor-msg:not([hidden]):has-text("${text}")`);

  const items = path.dirname(path.dirname(plan));
  const record = (id) => path.join(items, fs.readdirSync(items).find((f) => f.startsWith(id)), 'entity.md');
  const recordElsewhere = (commits) => fs.writeFileSync(record('WI-0005'),
    fs.readFileSync(record('WI-0005'), 'utf8').replace(/^review_commits:.*(\n- .*)*$/m, `review_commits: [${commits}]`));

  await step('started for somebody, then finished', async () => {
    await open('WI-0001');
    await move('Start grooming…');
    await field('Who:').fill('lin');
    await ok('Start'); await gone();
    await pillIs('grooming'); await has('Assignment', 'lin');
    await move('Finish grooming');
    await pillIs('groomed'); await has('Assignment', '(nobody)');
  });
  await step('a refused start says why, in the dialog', async () => {
    await move('Start designing… — schedule it first');
    if (await field('Who:').inputValue() !== 'lin') throw new Error('the last name used is not suggested');
    await ok('Start');
    await refusal('must be scheduled'); await refusal('Fix:');
    await page.click(`${D} button:text-is("Cancel")`); await gone();
    await pillIs('groomed');
  });
  await step("somebody else's item is let go with a reason, and given to another for later", async () => {
    await open('WI-0004');
    await has('Assignment', 'ada');
    await press('Assignment', 'Let go…');
    if (!await page.isDisabled(`${D} button.default`)) throw new Error('no reason is asked');
    await field('Reason:').fill('on holiday');
    // Changed elsewhere meanwhile: the reason stays, to send again.
    fs.appendFileSync(record('WI-0004'), '\nChanged elsewhere.\n');
    await ok('Let go'); await refusal('changed elsewhere'); await refusal('press Let go again');
    if (await field('Reason:').inputValue() !== 'on holiday') throw new Error('the reason is gone');
    await ok('Let go'); await gone();
    await has('Assignment', '(nobody)');
    await press('Assignment', 'Assign…');
    await field('Start:').selectOption({ label: 'Later: assign for designing' });
    await field('Who:').fill('mei');
    await ok('Assign'); await gone();
    await has('Assignment', 'mei'); await pillIs('To design');
  });
  await step('the author may not review; another may', async () => {
    await open('WI-0005');
    await has('Review', 'grace'); await has('Review', 'Executed by'); await has('Review', 'ada');
    await page.click('.item-page .pill.pick');
    const offered = await page.$$eval('.menu [role="menuitem"]', (els) => els.map((e) => e.textContent.trim()));
    if (offered.some((x) => x.includes('revising'))) throw new Error(`it offers a move that is always refused: ${offered.join(' | ')}`);
    await page.keyboard.press('Escape');
    await press('Review', 'Review it…');
    await field('Who:').fill('ada');
    await ok('Start'); await refusal('somebody else reviews it');
    await field('Who:').fill('lin');
    await ok('Start'); await gone();
    await has('Review', 'lin');
  });
  const verdict = async (who, what, commit, then = gone, meanwhile = () => {}) => {
    await press('Review', 'Verdict…');
    await field('Reviewer:').selectOption(who);
    await field('Verdict:').selectOption(what);
    if (commit) await field('Commits:').fill(commit);
    meanwhile();
    await ok('Give verdict'); await then();
  };
  await step('approved but held up says by what; a change asked for sends it back to its author', async () => {
    await verdict('grace', 'approve', 'acme/app#7@1a2b3c4');
    await has('Review', 'Approve'); await has('Review', 'acme/app#7 at 1a2b3c4');
    await verdict('lin', 'approve', null, () => page.waitForSelector(`${D}:has-text("stays in review"):has-text("plan.md")`));
    await page.click(`${D} button:has-text("OK")`); await gone();
    await move('Ask for changes…');
    if (await field('Verdict:').inputValue() !== 'request-changes') throw new Error('asking for changes is not chosen');
    await field('Reviewer:').selectOption('lin');
    await ok('Give verdict'); await gone();
    await has('Assignment', 'ada');
    fs.writeFileSync(plan, '- [x] plan\n');
    await open('WI-0005');
  });
  await step('new commits, and back to the same reviewers', async () => {
    await move('Start revising…');
    if (await field('Who:').inputValue() !== 'ada') throw new Error('its author is not suggested');
    await ok('Start'); await gone(); await pillIs('revising');
    await press('Review', 'New commits…');
    await field('Commits:').fill('acme/app#7@5d6e7f8');
    // Another pull request is recorded meanwhile: it is not taken off.
    recordElsewhere('acme/app#7@1a2b3c4, acme/api#9@3333333');
    await ok('Update'); await refusal('New under Commits: acme/api#9@3333333.');
    if (await field('Commits:').inputValue() !== 'acme/api#9@3333333\nacme/app#7@5d6e7f8') throw new Error(`the box has ${await field('Commits:').inputValue()}`);
    await ok('Update'); await gone();
    await has('Review', 'acme/app#7 at 5d6e7f8'); await has('Review', 'acme/api#9 at 3333333');
    await move('To review'); await pillIs('To review');
    for (const who of ['grace', 'lin']) {
      await press('Review', 'Review it…'); await field('Who:').fill(who); await ok('Start'); await gone();
    }
    // While the verdict is written, a pull request is added and another moves on.
    // Neither was read, so both are named and the box stays as it is: a second
    // press is refused, until the person puts them there.
    await verdict('grace', 'approve', null, () => refusal('Recorded meanwhile: acme/app#7@6666666, acme/docs#2@4444444. Read it'),
      () => recordElsewhere('acme/app#7@6666666, acme/api#9@3333333, acme/docs#2@4444444'));
    const box = (await field('Commits:').inputValue()).split('\n').sort().join();
    if (box !== 'acme/api#9@3333333,acme/app#7@5d6e7f8') throw new Error(`the box has ${box}`);
    await ok('Give verdict'); await refusal('acme/app#7');
    await field('Commits:').fill('acme/app#7@6666666\nacme/api#9@3333333');
    await ok('Give verdict'); await refusal('acme/docs#2');
    await field('Commits:').fill('acme/app#7@6666666\nacme/api#9@3333333\nacme/docs#2@4444444');
    await ok('Give verdict'); await gone();
    await verdict('lin', 'approve-with-comments');
    await pillIs('To merge');
  });
  await step('what waits for the owner is in one place', async () => {
    await page.locator(`${W} .tree .node:visible`, { hasText: 'Waiting for the owner' }).click();
    await page.waitForSelector(`${W} .lv tbody tr`);
    const ids = await page.$$eval(`${W} .lv tbody td:first-child`, (els) => els.map((e) => e.textContent.trim()));
    if (ids.join() !== 'WI-0005') throw new Error(`it lists ${ids.join(', ')}`);
  });

  await browser.close();
  if (errors.length) throw new Error(errors.join(' | '));
  console.log('review ok');
})().catch((e) => { console.error(e.message); process.exit(1); });
