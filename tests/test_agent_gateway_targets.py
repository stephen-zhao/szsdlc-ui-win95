"""agent_gateway.targets and .checks: the computers a config file lists, and trying each one for real (WI-0089)."""

from __future__ import annotations

import os
import sys

import pytest

pytest.importorskip("claude_agent_sdk")

from test_agent_gateway_ssh import PROGRAM, STAND_IN, install, posix  # noqa: E402

from agent_gateway import (  # noqa: E402
    AssistantError,
    ConfigError,
    Feature,
    Gateway,
    Local,
    ProposalTool,
    check,
    load,
)
from agent_gateway.checks import hider  # noqa: E402
from agent_gateway.ssh import Ssh  # noqa: E402

TOOL = ProposalTool("propose_items", "Propose the items.", {
    "type": "object", "required": ["title"], "properties": {"title": {"type": "string"}, "tags": {"type": "array"}}})


def written(tmp_path, text: str):
    path = tmp_path / "agents.toml"
    path.write_text(text, encoding="utf-8")
    return path


# -- the file -----------------------------------------------------------------------
def test_a_file_lists_targets_and_where_each_feature_runs(tmp_path):
    gateway = load(written(tmp_path, f"""
        default = "build box"
        [targets."build box"]
        kind = "ssh"
        host = "me@box"
        claude = "~/bin/claude"
        directory = "~/work"
        [targets.plain]
        kind = "ssh"
        host = "other"
        [targets.here]
        kind = "local"
        claude = '{sys.executable}'
        directory = '{tmp_path}'
        [features]
        refine = "here"
    """))
    box, plain, here = gateway.targets.values()
    assert (box.name, box.host, box.claude, box.directory) == ("build box", "me@box", "~/bin/claude", "~/work")
    assert (plain.claude, plain.directory) == ("claude", "")
    assert (here.cli_path, here.directory, here.name) == (sys.executable, str(tmp_path), "here")
    assert (gateway.target_for("refine"), gateway.target_for("another")) == ("here", "build box")


def test_the_first_target_is_the_default(tmp_path):
    gateway = load(written(tmp_path, '[targets.b]\nkind = "local"\n[targets.a]\nkind = "local"\n'))
    assert gateway.target_for("refine") == "b"


@pytest.mark.parametrize("text, says", [
    ("", "there is no target"),
    ("[targets.a", "not valid TOML"),
    ("targets = 3", "a table for each target"),
    ("[targets]\na = 3", "a table for each target"),
    ("[targets.a]\nhost = 'x'", "targets.a: kind has to be one of local, ssh"),
    ("[targets.a]\nkind = 'cloud'", "kind has to be one of local, ssh"),
    ("[targets.a]\nkind = ['ssh']", "kind has to be one of local, ssh"),
    ("[targets.a]\nkind = 'ssh'", "targets.a: an ssh target needs a host"),
    ("[targets.a]\nkind = 'ssh'\nhost = '-oProxyCommand=x'", "targets.a: host is not one"),
    ("[targets.a]\nkind = 'ssh'\nhost = 3", "host has to be a text"),
    ("[targets.a]\nkind = 'ssh'\nhost = ''", "host has to be a text"),
    ("[targets.a]\nkind = 'ssh'\nhost = 'x'\npassword = 'y'", "targets.a has 'password', which is not a setting"),
    ("[targets.a]\nkind = 'local'\nhost = 'x'", "targets.a has 'host'"),
    ("[targets.a]\nkind = 'local'\nclaude = 'no-such-program'", "targets.a: claude is not a program"),
    ("[targets.a]\nkind = 'local'\ndirectory = '/no/such/place'", "targets.a: its directory is not there"),
    ("[targets.'']\nkind = 'local'", "has no name"),
    ("[targets.a]\nkind = 'local'\n[feature]\nrefine = 'a'", "the file has 'feature'"),
    ("default = 'b'\n[targets.a]\nkind = 'local'", "default names 'b', which is not one of the targets: a"),
    ("default = 3\n[targets.a]\nkind = 'local'", "default has to be the name of a target"),
    ("features = 3\n[targets.a]\nkind = 'local'", "features has to be a table"),
    ("[targets.a]\nkind = 'local'\n[features]\nrefine = 'b'", "features.refine names 'b'"),
])
def test_a_file_that_cannot_be_used_says_where(tmp_path, text, says):
    with pytest.raises(ConfigError) as caught:
        load(written(tmp_path, text))
    assert says in str(caught.value)


def test_a_file_that_is_not_there(tmp_path):
    with pytest.raises(ConfigError, match="cannot be read"):
        load(tmp_path / "none.toml")


# -- a turn ----------------------------------------------------------------------------
def test_a_feature_runs_on_its_own_target_unless_another_is_named(claude):
    gateway = Gateway({"broken": Local("/no/such/claude", name="broken"), "works": Local(str(claude[0]))},
                      features={"draft": "works"})
    draft, other = (Feature(name, "Be brief.", [TOOL]) for name in ("draft", "other"))
    assert gateway.turn(draft, "x").calls and gateway.turn(other, "x", target="works").calls
    with pytest.raises(AssistantError):
        gateway.turn(other, "x")


@pytest.mark.parametrize("target", ["me@box", "/usr/bin/env", "-oProxyCommand=x"])
def test_only_a_listed_target_can_be_named(claude, target):
    gateway = Gateway({"works": Local(str(claude[0]))})
    with pytest.raises(AssistantError, match="no target called"):
        gateway.turn(Feature("draft", "x", [TOOL]), "y", target=target)
    assert not claude[1].exists(), "nothing ran"


# -- the check --------------------------------------------------------------------------
def checked(gateway) -> tuple[bool, str]:
    said: list[str] = []
    return check(gateway, said.append), "\n".join(said)


def test_a_target_here_passes_step_by_step(claude, monkeypatch):
    monkeypatch.setattr("agent_gateway.checks.RUN_FOR", 1)
    passed, said = checked(Gateway({"mine": Local(str(claude[0]), name="mine")}))
    assert passed, said
    steps = ["This computer: ", "Target 1 of 1, this computer", "ok    Reached: ", "found: 0.0.0 (stand-in)",
             "ok    Logged in, and answered in ", "ok    Stopped when asked", "Everything works."]
    at = [said.index(step) for step in steps]
    assert at == sorted(at)


@posix
def test_a_target_over_ssh_passes_and_one_that_fails_says_what_to_do(tmp_path, monkeypatch):
    monkeypatch.setattr("agent_gateway.checks.RUN_FOR", 1)
    home = tmp_path / "far"
    home.mkdir()
    install(home)
    monkeypatch.setenv("STUB_FAR_HOME", str(home))
    works = Ssh("the build box", "me@box", PROGRAM, ssh=STAND_IN)
    without = Ssh("the old laptop", "me@laptop", "no-such-claude", ssh=STAND_IN)
    passed, said = checked(Gateway({r.name: r for r in (works, without)}))
    assert not passed and "Target 1 of 2, over ssh\n  ok    Reached: Linux" in said and "0.0.0 (stand-in)" in said
    second = said[said.index("Target 2 of 2"):]
    assert "FAIL  Claude Code was not found on target 2." in second and "Install it there" in second
    assert second.endswith("Something failed: see FAIL above.")
    for private in ("build box", "old laptop", "me@", "laptop", str(tmp_path), PROGRAM, os.uname().nodename):
        assert private not in said, private


@posix
@pytest.mark.parametrize("env, says", [
    ({"STUB_FAIL": "Not logged in · Please run /login"}, ("FAIL  Not logged in", "Log in on target 1", "/login")),
], ids=["not-logged-in"])
def test_a_login_is_only_known_from_a_turn(tmp_path, monkeypatch, env, says):
    install(tmp_path, **env)
    monkeypatch.setenv("STUB_FAR_HOME", str(tmp_path))
    passed, said = checked(Gateway({"box": Ssh("box", "box", PROGRAM, ssh=STAND_IN)}))
    assert not passed and "ok    Claude Code found" in said and all(s in said for s in says), said


def test_a_claude_that_is_not_there(tmp_path):
    passed, said = checked(Gateway({"here": Local(str(tmp_path / "claude"), name="here")}))
    assert not passed and "FAIL  Claude Code was not found on target 1." in said


def test_what_is_printed_can_be_passed_on(monkeypatch):
    monkeypatch.setattr("socket.gethostname", lambda: "janes-pc")
    monkeypatch.setattr("getpass.getuser", lambda: "jane")
    hide = hider([("Jane's Mac", "target 1"), ("jane@mac.home.example", "its host")])
    said = hide("jane@mac.home.example: no key. Jane's Mac: cannot open /Users/jane/.ssh/id_x, C:\\Users\\Jane Doe\\a b, "
                "~/.claude/x or \\\\nas\\jane\\y; mac.home.example, 10.0.0.7:22, proxy.corp.example:8080 or gw:3128 "
                "said https://gw.corp.example/a no. See https://docs.claude.com/x, or use /login. janes-pc, jane. "
                "2.1.358 (Claude Code)")
    for private in ("jane", "mac.home", "10.0", "corp", "gw", "nas", "Doe", ".ssh", ".claude/"):
        assert private.lower() not in said.lower(), (private, said)
    for kept in ("no key", "target 1", "/login", "https://docs.claude.com/x", "2.1.358 (Claude Code)"):
        assert kept in said, (kept, said)
