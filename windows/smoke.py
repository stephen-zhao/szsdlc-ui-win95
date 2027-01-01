"""Put a built setup program through a person's life with it, on a real Windows.

    uv run --no-sync --with distlib python windows/smoke.py dist/szsdlc-ui-win95-setup-1.2.3.exe

Installs it, runs it against a project kept in a git repository, has an agent
(the tests' stand-in for Claude Code) draft in it, upgrades over the running
copy, quits, and uninstalls while it runs. It installs for real,
for the current user, so it is for CI or a throwaway machine: it refuses to
start where the app is already installed.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

import szsdlc_ui_win95
from szsdlc_ui_win95.agent_setup import settings_file
from szsdlc_ui_win95.desktop import Instance, data_dir, wait_for

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from stub_program import make_program  # noqa: E402

APP = "szsdlc-ui-win95"
SILENT = ["/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"]


def step(text: str) -> None:
    print(f"== {text}", flush=True)


def check(ok, what: str) -> None:
    if not ok:
        raise SystemExit(f"FAILED: {what}")
    print(f"   ok: {what}", flush=True)


def run(*command, timeout: int = 300, **kwargs) -> None:
    done = subprocess.run([str(c) for c in command], timeout=timeout, capture_output=True, text=True, check=False, **kwargs)
    if done.returncode != 0:
        raise SystemExit(f"FAILED: {command[0]} exited {done.returncode}\n{done.stdout}\n{done.stderr}")


def recorded_project(folder: Path) -> Path:
    """A project kept in a git repository, which szsdlc has recorded; returns the repository."""
    made, code, bare = folder / "made", folder / "code", folder / "tracker.git"
    made.mkdir()
    szsdlc = [sys.executable, "-m", "szsdlc.cli"]
    git = ["git", "-c", "user.name=smoke", "-c", "user.email=smoke@example.org", "-c", "init.defaultBranch=main"]
    run(*szsdlc, "init", "--name", "smoke", cwd=made)
    run(*git, "init", "-q", cwd=made)
    run(*git, "add", "-A", cwd=made)
    run(*git, "commit", "-q", "-m", "a project", cwd=made)
    run(*git, "clone", "-q", "--bare", made, bare)
    (code / ".claude").mkdir(parents=True)
    (code / ".claude" / "settings.json").write_text(json.dumps(
        {"env": {"SZSDLC_BACKEND": "git", "SZSDLC_BACKEND_GIT_URL": bare.as_uri()}}), encoding="utf-8")
    run(*szsdlc, "list", cwd=code)  # clones it, and records it
    return bare


class Installed:
    """The app as this script installed it."""

    def __init__(self) -> None:
        self.folder = Path(os.environ["LOCALAPPDATA"]) / "Programs" / APP
        self.program = self.folder / f"{APP}.exe"
        self.shortcut = Path(os.environ["APPDATA"]) / "Microsoft/Windows/Start Menu/Programs/szsdlc Viewer.lnk"

    def start(self) -> tuple[subprocess.Popen, Instance]:
        process = subprocess.Popen([str(self.program), "--no-browser"])
        running = wait_for(lambda: Instance.read(data_dir()) or process.poll() is not None, 120)
        check(isinstance(running, Instance), "it starts and answers")
        return process, running


def ask(running: Instance, path: str, body: dict | None = None):
    request = urllib.request.Request(running.url + path, data=None if body is None else json.dumps(body).encode(),
                                     headers={"X-Viewer-Token": running.token, "Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=60) as response:
        return json.loads(response.read())


def console_windows() -> dict[int, str]:
    """Every console window a person could see now, by its handle."""
    import ctypes
    from ctypes import wintypes

    user32, found = ctypes.WinDLL("user32"), {}

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def look(window, _):
        name, title = ctypes.create_unicode_buffer(256), ctypes.create_unicode_buffer(256)
        user32.GetClassNameW(wintypes.HWND(window), name, 256)
        if user32.IsWindowVisible(wintypes.HWND(window)) and name.value in (
                "ConsoleWindowClass", "CASCADIA_HOSTING_WINDOW_CLASS"):
            user32.GetWindowTextW(wintypes.HWND(window), title, 256)
            found[window] = title.value or "(no title)"
        return True

    user32.EnumWindows(look, 0)
    return found


class Watch:
    """The console windows that opened while it was watching."""

    def __enter__(self) -> Watch:
        self.opened, self._before, self._done = {}, console_windows(), threading.Event()
        self._thread = threading.Thread(target=self._look, daemon=True)
        self._thread.start()
        return self

    def _look(self) -> None:
        while not self._done.wait(0.05):
            self.opened.update({w: t for w, t in console_windows().items() if w not in self._before})

    def __exit__(self, *_) -> None:
        self._done.set()
        self._thread.join()


def drafts(app: Installed, pid: str, work: Path) -> None:
    """A turn in the installed app, against a stand-in for Claude Code on this computer."""
    with Watch() as watch:  # or seeing none would mean nothing
        subprocess.run([sys.executable, "-c", "import time; time.sleep(3)"], check=True,
                       creationflags=subprocess.CREATE_NEW_CONSOLE)
    check(watch.opened, "a console window is noticed when one opens")

    (work / "stand-in").mkdir()
    program = make_program(work / "stand-in")
    settings_file(data_dir()).write_text(f"[targets.'the stand-in']\nkind = 'local'\nclaude = '{program}'\n", encoding="utf-8")
    process, running = app.start()
    check(wait_for(lambda: ask(running, "api/meta")["agentic"], 60), "agentic actions are on")
    ref = ask(running, f"api/p/{pid}/capture", {"text": "drafted by the smoke test"})["result"]["id"]
    with Watch() as watch:
        out = ask(running, f"api/p/{pid}/entities/{ref}/assist/refine", {"note": "!slow"})
    check(out["draft"]["items"], "an agent drafts in the installed app")
    check(not watch.opened, f"with no console window ({', '.join(watch.opened.values()) or 'none'})")
    run(app.program, "--quit", timeout=60)
    check(ended(process), "and it quits")

    right = settings_file(data_dir()).read_text(encoding="utf-8")
    settings_file(data_dir()).write_text("[targets.box]\nkind = 'ssh'\n", encoding="utf-8")
    process, running = app.start()
    log = data_dir() / "viewer.log"
    check(wait_for(lambda: "needs a host" in log.read_text(encoding="utf-8"), 60), "a wrong file is said in the log")
    check(not ask(running, "api/meta")["agentic"], "and the viewer runs without agentic actions")
    settings_file(data_dir()).write_text(right, encoding="utf-8")
    run(app.program, "--quit", timeout=60)
    check(ended(process), "and it quits")


def ended(process: subprocess.Popen) -> bool:
    return wait_for(lambda: process.poll() is not None, 30)


def smoke(setup: Path, work: Path) -> None:
    app = Installed()
    print(f"   the setup program is {setup.stat().st_size / 1e6:.1f} MB", flush=True)
    check(not app.folder.exists() and not data_dir().exists(), "nothing of the app is here yet")

    step("a project kept in a git repository, recorded by szsdlc")
    bare = recorded_project(work)

    step("install")
    run(setup, *SILENT, f"/LOG={work / 'install.log'}")
    check(app.program.is_file(), "the program is there")
    check(app.shortcut.is_file(), "the Start menu has it")

    step("run")
    process, running = app.start()
    check(ask(running, "api/meta")["version"] == szsdlc_ui_win95.__version__, "it is this version")
    check(ask(running, "api/projects/skipped") == [], "no project was skipped")
    projects = {p["backend"]["kind"]: p for p in ask(running, "api/projects")}
    check("git" in projects, f"the project in a git repository opened (opened: {', '.join(projects)})")
    check(projects["git"]["update_warning"] is None, "and git brought it up to date")
    pid = projects["git"]["id"]
    ask(running, f"api/p/{pid}/capture", {"text": "captured by the smoke test"})
    check(ask(running, f"api/p/{pid}/send", {})["sent"], "an idea is captured and sent")
    kept = subprocess.run(["git", "-C", str(bare), "log", "--oneline", "main"], capture_output=True, text=True, check=True)
    check(len(kept.stdout.splitlines()) == 2, "and the repository has it")
    run(app.program, "--no-browser", timeout=60)
    check(process.poll() is None, "a second launch leaves the first running")

    step("agentic actions")
    run(app.program, "--quit", timeout=60)
    check(ended(process), "it quits")
    drafts(app, pid, work)

    step("upgrade over the running copy")
    process, _ = app.start()
    stale = app.folder / "_internal" / "from-the-old-version.txt"
    stale.write_text("x", encoding="utf-8")
    run(setup, *SILENT, f"/LOG={work / 'upgrade.log'}")
    check(ended(process), "the running copy was stopped")
    check(app.program.is_file() and not stale.exists(), "the program was replaced, with nothing left of the old one")

    step("quit")
    process, running = app.start()
    check(wait_for(lambda: ask(running, "api/meta")["agentic"], 60), "agentic actions are on, as before the upgrade")
    run(app.program, "--quit", timeout=60)
    check(ended(process) and process.returncode == 0, "it quits when asked")

    step("uninstall while it runs")
    process, _ = app.start()
    run(app.folder / "unins000.exe", *SILENT, f"/LOG={work / 'uninstall.log'}")
    # The uninstaller carries on from a copy of itself, so it can still be busy.
    check(wait_for(lambda: not app.folder.exists(), 60), "the program is gone")
    check(ended(process), "the running copy was stopped")
    check(not app.shortcut.exists(), "the Start menu entry is gone")
    kept = (data_dir() / "viewer.log", settings_file(data_dir()), bare)
    check(all(path.exists() for path in kept), "the person's own files are still there")


def main() -> None:
    setup = Path(sys.argv[1]).resolve()
    # In full: CI's temporary folder is spelt with a short name (RUNNER~1), and
    # szsdlc does not match its record of a clone against another spelling yet.
    work = Path(tempfile.mkdtemp(prefix="smoke-")).resolve()
    os.environ["CLAUDE_CONFIG_DIR"] = str(work / "claude")  # szsdlc's records, for everything started from here
    try:
        smoke(setup, work)
        log = (data_dir() / "viewer.log").read_text(encoding="utf-8")
        check("Traceback" not in log, "the app's log holds no error")
        print("The setup program works.")
    finally:
        for path in (*sorted(work.glob("*.log")), data_dir() / "viewer.log"):
            if path.is_file():
                print(f"\n---- {path.name}\n{path.read_text(encoding='utf-8', errors='replace')[-6000:]}")


if __name__ == "__main__":
    main()
