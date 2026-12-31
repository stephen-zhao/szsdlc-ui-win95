"""Claude Code as a program: its arguments, and a transport that carries the Agent SDK's messages to it."""

from __future__ import annotations

import asyncio
import contextlib
import json
import re
import subprocess
from collections.abc import AsyncIterator, Mapping, Sequence
from typing import Any

from claude_agent_sdk import Transport

from .contract import AssistantError

#: Keeps a console window from opening on Windows for a program that was started from one without a console.
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
#: A message is one line. The longest is an answer that quotes a whole draft back.
LONGEST_LINE = 64 * 1024 * 1024
#: Seconds `claude` gets to end by itself once its input is closed, before it is ended.
CLOSE_GRACE = 5


def claude_arguments(options: Any) -> list[str]:
    """claude's arguments for the options `Assistant` sets. The SDK applies them itself only in its own transport.

    A test holds these to what the SDK would pass.
    """
    servers = {name: {k: v for k, v in server.items() if k != "instance"}
               for name, server in options.mcp_servers.items()}
    arguments = ["--output-format", "stream-json", "--verbose", "--input-format", "stream-json",
                 f"--system-prompt={options.system_prompt}", f"--tools={','.join(options.tools)}",
                 f"--setting-sources={','.join(options.setting_sources)}", "--strict-mcp-config",
                 "--mcp-config", json.dumps({"mcpServers": servers}),
                 "--permission-prompt-tool=stdio", f"--max-turns={options.max_turns}"]
    if options.model:
        arguments.append(f"--model={options.model}")
    if options.resume:
        arguments.append(f"--resume={options.resume}")
    return arguments


def _last(said: str) -> str | None:
    """The last thing said, but for what ssh says when all is well."""
    return next((x.strip() for x in reversed(said.splitlines())
                 if x.strip() and not x.startswith("Warning: Permanently added")), None)


def stopped(name: str, code: int | None, said: str) -> AssistantError | None:
    """What to say of a `claude` on the computer `name` that ended with `code`, or None when it ended well."""
    if re.search(r"unknown option", said, re.IGNORECASE):
        return AssistantError(f"Claude Code on {name} is too old for this.", "Run claude update there.")
    if code:
        return AssistantError(f"Claude Code on {name} stopped: {_last(said) or 'it did not say why'}")
    return None


class ProcessTransport(Transport):
    """The SDK's messages, one JSON object a line, to and from a program: `claude`, or an `ssh` that reaches one.

    The SDK's own transport opens a console window on Windows when the program
    using it has none, as a desktop app has not, and does not say what a
    program that failed wrote on the side.
    """

    def __init__(self, command: Sequence[str], directory: str | None = None, env: Mapping[str, str] | None = None):
        self.command = list(command)
        self.directory = directory
        self.env = env
        #: Whether anything came back, so a connection that was lost can be told from one never made.
        self.answered = False
        self.missing = False
        self.started = False
        #: Whether it was closed while it still ran, so that how it ended says nothing of why.
        self.closed_first = False
        self._process: asyncio.subprocess.Process | None = None
        self._said = b""
        self._listening: asyncio.Task | None = None

    async def connect(self) -> None:
        try:
            self._process = await asyncio.create_subprocess_exec(
                *self.command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                limit=LONGEST_LINE, cwd=self.directory, env=self.env, creationflags=NO_WINDOW)
        except FileNotFoundError:
            self.missing = True
            raise
        self.started = True
        self._listening = asyncio.create_task(self._listen())

    async def _listen(self) -> None:
        """Keep the end of what is said on the side, which is where ssh and claude say what went wrong."""
        while part := await self._process.stderr.read(4096):
            self._said = (self._said + part)[-8192:]

    async def write(self, data: str) -> None:
        self._process.stdin.write(data.encode())
        await self._process.stdin.drain()

    async def read_messages(self) -> AsyncIterator[dict[str, Any]]:
        async for line in self._process.stdout:
            if not line.startswith(b"{"):
                continue  # a far profile that greets, before claude starts
            message = json.loads(line)
            self.answered = True
            yield message
        code = await self._process.wait()
        if code:
            raise ConnectionError(f"ended with {code}")

    async def _ending(self) -> None:
        """Give it time to end, and what it said last to arrive, which can be after it has ended."""
        ended = asyncio.ensure_future(self._process.wait())
        await asyncio.wait({ended, self._listening}, timeout=CLOSE_GRACE)
        ended.cancel()

    async def outcome(self) -> tuple[int | None, str]:
        """How it ended, None while it has not, and what was said on the side."""
        await self._ending()
        return self._process.returncode, self._said.decode(errors="replace")

    async def end_input(self) -> None:
        with contextlib.suppress(OSError):
            self._process.stdin.close()

    async def close(self) -> None:
        if self._process is None:
            return
        self.closed_first = self._process.returncode is None
        await self.end_input()
        try:
            await self._ending()
        finally:
            if self._process.returncode is None:
                with contextlib.suppress(ProcessLookupError):
                    self._process.kill()
                await self._process.wait()
            self._listening.cancel()  # only when something else still holds its stderr

    def is_ready(self) -> bool:
        return self._process is not None and self._process.returncode is None

    @property
    def silent(self) -> bool:
        """Whether it was given up on without a word, once it has ended."""
        return self.closed_first and not self.answered and _last(self._said.decode(errors="replace")) is None
