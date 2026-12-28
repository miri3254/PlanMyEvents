// Builds the program with from-code/setup.py next to a regular system, opens it from its icon and uses it.
//   PME_SYSTEM=<folder of the regular system, with FastAPI/.venv and Angular/node_modules> node test/from-code.mjs
import assert from 'node:assert/strict';
import { execFileSync, spawn } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { chromium } from 'playwright-core';

const windows = process.platform === 'win32';
const desktop = path.join(path.dirname(fileURLToPath(import.meta.url)), '..');
const system = process.env.PME_SYSTEM;
const python = path.join(system, 'FastAPI', '.venv', windows ? 'Scripts/python.exe' : 'bin/python');
const temp = fs.mkdtempSync(path.join(os.tmpdir(), 'pme-קוד-'));
const target = path.join(temp, 'program');
const data = path.join(temp, 'data', 'data');
const shots = path.join(desktop, 'test-output');
fs.mkdirSync(shots, { recursive: true });
const port = 9333;
const env = {
  ...process.env, PME_TARGET: target, PME_DATA_DIR: data,
  PME_BROWSER_ARGS: `--remote-debugging-port=${port}${windows ? '' : ' --no-sandbox'}`,
};
const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const setup = () => execFileSync(python, [path.join(desktop, 'from-code', 'setup.py')], { env, stdio: ['ignore', 'pipe', 'inherit'] }).toString();

const source = path.join(system, 'FastAPI', 'data', 'planmyevents.db');
assert.ok(!fs.existsSync(source), 'the test needs a system without data');
const seed = spawn(python, ['-X', 'utf8', path.join(desktop, 'test', 'seed.py'), path.join(desktop, '..', 'FastAPI'), source], { stdio: ['pipe', 'pipe', 'inherit'] });
await new Promise((resolve, reject) => {
  let text = '';
  seed.stdout.on('data', (d) => { text += d; if (text.includes('READY')) resolve(); });
  seed.on('exit', () => reject(new Error('seed failed')));
});

const first = setup();
assert.match(first, /הנתונים הועתקו: 1 אירועים, 1 מנות, 1 מוצרים/);
console.log('- built, data copied');

let command = [path.join(target, 'python', 'bin', 'python'), path.join(target, 'launcher.pyw')];
if (windows) {
  const link = execFileSync('powershell', ['-NoProfile', '-Command',
    "[Console]::OutputEncoding = [Text.Encoding]::UTF8; $l = (New-Object -ComObject Shell.Application).NameSpace([Environment]::GetFolderPath('Desktop')).ParseName('PlanMyEvents.lnk').GetLink; $l.Path; $l.Arguments"]).toString().trim().split(/\r?\n/);
  assert.match(link[0], /pythonw\.exe$/);
  assert.ok(link[1].includes('launcher.pyw'));
  command = [link[0], link[1].replaceAll('"', '')];
}
async function openProgram() {
  const program = spawn(command[0], [command[1]], { env, stdio: 'ignore' });
  const ended = new Promise((resolve) => program.once('exit', resolve));
  for (let i = 0; i < 120; i++) {
    try { return { browser: await chromium.connectOverCDP(`http://127.0.0.1:${port}`), ended }; } catch { await wait(500); }
  }
  throw new Error(`no window; ${fs.readFileSync(path.join(data, 'launcher.log'), 'utf8')}`);
}

const { browser, ended } = await openProgram();
const page = browser.contexts()[0].pages()[0];
await page.getByRole('heading', { name: 'לוח בקרה' }).waitFor({ timeout: 20_000 });
const origin = new URL(page.url()).origin;
await page.goto(`${origin}/products`);
await page.getByText('קמח שנשמר ברגע האחרון').first().waitFor({ timeout: 15_000 });
await page.waitForTimeout(500);
await page.screenshot({ path: path.join(shots, 'from-code.png') });
assert.equal((await fetch(`${origin}/api/products`)).status, 403);
assert.equal(await page.evaluate(() => fetch('/api/products', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ name: 'מוצר חדש' }) }).then((r) => r.status)), 201);
assert.equal(await page.evaluate(() => fetch('/api/events/1/waiter-pdf').then((r) => r.status)), 200);
console.log('- opened from the icon: screens, saving, PDF');

await wait(6000); // a window that ends within 5 seconds counts as passed on to another Edge process
const closing = await browser.newBrowserCDPSession();
await closing.send('Browser.close').catch(() => {});
assert.equal(await Promise.race([ended, wait(60_000).then(() => 'still running')]), 0);
await assert.rejects(fetch(`${origin}/api/health`));
console.log('- closing the window stops everything');

assert.match(setup(), /נשארו כמו שהם/);
const again = await openProgram();
const reopened = again.browser.contexts()[0].pages()[0];
await reopened.getByRole('heading', { name: 'לוח בקרה' }).waitFor({ timeout: 20_000 });
const names = await reopened.evaluate(() => fetch('/api/products').then((r) => r.text()));
assert.ok(names.includes('מוצר חדש'));
await wait(6000);
await (await again.browser.newBrowserCDPSession()).send('Browser.close').catch(() => {});
await again.ended;
console.log('- built again: the saved data stayed');

seed.stdin.end();
await new Promise((resolve) => seed.once('exit', resolve));
fs.rmSync(path.join(system, 'FastAPI', 'data'), { recursive: true, force: true, maxRetries: 10, retryDelay: 300 });
fs.rmSync(temp, { recursive: true, force: true, maxRetries: 10, retryDelay: 300 });
console.log('all good');
