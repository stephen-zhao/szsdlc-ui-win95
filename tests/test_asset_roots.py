"""A project's recorded asset roots (WI-0073): filled in from szsdlc's record, searched in order.

szsdlc records every asset root that has used a project (WI-0067) and lists them
publicly (WI-0063). Two asset roots here share one git-kept project, as the
szsdlc and szsdlc-ui-win95 repositories share szsdlc-szsdlc.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
import yaml
from conftest import szsdlc
from test_locations import remote  # noqa: F401  (a fixture: a bare repository holding the project)

from szsdlc_ui_win95.project import Project
from szsdlc_ui_win95.registry import Registry

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed")


def asset_root(tmp_path: Path, name: str, url: str, docs: dict[str, str]) -> Path:
    """An asset root whose settings keep its records in `url`, holding `docs`."""
    root = tmp_path / name
    settings = root / ".claude" / "settings.json"
    settings.parent.mkdir(parents=True)
    settings.write_text(json.dumps({"env": {"SZSDLC_BACKEND": "git", "SZSDLC_BACKEND_GIT_URL": url}}),
                        encoding="utf-8")
    for rel, text in docs.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text, encoding="utf-8")
    szsdlc(root, "list")  # any command run from an asset root links it to its project
    return root


@pytest.fixture
def shared(remote, tmp_path):  # noqa: F811
    first = asset_root(tmp_path, "first", remote.as_uri(), {"docs/only-first.md": "# First\n",
                                                          "docs/both.md": "# Both, first\n"})
    second = asset_root(tmp_path, "second", remote.as_uri(), {"docs/only-second.md": "# Second\n",
                                                            "docs/both.md": "# Both, second\n"})
    return first, second


def test_both_asset_roots_are_filled_in_without_being_typed(shared, remote):  # noqa: F811
    first, second = shared
    p = Project(remote.as_uri())  # opened by URL: no folder, no asset root named
    assert [path for path, _ in p.asset_roots] == [first, second]
    assert all(exists for _, exists in p.asset_roots)
    assert p.asset_root == first
    assert p.info()["asset_roots"] == [{"path": str(first), "exists": True}, {"path": str(second), "exists": True}]


def test_a_document_resolves_against_whichever_asset_root_holds_it(shared, remote):  # noqa: F811
    _, second = shared
    p = Project(remote.as_uri())
    hit = p.roots.resolve("docs/only-second.md", None)
    assert hit["exists"] and hit["root"] == "assets" and hit["asset_root"] == "second"
    assert p.doc("assets", "docs/only-second.md")["text"] == "# Second\n"
    assert p.roots.resolve("docs/only-first.md", None)["asset_root"] == "first"
    # The same path in both: the first wins.
    assert p.doc("assets", "docs/both.md")["text"] == "# Both, first\n"
    assert p.roots.safe_path("assets", "docs/only-second.md") == (second / "docs/only-second.md").resolve()
    # Containment still holds for every asset root.
    assert p.roots.safe_path("assets", "../first/docs/both.md") is None


def test_an_asset_root_that_is_gone_is_shown_as_missing_not_an_error(shared, remote):  # noqa: F811
    first, second = shared
    shutil.rmtree(first)
    p = Project(remote.as_uri())
    assert p.asset_roots == [(first, False), (second, True)]
    assert p.asset_root == second
    assert p.doc("assets", "docs/both.md")["text"] == "# Both, second\n"
    registry = Registry()
    pid = registry.add(remote.as_uri())
    assert registry.summary(pid, registry.get(pid))["asset_roots"][0] == {"path": str(first), "exists": False}
    assert registry.summary(pid, registry.get(pid), public=True)["asset_roots"] == [
        {"path": "first", "exists": False}, {"path": "second", "exists": True}]


def test_an_override_comes_first_and_only_it_is_saved(shared, remote, tmp_path):  # noqa: F811
    first, second = shared
    override = tmp_path / "override"
    (override / "docs").mkdir(parents=True)
    (override / "docs" / "both.md").write_text("# Both, override\n", encoding="utf-8")
    projects = tmp_path / "projects.yml"
    registry = Registry(projects_file=projects)
    pid = registry.add(remote.as_uri(), override, persist=True)
    p = registry.get(pid)
    assert [path for path, _ in p.asset_roots] == [override.resolve(), first, second]
    assert p.doc("assets", "docs/both.md")["text"] == "# Both, override\n"
    assert p.doc("assets", "docs/only-second.md")["exists"]  # the recorded ones are still searched
    assert yaml.safe_load(projects.read_text(encoding="utf-8")) == [
        {"location": remote.as_uri(), "asset_root": str(override.resolve())}]


def test_opening_a_linked_asset_root_opens_its_project_without_settings(shared, remote):  # noqa: F811
    first, _ = shared
    shutil.rmtree(first / ".claude")  # no settings, and no .szsdlc/ above it: only szsdlc's link remains
    p = Project(first)
    assert p.relocated and p.info()["backend"]["kind"] == "git"
    assert p.asset_root == first


def test_a_workdir_project_has_no_asset_roots_beyond_itself(project):
    p = Project(project)
    assert p.asset_roots == [] and p.asset_root is None
    assert p.info()["asset_roots"] == []


ABOUT_CHECK = r"""
const { chromium } = require('playwright');
(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1366, height: 860 } });
  const errors = [];
  page.on('pageerror', (e) => errors.push(e.message));
  await page.addInitScript(() => { try { localStorage.setItem('szv:welcome', '0'); } catch (e) { /* ignore */ } });
  await page.goto(process.argv[2]);
  await page.waitForSelector('.window.active .toolbar');
  await page.click('#start');
  await page.click('.menu button:has-text("About szsdlc Viewer")');
  const about = await page.textContent('.window:has-text("About szsdlc Viewer") dl');
  await page.keyboard.press('Escape');
  await page.click('#start');
  await page.click('.menu button:has-text("Projects…")');
  const listed = await page.textContent('.window:has-text("My Projects") .lv');
  await browser.close();
  if (errors.length) { console.error(errors.join(' | ')); process.exit(1); }
  const want = JSON.parse(process.argv[3]);
  for (const text of want) {
    if (!about.includes(text)) { console.error(`About lacks "${text}": ${about}`); process.exit(1); }
  }
  if (!listed.includes(`${want[0]} (missing)`)) { console.error(`My Projects lacks the missing root: ${listed}`); process.exit(1); }
  console.log('about ok');
})().catch((e) => { console.error(e.message); process.exit(1); });
"""


def test_about_and_my_projects_list_every_asset_root_in_a_real_browser(shared, remote, tmp_path):  # noqa: F811
    import os
    import subprocess
    import threading

    from test_frontend import _playwright_available

    from szsdlc_ui_win95.server import make_server

    if not _playwright_available():
        if os.environ.get("SZUI_REQUIRE_BROWSER"):
            pytest.fail("SZUI_REQUIRE_BROWSER is set but node cannot require('playwright')")
        pytest.skip("node playwright is not installed")
    first, second = shared
    shutil.rmtree(first)
    registry = Registry()
    registry.add(remote.as_uri())
    server = make_server(registry, "127.0.0.1", 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    script = tmp_path / "about.js"
    script.write_text(ABOUT_CHECK, encoding="utf-8")
    try:
        result = subprocess.run(["node", str(script), f"http://localhost:{server.server_port}/",
                                 json.dumps([str(first), "(missing)", str(second), "Asset roots:"])],
                                capture_output=True, text=True, timeout=120, check=False)
        assert result.returncode == 0, result.stdout + result.stderr
    finally:
        server.shutdown()
        server.server_close()


def test_the_viewer_reads_recorded_stores_only_through_szsdlcs_public_listing():
    """Neither the record's private path nor its JSON is the viewer's to read (WI-0063, WI-0064)."""
    from szsdlc_ui_win95 import locations, registry
    for module in (registry, locations):
        source = Path(module.__file__).read_text(encoding="utf-8")
        assert "_registry_path" not in source and "_project_sdlc_stores_path" not in source
        assert "stores.json" not in source and "project_sdlc_stores.json" not in source
