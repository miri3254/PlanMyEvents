"""Builds the desktop program on this computer from the code, with what the regular system already installed.
Nothing is downloaded. Run it with the Python of the regular system, from any folder:

    FastAPI\\.venv\\Scripts\\python.exe ..\\PlanMyEvents-Desktop\\desktop\\from-code\\setup.py

Running it again after `git pull` updates the program and leaves its data as it is.
"""
from __future__ import annotations

import importlib.metadata as metadata
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

WINDOWS = os.name == "nt"
HERE = Path(__file__).resolve().parent
CODE = HERE.parents[1]
SYSTEM = Path(sys.prefix).resolve().parents[1]  # <system>/FastAPI/.venv
TARGET = Path(os.environ.get("PME_TARGET") or Path(os.environ.get("LOCALAPPDATA", Path.home())) / "Programs" / "PlanMyEvents-from-code")
DATA_DIR = Path(os.environ.get("PME_DATA_DIR") or Path(os.environ.get("APPDATA", Path.home())) / "PlanMyEvents" / "data")
NOT_NEEDED = {"paddleocr", "paddlepaddle", "numpy"}  # receipt scanning, which no screen opens


def stop(message: str) -> None:
    sys.exit(f"\nלא הושלם: {message}")


def build_screens() -> Path:
    angular, modules = CODE / "Angular", CODE / "Angular" / "node_modules"
    installed = SYSTEM / "Angular" / "node_modules"
    if not modules.exists():
        if not (installed / "@angular" / "build").is_dir():
            stop(f"לא נמצאה התיקייה {installed}. יש להריץ npm.cmd install בתיקיית Angular של המערכת.")
        if WINDOWS:
            subprocess.run(["cmd", "/c", "mklink", "/J", str(modules), str(installed)], check=True, stdout=subprocess.DEVNULL)
        else:
            modules.symlink_to(installed, target_is_directory=True)
    node = shutil.which("node") or stop("Node לא נמצא במחשב.")
    ng = modules / "@angular" / "cli" / "bin" / "ng.js"
    done = subprocess.run([node, str(ng), "build"], cwd=angular, env={**os.environ, "NG_CLI_ANALYTICS": "false"})
    if done.returncode:
        stop("בניית המסכים נכשלה. השגיאה מופיעה למעלה.")
    return angular / "dist" / "PlanMyEvents" / "browser"


def normal(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def packages() -> list[metadata.Distribution]:
    """What the server needs, out of everything that is installed for the regular system."""
    lines = (CODE / "FastAPI" / "requirements.txt").read_text(encoding="utf-8").splitlines()
    waiting = [m.group() for line in lines if (m := re.match(r"[A-Za-z0-9][\w.-]*", line.strip()))]
    found: dict[str, metadata.Distribution | None] = {}
    while waiting:
        name = normal(waiting.pop())
        if name in found or name in NOT_NEEDED:
            continue
        try:
            found[name] = metadata.distribution(name)
        except metadata.PackageNotFoundError:
            found[name] = None  # for another system or Python version; a real lack shows in the check below
            continue
        for need in found[name].requires or []:
            if "extra ==" not in need:
                waiting.append(re.match(r"[A-Za-z0-9][\w.-]*", need).group())
    return [d for d in found.values() if d]


def build_program(web: Path, new: Path) -> Path:
    shutil.rmtree(new, ignore_errors=True)
    skip = shutil.ignore_patterns("__pycache__")
    for name in ("app", "alembic"):
        shutil.copytree(CODE / "FastAPI" / name, new / "backend" / name, ignore=skip)
    shutil.copy2(CODE / "FastAPI" / "desktop_server.py", new / "backend")
    shutil.copytree(web, new / "web")
    for name in ("launcher.pyw", "icon.ico"):
        shutil.copy2(HERE / name, new)
    subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(new / "python")], check=True)
    libraries = new / "python" / ("Lib" if WINDOWS else f"lib/python{sys.version_info[0]}.{sys.version_info[1]}") / "site-packages"
    for distribution in packages():
        for file in distribution.files or []:
            if ".." in file.parts or "__pycache__" in file.parts:
                continue  # command line helpers, not used here
            source = Path(distribution.locate_file(file))
            if source.is_file():
                (libraries / file).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, libraries / file)
    return new


def python_of(program: Path, windowed: bool = False) -> Path:
    return program / "python" / (("Scripts/pythonw.exe" if windowed else "Scripts/python.exe") if WINDOWS else "bin/python")


def check(program: Path) -> None:
    """The copied packages are enough: load the whole server in the new program, on a temporary folder."""
    import tempfile
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        done = subprocess.run([str(python_of(program)), "-X", "utf8", "-c", "import desktop_server; desktop_server.build_app()"],
                              cwd=folder, env={**os.environ, "PYTHONPATH": str(program / "backend"), "PME_DATA_DIR": folder})
    if done.returncode:
        stop("חסר רכיב להפעלת התוכנה. השגיאה מופיעה למעלה.")


def replace(new: Path) -> None:
    old = TARGET.with_name(TARGET.name + ".old")
    shutil.rmtree(old, ignore_errors=True)
    try:
        if TARGET.exists():
            TARGET.rename(old)
        new.rename(TARGET)
    except OSError:
        if not TARGET.exists() and old.exists():
            old.rename(TARGET)
        stop("התוכנה פתוחה כרגע. יש לסגור אותה ולהריץ שוב.")
    shutil.rmtree(old, ignore_errors=True)


def system_database() -> Path:
    """Where the regular system keeps its data: the usual file, unless its .env names another one."""
    env = SYSTEM / "FastAPI" / ".env"
    if env.is_file():
        for line in env.read_text(encoding="utf-8", errors="replace").splitlines():
            if m := re.match(r"\s*DATABASE_URL\s*=\s*[\"']?sqlite:///([^\"'\s][^\"']*)", line):
                return (SYSTEM / "FastAPI" / m.group(1).strip()).resolve()
    return SYSTEM / "FastAPI" / "data" / "planmyevents.db"


def bring_data() -> None:
    if (DATA_DIR / "planmyevents.db").is_file():
        print("\nהנתונים שכבר נמצאים בתוכנה נשארו כמו שהם.")
        return
    source = system_database()
    if not source.is_file():
        print(f"\nלא נמצאו נתונים ב-{source}. התוכנה תיפתח ריקה.")
        return
    done = subprocess.run([str(python_of(TARGET)), "-X", "utf8", str(TARGET / "backend" / "desktop_server.py"), "--import", str(source)],
                          env={**os.environ, "PME_DATA_DIR": str(DATA_DIR)}, capture_output=True, encoding="utf-8")
    line = next((l for l in done.stdout.splitlines() if l.startswith("RESULT ")), None)
    result = json.loads(line[7:]) if line else {"ok": False, "message": done.stderr[-2000:]}
    if not result["ok"]:
        stop(f"הנתונים לא הועברו, והמקור לא השתנה. {result['message']}")
    print(f"\nהנתונים הועתקו: {result['events']} אירועים, {result['dishes']} מנות, {result['products']} מוצרים, {result['tools']} כלים.")


def add_icon() -> None:
    # WScript.Shell only makes the file: it fails on Hebrew in a path where Windows is set to another
    # language. Shell.Application, which writes the details, does not.
    script = ("$ErrorActionPreference = 'Stop'; $folder = [Environment]::GetFolderPath('Desktop'); "
              "$file = Join-Path $folder 'PlanMyEvents.lnk'; "
              "if (-not (Test-Path $file)) { [Environment]::CurrentDirectory = $folder; "
              "$l = (New-Object -ComObject WScript.Shell).CreateShortcut('PlanMyEvents.lnk'); "
              "$l.TargetPath = \"$env:WINDIR\\explorer.exe\"; $l.Save(); if (-not (Test-Path $file)) { throw $file } }; "
              "$l = (New-Object -ComObject Shell.Application).NameSpace($folder).ParseName('PlanMyEvents.lnk').GetLink; "
              "$l.Path = $env:PME_EXE; $l.Arguments = '\"' + $env:PME_LAUNCHER + '\"'; "
              "$l.WorkingDirectory = $env:PME_FOLDER; $l.SetIconLocation($env:PME_ICON, 0); $l.Save($file)")
    subprocess.run(["powershell", "-NoProfile", "-Command", script], check=True, env={
        **os.environ, "PME_EXE": str(python_of(TARGET, windowed=True)), "PME_LAUNCHER": str(TARGET / "launcher.pyw"),
        "PME_ICON": str(TARGET / "icon.ico"), "PME_FOLDER": str(TARGET)})


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    if sys.prefix == sys.base_prefix or not (SYSTEM / "Angular").is_dir():
        stop("יש להריץ עם הפייתון של המערכת: FastAPI\\.venv\\Scripts\\python.exe")
    if "WindowsApps" in sys.base_prefix:
        stop("הפייתון הותקן מחנות Microsoft, והוא שומר קבצים במקום שתוכנות אחרות לא רואות.")
    print("בונה את המסכים. זה לוקח כדקה או שתיים.", flush=True)
    web = build_screens()
    print("\nמרכיב את התוכנה.", flush=True)
    new = build_program(web, TARGET.with_name(TARGET.name + ".new"))
    check(new)
    replace(new)
    bring_data()
    if WINDOWS:
        try:
            add_icon()
        except subprocess.CalledProcessError:
            stop(f"התוכנה מוכנה, אבל לא נוצר אייקון על שולחן העבודה. אפשר לפתוח אותה מהקובץ {TARGET / 'launcher.pyw'}")
    print("\nהתוכנה מוכנה. האייקון PlanMyEvents נמצא על שולחן העבודה.")


if __name__ == "__main__":
    main()
