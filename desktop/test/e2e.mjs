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
  const problems = [];
  page.on('pageerror', (e) => problems.push(`error: ${e}`));
  page.on('requestfailed', (r) => { if (!/ERR_ABORTED/.test(r.failure()?.errorText)) problems.push(`failed: ${r.url()}`); });
  page.on('response', (r) => { if (r.status() >= 400) problems.push(`${r.status()}: ${r.url()}`); });
  page.on('request', (r) => { if (/^https?:/.test(r.url()) && !r.url().startsWith(origin)) problems.push(`internet: ${r.url()}`); });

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
  await app.close();
  const marked = sql(path.join(empty, 'data', 'planmyevents.db'), 'SELECT version_num FROM alembic_version');
  assert.equal(marked.length, 1, 'a new database must carry its version, or later updates cannot upgrade it');
}

seed.stdin.end();
await new Promise((resolve) => seed.once('exit', resolve));
fs.rmSync(temp, { recursive: true, force: true, maxRetries: 10, retryDelay: 300 });
console.log('all good');
process.exit(0);
