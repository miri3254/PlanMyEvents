"""The desktop icon of a program that was built from the code (setup.py): starts the local server without a
command window and shows the screens in a window of Edge, which is part of Windows. Closing it stops both."""
from __future__ import annotations

import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser

HERE = Path(__file__).resolve().parent
WINDOWS = os.name == "nt"
DATA_DIR = Path(os.environ.get("PME_DATA_DIR") or Path(os.environ.get("APPDATA", Path.home())) / "PlanMyEvents" / "data")
SESSION = DATA_DIR / "session.json"
PREFERRED_PORT = 47822  # a steady address keeps the chosen theme between runs
QUIET = 180  # an open screen asks the server for its state at least once a minute


def tell(message: str) -> None:
    if WINDOWS:
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, message, "PlanMyEvents", 0x10 | 0x100000 | 0x80000)
    else:
        print(message, file=sys.__stderr__)


def answers(port: int, key: str) -> bool:
    request = urllib.request.Request(f"http://127.0.0.1:{port}/api/health", headers={"x-pme-key": key})
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(request, timeout=2) as response:
            return response.status == 200
    except OSError:
        return False


def browser() -> str | None:
    if not WINDOWS:
        return shutil.which("google-chrome")
    for place in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"):
        for name in (r"Microsoft\Edge\Application\msedge.exe", r"Google\Chrome\Application\chrome.exe"):
            file = Path(os.environ.get(place, "")) / name
            if file.is_file():
                return str(file)
    return None


def open_window(port: int, key: str) -> subprocess.Popen | None:
    address = f"http://127.0.0.1:{port}/open?key={key}"
    program = browser()
    if program is None:
        webbrowser.open(address)
        return None
    return subprocess.Popen([program, f"--app={address}", f"--user-data-dir={DATA_DIR.parent / 'window'}",
                             "--no-first-run", "--no-default-browser-check", "--disable-background-mode",
                             "--start-maximized", *os.environ.get("PME_BROWSER_ARGS", "").split()])


def free_port() -> int:
    for port in (PREFERRED_PORT, 0):
        with socket.socket() as probe:
            try:
                probe.bind(("127.0.0.1", port))
                return probe.getsockname()[1]
            except OSError:
                continue
    raise OSError("no free port")


def main() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    try:
        running = json.loads(SESSION.read_text())
    except (OSError, ValueError):
        running = None
    if running and answers(running["port"], running["key"]):
        open_window(running["port"], running["key"])  # already open: one more window on the same server
        return

    # Without a command window there is no output, and the server expects one.
    sys.stdout = sys.stderr = open(DATA_DIR / "launcher.log", "w", encoding="utf-8", buffering=1)
    port, key = free_port(), secrets.token_urlsafe(32)
    os.environ.update(PME_DATA_DIR=str(DATA_DIR), PME_WEB_DIR=str(HERE / "web"), PME_KEY=key)
    os.chdir(DATA_DIR)
    sys.path.insert(0, str(HERE / "backend"))
    import desktop_server
    import uvicorn

    if not desktop_server.DATABASE.is_file():
        desktop_server.create_empty_database()
    app = desktop_server.build_app()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning", access_log=False))

    def window():
        until = time.monotonic() + 90
        while not server.started and time.monotonic() < until and not server.should_exit:
            time.sleep(0.1)
        if server.started:
            SESSION.write_text(json.dumps({"port": port, "key": key}))
            process = open_window(port, key)
            if process:
                began = time.monotonic()
                process.wait()
                # Edge normally ends with its last window. When it ends at once it passed the window on to
                # another process, and the server then stays as long as the screens still ask it something.
                if time.monotonic() - began > 5:
                    server.should_exit = True
                    return
            while time.monotonic() - app.last_request < QUIET:
                time.sleep(2)
        server.should_exit = True

    threading.Thread(target=window, daemon=True).start()
    try:
        server.run()
    finally:
        SESSION.unlink(missing_ok=True)
    if not server.started:
        raise RuntimeError("the local server did not start")


if __name__ == "__main__":
    try:
        main()
    except BaseException as error:
        if isinstance(error, SystemExit) and not error.code:
            raise
        import traceback
        traceback.print_exc()
        tell(f"התוכנה לא הצליחה לעלות. הנתונים לא נפגעו.\nהפרטים נשמרו בקובץ {DATA_DIR / 'launcher.log'}")
