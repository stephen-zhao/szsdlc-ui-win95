"""The agent gateway: runs a turn of an LLM agent for a UI command, and hands back what it proposed.

It knows agents, sessions, turns and proposal tools, and nothing about szsdlc,
entity types or the viewer: it imports neither `szsdlc` nor `szsdlc_ui_win95`
(a test holds that). A `Feature` gives it fixed instructions, the JSON Schema
of each proposal tool, and the context to work from. The agent may only
*propose*: a proposal tool validates its input and records it, and nothing
runs. What a proposal means, and applying it, is the caller's business.

A `Gateway` holds the targets a config file lists (`load`): Claude Code on this
computer, or on another over SSH. A caller names a target and never a host or
a program. `check` tries each one for real.

What is still to come, for other tools to share it, is WI-0116: opening and
finding sessions, a protocol, and an HTTP service.
"""

from __future__ import annotations

from .assistant import Assistant
from .checks import check
from .contract import AssistantError, Call, Feature, ProposalTool, Turn
from .runners import Local
from .targets import ConfigError, Gateway, NoTarget, load

__all__ = ["Assistant", "AssistantError", "Call", "ConfigError", "Feature", "Gateway", "Local", "NoTarget",
           "ProposalTool", "Turn", "check", "load"]
