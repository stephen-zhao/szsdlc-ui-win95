"""agent_gateway.Assistant: the locked-down options, the proposal tools, and one turn (WI-0088)."""

from __future__ import annotations

import asyncio

import pytest

claude_agent_sdk = pytest.importorskip("claude_agent_sdk")
from claude_agent_sdk import AssistantMessage, PermissionResultAllow, PermissionResultDeny, ResultMessage, TextBlock  # noqa: E402

from agent_gateway import Assistant, AssistantError, Call, Feature, Local, ProposalTool  # noqa: E402
from agent_gateway.assistant import RECORDED, Recorder, validation_errors  # noqa: E402
from agent_gateway.runners import Connection  # noqa: E402

SCHEMA = {"type": "object", "required": ["title"], "additionalProperties": False,
          "properties": {"title": {"type": "string", "minLength": 1}, "tags": {"type": "array", "items": {"type": "string"}}}}
TOOL = ProposalTool("propose_items", "Propose the items.", SCHEMA)


def options(session=None):
    return Assistant(Local("/opt/claude"), max_turns=3).options("Be brief.", Recorder([TOOL]), session)


def test_the_session_is_locked_down():
    o = options()
    assert o.tools == []                       # no built-in tools at all
    assert o.setting_sources == []             # none of the user's settings, so none of their hooks
    assert o.plugins == []
    assert o.strict_mcp_config is True         # none of the user's MCP servers
    assert o.allowed_tools == []               # can_use_tool is the one gate
    assert set(o.mcp_servers) == {"propose"}
    assert o.system_prompt == "Be brief."
    assert (o.max_turns, o.resume) == (3, None)
    near = Local("/opt/claude", "/work").connect(o, 1).client
    assert (near.options.tools, near.options.setting_sources) == ([], [])
    ran = near._custom_transport
    assert (ran.command[0], ran.directory) == ("/opt/claude", "/work")
    assert {"--tools=", "--setting-sources=", "--strict-mcp-config"} <= set(ran.command)


def test_a_reply_resumes_its_session():
    assert options("sess-1").resume == "sess-1"


def test_can_use_tool_allows_only_the_proposal_tools():
    o = options()
    allow = asyncio.run(o.can_use_tool("mcp__propose__propose_items", {}, None))
    deny = asyncio.run(o.can_use_tool("Bash", {"command": "rm -rf /"}, None))
    assert isinstance(allow, PermissionResultAllow)
    assert isinstance(deny, PermissionResultDeny) and "only propose" in deny.message


def test_a_valid_call_is_recorded_and_an_invalid_one_answered():
    rec = Recorder([TOOL])
    handle = rec.handler(TOOL)
    bad = asyncio.run(handle({"tags": "viewer"}))
    assert bad["is_error"] is True
    assert "(input): 'title' is a required property" in bad["content"][0]["text"]
    assert "tags: 'viewer' is not of type 'array'" in bad["content"][0]["text"]
    assert rec.calls == []
    good = asyncio.run(handle({"title": "Refine with an agent", "tags": ["viewer"]}))
    assert good["content"][0]["text"] == RECORDED and "is_error" not in good
    assert rec.calls == [Call("propose_items", {"title": "Refine with an agent", "tags": ["viewer"]})]


def test_validation_errors_is_empty_for_a_valid_value():
    assert validation_errors(SCHEMA, {"title": "x"}) == []


class Fake:
    """A runner whose client plays a turn: records what it was sent, and yields the given messages."""

    def __init__(self, messages, fail=None):
        self.messages, self.fail = messages, fail
        self.sent: list[str] = []
        self.options = None
        self.closed = False

    login_fix = ""

    def connect(self, options, timeout):
        self.options = options
        return Connection(_Client(self))


class _Client:
    def __init__(self, fake):
        self.fake = fake

    async def connect(self):
        if self.fake.fail:
            raise self.fake.fail

    async def query(self, text):
        self.fake.sent.append(text)

    async def receive_response(self):
        for m in self.fake.messages:
            yield m

    async def disconnect(self):
        self.fake.closed = True


def result(session="sess-9", is_error=False):
    return ResultMessage(subtype="success", duration_ms=1, duration_api_ms=1, is_error=is_error,
                         num_turns=1, session_id=session)


def test_a_turn_gathers_text_and_the_session():
    fake = Fake([AssistantMessage(content=[TextBlock("Here is a draft.")], model="m"),
                       AssistantMessage(content=[TextBlock("  ")], model="m"), result()])
    turn = Assistant(fake).turn(Feature("draft", "Be brief.", [TOOL]), "Refine IDEA-1")
    assert (turn.session, turn.text, turn.calls, turn.is_error) == ("sess-9", "Here is a draft.", [], False)
    assert fake.sent == ["Refine IDEA-1"] and fake.closed


def test_a_turn_that_cannot_start_is_an_assistant_error():
    fake = Fake([], fail=RuntimeError("Claude Code not found"))
    with pytest.raises(AssistantError, match="Claude Code not found"):
        Assistant(fake).turn(Feature("draft", "x", [TOOL]), "y")
    assert fake.closed


def test_a_turn_with_no_result_is_an_assistant_error():
    with pytest.raises(AssistantError, match="without a result"):
        Assistant(Fake([])).turn(Feature("draft", "x", [TOOL]), "y")
