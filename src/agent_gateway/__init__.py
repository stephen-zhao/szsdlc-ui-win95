"""The agent gateway: runs a turn of an LLM agent for a UI command, and hands back what it proposed.

It knows agents, sessions, turns and proposal tools, and nothing about szsdlc,
entity types or the viewer: it imports neither `szsdlc` nor `szsdlc_ui_win95`
(a test holds that). A `Feature` gives it fixed instructions, the JSON Schema
of each proposal tool, and the context to work from. The agent may only
*propose*: a proposal tool validates its input and records it, and nothing
runs. What a proposal means, and applying it, is the caller's business.

WI-0088 needs one runner, Claude Code on this machine through the Agent SDK.
WI-0089 grows this package into the shared gateway (addressing, protocol,
runners, the HTTP binding).
"""

from __future__ import annotations

from .assistant import Assistant
from .contract import AssistantError, Call, Feature, ProposalTool, Turn
from .runners import Local

__all__ = ["Assistant", "AssistantError", "Call", "Feature", "Local", "ProposalTool", "Turn"]
