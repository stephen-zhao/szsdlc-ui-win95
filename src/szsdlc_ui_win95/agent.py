"""Wires the agent gateway into the viewer: part of the composition root, for the command and the desktop app.

The services define the assistant they need and the gateway knows nothing of the
viewer, so this is where the two meet. The gateway and the Agent SDK are loaded
only when an agent is asked for: a viewer without the `[agent]` extra has
neither, and loading them takes a second.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

from .services import Brief, Turn, Unavailable

EXTRA = "zhaostephen-szsdlc-ui-win95[agent]"
#: What the page calls the computer that `--agent` means. A browser may be on another.
HERE = "the viewer's computer"


class AgentError(Exception):
    """An agent was asked for and cannot work here."""


class NothingListed(AgentError):
    """The config file has no computer in it, which is also how it says "none"."""


class GatewayAssistant:
    """The services' `Assistant`, over an `agent_gateway.Gateway`."""

    def __init__(self, gateway: Any):
        self.gateway = gateway

    def where(self, feature: str) -> str:
        return self.gateway.target_for(feature)

    def turn(self, brief: Brief, message: str, session: str | None = None,
             cancel: threading.Event | None = None) -> Turn:
        import agent_gateway

        tool = agent_gateway.ProposalTool(brief.tool.name, brief.tool.description, brief.tool.schema)
        asked = agent_gateway.Feature(brief.feature, brief.instructions, [tool], brief.context)
        where = self.where(brief.feature)
        try:
            got = self.gateway.turn(asked, message, session, cancel)
        except agent_gateway.AssistantError as err:
            raise _unavailable(str(err), err.fix, where) from err
        proposals = [call.input for call in got.calls]
        if got.is_error and not proposals:  # a turn cut short after it proposed is still a draft
            raise _unavailable(got.text, got.fix, where)
        return Turn(got.session, got.text, proposals)


def _unavailable(why: str, fix: str, where: str) -> Unavailable:
    return Unavailable("The agent did not answer", why.strip() or "Its turn failed without a reason.",
                       fix=fix or f"Check that the agent runs and is logged in on {where}, then try again.")


def connect(claude: str = "", config: str | None = None) -> GatewayAssistant:
    """The assistant behind `--agent [CLAUDE]` or, given `config`, `--agent-config FILE`.

    `--agent` is this computer: `claude`, or the Agent SDK's own when none is
    named. A config file lists the computers it may run on instead.

    Checks what can be checked without running a turn, so a mistake is said at
    start and not in the middle of someone's work. Its credentials are not
    checked: only a turn, which costs, would tell (`check` runs some). They are
    its own business, never asked for, read or passed on here.
    """
    _ensure_extra()
    import agent_gateway
    from agent_gateway.targets import find

    if config is not None:
        try:
            return from_file(Path(config).expanduser())
        except AgentError as err:
            raise AgentError(f"--agent-config: {err}") from err
    path = find(claude) if claude else None
    if claude and path is None:
        raise AgentError(f"--agent {claude}: not a program that can be run. To serve a project and use the "
                         "default agent, name the project first, or write -- between them.")
    return GatewayAssistant(agent_gateway.Gateway({HERE: agent_gateway.Local(path, name=HERE)}))


def from_file(path: Path) -> GatewayAssistant:
    """The assistant that a config file describes: the computers it may run on. Nothing is connected to."""
    _ensure_extra()
    import agent_gateway

    try:
        return GatewayAssistant(agent_gateway.load(path))
    except agent_gateway.NoTarget as err:
        raise NothingListed(f"{err}.") from err
    except agent_gateway.ConfigError as err:
        raise AgentError(f"{err}.") from err


def _ensure_extra() -> None:
    try:
        import claude_agent_sdk  # noqa: F401

        import agent_gateway  # noqa: F401
    except ImportError as err:
        raise AgentError(f"Agentic actions need the agent extra ({err}). Install it: "
                         f"uv tool install '{EXTRA}', or pip install '{EXTRA}'.") from err


def check(assistant: GatewayAssistant, say: Callable[[str], None] = print) -> bool:
    """Try every computer for real, saying each step. True when all of them work."""
    import agent_gateway

    return agent_gateway.check(assistant.gateway, say)
