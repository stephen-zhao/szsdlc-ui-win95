"""The viewer as a desktop app: started from a shortcut, with no console, one copy at a time.

What the Windows installer runs. It serves every project sdlc store szsdlc has
recorded, as a bare `szsdlc-ui-win95` does, and opens the browser at it. A
second launch opens the browser at the copy already running.

Its files live in one per-user folder (`data_dir`):

- `viewer.lock`: held by the running copy for as long as it runs. The operating
  system drops the lock when the process ends, however it ends, so a crash
  never blocks the next launch.
- `instance.json`: where the running copy is (`url`, `token`, `pid`), written
  once it is listening.
- `viewer.log`: what a console would have shown.
- `agents.toml`: where agentic actions (✦) run, in the form `--agent-config`
  takes. They are off without it.
- `told.txt`: the last version mismatch the tray told of (`tray.py`).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from dataclasses import asdict, dataclass
from pathlib import Path

import szsdlc

from . import __version__
from .agent import AgentError, connect
from .registry import Registry
from .server import Server, make_server
from .tray import Tray

APP = "szsdlc-ui-win95"
#: Tried first, so the page keeps one address: a browser stores its settings per
#: address, port included. Not the command's 8095, so both can run at once.
PORT = 8096
#: Opening the recorded projects can fetch repositories, so a first launch can take a while.
START_TIMEOUT = 120.0
STOP_TIMEOUT = 30.0
LOG_LIMIT = 1_000_000

# The viewer is on this computer: a configured proxy has no part in reaching it.
_local = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def data_dir() -> Path:
    """The app's per-user folder: under %LOCALAPPDATA% on Windows."""
    base = os.environ.get("LOCALAPPDATA")
    return (Path(base) if base else Path.home() / ".local" / "state") / APP


def log_to_file(folder: Path) -> None:
    """Send output to `viewer.log` when there is no console to show it.

    A windowed program has no stdout or stderr at all (both are None), and the
    first thing printed would fail.
    """
    if sys.stdout is not None and sys.stderr is not None:
        return
    path = folder / "viewer.log"
    full = path.is_file() and path.stat().st_size > LOG_LIMIT
    log = open(path, "w" if full else "a", encoding="utf-8", errors="replace", buffering=1)  # open for the process's life
    sys.stdout = sys.stdout or log
    sys.stderr = sys.stderr or log


class Lock:
    """An exclusive lock on a file, held until released or the process ends."""

    def __init__(self, path: Path):
        self.path = path
        self._handle = None

    def acquire(self) -> bool:
        """Take the lock; False when another process holds it."""
        handle = open(self.path, "a+b")  # kept open while the lock is held
        try:
            if sys.platform == "win32":
                import msvcrt

                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            handle.close()
            return False
        self._handle = handle
        return True

    def release(self) -> None:
        if self._handle is not None:
            self._handle.close()  # closing the file drops its lock
            self._handle = None


@dataclass(frozen=True)
class Instance:
    """Where a running copy is."""

    url: str
    token: str
    pid: int

    @staticmethod
    def file(folder: Path) -> Path:
        return folder / "instance.json"

    def write(self, folder: Path) -> None:
        path = self.file(folder)
        part = path.with_suffix(".part")
        part.unlink(missing_ok=True)
        # Readable by its owner alone: the token is what lets a request write.
        with open(os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as f:
            json.dump(asdict(self), f)
        os.replace(part, path)  # whole or not at all, for a second launch reading it

    @classmethod
    def read(cls, folder: Path) -> Instance | None:
        """The copy recorded in `folder`, if there is one and it is still answering."""
        try:
            data = json.loads(cls.file(folder).read_text(encoding="utf-8"))
            found = cls(str(data["url"]), str(data["token"]), int(data["pid"]))
        except (OSError, ValueError, KeyError, TypeError):
            return None
        return found if found.answers() else None

    def answers(self) -> bool:
        """Whether this copy is the one at `url`.

        Its page carries its launch token, so finding the token there tells it
        from any other program that has the port now, without sending it the token.
        """
        try:
            with _local.open(self.url, timeout=5) as page:
                return bool(self.token) and self.token.encode() in page.read(1_000_000)
        except (OSError, ValueError):
            return False

    def quit(self) -> None:
        request = urllib.request.Request(f"{self.url}api/quit", data=b"{}", method="POST",
                                         headers={"X-Viewer-Token": self.token, "Content-Type": "application/json"})
        with _local.open(request, timeout=10):
            pass


def wait_for(check, timeout: float):
    """The first true answer from `check`, or its last one once `timeout` seconds have passed."""
    deadline = time.monotonic() + timeout
    while not (found := check()) and time.monotonic() < deadline:
        time.sleep(0.1)
    return found


def listen(registry: Registry) -> Server:
    """A server on the usual port, or on any free one when that is taken."""
    try:
        return make_server(registry, port=PORT, can_quit=True)
    except OSError:
        return make_server(registry, port=0, can_quit=True)


def show_running(folder: Path, browser: bool) -> int:
    """Another copy holds the lock: open the browser at it, once it is up."""
    running = wait_for(lambda: Instance.read(folder), START_TIMEOUT)
    if running is None:
        print(f"{APP}: another copy is running but does not answer", file=sys.stderr)
        return 1
    print(f"{APP}: already running at {running.url}")
    if browser:
        webbrowser.open(running.url)
    return 0


def quit_running(folder: Path, lock: Lock) -> int:
    """Stop the running copy and wait until it has gone. Nothing running is success."""
    if lock.acquire():
        lock.release()
        print(f"{APP}: not running")
        return 0
    # It can still be starting, or stop by itself while this waits.
    running = wait_for(lambda: Instance.read(folder), STOP_TIMEOUT)
    if running is not None:
        try:
            running.quit()
        except urllib.error.HTTPError as err:
            print(f"{APP}: the running copy refused to quit: {err}", file=sys.stderr)
        except OSError:
            pass  # it went away first
    if wait_for(lock.acquire, STOP_TIMEOUT):
        lock.release()
        return 0
    print(f"{APP}: the running copy did not stop", file=sys.stderr)
    return 1


def agents_file(folder: Path) -> Path:
    return folder / "agents.toml"


def turn_on_agents(folder: Path, server: Server) -> None:
    """Turn agentic actions on as `agents.toml` says. What is wrong with it goes to the log, and they stay off."""
    path = agents_file(folder)
    if not path.is_file():
        return
    try:
        server.assist.use(connect(config=str(path)))
    except AgentError as err:
        print(f"{APP}: agentic actions are off: {err}", file=sys.stderr)


def serve(folder: Path, browser: bool) -> int:
    """Serve until something quits this copy."""
    registry = Registry()
    registry.add_registered()
    server = listen(registry)
    # Off the main thread, which a tray icon needs for itself.
    thread = threading.Thread(target=server.serve_forever, name="server", daemon=True)
    thread.start()
    here = Instance(f"http://127.0.0.1:{server.server_port}/", server.token, os.getpid())
    try:
        here.write(folder)
        print(f"{APP} {__version__} (szsdlc {szsdlc.__version__}): "
              f"{len(registry.projects)} project(s) at {here.url}")
        if browser:
            webbrowser.open(here.url)
        # After the page is up: loading what they need takes a second.
        threading.Thread(target=turn_on_agents, args=(folder, server), name="agents", daemon=True).start()
        Tray(here.url, server.stop, folder / "told.txt").run(thread)
        thread.join()  # no tray, or it went away first
    except KeyboardInterrupt:
        pass
    finally:
        Instance.file(folder).unlink(missing_ok=True)
        server.shutdown()
        server.server_close()
    print(f"{APP}: stopped")
    return 0


def main(argv=None) -> int:
    folder = data_dir()
    folder.mkdir(parents=True, exist_ok=True)
    log_to_file(folder)  # before the parser, which prints
    ap = argparse.ArgumentParser(prog=f"{APP}-desktop", description="Start the viewer as a desktop app, or show the "
                                                                    "copy already running.")
    ap.add_argument("--quit", action="store_true", help="stop the running copy, and wait until it has stopped")
    ap.add_argument("--no-browser", action="store_true", help="start without opening the browser")
    args = ap.parse_args(argv)

    lock = Lock(folder / "viewer.lock")
    if args.quit:
        return quit_running(folder, lock)
    if not lock.acquire():
        return show_running(folder, not args.no_browser)
    try:
        return serve(folder, not args.no_browser)
    finally:
        lock.release()


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
