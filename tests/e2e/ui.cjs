// Browser end-to-end test of the bundled web UI. Run through tests/e2e/run.sh (needs Playwright).
const { chromium } = require('playwright');
const fs = require('fs');
const dir = process.argv[2];
const base = process.env.FILEVAULT_E2E_URL || 'http://127.0.0.1:8770';
// FILEVAULT_E2E_MODE=demo drives the browser-only GitHub Pages demo (tests/e2e/run-demo.sh).
const demo = process.env.FILEVAULT_E2E_MODE === 'demo';
const log = (m) => console.log('✔', m);
const problems = [];
(async () => {
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ acceptDownloads: true, viewport: { width: 1100, height: 800 } });
  const page = await ctx.newPage();
  page.on('console', (m) => { if (['error','warning'].includes(m.type())) problems.push(`console ${m.type()}: ${m.text()}`); });
  page.on('pageerror', (e) => problems.push('pageerror: ' + e.message));

  if (demo) {
    await page.goto(base);
    await page.waitForSelector('.demo-banner');
    await page.waitForSelector('#auth:not([hidden])');
    log('demo page loads with its banner and shows the sign-in screen');
  } else {
    await page.goto(base + '/');
    await page.waitForURL('**/ui/');
    await page.waitForSelector('#auth:not([hidden])');
    log('/ redirects to /ui/ and shows the sign-in screen');
  }

  await page.click('#tab-register');
  await page.fill('#email', 'me@example.com');
  await page.fill('#password', 'Correct-Horse-9');
  await page.click('#auth-submit');
  await page.waitForSelector('#app:not([hidden])');
  log('registered (first account) and signed in: ' + await page.textContent('#user-email'));

  await page.setInputFiles('#file-input', dir + '/hello.txt');
  await page.waitForSelector('td.name:has-text("hello.txt")');
  log('uploaded hello.txt, appears in list; quota: ' + await page.textContent('#quota-text'));

  const [dl] = await Promise.all([page.waitForEvent('download'), page.click('button:has-text("Download")')]);
  const got = fs.readFileSync(await dl.path(), 'utf8');
  if (got !== 'hello from the browser test\n') throw new Error('download content mismatch: ' + got);
  log('downloaded file via UI, content matches, name=' + dl.suggestedFilename());

  // new folder + upload into it
  await page.click('#new-folder'); await page.fill('dialog input', 'projects/2026'); await page.click('dialog button[type=submit]');
  await page.waitForSelector('#crumbs button:has-text("2026")');
  await page.setInputFiles('#file-input', dir + '/hello-v2.txt');
  await page.waitForSelector('td.name:has-text("hello-v2.txt")');
  log('created nested folder and uploaded into it');
  await page.click('#crumbs button:has-text("Home")');
  await page.waitForSelector('button:has-text("📁 projects")');
  log('folder shows up on Home');

  await page.fill('#search', 'v2');
  await page.waitForSelector('td.name:has-text("hello-v2.txt")');
  if (await page.locator('td.name:has-text("hello.txt")').count() && !(await page.locator('td.name', {hasText: 'hello-v2'}).count())) throw new Error('search failed');
  log('search finds hello-v2.txt');
  await page.fill('#search', ''); await page.waitForSelector('td.name:has-text("hello.txt")');

  // versions
  await page.locator('tr:has-text("hello.txt") button:has-text("v1")').click();
  await page.setInputFiles('dialog input[type=file]', dir + '/hello-v2.txt');
  await page.waitForSelector('tr:has-text("hello.txt") button:has-text("v2")');
  log('uploaded a new version (v2)');

  // share with password -> open public page in a fresh, signed-out context
  await page.locator('tr:has-text("hello.txt") button:has-text("Share")').click();
  await page.fill('dialog input[type=password]', 'open-sesame');
  await page.click('dialog button:has-text("Create link")');
  await page.waitForSelector('dialog .secret');
  const link = (await page.textContent('dialog .secret')).trim();
  log('share link created: ' + link.replace(/#.*/, '#<token>'));
  await page.click('dialog button:has-text("Close")');

  // Real server: a separate, signed-out browser context. Demo: the data lives in this browser
  // profile's IndexedDB, so use a new page of the same context (it still has no session).
  const ctx2 = demo ? ctx : await browser.newContext({ acceptDownloads: true });
  const pub = await ctx2.newPage();
  pub.on('pageerror', (e) => problems.push('public pageerror: ' + e.message));
  await pub.goto(link);
  await pub.waitForSelector('h2:has-text("hello.txt")');
  await pub.fill('input[type=password]', 'wrong'); await pub.click('button:has-text("Download")');
  await pub.waitForSelector('.error:has-text("password")');
  log('public page rejects wrong password');
  await pub.fill('input[type=password]', 'open-sesame');
  const [pdl] = await Promise.all([pub.waitForEvent('download'), pub.click('button:has-text("Download")')]);
  if (fs.readFileSync(await pdl.path(), 'utf8') !== 'second version content') throw new Error('public download mismatch');
  log('public page downloads latest version with the right password (no login)');

  // trash / restore / purge
  await page.locator('tr:has-text("hello.txt") button:has-text("Trash")').first().click();
  // The Home view lists the "projects" folder first, so check that this very row is gone.
  await page.waitForSelector('td.name:has-text("hello.txt")', { state: 'detached' });
  await page.click('#view-trash'); await page.waitForSelector('td.name:has-text("hello.txt")');
  log('moved to trash and visible in Trash view');
  await page.click('button:has-text("Restore")'); await page.waitForSelector('#listing .empty');
  await page.click('#view-files'); await page.waitForSelector('td.name:has-text("hello.txt")');
  log('restored from trash');

  await page.screenshot({ path: dir + '/files.png' });
  await pub.screenshot({ path: dir + '/share.png' });

  // session survives reload (refresh token in sessionStorage), logout returns to sign-in
  await page.reload(); await page.waitForSelector('#app:not([hidden])');
  log('session restored after reload');
  await page.click('#logout'); await page.waitForSelector('#auth:not([hidden])');
  log('signed out');

  if (demo) {
    page.once('dialog', (d) => d.accept());
    await page.click('#demo-reset');
    await page.waitForSelector('#auth:not([hidden])');
    await page.click('#tab-register');
    await page.fill('#email', 'me@example.com');
    await page.fill('#password', 'Correct-Horse-9');
    await page.click('#auth-submit');
    await page.waitForSelector('#app:not([hidden])');
    await page.waitForSelector('#listing .empty');
    log('Reset demo data wipes accounts and files (same email registers again, list is empty)');
  }

  await browser.close();
  console.log(problems.length ? 'BROWSER PROBLEMS:\n' + problems.join('\n') : '✔ no console errors / CSP violations');
  process.exit(problems.length ? 2 : 0);
})().catch((e) => { console.error('FAILED:', e.message); process.exit(1); });
