"""What a caller and the gateway exchange: a feature and its proposal tools in, a turn and its calls out."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

#: The name of the MCP server that holds a turn's proposal tools.
SERVER = "propose"


@dataclass(frozen=True)
class ProposalTool:
    """A tool the agent calls to propose something: a name, what it is for, and its input's JSON Schema."""

    name: str
    description: str
    schema: dict[str, Any]

    @property
    def qualified(self) -> str:
        """The name Claude Code knows it by."""
        return f"mcp__{SERVER}__{self.name}"


@dataclass(frozen=True)
class Feature:
    """What a UI command gives the agent to work with, by the command's `name`.

    `instructions` are the command's own and fixed: they go on the program's
    command line, which others on that computer can read and which Windows
    keeps short. So whatever comes from a project or a person belongs in
    `context`, which is sent ahead of the message over the connection. The
    session remembers it, so a reply gives it again only when it changed.
    """

    name: str
    instructions: str
    tools: Sequence[ProposalTool]
    context: str = ""


@dataclass(frozen=True)
class Call:
    """One valid call of a proposal tool."""

    tool: str
    input: dict[str, Any]


@dataclass(frozen=True)
class Turn:
    """What one turn produced: the session to reply in, the agent's text, and its valid proposals."""

    session: str
    text: str
    calls: list[Call] = field(default_factory=list)
    is_error: bool = False
    #: With `is_error`: what the person can do about it, when that is known.
    fix: str = ""


class AssistantError(Exception):
    """The turn could not run: Claude Code is missing, not signed in, or failed. `fix` is what to do, when known."""

    def __init__(self, why: str, fix: str = ""):
        super().__init__(why)
        self.fix = fix
