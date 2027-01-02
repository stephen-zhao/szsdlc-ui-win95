"""Migrating a project from the viewer (WI-0162): what it says about one that needs it, and szsdlc's `migrate` behind it."""

from __future__ import annotations

import subprocess
import threading
from pathlib import Path

import pytest
from szsdlc import migrate as sz_migrate
from szsdlc.errors import BadInput
from szsdlc.migrations import Option, Question, Step

from conftest import szsdlc
from szsdlc_ui_win95.project import Project, ProjectError
from szsdlc_ui_win95.registry import Registry
from szsdlc_ui_win95.server import make_server
from szsdlc_ui_win95.services import Forbidden, Invalid, NotFound, Rejected, ViewerService
from test_locations import remote  # noqa: F401  (a fixture)
from test_server import call, token

WHERE_TO = "horizon.roadmap.next"


def no_next(root: Path) -> None:
    """Take the list `next` from the config's roadmap, while EPIC-0001 is in it."""
    with (root / ".szsdlc" / "config.yml").open("a", encoding="utf-8") as config:
        config.write("\nroadmaps:\n  roadmap:\n    horizons: [now, later]\n")


def service_for(*projects, **kwargs) -> ViewerService:
    registry = Registry()
    for project in projects:
        registry.add(project)
    return ViewerService(registry, **kwargs)


def horizon_of(service, ref: str) -> str:
    return next(row["placement"]["horizon"] for row in service.entities("proj") if row["id"] == ref)


@pytest.fixture
def stuck(project):
    """A project whose config no longer has a horizon that an item is in."""
    no_next(project)
    return project


@pytest.fixture
def two_formats(monkeypatch):
    """A made-up format 2, since szsdlc has only one yet. Going back down asks two things, one after the other."""
    def down(root, ask):
        ask(Question("keep", "What becomes of it?", (Option("keep"), Option("drop", "it is lost")), recommended="keep"))
        (number,) = ask(Question("number", "How many?"))
        if not number.isdigit():
            raise BadInput(f"number: {number!r} is no number.")
    monkeypatch.setattr(sz_migrate, "STEPS", (Step(2, "0.5.0", "a made-up step", lambda root, ask: None, down),))


def cut_short(monkeypatch, service, **asked) -> None:
    """Migrate, and be killed before the last file is written."""
    with monkeypatch.context() as patch:
        def killed(root):
            raise KeyboardInterrupt
        patch.setattr(sz_migrate, "finish", killed)
        with pytest.raises(KeyboardInterrupt):
            service.migrate("proj", apply=True, **asked)


def last_message(bare: Path) -> str:
    return subprocess.run(["git", "log", "-1", "--format=%B", "main"], cwd=bare, check=True, capture_output=True,
                          text=True).stdout


# -- what the page is told -----------------------------------------------------------
def test_a_project_that_fits_its_config_can_be_written(project):
    info = service_for(project).info("proj")
    assert info["unwritable"] is None
    assert info["format"] == 1 and info["formats"] == [{"format": 1, "szsdlc": None}]


def test_a_change_of_the_config_makes_it_read_only_and_readable(stuck):
    service = service_for(stuck)
    why = service.info("proj")["unwritable"]
    assert why["class"] == "needs_migrating" and "next" in why["problem"]
    assert service.entity("proj", "EPIC-0001")["title"] == "Ship the viewer"
    with pytest.raises(Rejected, match="do not fit") as refused:
        service.capture("proj", "a thought")
    assert refused.value.refusal["class"] == "needs_migrating"


def test_it_is_noticed_while_the_project_is_open_and_forgotten_once_put_back(project):
    service, config = service_for(project), project / ".szsdlc" / "config.yml"
    was = config.read_text(encoding="utf-8")
    no_next(project)
    assert service.info("proj")["unwritable"]["class"] == "needs_migrating"
    config.write_text(was, encoding="utf-8")
    assert service.info("proj")["unwritable"] is None


def test_a_project_in_a_newer_format_says_to_update_the_viewer(project):
    service, config = service_for(project), project / ".szsdlc" / "config.yml"
    text = config.read_text(encoding="utf-8")
    assert "\nversion: 1" in f"\n{text}"
    config.write_text(text.replace("version: 1", "version: 9", 1), encoding="utf-8")
    why = service.info("proj")["unwritable"]
    assert why["class"] == "newer_project" and why["fix"] == "Update the viewer."
    assert service.entities("proj")  # what was read before stays on screen
    with pytest.raises(ProjectError, match="format 9") as refused:
        Project(project)
    assert refused.value.fix == "Update the viewer."


def test_any_other_reason_it_cannot_be_read_is_said_too(project):
    service, config = service_for(project), project / ".szsdlc" / "config.yml"
    config.write_text("entity_types: 3\n", encoding="utf-8")
    why = service.info("proj")["unwritable"]
    assert why["class"] not in ("needs_migrating", "newer_project", "migration_unfinished") and why["problem"]


def test_a_remembered_config_that_cannot_be_read_still_lets_the_project_open(project):
    (project / ".szsdlc" / "conforms-to.yml").write_text("<<<<<<< ours\n", encoding="utf-8")
    service = service_for(project)
    assert service.entities("proj")
    assert "conforms-to.yml" in service.info("proj")["unwritable"]["problem"]


def test_a_snapshot_says_nothing_of_it(stuck):
    info = Project(stuck).snapshot()["project"]
    assert info["unwritable"] is None and info["formats"] == []


# -- planning and applying -------------------------------------------------------------
def test_the_plan_asks_first_and_writes_nothing(stuck):
    service = service_for(stuck)
    plan = service.migrate("proj")["result"]
    assert [question["id"] for question in plan["questions"]] == [WHERE_TO]
    assert "now" in [option["value"] for option in plan["questions"][0]["options"]]
    plan = service.migrate("proj", answers={WHERE_TO: "now"})["result"]
    assert plan["questions"] == [] and plan["steps"] and not plan["applied"]
    assert service.info("proj")["unwritable"]


def test_applied_with_its_answer_the_project_can_be_written_again(stuck):
    service = service_for(stuck)
    result = service.migrate("proj", answers={WHERE_TO: "now"}, who="pat", apply=True)["result"]
    assert result["applied"] and "Decided by pat:" in result["message"]
    assert service.info("proj")["unwritable"] is None
    assert horizon_of(service, "EPIC-0001") == "now"
    assert service.capture("proj", "a thought")["result"]["id"]


def test_what_szsdlc_refuses_is_said_in_its_words(stuck):
    service = service_for(stuck)
    with pytest.raises(Invalid, match=WHERE_TO):
        service.migrate("proj", answers={WHERE_TO: "never"})
    with pytest.raises(Rejected, match="1 to answer first"):
        service.migrate("proj", apply=True)
    with pytest.raises(Invalid, match="who gives these answers"):
        service.migrate("proj", answers={WHERE_TO: "now"}, apply=True)
    assert service.info("proj")["unwritable"]


def test_migrating_sends_what_was_unsent_and_then_the_result(remote, tmp_path):  # noqa: F811
    service = service_for(remote.as_uri())
    pid = service.projects()[0]["id"]
    service.capture(pid, "a thought")
    assert service.changes(pid)["unsent"]
    root = service.known(pid).sdlc_root
    no_next(root)
    out = service.migrate(pid, answers={WHERE_TO: "later"}, who="pat", apply=True)
    assert out["result"]["applied"] and out["result"]["problem"] is None and out["result"]["message"] is None
    assert out["changes"] == {"unsent": False, "edits": [], "outside": False}
    assert "Decided by pat:" in last_message(remote)


def test_a_colleague_who_migrated_first_is_noticed(remote, tmp_path, monkeypatch):  # noqa: F811
    """Each on a computer of their own, both with the review open."""
    def on(computer: str) -> None:
        monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / computer))

    work = tmp_path / "work"
    subprocess.run(["git", "clone", "-q", str(remote), str(work)], check=True)
    no_next(work)
    subprocess.run(["git", "-c", "user.name=test", "-c", "user.email=test@example.org", "commit", "-qam", "no next"],
                   cwd=work, check=True)
    subprocess.run(["git", "push", "-q", "origin", "main"], cwd=work, check=True)
    answers = {WHERE_TO: "now"}
    on("mine")
    mine = service_for(remote.as_uri())
    pid = mine.projects()[0]["id"]
    assert mine.migrate(pid, answers=answers)["result"]["steps"]
    on("theirs")
    theirs = service_for(remote.as_uri())
    assert theirs.known(pid).sdlc_root != mine.known(pid).sdlc_root
    assert theirs.migrate(pid, answers=answers, who="pat", apply=True)["result"]["applied"]
    on("mine")
    with pytest.raises(Invalid, match="not a question of this migration"):
        mine.migrate(pid, answers=answers, who="sam", apply=True)
    assert mine.info(pid)["unwritable"] is None
    assert mine.migrate(pid)["result"]["steps"] == []


def test_up_a_format_and_one_step_back_down(project, two_formats):
    service = service_for(project)
    info = service.info("proj")
    assert info["formats"] == [{"format": 1, "szsdlc": "<0.5.0"}, {"format": 2, "szsdlc": None}]
    assert "format 1" in info["unwritable"]["problem"]
    assert service.migrate("proj", apply=True)["result"]["to"] == 2
    assert service.info("proj")["format"] == 2 and service.info("proj")["unwritable"] is None
    assert [q["id"] for q in service.migrate("proj", to=1)["result"]["questions"]] == ["keep"]
    (second,) = service.migrate("proj", to=1, answers={"keep": "keep"})["result"]["questions"]
    assert second["id"] == "number" and second["free"]
    down = service.migrate("proj", to=1, answers={"keep": "keep", "number": "3"}, who="pat", apply=True)["result"]
    assert (down["start"], down["to"], down["writable_by"]) == (2, 1, "<0.5.0")
    assert service.info("proj")["unwritable"]["class"] == "needs_migrating"


# -- one that was cut short ---------------------------------------------------------
def test_a_migration_cut_short_is_finished_from_the_open_project(stuck, monkeypatch):
    service = service_for(stuck)
    cut_short(monkeypatch, service, answers={WHERE_TO: "now"}, who="pat")
    assert service.info("proj")["unwritable"]["class"] == "migration_unfinished"
    with pytest.raises(Invalid):
        service.migrate("proj")
    out = service.migrate("proj", finish=True)["result"]
    assert out["applied"] and out["resumed"] and "Decided by pat:" in out["message"]
    assert service.info("proj")["unwritable"] is None and horizon_of(service, "EPIC-0001") == "now"


def test_one_that_somebody_else_finishes_is_noticed(stuck, monkeypatch):
    service = service_for(stuck)
    cut_short(monkeypatch, service, answers={WHERE_TO: "now"}, who="pat")
    szsdlc(stuck, "migrate", "--apply")
    assert service.info("proj")["unwritable"] is None


def test_finishing_never_starts_a_migration(stuck):
    service = service_for(stuck)
    assert service.migrate("proj", finish=True)["result"] is None
    assert service.info("proj")["unwritable"]["class"] == "needs_migrating"


def test_it_keeps_the_project_from_opening_until_it_is_finished(stuck, monkeypatch):
    cut_short(monkeypatch, service_for(stuck), answers={WHERE_TO: "now"}, who="pat")
    service = service_for()
    with pytest.raises(Invalid, match="not finished") as refused:
        service.open_project(str(stuck))
    assert refused.value.refusal["class"] == "migration_unfinished"
    service.registry.skip(stuck, _refusal(stuck))
    assert service.skipped_projects()[0]["unfinished"]
    with pytest.raises(Forbidden):
        ViewerService(service.registry, read_only=True).open_project(str(stuck), finish=True)
    assert service.open_project(str(stuck), finish=True)["id"] == "proj"
    assert service.skipped_projects() == [] and service.info("proj")["unwritable"] is None


def test_finishing_keeps_the_asset_root_that_the_projects_file_names(stuck, asset_root, tmp_path, monkeypatch):
    cut_short(monkeypatch, service_for(stuck), answers={WHERE_TO: "now"}, who="pat")
    saved = tmp_path / "projects.yml"
    saved.write_text(f"- location: {stuck}\n  asset_root: {asset_root}\n", encoding="utf-8")
    registry = Registry(projects_file=saved)
    registry.load()
    service = ViewerService(registry)
    (skipped,) = service.skipped_projects()
    service.open_project(skipped["location"], finish=True)
    assert str(asset_root) in saved.read_text(encoding="utf-8")


def _refusal(location) -> ProjectError:
    with pytest.raises(ProjectError) as refused:
        Project(location)
    return refused.value


def test_opening_with_finish_starts_no_migration_either(stuck):
    service = service_for()
    service.open_project(str(stuck), finish=True)
    assert service.info("proj")["unwritable"]["class"] == "needs_migrating"


# -- the route --------------------------------------------------------------------------
def test_the_route_plans_applies_and_keeps_the_guards(stuck):
    registry = Registry()
    registry.add(stuck)
    server = make_server(registry, "127.0.0.1", 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        sent = {"X-Viewer-Token": token(server)}
        path = "/api/p/proj/migrate"
        assert call(server, "POST", path, {})[0] == 403
        status, _, body = call(server, "POST", path, {}, sent)
        assert status == 200 and [question["id"] for question in body["result"]["questions"]] == [WHERE_TO]
        assert call(server, "POST", path, {"surprise": 1}, sent)[0] == 400
        assert call(server, "POST", "/api/p/nope/migrate", {}, sent)[0] == 404
        assert call(server, "POST", path, {"answers": {WHERE_TO: "never"}}, sent)[0] == 400
        assert call(server, "POST", path, {"answers": {WHERE_TO: "now"}, "who": "pat", "apply": True}, sent)[0] == 200
    finally:
        server.shutdown()
        server.server_close()


def test_a_read_only_viewer_migrates_nothing(stuck):
    service = service_for(stuck, read_only=True)
    assert service.info("proj")["unwritable"]
    for asked in ({}, {"apply": True}, {"finish": True}):
        with pytest.raises(Forbidden):
            service.migrate("proj", **asked)
    with pytest.raises(NotFound):
        service_for(stuck).migrate("nope")
