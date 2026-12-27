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
  keeps it in a draft release (`.github/workflows/desktop.yml`). Raise `version` in `package.json` for a new one.
- Changes made on `main` arrive here with `git merge origin/main`.
- Receipt scanning (OCR and a separate AI program) is not included; no screen opens it on `main` either.
- The installer is not signed, so Windows shows a warning the first time.

Local build on Windows, with Node 22 and Python 3.11: `npm ci && npm run build` in `Angular`, then
`npm ci && npm run dist` here. The installer is written to `out/`.
