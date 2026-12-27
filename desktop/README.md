# PlanMyEvents, desktop version

A Windows program that runs the whole system on one computer, without internet, without Python or Node
installed and without a command line. It lives on the branch `desktop-app`, a full copy of the code; the
regular system on `main` is not affected.

| Part | What it does |
|---|---|
| `src/main.js` | Window (Electron): starts the local server, menu, PDF windows, blocks every outside address |
| `src/start.*` | First start: bring the data of the previous system, choose a file, or start empty |
| `../FastAPI/desktop_server.py` | Serves the API and the screens from one local address; `--import FILE` copies data |
| `scripts/bundle.mjs` | Gathers Python for Windows, the server and the built screens into `bundle/` |
| `test/e2e.mjs` | Goes through the program as a user would |

- Data: `%APPDATA%\PlanMyEvents\data\planmyevents.db`, backups beside it in `backups`. Installing a newer
  version or removing the program leaves this folder as it is; a newer version upgrades the data by itself.
- Installer: every push to `desktop-app` builds it on Windows, installs it, tests it with internet blocked and
  keeps it in a draft release (`.github/workflows/desktop.yml`), once per `version` in `package.json`.
- Changes made on `main` arrive here with `git merge origin/main`.
- Receipt scanning (OCR and a separate AI program) is not included; no screen opens it on `main` either.
- The installer is not signed, so Windows shows a warning the first time.

## Without the installer

On a computer that already runs the regular system, `from-code/setup.py` builds the program from the code with
what is installed there and downloads nothing. The window is Edge, which is part of Windows. It copies the
present data once, puts an icon on the desktop, and uses the same data folder as the installer. It needs the
Python that the regular system was installed with to stay on the computer. From the folder of the regular system:

    git fetch origin desktop-app
    git worktree add ..\PlanMyEvents-Desktop desktop-app
    FastAPI\.venv\Scripts\python.exe ..\PlanMyEvents-Desktop\desktop\from-code\setup.py

To update: close the program, `git -C ..\PlanMyEvents-Desktop pull`, and run the last line again.

## Building the installer locally

On Windows, with Node 22 and Python 3.11: `npm ci && npm run build` in `Angular`, then
`npm ci && npm run dist` here. The installer is written to `out/`.
