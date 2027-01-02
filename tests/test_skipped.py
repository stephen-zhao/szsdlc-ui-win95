"""A project that cannot be opened is shown with why and what to do, and is not forgotten (WI-0081).

git missing is the case that matters: the desktop app opens what szsdlc has
recorded, and its console output is a log nobody reads.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import threading

import pytest
import yaml
from szsdlc import errors as sz_errors

from test_frontend import _playwright_available
from test_locations import remote  # noqa: F401  (fixture)
from test_server import call

from szsdlc_ui_win95 import cli, locations
from szsdlc_ui_win95.project import Project, ProjectError
from szsdlc_ui_win95.registry import Registry
from szsdlc_ui_win95.server import make_server
from szsdlc_ui_win95.services.errors import Invalid
from szsdlc_ui_win95.services.viewer import ViewerService

needs_git = pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed")


@pytest.fixture
def without_git(tmp_path, monkeypatch):
    """Call it to leave PATH holding nothing."""
    empty = tmp_path / "empty-path"
    empty.mkdir()
    return lambda: monkeypatch.setenv("PATH", str(empty))


@pytest.fixture
def folder(tmp_path):
    """A project that needs no backend, to open beside the others."""
    from conftest import szsdlc
    where = tmp_path / "plain"
    where.mkdir()
    szsdlc(where, "init", "--name", "plain")
    return where


@needs_git
def test_a_recorded_project_is_listed_with_why_when_git_is_missing(remote, folder, without_git):  # noqa: F811
    Project(remote.as_uri())  # szsdlc records it
    without_git()
    registry = Registry()
    registry.add_registered()
    assert sorted(registry.projects) == ["plain", "proj"]  # recorded too, and a project in a folder needs no git
    (skipped,) = ViewerService(registry).skipped_projects()
    assert skipped["name"] == "remote" and skipped["problem"] and skipped["fix"]


@needs_git
def test_saving_keeps_a_project_that_did_not_open_this_time(remote, folder, tmp_path, without_git, monkeypatch):  # noqa: F811
    """Opening another project rewrites the file; without git that used to forget this one."""
    path = tmp_path / "projects.yml"
    entry = {"location": remote.as_uri(), "asset_root": str(tmp_path)}
    path.write_text(yaml.safe_dump([entry]), encoding="utf-8")
    with_git = os.environ["PATH"]
    without_git()
    registry = Registry(projects_file=path)
    registry.load()
    assert registry.projects == {}
    registry.add(folder, persist=True)
    assert yaml.safe_load(path.read_text(encoding="utf-8")) == [{"location": str(folder)}, entry]

    monkeypatch.setenv("PATH", with_git)
    registry.add(remote.as_uri(), persist=True)  # it opens after all: listed once, no longer skipped
    assert registry.skipped == {}
    assert [e["location"] for e in yaml.safe_load(path.read_text(encoding="utf-8"))] == [str(folder), remote.as_uri()]


def test_a_skipped_location_is_shown_without_its_credentials():
    registry = Registry()
    registry.skip("https://someone:hunter2@host.example/org/repo.git", ProjectError("no", fix="do this"))
    (skipped,) = ViewerService(registry).skipped_projects()
    assert "hunter2" not in json.dumps(skipped) and "host.example/org/repo.git" in skipped["location"]
    assert skipped["problem"] == "no" and skipped["fix"] == "do this"


def test_a_project_named_on_the_command_line_is_listed_but_the_implied_folder_is_not(folder, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    parse = cli.build_parser().parse_args
    registry = cli.open_projects(parse([str(folder), str(tmp_path / "gone"), "--no-registered"]))
    assert list(registry.projects) == ["plain"]
    assert [s.location for s in registry.skipped.values()] == [str(tmp_path / "gone")]
    assert cli.open_projects(parse(["--no-registered"])).skipped == {}


def test_szsdlcs_own_fix_is_the_one_shown(project, monkeypatch):
    """Opening and refreshing pass on what szsdlc says to do, not a guess about the location."""
    def refuse(*_):
        raise sz_errors.ConfigError("git is not installed.", fix="install git")
    registry = Registry()
    service = ViewerService(registry)
    pid = registry.add(project)
    monkeypatch.setattr(registry.projects[pid].backend, "has_unsent_changes", refuse)
    with pytest.raises(Invalid) as refused:
        service.refresh(pid)
    assert (refused.value.detail, refused.value.fix) == ("git is not installed.", "install git")
    monkeypatch.setattr(locations.sz_backend, "ensure", refuse)
    with pytest.raises(Invalid) as refused:
        service.open_project("https://host.example/org/repo.git")
    assert (refused.value.detail, refused.value.fix) == ("git is not installed.", "install git")


CHECK = r"""
const { chromium } = require('playwright');
(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1366, height: 860 } });
  const errors = [];
  page.on('pageerror', (e) => errors.push(e.message));
  await page.addInitScript(() => { try { localStorage.setItem('szv:welcome', '0'); } catch (e) { /* ignore */ } });
  await page.goto(process.argv[2]);
  if (process.argv[3] === 'beside') {  // others opened: the project menu says one is missing
    await page.waitForSelector('.window.active .toolbar');
    await page.click('#switcher');
    await page.click('.menu button:has-text("1 project could not be opened")');
  }
  const text = await page.textContent('.window:has-text("My Projects") .skipped');
  if (process.argv[4]) await page.screenshot({ path: process.argv[4] });
  await browser.close();
  if (errors.length) { console.error(errors.join(' | ')); process.exit(1); }
  for (const want of ['1 project could not be opened', 'tracker', 'git is not installed <b>', 'Fix: install git']) {
    if (!text.includes(want)) { console.error(`My Projects lacks "${want}": ${text}`); process.exit(1); }
  }
})().catch((e) => { console.error(e.message); process.exit(1); });
"""


@pytest.mark.parametrize("beside", [False, True])
def test_my_projects_says_what_did_not_open_in_a_real_browser(project, tmp_path, beside):
    if not _playwright_available():
        if os.environ.get("SZUI_REQUIRE_BROWSER"):
            pytest.fail("SZUI_REQUIRE_BROWSER is set but node cannot require('playwright')")
        pytest.skip("node playwright is not installed")
    registry = Registry()
    if beside:
        registry.add(project)
    registry.skip("https://host.example/org/tracker.git",
                  ProjectError("git is not installed <b>", fix="install git"), name="tracker")
    server = make_server(registry, "127.0.0.1", 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    (tmp_path / "check.js").write_text(CHECK, encoding="utf-8")
    try:
        assert call(server, "GET", "/api/projects/skipped")[2] == ViewerService(registry).skipped_projects()
        result = subprocess.run(["node", str(tmp_path / "check.js"), f"http://localhost:{server.server_port}/",
                                 "beside" if beside else "alone", os.environ.get("SZUI_SHOT", "")],
                                capture_output=True, text=True, timeout=120, check=False)
        assert result.returncode == 0, result.stdout + result.stderr
    finally:
        server.shutdown()
        server.server_close()
