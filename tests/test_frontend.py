"""The frontend has no build step, so these checks stand in for one."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import threading
from pathlib import Path

import pytest
from szsdlc import migrate as sz_migrate

from conftest import refuse_tag, szsdlc
from szsdlc_ui_win95.project import ProjectError
from szsdlc_ui_win95.registry import Registry
from szsdlc_ui_win95.server import STATIC, make_server
from test_locations import remote  # noqa: F401  (a fixture: a bare repository holding the project)
from test_migrate import WHERE_TO, cut_short, service_for, stuck, two_formats  # noqa: F401  (two are fixtures)

APP = (STATIC / "app.js").read_text(encoding="utf-8")
DEFAULT_TYPES = ("idea", "epic", "requirement", "spike", "work_item", "decision", "IDEA", "EPIC", "REQ", "SPK", "WI", "ADR")


def test_app_names_no_entity_type():
    """Rule 1 of AGENTS.md: behaviour follows the descriptor, never a type name."""
    literals = re.findall(r"""['"`]([A-Za-z_]+)['"`]""", APP)
    assert not sorted(set(literals) & set(DEFAULT_TYPES))


def test_the_terminal_status_toggle_says_closed():
    """It hides every terminal status, not only done (WI-0050); the saved key is kept."""
    assert "'Hide closed'" in APP and "done hidden" not in APP and "not done.'" not in APP
    assert "store.get('hideDone')" in APP


def test_index_has_a_token_slot_and_loads_only_local_scripts():
    index = (STATIC / "index.html").read_text(encoding="utf-8")
    assert '<meta name="viewer-token" content="">' in index
    assert not re.search(r"<script[^>]+src=\"https?:", index)


def test_vendored_code_ships_with_its_licences():
    vendor = STATIC / "vendor"
    for lib, licence in (("marked.umd.js", "LICENSE.marked"), ("purify.min.js", "LICENSE.dompurify")):
        assert (vendor / lib).is_file() and (vendor / licence).is_file()


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_app_parses():
    subprocess.run(["node", "--check", str(STATIC / "app.js")], check=True)


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_the_refresh_scheduler_with_a_fake_clock():
    """Pause, skip, queue and backoff (WI-0056), in node with a fake clock."""
    script = Path(__file__).with_name("refresh.test.js")
    result = subprocess.run(["node", str(script)], capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_an_article_follows_the_sound_and_a_count_its_number():
    """Labels are the project's own words, so neither can be written out by hand (WI-0103)."""
    helpers = "\n".join(re.search(rf"^  const {name} = .*;$", APP, re.M).group() for name in ("counted", "withArticle"))
    script = helpers + """
      console.log(JSON.stringify([['idea', 'epic', 'work item', 'user story', 'unit', 'umbrella'].map(withArticle),
                                  [0, 1, 2].map((n) => counted(n, 'item'))]));"""
    shown = subprocess.run(["node", "-e", script], check=True, capture_output=True, text=True).stdout
    assert json.loads(shown) == [["an idea", "an epic", "a work item", "a user story", "a unit", "an umbrella"],
                                 ["0 items", "1 item", "2 items"]]


def test_the_scheduler_names_no_entity_type():
    script = (STATIC / "refresh.js").read_text(encoding="utf-8")
    literals = re.findall(r"""['"`]([A-Za-z_]+)['"`]""", script)
    assert not sorted(set(literals) & set(DEFAULT_TYPES))


def _playwright_available() -> bool:
    if shutil.which("node") is None:
        return False
    return subprocess.run(["node", "-e", "require('playwright')"], capture_output=True).returncode == 0


def test_smoke_in_a_real_browser(project, asset_root):
    if not _playwright_available():
        # CI's browser job sets this, so a broken install fails instead of passing as a skip.
        if os.environ.get("SZUI_REQUIRE_BROWSER"):
            pytest.fail("SZUI_REQUIRE_BROWSER is set but node cannot require('playwright')")
        pytest.skip("node playwright is not installed")
    registry = Registry()
    registry.add(project, asset_root)
    server = make_server(registry, "127.0.0.1", 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        script = Path(__file__).with_name("smoke.js")
        result = subprocess.run(["node", str(script), f"http://localhost:{server.server_port}/"],
                                capture_output=True, text=True, timeout=120)
        assert result.returncode == 0, result.stdout + result.stderr
    finally:
        server.shutdown()
        server.server_close()


def test_every_icon_can_be_seen_in_the_dark_scheme_in_a_real_browser():
    """Dark marks on a dark window were lost (WI-0098). The light scheme keeps each icon's own colors."""
    if not _playwright_available():
        if os.environ.get("SZUI_REQUIRE_BROWSER"):
            pytest.fail("SZUI_REQUIRE_BROWSER is set but node cannot require('playwright')")
        pytest.skip("node playwright is not installed")
    script = Path(__file__).with_name("smoke_icons.js")
    result = subprocess.run(["node", str(script), str(STATIC)], capture_output=True, text=True, timeout=120)
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed")
def test_editing_in_a_real_browser(remote):  # noqa: F811
    """Status, a gate, tags, a field, Send changes and a stale write, against a project kept in git (WI-0061)."""
    if not _playwright_available():
        if os.environ.get("SZUI_REQUIRE_BROWSER"):
            pytest.fail("SZUI_REQUIRE_BROWSER is set but node cannot require('playwright')")
        pytest.skip("node playwright is not installed")
    registry = Registry()
    registry.add(remote.as_uri())
    server = make_server(registry, "127.0.0.1", 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        script = Path(__file__).with_name("smoke_edit.js")
        result = subprocess.run(["node", str(script), f"http://localhost:{server.server_port}/"],
                                capture_output=True, text=True, timeout=180)
        assert result.returncode == 0, result.stdout + result.stderr
    finally:
        server.shutdown()
        server.server_close()


def test_drafts_count_as_unsaved_work_in_a_real_browser(project, tmp_path):
    """Open editors with unsaved text, over two projects: tray, Shut down, leaving, switching (WI-0091)."""
    if not _playwright_available():
        if os.environ.get("SZUI_REQUIRE_BROWSER"):
            pytest.fail("SZUI_REQUIRE_BROWSER is set but node cannot require('playwright')")
        pytest.skip("node playwright is not installed")
    second = tmp_path / "second"
    second.mkdir()
    szsdlc(second, "init")
    registry = Registry()
    registry.add(project)
    registry.add(second)
    server = make_server(registry, "127.0.0.1", 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        script = Path(__file__).with_name("smoke_drafts.js")
        result = subprocess.run(["node", str(script), f"http://localhost:{server.server_port}/"],
                                capture_output=True, text=True, timeout=180)
        assert result.returncode == 0, result.stdout + result.stderr
    finally:
        server.shutdown()
        server.server_close()


@pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed")
def test_refining_with_an_agent_in_a_real_browser(remote, claude, monkeypatch):  # noqa: F811
    """✦ Refine… from Draft through replies to Apply (WI-0088): the real Agent SDK, with a stand-in `claude`."""
    pytest.importorskip("claude_agent_sdk")
    from szsdlc_ui_win95.agent import connect
    if not _playwright_available():
        if os.environ.get("SZUI_REQUIRE_BROWSER"):
            pytest.fail("SZUI_REQUIRE_BROWSER is set but node cannot require('playwright')")
        pytest.skip("node playwright is not installed")
    exe, log = claude
    monkeypatch.setenv("STUB_TYPE", "work_item")
    refuse_tag(monkeypatch, "nope")  # so an Apply can be refused part way
    registry = Registry()
    registry.add(remote.as_uri())
    server = make_server(registry, "127.0.0.1", 0, assistant=connect(str(exe)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        script = Path(__file__).with_name("smoke_assist.js")
        result = subprocess.run(["node", str(script), f"http://localhost:{server.server_port}/", str(log)],
                                capture_output=True, text=True, timeout=180)
        assert result.returncode == 0, result.stdout + result.stderr
    finally:
        server.shutdown()
        server.server_close()


def test_typed_text_survives_a_redraw_in_a_real_browser(project, monkeypatch):
    """Text in a field's editor and in + Tag, through every way the page is redrawn (WI-0107)."""
    if not _playwright_available():
        if os.environ.get("SZUI_REQUIRE_BROWSER"):
            pytest.fail("SZUI_REQUIRE_BROWSER is set but node cannot require('playwright')")
        pytest.skip("node playwright is not installed")
    refuse_tag(monkeypatch, "refused")
    registry = Registry()
    registry.add(project)
    server = make_server(registry, "127.0.0.1", 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        script = Path(__file__).with_name("smoke_typed.js")
        result = subprocess.run(["node", str(script), f"http://localhost:{server.server_port}/", str(project), sys.executable],
                                capture_output=True, text=True, timeout=180)
        assert result.returncode == 0, result.stdout + result.stderr
    finally:
        server.shutdown()
        server.server_close()


def test_steps_and_phases_in_a_real_browser(phased):
    """The board, the filter, search, the strip and the status menu, on a workflow with phases (WI-0139)."""
    if not _playwright_available():
        if os.environ.get("SZUI_REQUIRE_BROWSER"):
            pytest.fail("SZUI_REQUIRE_BROWSER is set but node cannot require('playwright')")
        pytest.skip("node playwright is not installed")
    registry = Registry()
    registry.add(phased)
    server = make_server(registry, "127.0.0.1", 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        script = Path(__file__).with_name("smoke_steps.js")
        result = subprocess.run(["node", str(script), f"http://localhost:{server.server_port}/"],
                                capture_output=True, text=True, timeout=180)
        assert result.returncode == 0, result.stdout + result.stderr
    finally:
        server.shutdown()
        server.server_close()


def test_assigning_and_reviewing_in_a_real_browser(phased):
    """An item assigned, started, finished and sent through a review, and refusals that say why (WI-0140)."""
    if not _playwright_available():
        if os.environ.get("SZUI_REQUIRE_BROWSER"):
            pytest.fail("SZUI_REQUIRE_BROWSER is set but node cannot require('playwright')")
        pytest.skip("node playwright is not installed")
    plan = next((phased / "work-items").glob("WI-0005-*")) / "plan.md"  # what leaving the review needs
    registry = Registry()
    registry.add(phased)
    server = make_server(registry, "127.0.0.1", 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        script = Path(__file__).with_name("smoke_review.js")
        result = subprocess.run(["node", str(script), f"http://localhost:{server.server_port}/", str(plan)],
                                capture_output=True, text=True, timeout=180)
        assert result.returncode == 0, result.stdout + result.stderr
    finally:
        server.shutdown()
        server.server_close()


def test_a_link_to_what_is_not_there_says_so_in_a_real_browser(project, phased):
    """An item, folder, tag, document or project that a link names and that is not there (WI-0125)."""
    if not _playwright_available():
        if os.environ.get("SZUI_REQUIRE_BROWSER"):
            pytest.fail("SZUI_REQUIRE_BROWSER is set but node cannot require('playwright')")
        pytest.skip("node playwright is not installed")
    registry = Registry()
    registry.add(project)
    registry.add(phased)
    server = make_server(registry, "127.0.0.1", 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        script = Path(__file__).with_name("smoke_links.js")
        result = subprocess.run(["node", str(script), f"http://localhost:{server.server_port}/"],
                                capture_output=True, text=True, timeout=180)
        assert result.returncode == 0, result.stdout + result.stderr
    finally:
        server.shutdown()
        server.server_close()


SNAPSHOT_CHECK = r"""
const { chromium } = require('playwright');
(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1366, height: 860 } });
  const errors = [];
  page.on('pageerror', (e) => errors.push(e.message));
  await page.addInitScript(() => { try { localStorage.setItem('szv:welcome', '0'); } catch (e) { /* ignore */ } });
  await page.goto(process.argv[2]);
  await page.waitForSelector('.window.active .toolbar');
  const buttons = await page.$$('.toolbar button[aria-label="Refresh (F5)"]');
  await page.evaluate(() => { location.hash = '#proj--WI-0001'; });
  await page.waitForSelector('.window.active .item-page h2');
  const controls = await page.$$('.item-page .pill.pick, .item-page .untag, .item-page .chip.add, .item-page dd.editable .edit');
  const tray = await page.isVisible('#tray-unsent');
  await browser.close();
  if (errors.length) { console.error(errors.join(' | ')); process.exit(1); }
  if (buttons.length) { console.error('a snapshot shows a Refresh button'); process.exit(1); }
  if (controls.length || tray) { console.error('a snapshot shows editing controls'); process.exit(1); }
  console.log('snapshot ok');
})().catch((e) => { console.error(e.message); process.exit(1); });
"""


def test_a_snapshot_has_no_refresh_button_and_no_controls(project, asset_root, tmp_path):
    """A snapshot has nothing to refresh from (WI-0055), and nothing to edit (WI-0061)."""
    if not _playwright_available():
        if os.environ.get("SZUI_REQUIRE_BROWSER"):
            pytest.fail("SZUI_REQUIRE_BROWSER is set but node cannot require('playwright')")
        pytest.skip("node playwright is not installed")
    from szsdlc_ui_win95 import export

    registry = Registry()
    registry.add(project, asset_root)
    out = export.write(registry, tmp_path / "snap.html")
    script = tmp_path / "check.js"
    script.write_text(SNAPSHOT_CHECK, encoding="utf-8")
    result = subprocess.run(["node", str(script), out.as_uri()], capture_output=True, text=True, timeout=120)
    assert result.returncode == 0, result.stdout + result.stderr


def test_visible_text_speaks_the_glossary():
    """WI-0069: no user-visible string says "code root", "in tree" or "where the project is kept"."""
    retired = re.compile(r"code root|in tree|out of tree|where (?:the project|it) is kept", re.IGNORECASE)
    for name in ("app.js", "index.html"):
        text = (STATIC / name).read_text(encoding="utf-8")
        strings = re.findall(r"'[^'\n]*'|\"[^\"\n]*\"|`[^`\n]*`", text)
        hits = [s for s in strings if retired.search(s)]
        assert not hits, f"{name}: {hits[:3]}"


def test_the_text_editor_knows_nothing_of_what_it_edits():
    """WI-0075: one editor for every text the viewer writes; the caller validates and saves."""
    start = APP.index("function openTextEditor(")
    end = APP.index("\n  }\n", start)
    editor = APP[start:end]
    for word in ("capture", "intake", "hub.", "S.schema", "S.pid"):
        assert word not in editor, word


def _walk(script: str, registry: Registry, *args: str) -> None:
    """Run one of the browser scripts against a server over `registry`."""
    if not _playwright_available():
        if os.environ.get("SZUI_REQUIRE_BROWSER"):
            pytest.fail("SZUI_REQUIRE_BROWSER is set but node cannot require('playwright')")
        pytest.skip("node playwright is not installed")
    server = make_server(registry, "127.0.0.1", 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        result = subprocess.run(["node", str(Path(__file__).with_name(script)), f"http://localhost:{server.server_port}/", *args],
                                capture_output=True, text=True, timeout=180)
        assert result.returncode == 0, result.stdout + result.stderr
    finally:
        server.shutdown()
        server.server_close()


def test_migrating_a_project_in_a_real_browser(stuck, two_formats):  # noqa: F811
    """A project that needs migrating, its questions, and one step back down (WI-0162)."""
    registry = Registry()
    registry.add(stuck)
    _walk("smoke_migrate.js", registry, "wizard")


def test_a_project_that_needs_migrating_while_it_is_open_in_a_real_browser(project):
    registry = Registry()
    registry.add(project)
    _walk("smoke_migrate.js", registry, "while-open", str(project / ".szsdlc" / "config.yml"))


def test_somebody_else_migrates_it_first_in_a_real_browser(stuck):  # noqa: F811
    registry = Registry()
    registry.add(stuck)
    _walk("smoke_migrate.js", registry, "two-tabs", str(stuck / ".szsdlc" / "config.yml"))


def test_a_migration_that_dies_half_way_in_a_real_browser(stuck, monkeypatch):  # noqa: F811
    real, calls = sz_migrate.finish, []

    def full_disk_once(root):
        calls.append(root)
        if len(calls) == 1:
            raise OSError("No space left on device")
        return real(root)

    monkeypatch.setattr(sz_migrate, "finish", full_disk_once)
    registry = Registry()
    registry.add(stuck)
    _walk("smoke_migrate.js", registry, "half-way")


def test_finishing_a_migration_cut_short_in_a_real_browser(stuck, monkeypatch):  # noqa: F811
    """One that did not open at all is finished from My Projects."""
    service = service_for(stuck)
    cut_short(monkeypatch, service, answers={WHERE_TO: "now"}, who="pat")
    registry = Registry()
    with pytest.raises(ProjectError) as refused:
        registry.add(stuck)
    registry.skip(stuck, refused.value)
    _walk("smoke_migrate.js", registry, "unfinished")
