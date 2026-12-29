"""Where Claude Code runs. A runner opens a connection to it for one turn, and says what went wrong with one.

`Local` is Claude Code on this computer. `ssh.Ssh` is Claude Code on another.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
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

    #: What to do when Claude Code there is not logged in. Empty leaves it to the caller.
    login_fix: str

    def connect(self, options: Any, timeout: float) -> Connection:
        """A connection for one turn with these SDK options, which takes at most `timeout` seconds."""


class Local:
    """Claude Code on this computer. `cli_path` names its program (default: the one the SDK finds)."""

    login_fix = ""

    def __init__(self, cli_path: str | None = None, directory: str | None = None):
        self.cli_path = cli_path
        self.directory = directory

    def connect(self, options: Any, timeout: float) -> Connection:
        from dataclasses import replace

        from claude_agent_sdk import ClaudeSDKClient

        return Connection(ClaudeSDKClient(replace(options, cli_path=self.cli_path, cwd=self.directory)))
