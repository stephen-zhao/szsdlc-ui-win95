// Migrating a project from its banner (WI-0162), driven by tests/test_frontend.py.
const fs = require('fs');
const { chromium } = require('playwright');

(async () => {
  const [, , base, which, config] = process.argv;
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1366, height: 860 } });
  const errors = [];
  page.on('pageerror', (e) => errors.push(e.message));
  await page.addInitScript(() => { try { localStorage.setItem('szv:welcome', '0'); } catch { /* ignore */ } });
  const step = async (name, fn) => { try { await fn(); } catch (e) { throw new Error(`${name}: ${e.message}`); } };
  const must = (ok, why) => { if (!ok) throw new Error(why); };
  const W = '.window[aria-label^="Migrate - "]';
  const sees = (text) => page.waitForSelector(`${W} .mig-page:has-text("${text}")`);
  const press = (label) => page.click(`${W} button:text-is("${label}")`);
  const off = (label) => page.isDisabled(`${W} button:text-is("${label}")`);
  const says = (text) => page.waitForSelector(`${W} .editor-msg:not([hidden]):has-text("${text}")`);
  const closed = () => page.waitForSelector(W, { state: 'detached' });

  if (which === 'wizard') {
    await step('a project that needs migrating is read-only, and says why', async () => {
      await page.goto(`${base}#proj--EPIC-0001`);
      await page.waitForSelector('.item-page .item-id');
      await page.waitForSelector('.stuck:has-text("has to be migrated before it can be changed")');
      must(!(await page.locator('.item-page .pill.pick').count()), 'the status can still be changed');
    });
    await step('it asks, and goes on only with an answer', async () => {
      await page.click('.stuck button:text-is("Migrate…")');
      await sees('Where');
      must(await off('Next >'), 'Next works without an answer');
      must(await off('< Back'), 'Back works on the first page');
      await page.check(`${W} label:has-text("now") input`);
      await press('Next >');
    });
    await step('the review shows what changes, and Back keeps the answer', async () => {
      await sees('from format 1 to format 2'); await sees('a made-up step'); await sees('Your answers');
      must(await off('Migrate'), 'it can be applied without a name');
      await press('< Back');
      await sees('Where');
      must(await page.isChecked(`${W} label:has-text("now") input`), 'the answer is gone');
      await press('Next >');
      await sees('Your answers');
    });
    await step('applied, the project can be changed again', async () => {
      await page.fill(`${W} input[type="text"], ${W} input.field`, 'pat');
      await press('Migrate');
      await sees('is migrated'); await sees('Decided by pat:');
      must(!(await page.locator('.stuck').count()), 'the banner is still there');
      await press('Close'); await closed();
      await page.waitForSelector('.item-page .pill.pick');
    });
    await step('one step back down, with its own question', async () => {
      await page.click('.window.active .menubar button:has-text("File")');
      await page.locator('.menu [role="menuitem"]', { hasText: 'Change format…' }).click();
      await sees('Format 1 (szsdlc <0.5.0)');
      await press('Next >');
      await sees('What becomes of it?');
      must(await page.isChecked(`${W} label:has-text("recommended") input`), 'the recommended option is not chosen');
      await press('Next >');
      await sees('How many?');
      await page.fill(`${W} input.field`, 'some');
      await press('Next >');
      await says("'some' is no number."); await sees('How many?');
      await press('< Back');
      await sees('What becomes of it?');
      await press('Next >'); await sees('How many?');
      await page.fill(`${W} input.field`, '3');
      await press('Next >');
      await sees('from format 2 to format 1');
      must(await page.inputValue(`${W} input.field`) === 'pat', 'the name used last is not filled in');
    });
    await step('refused when applied, it says why and shows the plan as it is now', async () => {
      await page.route('**/migrate', (route) => route.fulfill({ status: 422, contentType: 'application/problem+json',
        body: JSON.stringify({ title: 'Not allowed', detail: 'migrate: something arrived.' }) }), { times: 1 });
      await press('Migrate');
      await says('something arrived'); await sees('from format 2 to format 1');
      await press('Migrate');
      await sees('now in format 1');
      await page.waitForSelector('.stuck:has-text("is in format 1")');
    });
    await step('nothing to decide, straight to the review', async () => {
      await page.click('.stuck button:text-is("Migrate…")');
      await sees('from format 1 to format 2');
      must(!(await page.locator(`${W} input`).count()), 'it asks for a name without a decision');
      await press('Migrate'); await sees('is migrated'); await press('Close'); await closed();
    });
  } else if (which === 'two-tabs') {
    const other = await browser.newPage({ viewport: { width: 1366, height: 860 } });
    other.on('pageerror', (e) => errors.push(e.message));
    const toReview = async (tab) => {
      await tab.goto(`${base}#proj--EPIC-0001`);
      await tab.click('.stuck button:text-is("Migrate…")');
      await tab.check(`${W} label:has-text("now") input`);
      await tab.click(`${W} button:text-is("Next >")`);
      await tab.fill(`${W} input.field`, 'pat');
    };
    await step('somebody else migrates it while the review is open', async () => {
      await toReview(page); await toReview(other);
      await other.click(`${W} button:text-is("Migrate")`);
      await other.waitForSelector(`${W} .mig-page:has-text("is migrated")`);
      await press('Migrate');
      await sees('There is nothing to migrate');
      must(!(await page.locator('.stuck').count()), 'the banner still asks to migrate');
      must(!(await page.locator(`${W} button:text-is("Migrate")`).count()), 'it can still be applied');
      await press('Close'); await closed();
      await page.waitForSelector('.item-page .pill.pick');
    });
    await step('the config changes while the review is open: asked anew, with the answer that still fits', async () => {
      const text = fs.readFileSync(config, 'utf8');
      // No status `ready` any more, which an item has.
      const noReady = (horizons) => `${text.replace('horizons: [now, later]', `horizons: [${horizons}]\n    requires_scheduling: {work_item: designing}`)}
entity_types:
  work_item:
    workflow:
      states:
        ready: null
        groomed: {to: [designing, dropped]}
`;
      fs.writeFileSync(config, noReady('soon, later'));
      await page.reload();
      await page.click('.stuck button:text-is("Migrate…")');
      await page.check(`${W} label:has-text("later") input`);
      await page.selectOption(`${W} select`, 'idea');
      await press('Next >'); await sees('Your answers');
      await page.fill(`${W} input.field`, 'pat');
      fs.writeFileSync(config, noReady('now, later'));
      await press('Migrate');
      await says('changed after you answered'); await sees('has no ready');
      must(!(await page.locator(`${W} .mig-options`).count()), 'it still asks what is settled');
      must(await page.inputValue(`${W} select`) === 'idea', 'the answer that still fits is gone');
      await press('Next >'); await sees('Your answers');
      await press('Migrate'); await sees('is migrated');
      await press('Close'); await closed();
    });
  } else if (which === 'half-way') {
    await step('one that dies half-way is finished in the wizard', async () => {
      await page.goto(`${base}#proj--EPIC-0001`);
      await page.click('.stuck button:text-is("Migrate…")');
      await page.check(`${W} label:has-text("now") input`);
      await press('Next >');
      await page.fill(`${W} input.field`, 'pat');
      await press('Migrate');
      await sees('was cut short');
      await page.waitForSelector('.stuck button:text-is("Finish migrating")');
      await press('Finish migrating');
      await sees('The migration is finished'); await sees('Decided by pat:');
      must(!(await page.locator('.stuck').count()), 'the banner is still there');
      await press('Close'); await closed();
    });
  } else if (which === 'while-open') {
    await step('a config that changes while a tag is typed: the edit is refused, and the text kept', async () => {
      await page.goto(`${base}#proj--EPIC-0001`);
      await page.waitForSelector('.item-page .pill.pick');
      await page.click('.item-page button:text-is("+ Tag")');
      await page.fill('.item-page .tag-field', 'typed');
      fs.appendFileSync(config, '\nroadmaps:\n  roadmap:\n    horizons: [now, later]\n');
      await page.press('.item-page .tag-field', 'Enter');
      await page.waitForSelector('.window:has-text("has to be migrated before it can be changed") button:text-is("OK")');
      await page.click('.window.active button:text-is("OK")');
      await page.waitForSelector('.stuck button:text-is("Migrate…")');
      await page.waitForSelector('.item-page .pill.pick', { state: 'detached' });
      must((await page.locator('.item-page').innerHTML()).includes('typed'), 'the typed text is gone');
     
    });
  } else {
    await step('one that was cut short is finished where the projects are listed', async () => {
      await page.goto(base);
      await page.waitForSelector('.skipped-item:has-text("is not finished")');
      await page.click('.skipped-item button:text-is("Finish migrating and open")');
      await page.waitForSelector('.window .tree');
      must(!(await page.locator('.stuck').count()), 'it is not finished');
      must(!(await page.locator('.skipped-item').count()), 'it is still listed as not opened');
    });
  }
  must(!errors.length, `page errors: ${errors.join('; ')}`);
  await browser.close();
})().catch((e) => { console.error(e.message); process.exit(1); });
