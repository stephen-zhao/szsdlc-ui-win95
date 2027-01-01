"""The tray icon that shows the desktop app is running: Open, Agentic actions, About and Quit.

pystray draws it. Only the Windows build installs that (the `windows` extra);
anywhere else `run` says there is no tray, and the viewer runs without one.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
import threading
import traceback
import webbrowser
from dataclasses import dataclass
from importlib import resources
from pathlib import Path
from typing import Callable

import szsdlc

from . import __version__
from .agent_setup import AgentSetup

TITLE = "szsdlc Viewer"
ICON = Path(str(resources.files("szsdlc_ui_win95") / "icon.ico"))


def installed_szsdlc() -> str | None:
    """The version of the szsdlc command on PATH, or None when there is none or it does not say."""
    command = shutil.which("szsdlc")
    if command is None:
        return None
    try:
        done = subprocess.run([command, "--version"], capture_output=True, text=True, timeout=20, check=False,
                              stdin=subprocess.DEVNULL,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))  # no console flashing up
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    found = re.search(r"\d+(?:\.\d+)+\S*", done.stdout) if done.returncode == 0 else None
    return found.group() if found else None


def mismatch(installed: str | None) -> str | None:
    """What to say when the szsdlc command is another version than the viewer's own; None when it is not."""
    if installed is None or installed == szsdlc.__version__:
        return None
    return (f"The szsdlc command on this computer is {installed}; this viewer has its own, {szsdlc.__version__}. "
            f"Views drawn by one can read as stale in the other.")


def about(installed: str | None) -> str:
    said = mismatch(installed)
    return (f"{TITLE} {__version__}\nIts own szsdlc: {szsdlc.__version__}\n"
            f"The szsdlc command: {installed or 'not installed'}" + (f"\n\n{said}" if said else ""))


def short(text: str) -> str:
    """As much as a notification holds: Windows takes 255 characters."""
    return text if len(text) < 256 else text[:254] + "…"


def message_box(text: str) -> None:
    """A plain message box. The tray is on Windows alone, so this is too."""
    import ctypes

    ctypes.windll.user32.MessageBoxW(None, text, f"About {TITLE}", 0x40 | 0x10000)  # information; to the front


@dataclass
class Tray:
    """The tray icon of the copy serving at `url`; `quit` stops that copy."""

    url: str
    quit: Callable[[], None]
    #: Remembers the mismatch already told, so a person hears of each one once.
    told: Path
    agents: AgentSetup | None = None

    def __post_init__(self) -> None:
        self._icon = None
        self._waiting: list[str] = []
        self._lock = threading.Lock()
        if self.agents:
            self.agents.on_change = self.changed
            self.agents.on_ready = self.open

    def open(self) -> None:
        webbrowser.open(self.url)

    def about(self) -> None:
        # On its own thread: the box waits for a person, and the icon must not.
        threading.Thread(target=lambda: message_box(about(installed_szsdlc())), name="about", daemon=True).start()

    def changed(self, said: str | None) -> None:
        """Agentic actions changed: show that in the menu, and tell a person `said`, once there is an icon to."""
        with self._lock:
            if self._icon is None:
                self._waiting += [said] if said else []
                return
            self._icon.update_menu()
            if said:
                self._icon.notify(short(said), TITLE)

    def news(self) -> str | None:
        """The mismatch to tell of now, if it has not been told before."""
        said = mismatch(installed_szsdlc())
        try:
            before = self.told.read_text(encoding="utf-8")
        except OSError:
            before = ""
        if (said or "") == before:
            return None
        try:
            self.told.write_text(said or "", encoding="utf-8")
        except OSError as err:  # told again next time, then
            print(f"tray: {err}", file=sys.stderr)
        return said

    def run(self, server: threading.Thread) -> bool:
        """Show the icon until `server` ends. Call it on the main thread. False when there is no tray to use."""
        try:
            import pystray
            from PIL import Image
        except ImportError:
            return False
        except Exception:  # noqa: BLE001 - it picks its backend as it loads, and that can fail: run without a tray
            traceback.print_exc()
            return False

        def shown(icon) -> None:  # on a thread of pystray's, once the icon can be shown
            threading.Thread(target=lambda: (server.join(), icon.stop()), name="tray-stop", daemon=True).start()
            try:
                icon.visible = True
                said = self.news()
                with self._lock:
                    self._icon = icon
                    said = "\n".join([*([said] if said else []), *self._waiting])
                icon.update_menu()
                if said and server.is_alive():
                    icon.notify(short(said), TITLE)
            except Exception:  # noqa: BLE001 - no taskbar to show it in, say: the viewer itself still runs
                traceback.print_exc()

        # A left click runs the default item.
        agents = [] if self.agents is None else [pystray.MenuItem("✦ Agentic actions", pystray.Menu(
            pystray.MenuItem(lambda item: self.agents.state, lambda icon, item: None, enabled=False),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Settings…", lambda icon, item: self.agents.edit()),
            pystray.MenuItem("Check and turn on…", lambda icon, item: self.agents.check())))]
        menu = pystray.Menu(pystray.MenuItem("Open", lambda icon, item: self.open(), default=True),
                            *agents,
                            pystray.MenuItem("About", lambda icon, item: self.about()),
                            pystray.Menu.SEPARATOR,
                            pystray.MenuItem("Quit", lambda icon, item: self.quit()))
        with Image.open(ICON) as image:
            image.load()
        try:
            pystray.Icon("szsdlc-ui-win95", image, TITLE, menu).run(shown)
        except Exception:  # noqa: BLE001 - the same
            traceback.print_exc()
            return False
        return True
