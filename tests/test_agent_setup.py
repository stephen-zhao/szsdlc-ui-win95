"""Agentic actions in the desktop app (WI-0142): its settings file, and turning them on in a running viewer."""

from __future__ import annotations

import ast
import re
import subprocess
import sys
import threading
from pathlib import Path

import pytest

pytest.importorskip("claude_agent_sdk")

import agent_gateway  # noqa: E402
from szsdlc_ui_win95 import agent_setup, tray  # noqa: E402
from szsdlc_ui_win95.agent_setup import TEMPLATE, AgentSetup  # noqa: E402
from szsdlc_ui_win95.registry import Registry  # noqa: E402
from szsdlc_ui_win95.services import FEATURES, AssistService, ViewerService  # noqa: E402

BLOCKS = re.split(r"\n\n\n", TEMPLATE)


def uncommented(block: str) -> str:
    """A block as a person leaves it who followed the file's own advice."""
    return re.sub(r"(?m)^#(?=[^ \n])", "", block)


class App:
    """The agentic half of a running desktop app; `said` and `shown` are what a person saw."""

    def __init__(self, folder: Path):
        self.assist = AssistService(ViewerService(Registry()), None, FEATURES)
        self.said, self.shown, self.ready = [], [], 0
        self.setup = AgentSetup(folder, self.assist, self.shown.append)
        self.setup.on_change = lambda said: self.said.append(said) if said else None
        self.setup.on_ready = lambda: setattr(self, "ready", self.ready + 1)

    def lists(self, *programs, name="this pc") -> None:
        self.setup.settings.write_text("".join(
            f"[targets.'{name}{i or ''}']\nkind = 'local'\nclaude = '{p}'\n" for i, p in enumerate(programs)),
            encoding="utf-8")

    def check(self) -> str:
        self.setup.check().join(60)
        return self.setup.report.read_text(encoding="utf-8")


@pytest.fixture
def app(tmp_path, monkeypatch) -> App:
    monkeypatch.setattr("agent_gateway.checks.RUN_FOR", 0.5)
    folder = tmp_path / "local"
    folder.mkdir()
    return App(folder)


# -- the file --------------------------------------------------------------------------
def test_settings_are_made_once_and_then_only_opened(app):
    app.setup.edit()
    assert app.shown == [app.setup.settings] and app.setup.settings.read_text(encoding="utf-8") == TEMPLATE
    app.setup.settings.write_text("# mine", encoding="utf-8")
    app.setup.edit()
    assert len(app.shown) == 2 and app.setup.settings.read_text(encoding="utf-8") == "# mine"


def test_the_template_as_it_is_turns_nothing_on(app):
    app.setup.edit()
    app.setup.start()
    assert (app.setup.state, app.said, app.assist.available) == ("Off", [], False)
    assert TEMPLATE.isascii()


@pytest.mark.parametrize("name, kind", [("build box", "Ssh"), ("this computer", "Local")])
def test_each_example_works_once_its_marks_are_gone(app, name, kind):
    block = next(b for b in BLOCKS if f'[targets."{name}"]' in b)
    app.setup.settings.write_text(TEMPLATE.replace(block, uncommented(block)), encoding="utf-8")
    app.setup.start()
    assert app.setup.state == f"On: {name}"
    assert type(app.assist.assistant.gateway.targets[name]).__name__ == kind


@pytest.mark.skipif(sys.platform != "win32", reason="Notepad is Windows' own")
def test_notepad_opens_on_windows(tmp_path, monkeypatch):
    started, real = [], subprocess.Popen
    monkeypatch.setattr(agent_setup.subprocess, "Popen", lambda args: started.append(real(args)) or started[-1])
    path = tmp_path / "a folder" / "agents.toml"
    path.parent.mkdir()
    path.write_text(TEMPLATE, encoding="utf-8")
    agent_setup.show_text(path)
    (notepad,) = started
    try:
        assert Path(notepad.args[0]).is_file() and notepad.args[1:] == [str(path)]
        # It stays open, or hands the file to a Notepad of its own and ends well.
        try:
            assert notepad.wait(3) == 0
        except subprocess.TimeoutExpired:
            pass
    finally:
        notepad.kill()


def test_without_notepad_the_folder_opens(tmp_path, monkeypatch):
    def gone(args):
        raise FileNotFoundError(args[0])

    opened = []
    monkeypatch.setattr(agent_setup.sys, "platform", "win32")
    monkeypatch.setattr(agent_setup.subprocess, "Popen", gone)
    monkeypatch.setattr(agent_setup.os, "startfile", opened.append, raising=False)
    agent_setup.show_text(tmp_path / "agents.toml")
    assert opened == [tmp_path]


# -- at launch -------------------------------------------------------------------------
def test_at_launch_nothing_is_tried(app, claude):
    app.lists(claude[0])
    app.setup.start()
    assert app.setup.state == "On: this pc" and not claude[1].exists(), "no turn ran"


def test_a_file_an_older_notepad_saved(app, claude):
    app.lists(claude[0])
    app.setup.settings.write_bytes(b"\xef\xbb\xbf" + app.setup.settings.read_bytes())
    app.setup.start()
    assert app.setup.state == "On: this pc"


@pytest.mark.parametrize("text, says", [
    (b"[targets.box]\nkind = 'ssh'\n", "needs a host"), (b"kind = ", "not valid TOML"),
    ("[targets]".encode("utf-16"), "cannot be read")])
def test_a_wrong_file_is_told_and_leaves_them_off(app, capsys, text, says):
    app.setup.settings.write_bytes(text)
    app.setup.start()
    assert app.setup.state == "Off: the settings are wrong" and not app.assist.available
    assert len(app.said) == 1 and "agents.toml" in app.said[0] and says in app.said[0]
    assert says in capsys.readouterr().err  # the viewer's log


# -- check and turn on -----------------------------------------------------------------
def test_a_check_that_passes_turns_them_on(app, claude):
    app.setup.start()
    app.lists(claude[0])
    said = app.check()
    assert "Everything works." in said and said.endswith("Agentic actions are on.\n")
    assert app.setup.state == "On: this pc" and app.assist.places() == {"refine": "this pc"}
    assert app.shown == [app.setup.report] and app.ready == 1


def test_one_that_fails_changes_nothing(app, claude, tmp_path):
    app.lists(tmp_path / "gone.exe", name="new pc")
    said = app.check()
    assert "FAIL" in said and said.endswith("Agentic actions stay off.\n") and not app.assist.available
    app.lists(claude[0])
    app.check()
    was = app.assist.assistant
    for wrong in ("[targets.box]\nkind = 'ssh'\n", "[targets.box]\nkind = 'local'\nclaude = 'no such program'\n"):
        app.setup.settings.write_text(wrong, encoding="utf-8")
        said = app.check()
        assert "FAIL  agents.toml: " in said and said.endswith("stay on, as they were.\n")
        assert app.assist.assistant is was and app.setup.state == "On: this pc"
    assert app.ready == 1


def test_one_that_runs_and_fails_changes_nothing_either(app, claude, monkeypatch):
    app.lists(claude[0])
    monkeypatch.setenv("STUB_FAIL", "Not logged in")
    said = app.check()
    assert "ok    Claude Code found" in said and "FAIL  Not logged in" in said and "/login" in said
    assert said.endswith("Agentic actions stay off.\n") and not app.assist.available and app.ready == 0
    monkeypatch.delenv("STUB_FAIL")
    app.check()
    was = app.assist.assistant
    monkeypatch.setenv("STUB_FAIL", "Not logged in")
    assert app.check().endswith("stay on, as they were.\n") and app.assist.assistant is was and app.ready == 1


@pytest.mark.parametrize("off", [lambda file: file.unlink(), lambda file: file.write_text(TEMPLATE, encoding="utf-8")])
def test_a_file_that_lists_nothing_turns_them_off(app, claude, off):
    app.lists(claude[0])
    app.setup.start()
    off(app.setup.settings)
    assert "actions are off" in app.check()
    assert (app.setup.state, app.assist.available, app.ready) == ("Off", False, 0)


def test_one_check_at_a_time(app, claude, monkeypatch):
    app.lists(claude[0])
    go, checked = threading.Event(), []
    monkeypatch.setattr(agent_setup, "check", lambda assistant, say: checked.append(1) or go.wait(20))
    first = app.setup.check()
    assert app.setup.state == "Checking…" and app.setup.check() is None
    go.set()
    first.join(20)
    assert checked == [1] and app.setup.state == "On: this pc"
    app.setup.check().join(20)
    assert len(checked) == 2


def test_a_check_that_breaks_says_so_and_can_be_run_again(app, claude, monkeypatch, capsys):
    app.lists(claude[0])
    monkeypatch.setattr(agent_setup, "check", lambda assistant, say: 1 / 0)
    said = app.check()
    assert "The check itself failed: ZeroDivisionError" in said and "stay off" in said
    assert "Traceback" in capsys.readouterr().err
    monkeypatch.undo()
    monkeypatch.setattr("agent_gateway.checks.RUN_FOR", 0.5)
    assert "Everything works." in app.check()


# -- what it says ----------------------------------------------------------------------
def test_nothing_the_app_can_show_names_an_option_of_the_command():
    """A person with the app has no command line to give one to."""
    files = [*Path(agent_gateway.__file__).parent.glob("*.py"), Path(agent_setup.__file__), Path(tray.__file__)]
    for file in files:
        tree = ast.parse(file.read_text(encoding="utf-8"))
        documents = {id(node.value) for node in ast.walk(tree) if isinstance(node, ast.Expr)}
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in documents:
                assert "--agent" not in node.value, f"{file.name}:{node.lineno}: {node.value}"
