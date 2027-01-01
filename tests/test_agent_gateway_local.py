"""Claude Code on this computer (WI-0142): which program runs, and what is said when it does not."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

pytest.importorskip("claude_agent_sdk")

from agent_gateway import Assistant, AssistantError, Feature, Local, ProposalTool, process, runners  # noqa: E402

TOOL = ProposalTool("propose", "Propose.", {"type": "object"})
posix = pytest.mark.skipif(os.name == "nt", reason="the program is a shell script")


def turn(runner, **kwargs):
    return Assistant(runner, **kwargs).turn(Feature("draft", "Be brief.", [TOOL]), "x")


def program(path: Path, script: str = "exit 0") -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"#!/bin/sh\n{script}\n", encoding="utf-8")
    path.chmod(0o755)
    return str(path)


@pytest.fixture
def computer(tmp_path, monkeypatch):
    """A computer with nothing installed: an empty home and PATH, and an Agent SDK without a program of its own."""
    monkeypatch.setattr(runners, "sdks_claude", lambda: None)
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    monkeypatch.setenv("PATH", str(tmp_path / "bin"))
    return tmp_path


# -- which program ---------------------------------------------------------------------
def test_the_named_program_then_the_sdks_own_then_an_installed_one(computer, monkeypatch):
    installed = program(computer / ("bin/claude.exe" if os.name == "nt" else "bin/claude"))
    assert Local().program() == installed
    monkeypatch.setattr(runners, "sdks_claude", lambda: "/sdk/claude")
    assert Local().program() == "/sdk/claude"
    assert Local("/opt/claude").program() == "/opt/claude"


def test_on_windows_only_a_native_program_and_never_the_current_directory(computer, monkeypatch):
    npm, native = computer / "npm", computer / "home/.local/bin/claude.exe"
    for path in (npm / "claude", npm / "claude.cmd", computer / "here/claude.exe"):
        program(path)
    monkeypatch.setenv("PATH", os.pathsep.join(["", ".", str(npm)]))
    monkeypatch.chdir(computer / "here")
    assert runners.find_claude(windows=True) is None
    program(native)
    assert runners.find_claude(windows=True) == str(native)
    program(npm / "claude.exe")
    assert runners.find_claude(windows=True) == str(npm / "claude.exe")


@pytest.mark.parametrize("name", ["claude", "claude.exe", "Claude", "my-claude"])
def test_a_name_never_finds_a_program_in_the_current_directory(computer, monkeypatch, name):
    """What Windows' own search finds first, whatever the spelling."""
    from agent_gateway import targets

    which = targets.shutil.which
    here = program(computer / "here" / (name if name.endswith(".exe") or os.name != "nt" else f"{name}.exe"))

    def as_windows(cmd, *args, **kwargs):
        return here if not os.path.dirname(cmd) else which(cmd, *args, **kwargs)
    monkeypatch.setattr(targets.shutil, "which", as_windows)
    monkeypatch.setattr(targets, "find_claude", lambda: None)
    monkeypatch.chdir(computer / "here")
    monkeypatch.setenv("PATH", os.pathsep.join(["", ".", str(computer / "bin")]))
    assert targets.find(name) is None
    installed = program(computer / "bin" / Path(here).name)
    assert os.path.normcase(targets.find(name)) == os.path.normcase(installed)
    assert targets.find(here) == here  # a path is what the person named


def test_npms_script_is_found_so_that_it_can_be_refused(computer, monkeypatch):
    from agent_gateway import targets

    monkeypatch.setattr(targets, "find_claude", lambda: None)
    monkeypatch.setenv("PATH", str(computer / "npm"))
    script = program(computer / "npm" / ("claude.cmd" if os.name == "nt" else "claude"))
    assert os.path.normcase(targets.find("claude")) == os.path.normcase(script)


@pytest.mark.skipif(os.name == "nt", reason="the places are a Mac's and Linux's")
def test_elsewhere_the_path_and_then_where_the_installers_put_it(computer):
    local = program(computer / "home/.local/bin/claude")  # a desktop app's PATH often lacks it
    assert runners.find_claude(windows=False) == local
    on_path = program(computer / "bin/claude")
    assert runners.find_claude(windows=False) == on_path


@pytest.mark.parametrize("script", ["C:/npm/claude.cmd", "C:/npm/CLAUDE.BAT", "C:/npm/claude.cmd. "])
def test_a_batch_file_is_never_run(script):
    for attempt in (lambda: turn(Local(script)), Local(script).probe):
        with pytest.raises(AssistantError, match="npm's, a script") as failed:
            attempt()
        assert "native" in failed.value.fix


def test_npms_script_alone_is_not_called_missing(computer, monkeypatch):
    monkeypatch.setattr(runners, "find_claude", lambda: None)  # as on Windows, where the PATH has claude.cmd alone
    monkeypatch.setattr(runners.shutil, "which", lambda name: "C:/npm/claude.cmd")
    with pytest.raises(AssistantError, match="npm's, a script"):
        turn(Local())
    monkeypatch.setattr(runners.shutil, "which", lambda name: None)
    with pytest.raises(AssistantError, match="was not found on this computer"):
        turn(Local())


# -- what is said ----------------------------------------------------------------------
def test_a_program_or_a_directory_that_is_not_there(tmp_path):
    with pytest.raises(AssistantError, match="was not found on my pc") as failed:
        turn(Local(str(tmp_path / "claude"), name="my pc"))
    assert "Install it" in failed.value.fix
    with pytest.raises(AssistantError, match="directory set for my pc is not there"):
        turn(Local(sys.executable, str(tmp_path / "gone"), "my pc"))


@posix
def test_a_program_that_cannot_be_started(tmp_path):
    (tmp_path / "claude").write_text("not a program", encoding="utf-8")
    with pytest.raises(AssistantError, match="could not be started"):
        turn(Local(str(tmp_path / "claude")))


@posix
@pytest.mark.parametrize("script, says", [
    ("echo 'out of cheese' >&2; exit 3", "stopped: out of cheese"),
    ("exit 3", "stopped: it did not say why"),
    ("echo \"error: unknown option '--strict'\" >&2; exit 1", "too old for this"),
])
def test_a_program_that_fails_says_why(tmp_path, script, says):
    with pytest.raises(AssistantError, match=says):
        turn(Local(program(tmp_path / "claude", script)))


@posix
def test_a_program_that_never_answers_is_ended(tmp_path, monkeypatch):
    monkeypatch.setattr(process, "CLOSE_GRACE", 0.3)
    pid = tmp_path / "pid"
    with pytest.raises(AssistantError, match="stopped after 1 seconds"):
        turn(Local(program(tmp_path / "claude", f"echo $$ > {pid}; exec sleep 60")), timeout=1)
    with pytest.raises(ProcessLookupError):
        os.kill(int(pid.read_text(encoding="utf-8")), 0)


# -- how it is started -----------------------------------------------------------------
def test_no_window_opens_and_it_is_not_part_of_another_claude_code(claude, monkeypatch, tmp_path):
    monkeypatch.setenv("CLAUDECODE", "1")
    started, start = [], process.asyncio.create_subprocess_exec

    async def remember(*command, **how):
        started.append(how)
        return await start(*command, **how)

    monkeypatch.setattr(process.asyncio, "create_subprocess_exec", remember)
    Assistant(Local(str(claude[0]), str(tmp_path))).turn(Feature("draft", "Be brief.", [SCHEMA_TOOL]), "x")
    how = started[0]
    assert "CLAUDECODE" not in how["env"] and how["env"]["PATH"] == os.environ["PATH"]
    assert how["cwd"] == str(tmp_path) and how["creationflags"] == process.NO_WINDOW
    assert bool(process.NO_WINDOW) is (os.name == "nt")


SCHEMA_TOOL = ProposalTool("propose_items", "Propose the items.", {
    "type": "object", "required": ["title"], "additionalProperties": False,
    "properties": {"title": {"type": "string"}, "tags": {"type": "array", "items": {"type": "string"}}}})
