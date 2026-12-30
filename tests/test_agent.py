"""`--agent`: the gateway wired into the viewer, from the option to an applied draft (WI-0088).

The Agent SDK is the real one; the `claude` it starts is a stand-in, so no key and no model.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys

import pytest

from szsdlc_ui_win95 import cli
from szsdlc_ui_win95.agent import HERE, AgentError, GatewayAssistant, connect
from szsdlc_ui_win95.project import Project
from szsdlc_ui_win95.services import Brief, ProposalTool, Turn, Unavailable
from szsdlc_ui_win95.web.wire_model import MetaResponse
from test_assist import Scripted
from test_assist_routes import APPLY, REFINE, serving
from test_server import call

pytest.importorskip("claude_agent_sdk")

import agent_gateway  # noqa: E402

BRIEF = Brief("refine", "Only propose.", ProposalTool("propose_items", "Propose.", {"type": "object"}))


# -- a draft, all the way ----------------------------------------------------------
def test_a_draft_a_reply_and_apply_through_the_agent_sdk(project, claude, monkeypatch):
    exe, log = claude
    monkeypatch.setenv("STUB_TYPE", "work_item")
    with serving(project, assistant=connect(str(exe))) as (post, _, _server):
        status, _, draft = post(REFINE, {"note": "Keep it small"})
        assert status == 200 and draft["text"] == "Proposed: Refine with an agent"
        assert [(i["type"], i["title"]) for i in draft["draft"]["items"]] == [("work_item", "Refine with an agent")]
        seen = json.loads(log.read_text(encoding="utf-8"))
        assert seen["user"] == "Keep it small"
        assert "maybe a dark scheme" in seen["context"][0].lower() and "Ship the viewer" in seen["context"][0]
        # Others on the computer can read a command line, so nothing of the project's or the person's is on it.
        argv = " ".join(seen["argv"])
        for private in ("dark scheme", "Ship the viewer", "EPIC-0001", "IDEA-0001", "work_item", "Keep it small"):
            assert private not in argv, private
        first = next(a["response"]["mcp_response"]["result"] for a in seen["answers"]
                     if a["response"].get("mcp_response", {}).get("id") == 3)
        assert first["isError"] and "'no such type' is not one of" in first["content"][0]["text"]

        status, _, again = post(f"/api/p/proj/assist/{draft['session']}/reply", {"message": "Another title"})
        assert status == 200 and again["draft"]["items"][0]["title"] == "Retitled after the reply"
        seen = json.loads(log.read_text(encoding="utf-8"))
        assert "--resume" in " ".join(seen["argv"]) and seen["context"] == []

        status, _, out = post(APPLY, {k: again[k] for k in ("expect", "draft")})
        assert status == 200 and out["refusal"] is None
    made = Project(project).entity(out["made"][0])
    assert made["title"] == "Retitled after the reply" and "## Done when" in made["body"]


def test_an_agent_without_credentials_is_a_502_that_says_so(project, claude, monkeypatch):
    monkeypatch.setenv("STUB_FAIL", "Not logged in")
    with serving(project, assistant=connect(str(claude[0]))) as (post, _, _server):
        status, _, out = post(REFINE, {})
    assert (status, out["title"], out["detail"]) == (502, "The agent did not answer", "Not logged in")
    assert out["fix"].startswith("Log in on the viewer's computer")


@pytest.mark.skipif(os.name == "nt", reason="the program is a shell script")
def test_a_program_that_is_not_an_agent_is_a_502(project, tmp_path):
    exe = tmp_path / "claude"
    exe.write_text("#!/bin/sh\nexit 3\n", encoding="utf-8")
    exe.chmod(0o755)
    with serving(project, assistant=connect(str(exe))) as (post, _, _server):
        assert post(REFINE, {})[0] == 502


# -- the adapter ---------------------------------------------------------------------
class Gateway:
    def __init__(self, answer):
        self.answer = answer

    def target_for(self, _feature):
        return "the build box"

    def turn(self, *_args):
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


def test_a_turn_cut_short_after_it_proposed_is_still_a_draft():
    call_ = agent_gateway.Call("propose_items", {"items": []})
    cut = agent_gateway.Turn("s", "", [call_], is_error=True)
    assert GatewayAssistant(Gateway(cut)).turn(BRIEF, "m") == Turn("s", "", [{"items": []}])


@pytest.mark.parametrize("answer, says", [
    (agent_gateway.AssistantError("It stopped."), "It stopped."),
    (agent_gateway.Turn("s", " ", is_error=True), "failed without a reason"),
], ids=["raised", "silent"])
def test_what_went_wrong_is_passed_on(answer, says):
    with pytest.raises(Unavailable, match=says) as caught:
        GatewayAssistant(Gateway(answer)).turn(BRIEF, "m")
    assert "logged in on the build box" in caught.value.fix


def test_a_fix_the_gateway_knows_is_passed_on():
    turn = agent_gateway.Turn("s", "Not logged in", is_error=True, fix="Log in there.")
    with pytest.raises(Unavailable) as caught:
        GatewayAssistant(Gateway(turn)).turn(BRIEF, "m")
    assert caught.value.fix == "Log in there."


# -- the option ----------------------------------------------------------------------
def runner(assistant, name=HERE):
    return assistant.gateway.targets[name]


def parse(*argv: str):
    return cli.build_parser().parse_args(argv)


def test_the_option_may_name_the_program_or_not():
    assert parse("proj").agent is None and parse("proj", "--agent").agent == ""
    assert parse("proj", "--agent", "/opt/claude").agent == "/opt/claude"
    assert (parse("--agent", "--", "proj").agent, parse("--agent", "--", "proj").projects) == ("", ["proj"])
    assert runner(connect()).cli_path is None  # the SDK's own


def test_a_named_program_is_found_before_anything_is_served(claude, project, monkeypatch, capsys):
    exe, _ = claude
    monkeypatch.setenv("PATH", str(exe.parent))
    found = runner(connect("claude")).cli_path  # by name, on the PATH
    assert os.path.normcase(found) == os.path.normcase(exe)
    monkeypatch.setattr(cli, "open_projects", lambda args: pytest.fail("projects were opened first"))
    assert cli.main(["--agent", str(project)]) == 2  # `--agent PROJECT`, an easy slip
    said = capsys.readouterr().err
    assert "not a program" in said and "name the project first" in said


CONFIG = """
default = "build box"
[targets."build box"]
kind = "ssh"
host = "box"
"""


def test_a_config_file_says_where_it_runs(project, tmp_path, capsys):
    path = tmp_path / "agents.toml"
    path.write_text(CONFIG, encoding="utf-8")
    assistant = connect("", str(path))
    assert assistant.where("refine") == "build box" and runner(assistant, "build box").host == "box"
    with serving(project, assistant=assistant) as (_post, _, server):
        assert call(server, "GET", "/api/meta")[2]["agents"] == {"refine": "build box"}  # its name, and no host
    path.write_text(CONFIG.replace("ssh", "cloud"), encoding="utf-8")
    assert cli.main([str(project), "--agent-config", str(path)]) == 2
    assert "--agent-config: targets.build box: kind has to be one of" in capsys.readouterr().err


def test_one_of_the_two_options(capsys):
    with pytest.raises(SystemExit):
        parse("proj", "--agent", "--agent-config", "x.toml")
    assert "not allowed with" in capsys.readouterr().err


def test_the_check_says_each_step_and_exits_with_the_outcome(claude, monkeypatch, capsys):
    monkeypatch.setattr("agent_gateway.checks.RUN_FOR", 1)
    monkeypatch.setattr(cli, "open_projects", lambda args: pytest.fail("projects were opened"))
    assert cli.main(["--agent", str(claude[0]), "--agent-check"]) == 0
    said = capsys.readouterr().out
    assert said.startswith("szsdlc-ui-win95 ") and "Stopped when asked" in said and "Everything works." in said
    monkeypatch.setenv("STUB_FAIL", "Not logged in")
    assert cli.main(["--agent", str(claude[0]), "--agent-check"]) == 1
    said = capsys.readouterr().out
    assert "FAIL  Not logged in" in said and "/login" in said


def test_without_the_extra_it_says_what_to_install(monkeypatch, capsys):
    monkeypatch.setitem(sys.modules, "claude_agent_sdk", None)
    with pytest.raises(AgentError, match="agent extra"):
        connect()
    assert cli.main(["--agent"]) == 2 and "[agent]" in capsys.readouterr().err


def test_a_viewer_without_the_option_loads_no_agent_code():
    """A viewer-only install lacks the SDK, and the desktop app bundles neither."""
    code = ("import sys, szsdlc_ui_win95.cli, szsdlc_ui_win95.desktop;"
            "print(sorted({'agent_gateway', 'claude_agent_sdk'} & set(sys.modules)))")
    assert subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout == "[]\n"
    code = "import sys, szsdlc_ui_win95.desktop; print('szsdlc_ui_win95.agent' in sys.modules)"
    assert subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout == "False\n"


class Served:
    server_port = 8095

    def serve_forever(self):
        raise KeyboardInterrupt

    def server_close(self):
        pass


@pytest.mark.parametrize("options, says, wired", [
    ([], "(editing through szsdlc; Ctrl-C", False),
    (["--agent"], "agentic actions on;", True),
    (["--agent", "--read-only"], "read-only, so agentic actions stay off;", True),
], ids=["without", "with", "read-only"])
def test_the_command_hands_it_to_the_server_and_says_so(project, monkeypatch, capsys, options, says, wired):
    given = {}
    monkeypatch.setattr(cli, "make_server", lambda *args, **kwargs: given.update(kwargs) or Served())
    assert cli.main([str(project), "--no-registered", *options]) == 0
    assert says in capsys.readouterr().out and (given["assistant"] is not None) is wired


def test_a_snapshot_needs_no_agent_and_says_it_has_none(project, tmp_path, monkeypatch):
    monkeypatch.setitem(sys.modules, "claude_agent_sdk", None)
    out = tmp_path / "snap.html"
    assert cli.main([str(project), "--export", str(out), "--agent"]) == 0
    assert '"agentic": false' in out.read_text(encoding="utf-8").replace('"agentic":false', '"agentic": false')


# -- what the page is told ---------------------------------------------------------------
@pytest.mark.parametrize("options, agentic", [
    ({"assistant": Scripted()}, True), ({"assistant": None}, False),
    ({"assistant": Scripted(), "read_only": True}, False),
], ids=["with", "without", "read-only"])
def test_meta_says_whether_agentic_actions_can_be_used(project, options, agentic):
    with serving(project, **options) as (_post, _, server):
        meta = call(server, "GET", "/api/meta")[2]
    told = MetaResponse.model_validate(meta)
    assert told.agentic is agentic and told.agents == ({"refine": "the test's computer"} if agentic else {})
