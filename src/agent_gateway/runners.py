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
    """Claude Code on this computer. `cli_path` names its program (default: the one the SDK finds).

    `name` is what messages call this computer.
    """

    def __init__(self, cli_path: str | None = None, directory: str | None = None, name: str = "this computer"):
        self.cli_path = cli_path
        self.directory = directory
        self.name = name
        self.login_fix = f"Log in on {name}: run claude there, and use /login."

    def connect(self, options: Any, timeout: float) -> Connection:
        from dataclasses import replace

        from claude_agent_sdk import ClaudeSDKClient

        return Connection(ClaudeSDKClient(replace(options, cli_path=self.cli_path, cwd=self.directory)))

    def probe(self) -> tuple[str, str]:
        import claude_agent_sdk

        own = Path(claude_agent_sdk.__file__).parent / "_bundled" / ("claude.exe" if os.name == "nt" else "claude")
        program = self.cli_path or (str(own) if own.is_file() else shutil.which("claude"))
        try:
            if program is None:
                raise FileNotFoundError
            said = subprocess.run([program, "--version"], stdin=subprocess.DEVNULL, capture_output=True, text=True,
                                  encoding="utf-8", errors="replace", timeout=60, check=True)
        except FileNotFoundError as err:
            raise AssistantError(f"Claude Code was not found on {self.name}.", "Install it there.") from err
        except (OSError, subprocess.SubprocessError) as err:
            raise AssistantError(f"Claude Code on {self.name} does not run: {type(err).__name__}.") from err
        return f"{platform.system()} {platform.machine()}", said.stdout.strip()
