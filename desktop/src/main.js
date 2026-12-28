// Desktop version of PlanMyEvents: starts the local server (Python, shipped with the program) and shows
// the screens in a window. Nothing here or in the screens needs internet, and other addresses are blocked.
const { app, BrowserWindow, Menu, dialog, ipcMain, session, shell } = require('electron');
const { spawn } = require('node:child_process');
const crypto = require('node:crypto');
const fs = require('node:fs');
const net = require('node:net');
const path = require('node:path');

if (process.env.PME_USER_DATA) app.setPath('userData', process.env.PME_USER_DATA); // tests only

const DATA_DIR = path.join(app.getPath('userData'), 'data');
const DATABASE = path.join(DATA_DIR, 'planmyevents.db');
const KEY = crypto.randomBytes(32).toString('hex');
const PREFERRED_PORT = 47821; // a steady address keeps the chosen theme between runs
const START_TIMEOUT = 90_000; // the first start after installing is slow while the antivirus checks files

const root = app.isPackaged ? path.join(process.resourcesPath, 'bundle') : path.join(__dirname, '..', '..');
const paths = app.isPackaged
  ? { python: path.join(root, 'python', 'python.exe'), backend: path.join(root, 'backend'), web: path.join(root, 'web') }
  : { python: process.env.PME_PYTHON, backend: path.join(root, 'FastAPI'), web: process.env.PME_WEB_DIR };

let origin = null;
let server = null;
let startWindow = null;
let mainWindow = null;
let stopping = false;

// ── local server ───────────────────────────────────────────────────────

function python(args, extraEnv) {
  // -E -s: a Python installed on this computer, or its settings, must not affect the program.
  return spawn(paths.python, ['-X', 'utf8', '-E', '-s', '-B', path.join(paths.backend, 'desktop_server.py'), ...args], {
    cwd: DATA_DIR,
    env: { ...process.env, PME_DATA_DIR: DATA_DIR, PME_WEB_DIR: paths.web, PME_KEY: KEY, ...extraEnv },
    windowsHide: true,
  });
}

function freePort(port) {
  return new Promise((resolve) => {
    const probe = net.createServer();
    probe.once('error', () => resolve(port ? freePort(0) : null));
    probe.listen(port, '127.0.0.1', () => {
      const found = probe.address().port;
      probe.close(() => resolve(found));
    });
  });
}

async function startServer() {
  fs.mkdirSync(DATA_DIR, { recursive: true });
  const port = await freePort(PREFERRED_PORT);
  origin = `http://127.0.0.1:${port}`;
  let lastWords = '';
  let ended = false;
  const child = python([], { PME_PORT: String(port) });
  server = child;
  child.stdout.resume();
  child.stderr.on('data', (text) => { lastWords = (lastWords + text).slice(-4000); });
  child.on('error', (error) => { ended = true; lastWords += String(error); });
  child.on('exit', () => {
    ended = true;
    if (server !== child) return;
    server = null;
    if (mainWindow && !stopping) serverDied();
  });

  const until = Date.now() + START_TIMEOUT;
  while (Date.now() < until) {
    if (ended) break;
    try {
      const answer = await fetch(`${origin}/api/health`, { headers: { 'x-pme-key': KEY } });
      if (answer.ok) return;
    } catch { /* not listening yet */ }
    await new Promise((resolve) => setTimeout(resolve, 150));
  }
  const log = path.join(DATA_DIR, 'startup-error.log');
  fs.writeFileSync(log, lastWords || 'no answer from the local server');
  await stopServer();
  throw new Error(`התוכנה לא הצליחה לעלות. הנתונים לא נפגעו. הפרטים נשמרו בקובץ ${log}`);
}

function stopServer() {
  const child = server;
  server = null;
  if (!child || child.exitCode !== null) return Promise.resolve();
  return new Promise((resolve) => {
    const force = setTimeout(() => child.kill(), 5000);
    child.once('exit', () => { clearTimeout(force); resolve(); });
    child.stdin.end(); // the server closes by itself when its stdin closes
  });
}

async function serverDied() {
  const { response } = await dialog.showMessageBox(mainWindow, {
    type: 'error', title: 'PlanMyEvents', message: 'התוכנה הפסיקה להגיב. הנתונים שנשמרו לא נפגעו.',
    buttons: ['הפעלה מחדש', 'סגירה'], defaultId: 0, cancelId: 1, noLink: true,
  });
  if (response === 0) app.relaunch();
  app.exit();
}

// ── bringing data from the previous system ─────────────────────────────

/** Database files of the previous system under Documents and Desktop, newest first. */
function findPrevious() {
  const places = process.env.PME_SEARCH_DIR ? [process.env.PME_SEARCH_DIR] : [app.getPath('documents'), app.getPath('desktop')];
  const found = [];
  const skip = new Set(['node_modules', '__pycache__', 'dist', 'venv']);
  const until = Date.now() + 4000;
  let level = places;
  for (let depth = 0; depth < 6 && level.length; depth++) {
    const next = [];
    for (const folder of level) {
      if (Date.now() > until) break;
      const file = path.join(folder, 'FastAPI', 'data', 'planmyevents.db');
      const times = [file, `${file}-wal`].map((f) => fs.statSync(f, { throwIfNoEntry: false })?.mtimeMs ?? 0);
      if (times[0]) found.push({ file, changed: Math.max(...times) });
      try {
        for (const entry of fs.readdirSync(folder, { withFileTypes: true })) {
          if (entry.isDirectory() && !entry.name.startsWith('.') && !skip.has(entry.name)) next.push(path.join(folder, entry.name));
        }
      } catch { /* a folder this user may not open */ }
    }
    level = next;
  }
  return found.sort((a, b) => b.changed - a.changed).slice(0, 5);
}

function importFrom(file) {
  fs.mkdirSync(DATA_DIR, { recursive: true });
  return new Promise((resolve) => {
    let output = '';
    const failed = { ok: false, message: 'העברת הנתונים לא הצליחה. הקובץ המקורי לא השתנה.' };
    const child = python(['--import', file]);
    child.stdout.setEncoding('utf8').on('data', (text) => { output += text; });
    child.stderr.resume();
    child.on('error', () => resolve(failed));
    child.on('close', () => {
      const line = output.split(/\r?\n/).find((l) => l.startsWith('RESULT '));
      resolve(line ? JSON.parse(line.slice(7)) : failed);
    });
  });
}

// ── windows ────────────────────────────────────────────────────────────

const icon = path.join(__dirname, 'icon.png');

function showStart(view) {
  startWindow = new BrowserWindow({
    width: 640, height: 560, resizable: false, maximizable: false, show: false, icon, title: 'PlanMyEvents',
    webPreferences: { preload: path.join(__dirname, 'start-preload.js') },
  });
  startWindow.setMenu(null);
  startWindow.once('ready-to-show', () => startWindow?.show());
  startWindow.on('closed', () => { startWindow = null; });
  return startWindow.loadFile(path.join(__dirname, 'start.html'), { hash: view });
}

function closeStart() {
  const old = startWindow;
  startWindow = null;
  old?.destroy();
}

async function openMain() {
  mainWindow = new BrowserWindow({ width: 1400, height: 900, minWidth: 900, minHeight: 600, show: false, icon, title: 'PlanMyEvents' });
  mainWindow.maximize();
  mainWindow.on('closed', () => { mainWindow = null; });
  mainWindow.webContents.on('will-prevent-unload', (event) => {
    // The event form has unsaved changes. A browser would ask; here the window has to.
    const choice = dialog.showMessageBoxSync(mainWindow, {
      type: 'warning', title: 'PlanMyEvents', message: 'יש שינויים שלא נשמרו. לצאת בלי לשמור?',
      buttons: ['חזרה לעריכה', 'יציאה בלי לשמור'], defaultId: 0, cancelId: 0, noLink: true,
    });
    if (choice === 1) event.preventDefault();
  });
  await mainWindow.loadURL(origin);
  closeStart();
}

async function startAndOpen() {
  try {
    await startServer();
    await openMain();
    return { ok: true };
  } catch (error) {
    if (stopping) return { ok: false };
    if (server && !mainWindow) { // the window was closed while the screens were still loading
      app.quit();
      return { ok: false };
    }
    if (!startWindow) await showStart('loading');
    startWindow?.webContents.send('start-failed', error.message);
    return { ok: false, message: error.message };
  }
}

/** Menu action: replace the present data with another copy. The present data is kept as a backup. */
async function importLater() {
  const { canceled, filePaths } = await dialog.showOpenDialog(mainWindow, {
    title: 'בחירת קובץ הנתונים או גיבוי', properties: ['openFile'], filters: [{ name: 'קובץ נתונים', extensions: ['db'] }],
  });
  if (canceled) return;
  const { response } = await dialog.showMessageBox(mainWindow, {
    type: 'warning', title: 'PlanMyEvents', message: 'כל הנתונים שבתוכנה יוחלפו בנתונים מהקובץ.',
    detail: 'הנתונים הנוכחיים יישמרו קודם כגיבוי.', buttons: ['ביטול', 'החלפת הנתונים'], defaultId: 0, cancelId: 0, noLink: true,
  });
  if (response !== 1) return;
  stopping = true;
  await stopServer();
  const result = await importFrom(filePaths[0]);
  stopping = false;
  try {
    await startServer();
    await mainWindow.loadURL(origin);
  } catch (error) {
    dialog.showErrorBox('PlanMyEvents', error.message);
    return;
  }
  dialog.showMessageBox(mainWindow, {
    type: result.ok ? 'info' : 'error', title: 'PlanMyEvents',
    message: result.ok ? `הנתונים הוחלפו: ${result.events} אירועים, ${result.dishes} מנות, ${result.products} מוצרים.` : result.message,
    buttons: ['אישור'],
  });
}

function buildMenu() {
  Menu.setApplicationMenu(Menu.buildFromTemplate([
    {
      label: 'קובץ',
      submenu: [
        { label: 'פתיחת תיקיית הגיבויים', click: () => { const f = path.join(DATA_DIR, 'backups'); fs.mkdirSync(f, { recursive: true }); shell.openPath(f); } },
        { label: 'העברת נתונים מקובץ…', click: importLater },
        { type: 'separator' },
        { label: 'יציאה', role: 'quit' },
      ],
    },
    {
      label: 'עריכה',
      submenu: [
        { label: 'ביטול', role: 'undo' }, { label: 'חזרה', role: 'redo' }, { type: 'separator' },
        { label: 'גזירה', role: 'cut' }, { label: 'העתקה', role: 'copy' }, { label: 'הדבקה', role: 'paste' }, { label: 'בחירת הכול', role: 'selectAll' },
      ],
    },
    {
      label: 'תצוגה',
      submenu: [
        { label: 'רענון', role: 'reload' },
        { label: 'הגדלה', role: 'zoomIn', accelerator: 'CmdOrCtrl+=' }, { label: 'הקטנה', role: 'zoomOut' }, { label: 'גודל רגיל', role: 'resetZoom' },
        { type: 'separator' }, { label: 'מסך מלא', role: 'togglefullscreen' },
      ],
    },
    {
      label: 'עזרה',
      submenu: [{
        label: 'אודות', click: () => dialog.showMessageBox(mainWindow, {
          type: 'info', title: 'PlanMyEvents', message: `PlanMyEvents, גרסה ${app.getVersion()}`,
          detail: `התוכנה עובדת בלי אינטרנט. הנתונים נשמרים במחשב הזה:\n${DATA_DIR}`, buttons: ['אישור'],
        }),
      }],
    },
  ]));
}

// ── life cycle ─────────────────────────────────────────────────────────

app.on('web-contents-created', (_event, contents) => {
  contents.setWindowOpenHandler(({ url }) => {
    if (!origin || !url.startsWith(`${origin}/`)) return { action: 'deny' };
    const { pathname, searchParams } = new URL(url);
    if (['docx', 'xlsx'].includes(searchParams.get('format')) || pathname.endsWith('/download')) {
      contents.downloadURL(url); // a file to save; a window would stay empty behind it
      return { action: 'deny' };
    }
    // Documents (PDF) open in their own window, with the viewer's print and save buttons.
    return { action: 'allow', overrideBrowserWindowOptions: { width: 1000, height: 900, icon, autoHideMenuBar: true, webPreferences: { plugins: true } } };
  });
  contents.on('will-navigate', (event, url) => {
    if (!origin || !url.startsWith(`${origin}/`)) event.preventDefault();
  });
});

if (!app.requestSingleInstanceLock()) {
  app.quit();
} else {
  app.on('second-instance', () => {
    const window = mainWindow ?? startWindow;
    if (window?.isMinimized()) window.restore();
    window?.focus();
  });

  app.whenReady().then(async () => {
    session.defaultSession.webRequest.onBeforeRequest((details, callback) => {
      const remote = /^(https?|wss?|ftp):/.test(details.url) && !(origin && details.url.startsWith(`${origin}/`));
      callback({ cancel: remote });
    });
    session.defaultSession.webRequest.onBeforeSendHeaders((details, callback) => {
      if (origin && details.url.startsWith(`${origin}/`)) details.requestHeaders['x-pme-key'] = KEY;
      callback({ requestHeaders: details.requestHeaders });
    });
    buildMenu();

    ipcMain.handle('find-previous', () => findPrevious());
    ipcMain.handle('pick-file', async () => {
      const result = await dialog.showOpenDialog(startWindow, {
        title: 'בחירת קובץ הנתונים או גיבוי', properties: ['openFile'], filters: [{ name: 'קובץ נתונים', extensions: ['db'] }],
      });
      return result.canceled ? null : result.filePaths[0];
    });
    ipcMain.handle('import', (_event, file) => importFrom(file));
    ipcMain.handle('open', () => startAndOpen());

    if (fs.existsSync(DATABASE)) {
      await showStart('loading');
      await startAndOpen();
    } else {
      await showStart('welcome');
    }
  });

  app.on('window-all-closed', () => app.quit());
  app.on('before-quit', () => { stopping = true; });
  app.on('will-quit', (event) => {
    if (!server) return;
    event.preventDefault();
    stopServer().finally(() => app.quit());
  });
}
