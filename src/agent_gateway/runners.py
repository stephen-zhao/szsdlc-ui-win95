"""Where Claude Code runs. A runner opens a connection to it for one turn, and says what went wrong with one.

`Local` is Claude Code on this computer. `ssh.Ssh` is Claude Code on another.
"""

from __future__ import annotations

import os
import platform
import shutil
import subprocess
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from .contract import AssistantError


async def _unknown() -> AssistantError | None:
    return None


@dataclass
class Connection:
    """One turn's connection: an SDK client that is not connected yet."""

    client: Any
    #: What went wrong with it, in words for a person, or None when only the SDK's own error tells.
    why: Callable[[], Awaitable[AssistantError | None]] = _unknown


class Runner(Protocol):
    """A place that has Claude Code."""

    #: What messages call that computer.
    name: str
    #: What to do when Claude Code there is not logged in.
    login_fix: str

    def connect(self, options: Any, timeout: float) -> Connection:
        """A connection for one turn with these SDK options, which takes at most `timeout` seconds."""

    def probe(self) -> tuple[str, str]:
        """The system there and its version of Claude Code. Raises `AssistantError` when it cannot be used."""


class Local:
    """Claude Code on this computer. `cli_path` names its program (default: see `find_claude`).

    `name` is what messages call this computer.
    """

    def __init__(self, cli_path: str | None = None, directory: str | None = None, name: str = "this computer"):
        self.cli_path = cli_path
        self.directory = directory
        self.name = name
        self.login_fix = f"Log in on {name}: run claude there, and use /login."

    def program(self) -> str:
        """The program to run, for a turn as for a probe. Raises `AssistantError` when there is none."""
        found = self.cli_path or sdks_claude() or find_claude()
        if found is None or is_script(found):
            raise self._only_a_script() if found or shutil.which("claude") else self._missing()
        return found

    def _missing(self) -> AssistantError:
        return AssistantError(f"Claude Code was not found on {self.name}.", "Install it there.")

    def _only_a_script(self) -> AssistantError:
        return AssistantError(f"Claude Code on {self.name} is npm's, a script that cannot be used from here.",
                              "Install its native program there: https://code.claude.com/docs/en/setup says how.")

    def connect(self, options: Any, timeout: float) -> Connection:
        import claude_agent_sdk

        from .process import ProcessTransport, claude_arguments, stopped

        # As the SDK starts one: not as a part of a Claude Code this may have been started from.
        env = {**{k: v for k, v in os.environ.items() if k != "CLAUDECODE"},
               "CLAUDE_CODE_ENTRYPOINT": "sdk-py", "CLAUDE_AGENT_SDK_VERSION": claude_agent_sdk.__version__}
        transport = ProcessTransport([self.program(), *claude_arguments(options)], self.directory, env)

        async def why() -> AssistantError | None:
            if not transport.started and self.directory and not os.path.isdir(self.directory):
                return AssistantError(f"The directory set for {self.name} is not there.",
                                      "Change it in the agent config.")
            if transport.missing:
                return self._missing()
            if not transport.started:
                return AssistantError(f"Claude Code on {self.name} could not be started.",
                                      "Run claude there to see why.")
            code, said = await transport.outcome()
            if transport.silent:
                return AssistantError(f"Claude Code on {self.name} did not answer.",
                                      "Run claude there, to see whether it starts.")
            return stopped(self.name, code, said)

        return Connection(claude_agent_sdk.ClaudeSDKClient(options, transport=transport), why)

    def probe(self) -> tuple[str, str]:
        from .process import NO_WINDOW

        try:
            said = subprocess.run([self.program(), "--version"], stdin=subprocess.DEVNULL, capture_output=True,
                                  text=True, encoding="utf-8", errors="replace", timeout=60, check=True,
                                  creationflags=NO_WINDOW)
        except FileNotFoundError as err:
            raise self._missing() from err
        except (OSError, subprocess.SubprocessError) as err:
            raise AssistantError(f"Claude Code on {self.name} does not run: {type(err).__name__}.") from err
        return f"{platform.system()} {platform.machine()}", said.stdout.strip()


def is_script(program: str) -> bool:
    """Whether it is a Windows batch file. One would run its arguments through cmd.exe, so none is run."""
    return program.rstrip(". ").lower().endswith((".cmd", ".bat"))


def sdks_claude() -> str | None:
    """The program that comes with the Agent SDK, where that was installed with it."""
    import claude_agent_sdk

    own = Path(claude_agent_sdk.__file__).parent / "_bundled" / ("claude.exe" if os.name == "nt" else "claude")
    return str(own) if own.is_file() else None


def find_claude(windows: bool = os.name == "nt") -> str | None:
    """The `claude` a person installed on this computer: on the PATH, or where its installers put it."""
    home = Path.home()
    if windows:
        # Only the native program, and not from the current directory, which Windows would search first.
        folders = [Path(p) for p in os.environ.get("PATH", "").split(os.pathsep) if os.path.isabs(p)]
        places = [folder / "claude.exe" for folder in (*folders, home / ".local/bin")]
    else:
        found = shutil.which("claude")
        if found:
            return found
        places = [home / ".local/bin/claude", home / ".claude/local/claude", Path("/opt/homebrew/bin/claude"),
                  Path("/usr/local/bin/claude")]
    return next((str(place) for place in places if os.path.isfile(place)), None)
