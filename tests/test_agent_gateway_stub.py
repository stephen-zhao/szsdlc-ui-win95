"""agent_gateway.Assistant against a stand-in `claude` that speaks stream-json (WI-0088).

The Agent SDK runs as it would against Claude Code: a real subprocess, the real
control protocol, the real in-process MCP bridge for the proposal tool. Only
the model is missing. This proves the wiring with no model and no key.
"""

from __future__ import annotations

import json
import os
import threading
import time

import pytest

pytest.importorskip("claude_agent_sdk")

from agent_gateway import Assistant, AssistantError, Call, Feature, Local, ProposalTool, assistant  # noqa: E402

SCHEMA = {"type": "object", "required": ["title"], "additionalProperties": False,
          "properties": {"title": {"type": "string"}, "tags": {"type": "array", "items": {"type": "string"}}}}
TOOL = ProposalTool("propose_items", "Propose the items.", SCHEMA)


def test_a_turn_runs_end_to_end_through_the_sdk(claude):
    exe, log = claude
    turn = Assistant(Local(str(exe))).turn(Feature("draft", "Be brief.", [TOOL]), "Refine IDEA-0001")

    assert turn.session == "stub-session-1"
    assert turn.text == "Proposed: Refine with an agent"
    assert turn.calls == [Call("propose_items", {"title": "Refine with an agent"})], "only the valid call is recorded"
    assert not turn.is_error

    seen = json.loads(log.read_text(encoding="utf-8"))
    assert seen["user"] == "Refine IDEA-0001"
    assert [t["name"] for t in seen["tools"]["response"]["mcp_response"]["result"]["tools"]] == ["propose_items"]
    calls = [a["response"]["mcp_response"]["result"] for a in seen["answers"]
             if a["response"].get("mcp_response", {}).get("id") in (3, 4)]
    assert calls[0]["isError"] is True and "'title' is a required property" in calls[0]["content"][0]["text"]
    assert not calls[1].get("isError")
    permission = [a["response"] for a in seen["answers"] if "behavior" in a.get("response", {})]
    assert permission and permission[0]["behavior"] == "deny", "Bash is refused over the wire"


def test_the_lockdown_reaches_the_command_line(claude):
    exe, log = claude
    Assistant(Local(str(exe))).turn(Feature("draft", "Be brief.", [TOOL]), "x")
    argv = json.loads(log.read_text(encoding="utf-8"))["argv"]

    def value(flag):
        """The SDK passes most flags as --flag=value, a few as two arguments."""
        for i, a in enumerate(argv):
            if a.startswith(flag + "="):
                return a.split("=", 1)[1]
            if a == flag:
                return argv[i + 1]
        return None

    assert value("--tools") == "", "no built-in tools"
    assert value("--setting-sources") == "", "none of the user's settings, hooks or plugins"
    assert "--strict-mcp-config" in argv, "none of the user's MCP servers"
    assert json.loads(value("--mcp-config")) == {"mcpServers": {"propose": {"type": "sdk", "name": "propose"}}}
    assert value("--allowedTools") is None, "can_use_tool is the one gate"
    assert value("--permission-prompt-tool") == "stdio"
    assert value("--resume") is None


def test_the_context_goes_over_the_connection_and_not_on_the_command_line(claude):
    """However long it is: Windows stops a command line at about 32 000 characters."""
    exe, log = claude
    context = "The idea: a secret plan.\n" * 20_000
    turn = Assistant(Local(str(exe))).turn(Feature("draft", "Be brief.", [TOOL], context), "Refine it", session=None)
    seen = json.loads(log.read_text(encoding="utf-8"))
    assert turn.calls and (seen["context"], seen["user"]) == ([context], "Refine it")
    assert "secret" not in " ".join(seen["argv"])


def test_a_reply_resumes_the_session(claude):
    exe, log = claude
    turn = Assistant(Local(str(exe))).turn(Feature("draft", "Be brief.", [TOOL]), "Shorter title", session="stub-session-1")
    argv = json.loads(log.read_text(encoding="utf-8"))["argv"]
    assert "--resume=stub-session-1" in argv or argv[argv.index("--resume") + 1] == "stub-session-1"
    assert turn.calls == [Call("propose_items", {"title": "Retitled after the reply"})]


def test_a_turn_that_takes_too_long_is_stopped(claude, monkeypatch):
    exe, _ = claude
    monkeypatch.setenv("STUB_HANG", "1")
    began = time.monotonic()
    with pytest.raises(AssistantError, match="stopped after 1 seconds"):
        Assistant(Local(str(exe)), timeout=1).turn(Feature("draft", "Be brief.", [TOOL]), "x")
    assert time.monotonic() - began < 30, "it does not wait for the program"


@pytest.mark.skipif(os.name == "nt", reason="os.kill(pid, 0) asks nothing on Windows; it sends Ctrl+C")
def test_a_cancelled_turn_ends_its_program(claude, monkeypatch):
    exe, log = claude
    monkeypatch.setenv("STUB_HANG", "1")
    monkeypatch.setattr(assistant, "CANCEL_GRACE", 0.2)
    pid = log.with_name("stub.pid")
    monkeypatch.setenv("STUB_PID", str(pid))
    cancel = threading.Event()

    def when_running():
        while not pid.exists():
            time.sleep(0.05)
        cancel.set()

    threading.Thread(target=when_running, daemon=True).start()
    began = time.monotonic()
    with pytest.raises(AssistantError, match="cancelled"):
        Assistant(Local(str(exe))).turn(Feature("draft", "Be brief.", [TOOL]), "x", cancel=cancel)
    assert time.monotonic() - began < 30, "it does not wait for the program"
    with pytest.raises(ProcessLookupError):
        os.kill(int(pid.read_text(encoding="utf-8")), 0)


def test_a_turn_nobody_cancels_is_as_before(claude):
    turn = Assistant(Local(str(claude[0]))).turn(Feature("draft", "Be brief.", [TOOL]), "x", cancel=threading.Event())
    assert len(turn.calls) == 1 and not turn.is_error


def test_a_failed_turn_says_why(claude, monkeypatch):
    exe, _ = claude
    monkeypatch.setenv("STUB_FAIL", "Not logged in")
    turn = Assistant(Local(str(exe))).turn(Feature("draft", "Be brief.", [TOOL]), "x")
    assert turn.is_error and turn.text == "Not logged in" and turn.calls == []
