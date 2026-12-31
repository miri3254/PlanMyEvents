// Runs the program as a user would, without internet: brings data from the previous system, opens every
// screen, opens a PDF, closes, opens again. Also a start without data.
//   packaged:  PME_EXE=...\PlanMyEvents.exe node test/e2e.mjs
//   from code: PME_PYTHON=... PME_WEB_DIR=... node test/e2e.mjs
import assert from 'node:assert/strict';
import { execFileSync, spawn } from 'node:child_process';
import crypto from 'node:crypto';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { _electron } from 'playwright-core';

const desktop = path.join(path.dirname(fileURLToPath(import.meta.url)), '..');
const exe = process.env.PME_EXE;
const resources = exe && path.join(path.dirname(exe), 'resources', 'bundle');
const python = exe ? path.join(resources, 'python', 'python.exe') : process.env.PME_PYTHON;
const backend = exe ? path.join(resources, 'backend') : path.join(desktop, '..', 'FastAPI');
const temp = fs.mkdtempSync(path.join(os.tmpdir(), 'pme-בדיקה-'));
const shots = path.join(desktop, 'test-output');
fs.mkdirSync(shots, { recursive: true });

const step = (text) => console.log(`- ${text}`);
const sha = (file) => crypto.createHash('sha256').update(fs.readFileSync(file)).digest('hex');
const sql = (file, query) => JSON.parse(execFileSync(python, ['-c',
  'import json,sqlite3,sys; print(json.dumps(sqlite3.connect(sys.argv[1]).execute(sys.argv[2]).fetchall()))', file, query]).toString());

async function launch(userData, env = {}) {
  const app = await _electron.launch({
    executablePath: exe,
    args: exe ? [] : ['--no-sandbox', desktop],
    env: { ...process.env, PME_USER_DATA: userData, PME_SEARCH_DIR: path.join(temp, 'documents'), ...env },
    timeout: 60_000,
  });
  return { app, first: await app.firstWindow() };
}

async function mainWindow(app) {
  for (let i = 0; i < 600; i++) {
    const page = app.windows().find((w) => w.url().startsWith('http://127.0.0.1:'));
    if (page) return page;
    await new Promise((resolve) => setTimeout(resolve, 150));
  }
  throw new Error('the main window did not open');
}

/** A click after which the start window closes, sometimes before the click itself has returned. */
const clickAndLeave = (page, button) => page.click(button).catch((error) => {
  if (!/closed/.test(error.message)) throw error;
});

/** Everything that must not happen while a page is used: script errors, failed or refused requests, internet. */
function watch(page, origin) {
  const problems = [];
  page.on('pageerror', (e) => problems.push(`error: ${e}`));
  page.on('requestfailed', (r) => { if (!/ERR_ABORTED/.test(r.failure()?.errorText)) problems.push(`failed: ${r.url()}`); });
  page.on('response', (r) => { if (r.status() >= 400) problems.push(`${r.status()}: ${r.url()}`); });
  page.on('request', (r) => { if (/^https?:/.test(r.url()) && !r.url().startsWith(origin)) problems.push(`internet: ${r.url()}`); });
  return problems;
}

const count = (page, kind) => page.evaluate((k) => fetch(`/api/delete-all/${k}`).then((r) => r.json()), kind);

/** "מחיקת הכול" of one table through its button. Answers what stayed. */
async function deleteAll(page, origin, address, kind, shot) {
  const before = await count(page, kind);
  await page.goto(`${origin}/${address}`, { waitUntil: 'networkidle' });
  await page.locator('app-delete-all button').first().click();
  const box = page.locator('.p-dialog').filter({ has: page.locator('.delete-all') });
  await box.locator('.banner').first().waitFor({ timeout: 15_000 });
  await page.waitForTimeout(400); // the entrance animation
  await page.screenshot({ path: path.join(shots, `delete-${shot ?? kind}.png`) });
  if (before.count) {
    await box.locator('.delete-all-footer .p-button-danger').click();
    await box.locator('.banner.success').waitFor({ timeout: 30_000 });
  }
  await box.locator('.delete-all-footer .p-button-secondary').click();
  await box.waitFor({ state: 'hidden', timeout: 10_000 });
  const after = await count(page, kind);
  assert.equal(after.count, 0, `${kind}: rows that could be deleted are still there`);
  assert.equal(after.kept.length, before.kept.length, `${kind}: a used row was deleted`);
  return after.kept.length;
}

const previous = path.join(temp, 'documents', 'מירי', 'PlanMyEvents', 'FastAPI', 'data', 'planmyevents.db');
const seed = spawn(python, ['-X', 'utf8', path.join(desktop, 'test', 'seed.py'), backend, previous], { stdio: ['pipe', 'pipe', 'inherit'] });
await new Promise((resolve, reject) => {
  let text = '';
  seed.stdout.on('data', (d) => { text += d; if (text.includes('READY')) resolve(); });
  seed.on('exit', () => reject(new Error('seed failed')));
});
const before = [sha(previous), sha(`${previous}-wal`)];

const userData = path.join(temp, 'user data');
const data = path.join(userData, 'data', 'planmyevents.db');
{
  step('first start: finds the previous data and brings it');
  const { app, first } = await launch(userData);
  await first.locator('input[name=source]').first().waitFor({ timeout: 15_000 });
  assert.equal(await first.locator('input[name=source]').count(), 1);
  await first.screenshot({ path: path.join(shots, '1-welcome.png') });
  await first.click('#bring');
  await first.locator('#done.on').waitFor({ timeout: 60_000 });
  assert.match(await first.textContent('#summary'), /^1 אירועים, 1 מנות, 1 מוצרים/);
  await first.screenshot({ path: path.join(shots, '2-imported.png') });
  assert.deepEqual([sha(previous), sha(`${previous}-wal`)], before, 'the previous database changed');
  await clickAndLeave(first, '#go');

  const page = await mainWindow(app);
  const origin = new URL(page.url()).origin;
  const problems = watch(page, origin);

  for (const screen of ['', 'events', 'menus', 'dishes', 'products', 'tools', 'settings', 'backup']) {
    step(`screen /${screen}`);
    await page.goto(`${origin}/${screen}`, { waitUntil: 'networkidle' });
    assert.equal(new URL(page.url()).pathname, `/${screen}`);
    await page.waitForFunction(() => (document.querySelector('router-outlet')?.nextElementSibling?.innerText ?? '').length > 40, null, { timeout: 15_000 });
    await page.waitForTimeout(400); // the entrance animation
    await page.screenshot({ path: path.join(shots, `screen-${screen || 'dashboard'}.png`) });
  }
  assert.ok(await page.evaluate(() => document.fonts.check('16px Heebo', 'שלום') && [...document.fonts].some((f) => f.status === 'loaded' && /Heebo/.test(f.family))), 'Heebo did not load');
  await page.goto(`${origin}/products`, { waitUntil: 'networkidle' });
  await page.getByText('קמח שנשמר ברגע האחרון').first().waitFor({ timeout: 10_000 });

  step('internet addresses are blocked');
  assert.equal(await page.evaluate(() => fetch('https://github.com', { mode: 'no-cors' }).then(() => 'open', () => 'blocked')), 'blocked');
  problems.splice(0, problems.length, ...problems.filter((p) => !p.includes('github.com')));

  step('another program or web page gets no answer');
  assert.equal((await fetch(`${origin}/api/products`)).status, 403);

  step('saving');
  assert.equal(await page.evaluate(() => fetch('/api/products', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ name: 'מוצר חדש' }) }).then((r) => r.status)), 201);

  step('PDF documents');
  for (const kind of ['waiter-pdf', 'catering-pdf', 'shopping-pdf', 'delivery-sheet/pdf']) {
    const head = await page.evaluate((k) => fetch(`/api/events/1/${k}`).then(async (r) => [r.status, (await r.text()).slice(0, 5)]), kind);
    assert.deepEqual(head, [200, '%PDF-'], kind);
  }
  const opened = app.waitForEvent('window');
  await page.evaluate(() => { window.open('/api/events/1/waiter-pdf', '_blank'); });
  const pdf = await opened;
  await new Promise((resolve) => setTimeout(resolve, 4000));
  assert.match(pdf.url(), /waiter-pdf$/);
  const image = await app.evaluate(async ({ BrowserWindow }) => {
    const w = BrowserWindow.getAllWindows().find((b) => b.webContents.getURL().endsWith('waiter-pdf'));
    return (await w.webContents.capturePage()).toPNG().toString('base64');
  });
  fs.writeFileSync(path.join(shots, 'pdf-window.png'), Buffer.from(image, 'base64'));

  step('Word and Excel documents, Excel template and import');
  const windowsBefore = app.windows().length;
  for (const [kind, format] of [['waiter', 'docx'], ['shopping', 'xlsx']]) {
    const file = path.join(temp, `document.${format}`);
    await app.evaluate(({ session }, target) => {
      session.defaultSession.once('will-download', (_event, item) => item.setSavePath(target));
    }, file);
    await page.evaluate((url) => { window.open(url, '_blank'); }, `/api/events/1/documents/${kind}?format=${format}`);
    for (let i = 0; i < 100 && !(fs.existsSync(file) && fs.statSync(file).size > 1000); i++) await page.waitForTimeout(100);
    assert.equal(fs.readFileSync(file).subarray(0, 2).toString(), 'PK', `${kind} ${format}`);
  }
  assert.equal(app.windows().length, windowsBefore, 'a saved document must not leave an empty window');
  assert.deepEqual(await page.evaluate(async () => {
    const template = await fetch('/api/excel/template?group=all');
    const check = await fetch('/api/excel/import?group=all&dry_run=true', { method: 'POST', headers: { 'Content-Type': 'application/octet-stream' }, body: await template.blob() });
    return [template.status, check.status];
  }), [200, 200]);

  assert.deepEqual(problems, []);
  await app.close();
}

{
  step('closing while the screens are still loading');
  const { app } = await launch(userData);
  await mainWindow(app);
  const closed = app.close().then(() => 'closed');
  assert.equal(await Promise.race([closed, new Promise((resolve) => setTimeout(resolve, 20_000, 'stuck'))]), 'closed');
}

{
  step('second start: opens straight to the saved data');
  assert.deepEqual(sql(data, 'SELECT COUNT(*) FROM products'), [[2]]);
  const { app } = await launch(userData);
  const page = await mainWindow(app);
  const names = await page.evaluate(() => fetch('/api/products').then((r) => r.text()));
  assert.ok(names.includes('מוצר חדש'));
  await app.close();
}

{
  step('start without data');
  const empty = path.join(temp, 'empty');
  const { app, first } = await launch(empty, { PME_SEARCH_DIR: path.join(temp, 'nothing') });
  await clickAndLeave(first, '#empty');
  const page = await mainWindow(app);
  await page.getByRole('heading', { name: 'לוח בקרה' }).waitFor({ timeout: 15_000 });
  await page.waitForTimeout(400);
  await page.screenshot({ path: path.join(shots, 'empty-dashboard.png') });

  step('restoring a file on the backup page');
  const file = process.env.PME_CLIENT_DB || data;
  const expected = sql(file, 'SELECT COUNT(*) FROM events WHERE is_deleted = 0')[0][0];
  const origin = new URL(page.url()).origin;
  await page.goto(`${origin}/backup`);
  await page.locator('input[type=file]').setInputFiles(file);
  await page.locator('.p-confirmdialog').waitFor({ timeout: 10_000 });
  await page.locator('.p-confirmdialog-accept-button').click();
  await page.waitForFunction(async (n) => {
    const answer = await fetch('/api/events?limit=100').then((r) => r.json()).catch(() => null);
    return (answer?.total ?? answer?.events?.length ?? answer?.items?.length) === n;
  }, expected, { timeout: 30_000, polling: 500 });
  if (process.env.PME_CLIENT_DB) {
    for (const screen of ['', 'events', 'menus', 'dishes', 'products', 'tools', 'settings']) {
      await page.goto(`${origin}/${screen}`, { waitUntil: 'networkidle' });
      await page.waitForTimeout(700);
      await page.screenshot({ path: path.join(shots, `client-${screen || 'dashboard'}.png`) });
    }
    const failed = await page.evaluate(async () => {
      const ids = (await fetch('/api/events?limit=100').then((r) => r.json()));
      const bad = [];
      for (const { id } of ids.events ?? ids.items) {
        for (const kind of ['waiter', 'shopping']) {
          for (const format of ['pdf', 'docx']) {
            const r = await fetch(`/api/events/${id}/documents/${kind}?format=${format}`);
            if (!r.ok) bad.push(`${id} ${kind} ${format} ${r.status}`);
          }
        }
      }
      return bad;
    });
    assert.deepEqual(failed, []);
  }
  const problems = watch(page, origin);
  step('every subject of the settings');
  await page.goto(`${origin}/settings`, { waitUntil: 'networkidle' });
  const subjects = page.locator('.settings-nav-item');
  const total = await subjects.count();
  assert.ok(total >= 10, `only ${total} subjects`);
  for (let i = 0; i < total; i++) {
    await subjects.nth(i).click();
    await page.waitForLoadState('networkidle');
    await page.waitForTimeout(250);
    const key = new URL(page.url()).hash.slice(1);
    const shown = await page.evaluate(() => document.querySelector('.settings-content').innerText.length);
    assert.ok(shown > 60, `the subject ${key} is empty`);
    await page.screenshot({ path: path.join(shots, `settings-${key}.png`) });
  }

  step('leaving the settings with a change that was not saved');
  await page.goto(`${origin}/settings#waiters`);
  await page.reload({ waitUntil: 'networkidle' });
  const guests = page.getByLabel('סועדים לשולחן', { exact: true });
  const saved = await guests.inputValue();
  await guests.fill(String(Number(saved) + 1));
  const products = page.locator('a[href="/products"], a[routerlink="/products"]').first();
  const toProducts = async () => { // in a narrow window the links are behind the menu button
    if (!await products.isVisible()) await page.locator('.menu-toggle').click();
    await products.click();
  };
  const question = page.locator('.p-confirmdialog').filter({ hasText: 'שינויים שלא נשמרו' });
  await toProducts();
  await question.waitFor({ timeout: 10_000 });
  await page.waitForTimeout(400);
  await page.screenshot({ path: path.join(shots, 'settings-unsaved.png') });
  await question.locator('.p-confirmdialog-reject-button').click();
  await question.waitFor({ state: 'hidden', timeout: 10_000 });
  assert.equal(new URL(page.url()).pathname, '/settings');
  assert.equal(await guests.inputValue(), String(Number(saved) + 1), 'the change was lost');
  await toProducts();
  await question.locator('.p-confirmdialog-accept-button').click();
  await page.waitForURL('**/products', { timeout: 10_000 });

  step('subjects that moved to the tools page');
  await page.goto(`${origin}/settings#table-setting`);
  await page.reload();
  await page.waitForURL('**/tools?tab=table-setting', { timeout: 10_000 });
  for (const tab of ['templates', 'table-setting', 'defaults']) {
    await page.goto(`${origin}/tools?tab=${tab}`, { waitUntil: 'networkidle' });
    await page.waitForTimeout(400);
    await page.screenshot({ path: path.join(shots, `tools-${tab}.png`) });
  }

  step('"delete all" of every table');
  const backups = () => fs.readdirSync(path.join(empty, 'data', 'backups')).filter((f) => f.startsWith('before_delete_') && f.endsWith('.db'));
  assert.ok(await deleteAll(page, origin, 'dishes', 'dishes', 'dishes-in-use') > 0, 'dishes of an event must stay');
  for (const [address, kind] of [['events', 'events'], ['menus', 'menus'], ['dishes', 'dishes'], ['products', 'products'],
    ['tools?tab=templates', 'serving_templates'], ['tools?tab=table-setting', 'table_settings'], ['tools', 'tools']]) {
    assert.equal(await deleteAll(page, origin, address, kind), 0, `${kind}: something stayed although nothing uses it`);
  }
  assert.ok(backups().length, 'no backup before deleting');

  step('"delete all" of the whole system, and back from the backup');
  assert.equal(await page.evaluate(() => fetch('/api/products', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ name: 'לפני המחיקה' }) }).then((r) => r.status)), 201);
  const older = new Set(backups());
  await page.goto(`${origin}/settings#display`);
  await page.reload({ waitUntil: 'networkidle' });
  await page.locator('app-delete-all button').click();
  const box = page.locator('.p-dialog').filter({ has: page.locator('.delete-all') });
  const remove = box.locator('.delete-all-footer button.p-button-danger');
  await box.locator('.typed input').waitFor();
  assert.ok(await remove.isDisabled(), 'the whole system can be deleted without the typed word');
  await box.locator('.typed input').fill('מחיקה');
  await page.waitForTimeout(400);
  await page.screenshot({ path: path.join(shots, 'delete-system.png') });
  await remove.click();
  await box.locator('.banner.success').waitFor({ timeout: 30_000 });
  const reloaded = page.waitForEvent('load');
  await box.locator('.delete-all-footer .p-button-secondary').click();
  await reloaded;
  assert.equal((await count(page, 'products')).count, 0);
  const made = backups().filter((f) => !older.has(f));
  assert.equal(made.length, 1);
  assert.deepEqual(sql(path.join(empty, 'data', 'backups', made[0]), "SELECT COUNT(*) FROM products WHERE is_deleted = 0 AND name = 'לפני המחיקה'"), [[1]]);
  for (const screen of ['', 'events', 'menus', 'dishes', 'products', 'tools', 'settings', 'backup']) {
    await page.goto(`${origin}/${screen}`, { waitUntil: 'networkidle' });
  }
  assert.deepEqual(problems, []);

  await app.close();
  const marked = sql(path.join(empty, 'data', 'planmyevents.db'), 'SELECT version_num FROM alembic_version');
  assert.equal(marked.length, 1, 'a new database must carry its version, or later updates cannot upgrade it');
}

seed.stdin.end();
await new Promise((resolve) => seed.once('exit', resolve));
fs.rmSync(temp, { recursive: true, force: true, maxRetries: 10, retryDelay: 300 });
console.log('all good');
process.exit(0);
