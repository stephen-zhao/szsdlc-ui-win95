"""Tries each target for real, step by step, and says what to do about the first step that fails.

It is for a computer nobody else can look at, so what it prints is meant to be
passed on: it leaves out host names, addresses, paths and people's names.

Being logged in is only certain once a turn has answered (`claude auth status`
can say yes where a turn is refused), so a check runs two short turns.
"""

from __future__ import annotations

import getpass
import platform
import re
import socket
import threading
import time
from collections.abc import Callable, Iterable

from .assistant import CANCELLED
from .contract import AssistantError, Feature, ProposalTool
from .runners import Local
from .targets import Gateway

READY = ProposalTool("report", "Report that you can be reached.", {
    "type": "object", "required": ["ready"], "additionalProperties": False, "properties": {"ready": {"const": True}}})
CHECK = Feature("check", "You are answering a connection check. Do only what the message asks.", [READY])
ANSWER = "Call the report tool once with ready set to true. Then say: done."
GO_ON = "Write the numbers from 1 to 2000 in words, one on each line. Do not call a tool."
#: What a failure may quote that says where something is. A page of Anthropic's own says nothing of the person's.
HIDDEN = (
    (r"\b[A-Za-z][\w+.-]*://(?!(?:[\w-]+\.)*(?:anthropic|claude)\.(?:com|ai)\b)\S+", "(an address)"),
    (r"[\w.+-]+@[\w.-]+", "(an address)"),
    (r"\b[A-Za-z]:[\\/][^'\",;\n]*", "(a path)"),
    (r"(?<![\w:/.])(?:~[\\/][^\s'\",]*|(?:[\\/][^\s\\/:'\",]+){2,}[\\/]?)", "(a path)"),
    (r"\b\d{1,3}(?:\.\d{1,3}){3}(?::\d+)?\b", "(an address)"),
    (r"\b(?!(?:[\w-]+\.)*(?:anthropic|claude)\.(?:com|ai)\b)(?:[\w-]+\.)+[A-Za-z]{2,}(?::\d+)?\b", "(an address)"),
    (r"\b[A-Za-z][\w-]*:\d{2,5}\b", "(an address)"),
)
#: Seconds a turn runs before it is stopped, and how long that may take.
RUN_FOR = 3.0
STOP_WITHIN = 15.0


def check(gateway: Gateway, say: Callable[[str], None] = print) -> bool:
    """Check every target in turn. True when all of them passed."""
    say(f"This computer: {platform.system()} {platform.release()}, {platform.machine()}, "
        f"Python {platform.python_version()}")
    passed = True
    for number, name in enumerate(gateway.targets, start=1):
        runner = gateway.targets[name]
        kind = "this computer" if isinstance(runner, Local) else "over ssh"
        say(f"Target {number} of {len(gateway.targets)}, {kind}")
        hide = hider([(name, f"target {number}"), (getattr(runner, "host", ""), "its host")])
        try:
            for done in steps(gateway, name):
                say(f"  ok    {hide(done)}")
        except AssistantError as err:
            say(f"  FAIL  {hide(str(err))}")
            if err.fix:
                say(f"        {hide(err.fix)}")
            passed = False
    say("Everything works." if passed else "Something failed: see FAIL above.")
    return passed


def steps(gateway: Gateway, name: str) -> Iterable[str]:
    """What worked, in order. The first thing that does not raises `AssistantError`."""
    system, version = gateway.targets[name].probe()
    yield f"Reached: {system}"
    yield f"Claude Code found: {version}"

    began = time.monotonic()
    turn = gateway.turn(CHECK, ANSWER, target=name)
    if turn.is_error:
        raise AssistantError(turn.text or "A turn failed without a reason.", turn.fix)
    if not turn.calls:
        raise AssistantError("A turn answered, but did not use the tool it was asked to.", "Run the check again.")
    yield f"Logged in, and answered in {time.monotonic() - began:.1f} s"

    cancel, asked = threading.Event(), [0.0]

    def stop() -> None:
        asked[0] = time.monotonic()
        cancel.set()

    timer = threading.Timer(RUN_FOR, stop)
    timer.start()
    try:
        gateway.turn(CHECK, GO_ON, cancel=cancel, target=name)
        yield "Answered before it could be stopped"
    except AssistantError as err:
        if str(err) != CANCELLED:
            raise
        took = time.monotonic() - asked[0]
        if took > STOP_WITHIN:
            raise AssistantError(f"Stopping took {took:.0f} seconds.") from err
        yield f"Stopped when asked, in {took:.1f} s"
    finally:
        timer.cancel()


def hider(known: Iterable[tuple[str, str]]) -> Callable[[str], str]:
    """Takes out what says who or where: the given names, this computer's and its user's, addresses and paths."""
    names = [*known, *((host.rpartition("@")[2], word) for host, word in known if "@" in host)]
    for find_out, word in ((socket.gethostname, "this computer"), (getpass.getuser, "the user")):
        try:
            names.append((find_out(), word))
        except (OSError, KeyError):
            pass

    def hide(text: str) -> str:
        for pattern, word in HIDDEN:
            text = re.sub(pattern, word, text)
        for name, word in sorted((n for n in names if n[0]), key=lambda n: -len(n[0])):
            text = re.sub(rf"(?<!\w){re.escape(name)}(?!\w)", word, text)
        return text
    return hide
