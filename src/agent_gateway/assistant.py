"""One turn of an agent that may only propose: Claude Code, on this machine, through the Agent SDK.

The session is locked down, whatever the user has installed:

- no built-in tools (`tools=[]`): no shell, no file reads, no edits;
- none of the user's settings, plugins, hooks or MCP servers
  (`setting_sources=[]`, `plugins=[]`, `strict_mcp_config=True`), so a plugin's
  turn-end hook (szsdlc's sync, say) can never fire from here;
- `can_use_tool` is the one gate: it allows the turn's proposal tools and
  refuses anything else that asks. (Listing them in `allowed_tools` too would
  approve them before the callback is consulted, so they are not listed.)

A proposal tool validates its input against its JSON Schema. A valid call is
recorded and answered "recorded"; an invalid one is answered with what is
wrong, so the agent can correct it within the same turn. Nothing runs.
"""

from __future__ import annotations

import asyncio
import contextlib
import threading
from collections.abc import AsyncIterator, Callable, Sequence
from dataclasses import dataclass, field
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker

SERVER = "propose"
RECORDED = "Recorded. A person will review this proposal before anything changes."
#: Seconds between looks at whether a turn was cancelled, and how long the agent gets to stop by itself.
CANCEL_POLL = 0.1
CANCEL_GRACE = 2
CANCELLED = "The turn was cancelled."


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
    """What a UI command gives the agent to work with.

    `instructions` are the command's own and fixed: they go on the program's
    command line, which others on that computer can read and which Windows
    keeps short. So whatever comes from a project or a person belongs in
    `context`, which is sent ahead of the message over the connection. The
    session remembers it, so a reply gives it again only when it changed.
    """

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


class AssistantError(Exception):
    """The turn could not run: Claude Code is missing, not signed in, or failed."""


def validation_errors(schema: dict[str, Any], value: Any) -> list[str]:
    """Every way `value` breaks `schema`, its formats (`date`) included, as short lines, in a stable order."""
    validator = Draft202012Validator(schema, format_checker=FormatChecker())
    errors = sorted(validator.iter_errors(value), key=lambda e: list(e.absolute_path))
    return [f"{'/'.join(str(p) for p in e.absolute_path) or '(input)'}: {e.message}" for e in errors]


class Recorder:
    """The handlers behind a turn's proposal tools, and the calls they accepted."""

    def __init__(self, tools: Sequence[ProposalTool]):
        self.tools = list(tools)
        self.calls: list[Call] = []

    def handler(self, tool: ProposalTool) -> Callable[[dict[str, Any]], Any]:
        async def handle(args: dict[str, Any]) -> dict[str, Any]:
            problems = validation_errors(tool.schema, args)
            if problems:
                text = "Not recorded; fix these and call again:\n" + "\n".join(problems)
                return {"content": [{"type": "text", "text": text}], "is_error": True}
            self.calls.append(Call(tool.name, args))
            return {"content": [{"type": "text", "text": RECORDED}]}
        return handle


class Assistant:
    """Runs turns of a locked-down Claude Code session.

    `cli_path` names the `claude` binary (default: the one the SDK finds).
    A turn that takes longer than `timeout` seconds is stopped, and is an error.
    `client_factory` builds the SDK client from options; tests replace it.
    """

    def __init__(self, *, cli_path: str | None = None, model: str | None = None, max_turns: int = 6,
                 cwd: str | None = None, timeout: float = 300, client_factory: Callable[[Any], Any] | None = None):
        self.cli_path = cli_path
        self.model = model
        self.max_turns = max_turns
        self.cwd = cwd
        self.timeout = timeout
        self._client_factory = client_factory

    def options(self, instructions: str, recorder: Recorder, session: str | None = None) -> Any:
        """The SDK options for one turn: the lockdown, the proposal tools, and `resume` for a reply."""
        from claude_agent_sdk import (ClaudeAgentOptions, PermissionResultAllow, PermissionResultDeny, SdkMcpTool,
                                      create_sdk_mcp_server)

        tools = [SdkMcpTool(name=t.name, description=t.description, input_schema=t.schema, handler=recorder.handler(t))
                 for t in recorder.tools]
        allowed = [t.qualified for t in recorder.tools]

        async def can_use_tool(name: str, _input: dict[str, Any], _context: Any) -> Any:
            if name in allowed:
                return PermissionResultAllow()
            return PermissionResultDeny(message=f"{name} is not available here: only propose.")

        return ClaudeAgentOptions(
            system_prompt=instructions,
            tools=[],
            can_use_tool=can_use_tool,
            mcp_servers={SERVER: create_sdk_mcp_server(name=SERVER, tools=tools)},
            strict_mcp_config=True,
            setting_sources=[],
            plugins=[],
            max_turns=self.max_turns,
            model=self.model,
            cli_path=self.cli_path,
            cwd=self.cwd,
            resume=session,
        )

    async def aturn(self, feature: Feature, message: str, session: str | None = None,
                    cancel: threading.Event | None = None) -> Turn:
        """One turn: send `message`, and gather the text and the valid proposals until the result.

        Setting `cancel` stops it: the agent is interrupted, its program ended, and the turn is an error.
        """
        from claude_agent_sdk import AssistantMessage, ClaudeSDKClient, ResultMessage, TextBlock

        recorder = Recorder(feature.tools)
        options = self.options(feature.instructions, recorder, session)
        client = (self._client_factory or ClaudeSDKClient)(options)
        texts: list[str] = []
        result: Any = None
        watch: asyncio.Task | None = None
        try:
            async with asyncio.timeout(self.timeout) as limit:
                if cancel is not None:
                    watch = asyncio.create_task(_stop_when(cancel, client, limit))
                await client.connect()
                await client.query(_blocks(feature.context, message) if feature.context else message)
                async for msg in client.receive_response():
                    if isinstance(msg, AssistantMessage):
                        texts += [b.text for b in msg.content if isinstance(b, TextBlock)]
                    elif isinstance(msg, ResultMessage):
                        result = msg
        except AssistantError:
            raise
        except TimeoutError as exc:
            if cancel is not None and cancel.is_set():
                raise AssistantError(CANCELLED) from exc
            if limit.expired():
                raise AssistantError(f"The turn was stopped after {self.timeout:g} seconds.") from exc
            raise AssistantError(f"{type(exc).__name__}: {exc}") from exc
        except Exception as exc:  # the SDK's own errors: CLI not found, process failed, bad JSON
            raise AssistantError(f"{type(exc).__name__}: {exc}") from exc
        finally:
            if watch is not None:
                watch.cancel()
            try:
                await client.disconnect()
            except Exception:  # noqa: BLE001 - closing must not hide the turn's own outcome
                pass
        if cancel is not None and cancel.is_set():
            raise AssistantError(CANCELLED)
        if result is None:
            raise AssistantError("The turn ended without a result.")
        if result.is_error and not any(t.strip() for t in texts):
            # Nothing was said, so what went wrong is all there is to say.
            texts = [*(result.errors or []), result.result or ""]
        return Turn(session=result.session_id, text="\n\n".join(t for t in texts if t.strip()),
                    calls=recorder.calls, is_error=bool(result.is_error))

    def turn(self, feature: Feature, message: str, session: str | None = None,
             cancel: threading.Event | None = None) -> Turn:
        """`aturn`, for synchronous callers (a service running in a worker thread)."""
        return asyncio.run(self.aturn(feature, message, session, cancel))


async def _blocks(*texts: str) -> AsyncIterator[dict[str, Any]]:
    """One message of several texts, kept apart so that what the person wrote stands on its own."""
    yield {"type": "user", "message": {"role": "user", "content": [{"type": "text", "text": t} for t in texts]},
           "parent_tool_use_id": None}


async def _stop_when(cancel: threading.Event, client: Any, limit: asyncio.Timeout) -> None:
    """Once `cancel` is set, interrupt the agent, then end the turn if that did not."""
    while not cancel.is_set():
        await asyncio.sleep(CANCEL_POLL)
    with contextlib.suppress(Exception):  # not connected yet, or it does not answer: ended below
        async with asyncio.timeout(CANCEL_GRACE):
            await client.interrupt()
            await asyncio.sleep(CANCEL_GRACE)  # its last words, and its session, before it is closed
    limit.reschedule(asyncio.get_running_loop().time())

