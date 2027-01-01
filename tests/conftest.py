"""Fixture projects are built with szsdlc's own CLI, so they are always valid ones.

Every test runs with szsdlc's per-user state (settings and the store registry)
redirected into a temporary directory, so nothing on the machine leaks in.
"""

from __future__ import annotations

import io
import os
import stat
import sys
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

import pytest
import yaml
from szsdlc import cli as sz_cli


@pytest.fixture(autouse=True)
def isolated_szsdlc(tmp_path_factory, monkeypatch):
    home = tmp_path_factory.mktemp("claude-config")
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(home))
    monkeypatch.delenv("CLAUDE_PROJECT_DIR", raising=False)
    # Inside a Claude Code turn szsdlc commits but leaves sending to the turn end;
    # outside one it sends after every command. Tests run as CI does: outside.
    monkeypatch.delenv("CLAUDECODE", raising=False)
    for key in list(os.environ):
        if key.startswith("SZSDLC_"):
            monkeypatch.delenv(key)
    return home


def szsdlc(project: Path, *args: str) -> str:
    """Run one szsdlc command in `project`; fail the test if szsdlc refuses."""
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = sz_cli.main(["-C", str(project), *args])
    assert code == 0, f"szsdlc {' '.join(args)} exited {code}: {err.getvalue()}"
    return out.getvalue()


PLAN = """# Plan

- [x] **Step 1:** Draw the tree
- [x] **Step 2:** Nest by the parent relation
- [ ] **Step 3:** Make the pane resizable
"""

DESIGN = """# Design

Reads [the guide](../../docs/guide.md) and `docs/guide.md`, and the
[relation model](../../requirements/REQ-0001-every-view-follows-traits.md).
See https://example.org/spec for background.
"""


@pytest.fixture
def asset_root(tmp_path) -> Path:
    """The repository a project describes, holding an out-of-tree document."""
    root = tmp_path / "assets"
    (root / "docs").mkdir(parents=True)
    (root / "docs" / "guide.md").write_text("# Guide\n\nOut of tree.\n", encoding="utf-8")
    return root


@pytest.fixture
def project(tmp_path) -> Path:
    """A small, valid project using szsdlc's default types."""
    root = tmp_path / "proj"
    root.mkdir()
    szsdlc(root, "init")
    szsdlc(root, "new", "epic", "--title", "Ship the viewer")
    szsdlc(root, "new", "requirement", "--title", "Every view follows traits")
    szsdlc(root, "new", "work_item", "--title", "Render the tree")
    szsdlc(root, "new", "work_item", "--title", "Draw the graph")
    szsdlc(root, "link", "WI-0001", "parent", "EPIC-0001")
    szsdlc(root, "link", "WI-0002", "parent", "EPIC-0001")
    szsdlc(root, "link", "WI-0001", "implements", "REQ-0001")
    szsdlc(root, "link", "WI-0002", "depends_on", "WI-0001")
    szsdlc(root, "tag", "WI-0001", "ui")
    for status in ("reviewed", "approved"):
        szsdlc(root, "set", "REQ-0001", f"status={status}")
    home = next((root / "work-items").glob("WI-0001-*"))
    (home / "design.md").write_text(DESIGN, encoding="utf-8")
    (home / "plan.md").write_text(PLAN, encoding="utf-8")
    for status in ("groomed", "ready"):
        szsdlc(root, "set", "WI-0001", f"status={status}")
    szsdlc(root, "schedule", "WI-0001", "--horizon", "now")
    szsdlc(root, "schedule", "EPIC-0001", "--horizon", "next")
    szsdlc(root, "capture", "maybe a dark scheme")
    szsdlc(root, "render")
    return root


#: A work item's way through ADR-0006's pipeline.
PIPELINE = {
    "groom": {"phases": ["queued", "active", "finished"], "to": ["design", "dropped"],
              "labels": {"active": "grooming", "finished": "groomed"}},
    "design": {"phases": ["queued", "active", "finished"], "to": ["execute", "dropped"],
               "requires_artifact": ["design.md"], "labels": {"active": "designing", "finished": "designed"}},
    "execute": {"phases": ["queued", "active", "finished"], "to": ["review", "dropped"],
                "labels": {"active": "executing", "finished": "executed"}},
    "review": {"phases": ["queued", "active"], "to": ["revise", "merge", "dropped"], "holder": "reviewers",
               "requires_artifact": ["plan.md"]},
    "revise": {"phases": ["queued", "active"], "to": ["review", "dropped"], "holder": "author",
               "labels": {"active": "revising"}},
    "merge": {"phases": ["queued"], "to": ["done", "dropped"], "holder": "owner"},
    "done": {"terminal": True},
    "dropped": {"terminal": True, "abandoned": True},
}


@pytest.fixture
def phased(tmp_path) -> Path:
    """A project whose work items go through steps with phases; its other types have flat statuses."""
    root = tmp_path / "phased"
    root.mkdir()
    szsdlc(root, "init")
    config = root / ".szsdlc" / "config.yml"
    data = yaml.safe_load(config.read_text(encoding="utf-8")) or {}
    data.setdefault("entity_types", {}).setdefault("work_item", {})["workflow"] = {
        "initial": "groom", "states": {"_replace": True, **PIPELINE}}
    data.setdefault("roadmaps", {}).setdefault("roadmap", {})["requires_scheduling"] = {"work_item": "groom"}
    config.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    szsdlc(root, "new", "epic", "--title", "Ship the viewer")
    szsdlc(root, "schedule", "EPIC-0001", "--horizon", "next")
    for title in ("Not looked at yet", "Being groomed", "Ready to schedule", "On its way", "Under review"):
        szsdlc(root, "new", "work_item", "--title", title)
    for n in (2, 3, 4, 5):
        szsdlc(root, "assignee", "set", f"WI-000{n}", "--who", "ada")
    for n in (3, 4, 5):
        szsdlc(root, "set", f"WI-000{n}", "status=groom.finished")
    for n in (4, 5):
        szsdlc(root, "schedule", f"WI-000{n}", "--horizon", "now")
        szsdlc(root, "assignee", "set", f"WI-000{n}", "--who", "ada", "--step", "design")
    home = next((root / "work-items").glob("WI-0005-*"))
    (home / "design.md").write_text("# Design\n", encoding="utf-8")
    szsdlc(root, "assignee", "set", "WI-0005", "--who", "ada", "--step", "execute")
    szsdlc(root, "set", "WI-0005", "status=execute.finished")
    szsdlc(root, "review", "claim", "WI-0005", "--who", "grace")
    return root


def refuse_tag(monkeypatch, tag: str) -> None:
    """Make szsdlc refuse one tag, as it would a step nobody could check before."""
    from szsdlc_ui_win95 import edits

    run = edits.sz_ops.call

    def call(op, params, *rest):
        if op == "tag" and tag in params["tags"]:
            raise edits.sz_errors.BadInput(f"tag: {tag} is not allowed.")
        return run(op, params, *rest)

    monkeypatch.setattr(edits.sz_ops, "call", call)


@pytest.fixture
def claude(tmp_path, monkeypatch):
    """An executable `claude` that runs the stub, and the path of the log it writes."""
    exe = tmp_path / ("claude.exe" if os.name == "nt" else "claude")
    stub = Path(__file__).with_name("stub_claude.py")
    if os.name == "nt":  # the Agent SDK runs no .cmd there, so the stub becomes a program, as pip makes one
        scripts = pytest.importorskip("distlib.scripts")
        (tmp_path / "source").mkdir()
        (tmp_path / "source" / "claude.py").write_text("#!python\n" + stub.read_text(encoding="utf-8"), encoding="utf-8")
        scripts.ScriptMaker(str(tmp_path / "source"), str(tmp_path)).make("claude.py")
    else:
        exe.write_text(f'#!/bin/sh\nexec "{sys.executable}" -I "{stub}" "$@"\n', encoding="utf-8")
        exe.chmod(exe.stat().st_mode | stat.S_IXUSR)
    log = tmp_path / "stub.json"
    monkeypatch.setenv("STUB_LOG", str(log))
    return exe, log
