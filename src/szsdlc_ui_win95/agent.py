"""Wires the agent gateway into the viewer: part of the composition root, loaded only for `--agent`.

The services define the assistant they need and the gateway knows nothing of the
viewer, so this is where the two meet. It stays out of `server`, which the
desktop app bundles without the `[agent]` extra.
"""

from __future__ import annotations

import shutil
import threading
from pathlib import Path
from typing import Any

from .services import Assistant, Feature, Turn, Unavailable

EXTRA = "zhaostephen-szsdlc-ui-win95[agent]"


class AgentError(Exception):
    """`--agent` was asked for and cannot work here."""


class GatewayAssistant:
    """The services' `Assistant`, over an `agent_gateway.Assistant`."""

    def __init__(self, gateway: Any):
        self.gateway = gateway

    def turn(self, feature: Feature, message: str, session: str | None = None,
             cancel: threading.Event | None = None) -> Turn:
        import agent_gateway

        tool = agent_gateway.ProposalTool(feature.tool.name, feature.tool.description, feature.tool.schema)
        asked = agent_gateway.Feature(feature.instructions, [tool], feature.context)
        try:
            got = self.gateway.turn(asked, message, session, cancel)
        except agent_gateway.AssistantError as err:
            raise _unavailable(str(err), err.fix) from err
        proposals = [call.input for call in got.calls]
        if got.is_error and not proposals:  # a turn cut short after it proposed is still a draft
            raise _unavailable(got.text, got.fix)
        return Turn(got.session, got.text, proposals)


def _unavailable(why: str, fix: str = "") -> Unavailable:
    return Unavailable("The agent did not answer", why.strip() or "Its turn failed without a reason.",
                       fix=fix or "Check that the agent runs and is logged in on the viewer's computer, then try again.")


def connect(claude: str = "") -> Assistant:
    """The assistant behind `--agent [CLAUDE]`; the Agent SDK's own `claude` when none is named.

    Checks what can be checked without running a turn, so a mistake is said at
    start and not in the middle of someone's work. Its credentials are not
    checked: only a turn, which costs, would tell. They are its own business,
    never asked for, read or passed on here.
    """
    try:
        import claude_agent_sdk  # noqa: F401

        import agent_gateway
    except ImportError as err:
        raise AgentError(f"--agent needs the agent extra ({err}). Install it: "
                         f"uv tool install '{EXTRA}', or pip install '{EXTRA}'.") from err
    path = None
    if claude:
        found = shutil.which(Path(claude).expanduser())
        if found is None:
            raise AgentError(f"--agent {claude}: not a program that can be run. To serve a project and use the "
                             "default agent, name the project first, or write -- between them.")
        path = str(Path(found).absolute())
    return GatewayAssistant(agent_gateway.Assistant(agent_gateway.Local(path)))
