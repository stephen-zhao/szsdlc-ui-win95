"""Agentic actions (✦) in the desktop app: a settings file, and turning them on while the viewer runs.

The command takes `--agent-config`; the app has no command line for a person,
so its tray offers this instead. Which computer or program runs is still said
by a file alone: no request reads or writes it.
"""

from __future__ import annotations

import os
import subprocess
import sys
import threading
import traceback
from collections.abc import Callable
from pathlib import Path

import szsdlc

from . import __version__
from .agent import AgentError, GatewayAssistant, NothingListed, check, from_file
from .services import AssistService

#: What to do about agentic actions that are off, said wherever that is refused.
TURN_ON = "Turn them on from the viewer's icon beside the clock, under Agentic actions."

# Plain ASCII, so any editor shows it. A line to use starts with "#" and no space; an explanation has a space.
TEMPLATE = """\
# Agent config of the szsdlc Viewer: where agentic actions run.
#
# They run in Claude Code, as you use it yourself: on this computer, or on
# another one that you can reach with ssh. No API key is needed, and no
# password belongs in this file.
#
#   1. Choose ONE example below and do what it says first. Then remove the "#"
#      at the start of its last lines, from the one with [targets...] on.
#   2. Save this file.
#   3. On the viewer's icon beside the clock, choose Agentic actions, then
#      "Check and turn on". The check takes two short turns of your Claude plan.
#
# To turn them off, put the "#" back, save, and check again.


# ---- Example 1: Claude Code on another computer ----
#
# First, in a Command Prompt on this computer:
#   - run "ssh buildbox", with the name or user@name of that computer. It has
#     to connect without asking for a password.
#   - in that same window, run "claude", then "/login".
#
#[targets."build box"]
#kind = "ssh"
#host = "buildbox"


# ---- Example 2: Claude Code on this computer ----
#
# First install its native program (https://code.claude.com/docs/en/setup),
# run "claude" in a Command Prompt, then "/login".
#
#[targets."this computer"]
#kind = "local"


# Everything else this file can hold:
# https://github.com/stephen-zhao/szsdlc-ui-win95#claude-code-on-another-computer
"""


def settings_file(folder: Path) -> Path:
    return folder / "agents.toml"


def report_file(folder: Path) -> Path:
    return folder / "agent-check.txt"


def show_text(path: Path) -> None:
    """Open a text file for a person to read or edit. Windows has no program set for a .toml, so it is Notepad."""
    if sys.platform == "win32":
        try:
            subprocess.Popen([str(Path(os.environ.get("SYSTEMROOT", r"C:\Windows")) / "notepad.exe"), str(path)])
        except OSError:  # Notepad can be uninstalled
            os.startfile(path.parent)
    else:  # there is no tray to ask from
        print(path)


class AgentSetup:
    """The agentic actions of one running viewer: as its file says, and changed only by a check that passed."""

    def __init__(self, folder: Path, assist: AssistService, show: Callable[[Path], None] = show_text):
        self.settings = settings_file(folder)
        self.report = report_file(folder)
        self.assist = assist
        self.show = show
        #: Told when something changed that a person should see: what to say, or None when only `state` did.
        self.on_change: Callable[[str | None], None] = lambda said: None
        #: Told when a check turned them on, which a page already open does not know.
        self.on_ready: Callable[[], None] = lambda: None
        self._problem = ""
        self._busy = threading.Lock()

    @property
    def state(self) -> str:
        """How things are, in a few words."""
        if self._busy.locked():
            return "Checking…"
        places = sorted(set(self.assist.places().values()))
        return f"On: {', '.join(places)}" if places else self._problem or "Off"

    def _load(self) -> GatewayAssistant | None:
        """What the file describes, or None when it is not there or lists nothing. `AgentError` when it is wrong."""
        try:
            return from_file(self.settings) if self.settings.is_file() else None
        except NothingListed:
            return None

    def expect(self) -> None:
        """Before the page can load: say that `start` is to come, when there is something to turn on."""
        self.assist.pending = self.settings.is_file()

    def start(self) -> None:
        """At launch: turn them on as the file says, without a check, which would cost turns every time.

        What is wrong with the file is told, and the viewer goes on without them.
        """
        try:
            self.assist.use(self._load())
        except AgentError as err:
            self._problem = "Off: the settings are wrong"
            print(f"Agentic actions are off. {self.settings.name}: {err}", file=sys.stderr)
            self.on_change(f"Agentic actions are off. {self.settings.name}: {err}")
        else:
            self.on_change(None)
        finally:
            self.assist.pending = False

    def edit(self) -> None:
        """Open the file, made from the template when there is none."""
        try:
            with open(self.settings, "x", encoding="utf-8") as file:
                file.write(TEMPLATE)
        except FileExistsError:
            pass
        self.show(self.settings)

    def check(self) -> threading.Thread | None:
        """Read the file again and try it for real, on a thread of its own. None when a check is running already."""
        if not self._busy.acquire(blocking=False):
            return None
        thread = threading.Thread(target=self._check, name="agent-check", daemon=True)
        thread.start()
        self.on_change(None)
        return thread

    def _check(self) -> None:
        lines = [f"szsdlc-ui-win95 {__version__} (szsdlc {szsdlc.__version__})"]
        ready = False
        try:
            assistant = self._load()
            if assistant is None:
                self.assist.use(None)
                self._problem = ""
                lines += [f"{self.settings.name} lists no computer, so agentic actions are off.",
                          'To turn them on, choose "Settings" on the viewer\'s icon beside the clock.']
            elif ready := check(assistant, lines.append):
                self.assist.use(assistant)
                self._problem = ""
                lines.append("Agentic actions are on.")
            else:
                lines.append(self._as_before())
        except AgentError as err:
            lines += [f"FAIL  {self.settings.name}: {err}", self._as_before()]
        except Exception as err:  # noqa: BLE001 - nobody is waiting for this thread to say it otherwise
            traceback.print_exc()
            lines += [f"FAIL  The check itself failed: {type(err).__name__}. The viewer's log says more.",
                      self._as_before()]
        finally:
            self._busy.release()
        self.on_change(None)
        self.report.write_text("\n".join(lines) + "\n", encoding="utf-8")
        self.show(self.report)
        if ready:
            self.on_ready()

    def _as_before(self) -> str:
        return f"Agentic actions stay {'on, as they were' if self.assist.available else 'off'}."
