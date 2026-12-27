// Gathers everything the program needs into desktop/bundle: Python for Windows with the server's packages,
// the server itself, and the built screens (run `npm run build` in Angular first). Works on Windows and Linux.
// Needs Python 3.11 with pip on the building computer: PME_BUILD_PYTHON, or `python`.
import { execFileSync } from 'node:child_process';
import crypto from 'node:crypto';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const PYTHON = {
  url: 'https://api.nuget.org/v3-flatcontainer/python/3.11.9/python.3.11.9.nupkg',
  sha256: '9283876d58c017e0e846f95b490da3bca0fc0a6ee1134b2870677cfb7eec3c67',
};

const desktop = path.join(path.dirname(fileURLToPath(import.meta.url)), '..');
const repo = path.join(desktop, '..');
const bundle = path.join(desktop, 'bundle');
const buildPython = process.env.PME_BUILD_PYTHON || 'python';
const run = (args) => execFileSync(buildPython, args, { stdio: 'inherit' });

fs.rmSync(bundle, { recursive: true, force: true });
fs.mkdirSync(bundle, { recursive: true });

const web = process.env.PME_WEB_DIR || path.join(repo, 'Angular', 'dist', 'PlanMyEvents', 'browser');
const page = fs.readFileSync(path.join(web, 'index.html'), 'utf8');
if (/https?:\/\//.test(page)) throw new Error('index.html loads something from the internet');
fs.cpSync(web, path.join(bundle, 'web'), { recursive: true });

const backend = path.join(bundle, 'backend');
const skip = (from) => path.basename(from) !== '__pycache__';
for (const name of ['app', 'alembic']) fs.cpSync(path.join(repo, 'FastAPI', name), path.join(backend, name), { recursive: true, filter: skip });
fs.copyFileSync(path.join(repo, 'FastAPI', 'desktop_server.py'), path.join(backend, 'desktop_server.py'));

const temp = fs.mkdtempSync(path.join(os.tmpdir(), 'pme-'));
const file = path.join(temp, 'python.zip');
fs.writeFileSync(file, Buffer.from(await (await fetch(PYTHON.url)).arrayBuffer()));
const sha = crypto.createHash('sha256').update(fs.readFileSync(file)).digest('hex');
if (sha !== PYTHON.sha256) throw new Error(`unexpected Python download: ${sha}`);
run(['-m', 'zipfile', '-e', file, path.join(temp, 'python')]);
const python = path.join(bundle, 'python');
fs.cpSync(path.join(temp, 'python', 'tools'), python, { recursive: true });
fs.rmSync(temp, { recursive: true, force: true });
for (const extra of ['include', 'libs', 'Tools', 'Scripts', 'Lib/test', 'Lib/idlelib', 'Lib/tkinter', 'Lib/turtledemo', 'Lib/ensurepip', 'Lib/lib2to3', 'Lib/site-packages']) {
  fs.rmSync(path.join(python, extra), { recursive: true, force: true });
}

const packages = path.join(python, 'Lib', 'site-packages');
run(['-m', 'pip', 'install', '--quiet', '--disable-pip-version-check', '--no-deps', '--no-compile', '--only-binary=:all:',
  '--platform', 'win_amd64', '--python-version', '3.11', '--implementation', 'cp',
  '--target', packages, '-r', path.join(repo, 'FastAPI', 'requirements-desktop.txt')]);
fs.rmSync(path.join(packages, 'bin'), { recursive: true, force: true });

// Compiled ahead, because the program never writes into its own folder. The version must match the shipped Python.
const compiler = process.platform === 'win32' ? path.join(python, 'python.exe') : buildPython;
const version = execFileSync(compiler, ['-c', 'import sys; print("%d.%d" % sys.version_info[:2])']).toString().trim();
if (version !== '3.11') throw new Error(`compiling needs Python 3.11, found ${version}`);
execFileSync(compiler, ['-m', 'compileall', '-q', '-j', '0', '--invalidation-mode', 'unchecked-hash', python, backend], { stdio: 'inherit' });
console.log('bundle is ready');
