"""Editing through szsdlc's own operations: the core, the service and every write route.

The viewer writes no file: each edit is one szsdlc operation, so these check
that its refusals arrive as data (stale, gate, bad input, unknown reference),
that the precondition really is passed, and that every route keeps the guards.
"""

from __future__ import annotations

import json
import shutil
import threading

import pytest

from conftest import szsdlc
from szsdlc import errors as sz_errors
from szsdlc import ops as sz_ops

from szsdlc_ui_win95.edits import APPLICABLE, LOGGED
from szsdlc_ui_win95.project import Project
from szsdlc_ui_win95.registry import Registry
from szsdlc_ui_win95.server import make_server
from szsdlc_ui_win95.services import Forbidden, Invalid, NotFound, Rejected, Stale, ViewerService
from test_locations import git, remote  # noqa: F401  (remote is a fixture)
from test_server import call, token


def service_for(project, **kwargs) -> ViewerService:
    registry = Registry()
    registry.add(project)
    return ViewerService(registry, **kwargs)


def expect(service, ref: str) -> str:
    return service.entity("proj", ref)["hash"]


# -- the core and the service ----------------------------------------------------
def test_an_entity_carries_the_hash_a_write_passes(project):
    detail = Project(project).entity("WI-0002")
    assert len(detail["hash"]) >= 16


def test_set_moves_the_status_through_the_workflow(project):
    svc = service_for(project)
    out = svc.set("proj", "WI-0002", {"status": "groomed"}, expect=expect(svc, "WI-0002"))
    assert out["result"]["changes"][0] == {"field": "status", "before": "idea", "after": "groomed",
                                            "forced": None, "notes": []}
    assert out["entity"]["status"] == "groomed" and out["entity"]["hash"] != expect(svc, "WI-0001")
    assert svc.entity("proj", "WI-0002")["status"] == "groomed"  # the next read agrees
    assert set(out["findings"]) == {"errors", "warnings"}
    assert out["changes"] == {"unsent": False, "edits": [], "outside": False}  # kept in this folder: nothing to send


def test_a_scalar_field_is_set(project):
    svc = service_for(project)
    out = svc.set("proj", "WI-0002", {"opened": "2026-01-02"}, expect=expect(svc, "WI-0002"))
    assert out["entity"]["fields"]["opened"] == "2026-01-02"


def test_a_write_made_since_the_page_was_drawn_is_refused(project):
    svc = service_for(project)
    seen = expect(svc, "WI-0002")
    szsdlc(project, "set", "WI-0002", "status=groomed")  # an agent, behind the page's back
    with pytest.raises(Stale) as refused:
        svc.set("proj", "WI-0002", {"status": "dropped"}, expect=seen)
    assert refused.value.refusal["class"] == "stale_precondition"
    assert svc.entity("proj", "WI-0002")["status"] == "groomed"  # nothing overwritten


def test_a_gate_refuses_with_its_remedy(project):
    svc = service_for(project)
    for status in ("groomed", "ready", "planning"):
        svc.set("proj", "WI-0002", {"status": status}, expect=expect(svc, "WI-0002"))
    with pytest.raises(Rejected) as refused:  # planned needs plan.md, which WI-0002 lacks
        svc.set("proj", "WI-0002", {"status": "planned"}, expect=expect(svc, "WI-0002"))
    assert refused.value.refusal["class"] == "refused" and "plan.md" in refused.value.detail
    assert refused.value.fix


def test_a_forced_move_needs_a_reason_and_is_recorded(project):
    svc = service_for(project)
    with pytest.raises(Invalid):
        svc.set("proj", "WI-0002", {"status": "ready"}, expect=expect(svc, "WI-0002"), force=True)
    out = svc.set("proj", "WI-0002", {"status": "ready"}, expect=expect(svc, "WI-0002"), force=True,
                  reason="groomed elsewhere")  # idea → ready skips groomed
    assert out["result"]["changes"][0]["forced"] == "groomed elsewhere"
    assert out["entity"]["status"] == "ready"


def test_bad_fields_values_and_refs_are_refused(project):
    svc = service_for(project)
    h = expect(svc, "WI-0002")
    with pytest.raises(Invalid):
        svc.set("proj", "WI-0002", {"bogus": "x"}, expect=h)
    with pytest.raises(Invalid):
        svc.set("proj", "WI-0002", {"opened": "not a date"}, expect=h)
    with pytest.raises(Invalid):
        svc.set("proj", "WI-0002", {}, expect=h)
    with pytest.raises(Invalid):  # tags have their own operation (C3)
        svc.set("proj", "WI-0002", {"tags": "x"}, expect=h)
    with pytest.raises(NotFound):
        svc.set("proj", "WI-9999", {"status": "groomed"}, expect=h)
    with pytest.raises(NotFound):
        svc.set("nope", "WI-0002", {"status": "groomed"}, expect=h)


def test_tags_are_added_and_removed(project):
    svc = service_for(project)
    out = svc.tag("proj", "WI-0002", ["api", " graph "], expect=expect(svc, "WI-0002"))
    assert out["result"]["tags"] == ["api", "graph"]
    out = svc.tag("proj", "WI-0002", ["api"], expect=out["entity"]["hash"], add=False)
    assert out["entity"]["tags"] == ["graph"]
    with pytest.raises(Invalid):
        svc.tag("proj", "WI-0002", [" "], expect=out["entity"]["hash"])


def test_read_only_refuses_every_edit(project):
    svc = service_for(project, read_only=True)
    assert svc.meta()["readonly"] and svc.info("proj")["readonly"]
    with pytest.raises(Forbidden):
        svc.set("proj", "WI-0002", {"status": "groomed"}, expect=expect(svc, "WI-0002"))
    with pytest.raises(Forbidden):
        svc.tag("proj", "WI-0002", ["x"], expect="h")
    with pytest.raises(Forbidden):
        svc.send("proj")
    assert service_for(project).meta()["readonly"] is False


def test_findings_are_validate_as_data(project):
    svc = service_for(project)
    found = svc.findings("proj")
    assert set(found) == {"errors", "warnings", "total", "rows"} and found["total"] == len(found["rows"])
    szsdlc(project, "tag", "WI-0002", "lonely")
    assert any(r["ref"] for r in svc.findings("proj")["rows"])


def test_send_in_a_folder_project_only_renders(project):
    svc = service_for(project)
    svc.set("proj", "WI-0002", {"status": "groomed"}, expect=expect(svc, "WI-0002"))
    out = svc.send("proj")
    assert out["sent"] is False and out["arrived"] is False
    assert out["changes"] == {"unsent": False, "edits": [], "outside": False}


@pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed")
def test_edits_to_a_clone_are_unsent_until_sent(remote, tmp_path):  # noqa: F811
    registry = Registry()
    pid = registry.add(remote.as_uri())
    svc = ViewerService(registry)
    assert svc.changes(pid) == {"unsent": False, "edits": [], "outside": False}
    h = svc.entity(pid, "WI-0002")["hash"]
    out = svc.set(pid, "WI-0002", {"status": "groomed"}, expect=h)
    assert out["changes"]["unsent"] is True
    assert [e["summary"] for e in out["changes"]["edits"]] == ["status idea → groomed"]
    out = svc.tag(pid, "WI-0002", ["api"], expect=out["entity"]["hash"])
    assert [e["summary"] for e in out["changes"]["edits"]][-1] == "tag +api"
    # Refresh asks before replacing them, as for any unsent change.
    with pytest.raises(Exception, match="unsent"):
        registry.get(pid).refresh_from_backend()
    sent = svc.send(pid)
    assert sent["sent"] is True and sent["changes"] == {"unsent": False, "edits": [], "outside": False}
    # It arrived where the project is kept: a fresh clone sees it.
    check = tmp_path / "check"
    git("clone", "-q", remote.as_uri(), str(check), cwd=tmp_path)
    assert "status: groomed" in next((check / "work-items").glob("WI-0002-*/entity.md")).read_text()


@pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed")
def test_unsent_changes_made_outside_the_viewer_are_named(remote, monkeypatch):  # noqa: F811
    registry = Registry()
    pid = registry.add(remote.as_uri())
    project = registry.get(pid)
    # An agent in a Claude Code turn: szsdlc commits, and sending waits for the turn's end.
    monkeypatch.setenv("CLAUDECODE", "1")
    szsdlc(project.sdlc_root, "tag", "WI-0002", "cli")
    assert ViewerService(registry).changes(pid) == {"unsent": True, "edits": [], "outside": True}


# -- over HTTP --------------------------------------------------------------------
@pytest.fixture
def served(project):
    registry = Registry()
    registry.add(project)
    server = make_server(registry, "127.0.0.1", 0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield server
    server.shutdown()
    server.server_close()


def hash_of(server, ref="WI-0002") -> str:
    return call(server, "GET", f"/api/p/proj/entities/{ref}")[2]["hash"]


def test_every_write_route_keeps_the_guards(served):
    auth = {"X-Viewer-Token": token(served)}
    routes = [("/api/p/proj/entities/WI-0002/set", {"expect": "h", "values": {"status": "groomed"}}),
              ("/api/p/proj/entities/WI-0002/tag", {"expect": "h", "tags": ["x"]}),
              ("/api/p/proj/entities/WI-0002/untag", {"expect": "h", "tags": ["x"]}),
              ("/api/p/proj/entities/WI-0002/schedule", {"expect": "h", "horizon": "now"}),
              ("/api/p/proj/entities/WI-0002/assign", {"expect": "h", "who": "ada"}),
              ("/api/p/proj/entities/WI-0002/unassign", {"expect": "h", "who": "ada"}),
              ("/api/p/proj/entities/WI-0002/review/claim", {"expect": "h", "who": "ada"}),
              ("/api/p/proj/entities/WI-0002/review/verdict",
               {"expect": "h", "who": "ada", "verdict": "approve", "at": ["acme/app#7@1a2b3c4"]}),
              ("/api/p/proj/entities/WI-0002/review/update", {"expect": "h", "at": ["acme/app#7@1a2b3c4"]}),
              ("/api/p/proj/entities/WI-0002/review/leave", {"expect": "h", "who": "ada"}),
              ("/api/p/proj/send", {})]
    for path, body in routes:
        assert call(served, "POST", path, body)[0] == 403, path  # no launch token
        assert call(served, "POST", path, body, {**auth, "Origin": "http://evil.example"})[0] == 403, path
        assert call(served, "POST", path, b"x" * 70000, auth)[0] == 413, path
        assert call(served, "POST", path.replace("/proj/", "/nope/"), body, auth)[0] == 404, path
        if body:
            assert call(served, "POST", path, b"not json", auth)[0] == 400, path
            assert call(served, "POST", path, {k: v for k, v in body.items() if k != "expect"}, auth)[0] == 400, path
    assert call(served, "GET", "/api/p/proj/entities/WI-0002", host="evil.example")[0] == 403


def test_an_edit_answers_with_its_post_state(served):
    auth = {"X-Viewer-Token": token(served)}
    status, resp, body = call(served, "POST", "/api/p/proj/entities/WI-0002/set",
                              {"expect": hash_of(served), "values": {"status": "groomed"}}, auth)
    assert status == 200 and resp.getheader("Content-Type").startswith("application/json")
    assert body["entity"]["status"] == "groomed" and body["result"]["id"] == "WI-0002"
    assert body["entity"]["hash"] == hash_of(served)
    status, _, body = call(served, "POST", "/api/p/proj/entities/WI-0002/tag",
                           {"expect": hash_of(served), "tags": ["api"]}, auth)
    assert status == 200 and "api" in body["entity"]["tags"]
    status, _, body = call(served, "POST", "/api/p/proj/entities/WI-0002/untag",
                           {"expect": hash_of(served), "tags": ["api"]}, auth)
    assert status == 200 and "api" not in body["entity"]["tags"]
    status, _, body = call(served, "POST", "/api/p/proj/send", {}, auth)
    assert status == 200 and body["sent"] is False
    assert call(served, "GET", "/api/p/proj/changes")[2] == {"unsent": False, "edits": [], "outside": False}
    found = call(served, "GET", "/api/p/proj/findings")[2]
    assert {"errors", "warnings", "total", "rows"} <= set(found)


def test_a_bool_or_number_is_sent_as_szsdlc_reads_it():
    from szsdlc_ui_win95.web.map_requests import set_args
    args = set_args({"expect": "h", "values": {"a": True, "b": False, "c": 3, "d": "x"}})
    assert args["values"] == {"a": "true", "b": "false", "c": "3", "d": "x"}
    assert args["force"] is False and args["reason"] is None


def test_refusals_are_problems_with_the_refusal_as_data(served, project):
    auth = {"X-Viewer-Token": token(served)}
    seen = hash_of(served)
    szsdlc(project, "set", "WI-0002", "status=groomed")  # behind the page's back
    status, resp, body = call(served, "POST", "/api/p/proj/entities/WI-0002/set",
                              {"expect": seen, "values": {"status": "dropped"}}, auth)
    assert status == 409 and resp.getheader("Content-Type") == "application/problem+json"
    assert body["title"] == "Changed on disk" and body["refusal"]["class"] == "stale_precondition"
    assert body["refusal"]["fix"] == {"op": "show", "params": {"ref": "WI-0002"}} or body["refusal"]["fix"]["op"] == "show"
    status, _, body = call(served, "POST", "/api/p/proj/entities/WI-0002/set",
                           {"expect": hash_of(served), "values": {"status": "planned"}}, auth)
    assert status == 422 and body["refusal"]["class"] == "refused" and body["fix"]
    status, _, body = call(served, "POST", "/api/p/proj/entities/WI-0002/set",
                           {"expect": hash_of(served), "values": {"bogus": "x"}}, auth)
    assert status == 400 and body["refusal"]["class"] == "bad_input"
    status, _, body = call(served, "POST", "/api/p/proj/entities/WI-9999/tag",
                           {"expect": "h", "tags": ["x"]}, auth)
    assert status == 404 and body["refusal"]["class"] == "unknown_reference"
    # A problem the viewer raises itself carries no refusal.
    assert "refusal" not in call(served, "POST", "/api/p/proj/entities/WI-0002/tag",
                                 {"expect": "h", "tags": []}, auth)[2]


def test_read_only_answers_403_to_every_edit(project):
    registry = Registry()
    registry.add(project)
    server = make_server(registry, "127.0.0.1", 0, read_only=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        auth = {"X-Viewer-Token": token(server)}
        assert call(server, "GET", "/api/meta")[2]["readonly"] is True
        for path in ("/api/p/proj/entities/WI-0002/set", "/api/p/proj/entities/WI-0002/tag", "/api/p/proj/send"):
            assert call(server, "POST", path, {}, auth)[0] == 403, path
        assert call(server, "POST", "/api/p/proj/refresh", {}, auth)[0] == 200  # changes no record
    finally:
        server.shutdown()
        server.server_close()


def test_the_api_description_names_the_edit_routes(served):
    paths = call(served, "GET", "/api/openapi.json")[2]["paths"]
    for path in ("/api/p/{pid}/entities/{ref}/set", "/api/p/{pid}/entities/{ref}/tag",
                 "/api/p/{pid}/entities/{ref}/untag", "/api/p/{pid}/entities/{ref}/schedule", "/api/p/{pid}/send", "/api/p/{pid}/changes",
                 "/api/p/{pid}/findings"):
        assert path in paths, path


# -- capture (WI-0075) ------------------------------------------------------------
def test_capture_makes_an_idea_and_logs_it(project):
    svc = service_for(project)
    out = svc.capture("proj", "Dark mode for the board\nWith a toggle in the toolbar.")
    new = out["result"]["id"]
    assert out["entity"]["id"] == new and svc.entity("proj", new)["body"].startswith("Dark mode")
    assert out["changes"] == {"unsent": False, "edits": [], "outside": False}  # a folder project sends nothing
    log = registry_project(svc).edits.log()
    assert [(e.op, e.summary) for e in log] == [("capture", "captured: Dark mode for the board")]


def registry_project(svc):
    return svc.registry.get("proj")


def test_an_empty_capture_is_szsdlcs_refusal(project):
    svc = service_for(project)
    with pytest.raises(Invalid) as refused:
        svc.capture("proj", "   \n  ")
    assert refused.value.refusal["class"] == "bad_input" and "nothing to capture" in refused.value.detail


def test_two_intake_types_need_a_type(project):
    config = project / ".szsdlc" / "config.yml"
    config.write_text(config.read_text(encoding="utf-8") + "entity_types: {spike: {intake: true}}\n",
                      encoding="utf-8")
    svc = service_for(project)
    with pytest.raises(Invalid) as refused:
        svc.capture("proj", "which one?")
    assert "--type is required" in refused.value.detail
    out = svc.capture("proj", "a spike thought", type_name="spike")
    assert out["entity"]["type"] == "SPK"


def test_capture_is_refused_read_only(project):
    with pytest.raises(Forbidden):
        service_for(project, read_only=True).capture("proj", "nope")


@pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed")
def test_a_capture_to_a_clone_is_unsent_until_sent(remote):  # noqa: F811
    registry = Registry()
    pid = registry.add(remote.as_uri())
    svc = ViewerService(registry)
    out = svc.capture(pid, "Captured in the viewer")
    assert out["changes"]["unsent"] and out["changes"]["edits"][0]["summary"] == "captured: Captured in the viewer"
    assert svc.send(pid)["sent"] is True


def test_the_capture_route_keeps_the_guards_and_maps_refusals(served):
    auth = {"X-Viewer-Token": token(served)}
    path = "/api/p/proj/capture"
    assert call(served, "POST", path, {"text": "x"})[0] == 403  # no launch token
    assert call(served, "POST", path, {"text": "x"}, {**auth, "Origin": "http://evil.example"})[0] == 403
    assert call(served, "POST", path, b"x" * 70000, auth)[0] == 413
    assert call(served, "POST", "/api/p/nope/capture", {"text": "x"}, auth)[0] == 404
    assert call(served, "POST", path, b"not json", auth)[0] == 400
    assert call(served, "POST", path, {}, auth)[0] == 400  # text is required
    status, _, body = call(served, "POST", path, {"text": "  "}, auth)
    assert status == 400 and body["refusal"]["class"] == "bad_input"
    status, _, body = call(served, "POST", path, {"text": "Served idea"}, auth)
    assert status == 200 and body["entity"]["id"] == body["result"]["id"]
    assert "/api/p/{pid}/capture" in call(served, "GET", "/api/openapi.json")[2]["paths"]


# -- refine (WI-0076) -------------------------------------------------------------
def test_refine_makes_an_entity_and_marks_the_idea(project):
    svc = service_for(project)
    out = svc.refine("proj", "IDEA-0001", into="work_item", title="Dark scheme", expect=expect(svc, "IDEA-0001"))
    new = out["result"]["id"]
    assert out["entity"]["id"] == new and out["entity"]["title"] == "Dark scheme"
    assert out["result"]["source"] == "IDEA-0001" and out["link"] is None and out["link_refusal"] is None
    assert svc.entity("proj", "IDEA-0001")["status"] == out["result"]["after"]
    log = registry_project(svc).edits.log()
    assert [(e.ref, e.op, e.summary) for e in log] == [("IDEA-0001", "refine", f"refined into {new}")]


def test_refine_links_the_parent_by_the_projects_parent_relation(project):
    svc = service_for(project)
    out = svc.refine("proj", "IDEA-0001", into="work_item", parent="EPIC-0001", expect=expect(svc, "IDEA-0001"))
    new = out["result"]["id"]
    assert out["link"]["relation"] == "parent" and out["link"]["target"] == "EPIC-0001"
    assert svc.entity("proj", new)["parent"] == "EPIC-0001"
    log = registry_project(svc).edits.log()
    assert [(e.ref, e.summary) for e in log][-1] == (new, "parent EPIC-0001")


def test_a_refused_link_keeps_the_new_entity(project):
    svc = service_for(project)
    out = svc.refine("proj", "IDEA-0001", into="work_item", parent="REQ-0001", expect=expect(svc, "IDEA-0001"))
    new = out["result"]["id"]
    refused = out["link_refusal"]
    assert out["link"] is None and refused["problem"] == refused["refusal"]["problem"]
    assert refused["fix"].startswith("szsdlc ")  # text to read, as in every other refusal (WI-0099)
    assert svc.entity("proj", new)["parent"] is None  # made, not linked


def test_refining_twice_makes_two_entities(project):
    svc = service_for(project)
    first = svc.refine("proj", "IDEA-0001", into="work_item", expect=expect(svc, "IDEA-0001"))["result"]["id"]
    second = svc.refine("proj", "IDEA-0001", into="requirement", expect=expect(svc, "IDEA-0001"))["result"]["id"]
    assert first != second and svc.entity("proj", second)["type"] == "REQ"


def test_refine_is_refused_on_a_stale_hash_and_read_only(project):
    svc = service_for(project)
    seen = expect(svc, "IDEA-0001")
    szsdlc(project, "tag", "IDEA-0001", "later")  # behind the page's back
    with pytest.raises(Stale):
        svc.refine("proj", "IDEA-0001", into="work_item", expect=seen)
    with pytest.raises(Forbidden):
        service_for(project, read_only=True).refine("proj", "IDEA-0001", into="work_item", expect=seen)


def test_a_dropped_idea_is_szsdlcs_refusal(project):
    svc = service_for(project)
    szsdlc(project, "drop", "IDEA-0001", "--reason", "not now")
    with pytest.raises((Rejected, Invalid)) as refused:
        svc.refine("proj", "IDEA-0001", into="work_item", expect=expect(svc, "IDEA-0001"))
    assert refused.value.refusal["class"] in {"refused", "bad_input"}


def test_the_refine_route_gives_a_refused_link_its_fix_as_text(served):
    auth = {"X-Viewer-Token": token(served)}
    seen = call(served, "GET", "/api/p/proj/entities/IDEA-0001", None, auth)[2]["hash"]
    status, _, out = call(served, "POST", "/api/p/proj/entities/IDEA-0001/refine",
                          {"expect": seen, "into": "work_item", "parent": "REQ-0001"}, auth)
    assert status == 200 and out["link"] is None
    assert isinstance(out["link_refusal"]["fix"], str) and out["link_refusal"]["refusal"]["class"]


def test_the_refine_route_keeps_the_guards_and_reports_both_results(served):
    auth = {"X-Viewer-Token": token(served)}
    path = "/api/p/proj/entities/IDEA-0001/refine"
    seen = call(served, "GET", "/api/p/proj/entities/IDEA-0001", None, auth)[2]["hash"]
    body = {"expect": seen, "into": "work_item", "parent": "EPIC-0001"}
    assert call(served, "POST", path, body)[0] == 403  # no launch token
    assert call(served, "POST", path, body, {**auth, "Origin": "http://evil.example"})[0] == 403
    assert call(served, "POST", path, b"x" * 70000, auth)[0] == 413
    assert call(served, "POST", "/api/p/nope/entities/IDEA-0001/refine", body, auth)[0] == 404
    assert call(served, "POST", path, {"into": "work_item"}, auth)[0] == 400  # expect is required
    assert call(served, "POST", path, {**body, "relation": "x"}, auth)[0] == 400  # the relation is not the caller's
    assert call(served, "POST", path, {**body, "expect": "stale"}, auth)[0] == 409
    status, _, out = call(served, "POST", path, body, auth)
    assert status == 200 and out["entity"]["id"] == out["result"]["id"] and out["link"]["target"] == "EPIC-0001"
    assert "/api/p/{pid}/entities/{ref}/refine" in call(served, "GET", "/api/openapi.json")[2]["paths"]


# -- drop (WI-0077) ---------------------------------------------------------------
def test_drop_abandons_an_idea_with_its_reason_and_logs_it(project):
    svc = service_for(project)
    out = svc.drop("proj", "IDEA-0001", reason="covered by\n  WI-0002", expect=expect(svc, "IDEA-0001"))
    assert out["result"]["after"] == out["entity"]["status"]
    assert "WI-0002" in json.dumps(out["entity"])  # the reason shows on the item
    log = registry_project(svc).edits.log()
    assert [(e.ref, e.op, e.summary) for e in log] == [("IDEA-0001", "drop", "dropped: covered by WI-0002")]


def test_dropping_a_scheduled_work_item_takes_it_off_the_roadmap(project):
    svc = service_for(project)
    out = svc.drop("proj", "WI-0001", reason="superseded", expect=expect(svc, "WI-0001"))
    assert out["entity"]["status"] == out["result"]["after"]
    assert any("roadmap" in note for note in out["result"]["notes"]), out["result"]["notes"]
    assert "WI-0001" not in szsdlc(project, "next", "--horizon", "now", "--limit", "0")


def test_drop_refusals_are_szsdlcs(project):
    svc = service_for(project)
    with pytest.raises(Invalid) as empty:
        svc.drop("proj", "IDEA-0001", reason="  ", expect=expect(svc, "IDEA-0001"))
    assert empty.value.refusal["class"] == "bad_input"
    svc.drop("proj", "IDEA-0001", reason="not now", expect=expect(svc, "IDEA-0001"))
    with pytest.raises(Invalid):  # already in its abandoned status
        svc.drop("proj", "IDEA-0001", reason="again", expect=expect(svc, "IDEA-0001"))
    seen = expect(svc, "WI-0002")
    szsdlc(project, "tag", "WI-0002", "later")  # behind the page's back
    with pytest.raises(Stale):
        svc.drop("proj", "WI-0002", reason="x", expect=seen)
    with pytest.raises(Forbidden):
        service_for(project, read_only=True).drop("proj", "WI-0002", reason="x", expect=expect(svc, "WI-0002"))


def test_the_drop_route_keeps_the_guards(served):
    auth = {"X-Viewer-Token": token(served)}
    path = "/api/p/proj/entities/IDEA-0001/drop"
    body = {"expect": hash_of(served, "IDEA-0001"), "reason": "not now"}
    assert call(served, "POST", path, body)[0] == 403  # no launch token
    assert call(served, "POST", path, body, {**auth, "Origin": "http://evil.example"})[0] == 403
    assert call(served, "POST", path, b"x" * 70000, auth)[0] == 413
    assert call(served, "POST", "/api/p/nope/entities/IDEA-0001/drop", body, auth)[0] == 404
    assert call(served, "POST", path, {"reason": "x"}, auth)[0] == 400  # expect is required
    assert call(served, "POST", path, {**body, "status": "done"}, auth)[0] == 400  # the target is szsdlc's
    assert call(served, "POST", path, {**body, "expect": "stale"}, auth)[0] == 409
    status, _, out = call(served, "POST", path, {**body, "reason": ""}, auth)
    assert status == 400 and out["refusal"]["class"] == "bad_input"
    status, _, out = call(served, "POST", path, body, auth)
    assert status == 200 and out["result"]["id"] == "IDEA-0001" and out["entity"]["status"] == out["result"]["after"]
    assert "/api/p/{pid}/entities/{ref}/drop" in call(served, "GET", "/api/openapi.json")[2]["paths"]


# -- new, body_set and a list of operations (WI-0088) -------------------------------
def step(op: str, **params) -> dict:
    return {"op": op, "params": params}


@pytest.fixture
def loaded(project) -> Project:
    return Project(project)


def logged(loaded) -> list[tuple[str, str, str]]:
    return [(e.ref, e.op, e.summary) for e in loaded.edits.log()]


def on_disk(root) -> dict[str, bytes]:
    return {str(p.relative_to(root)): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def test_new_makes_an_item_and_logs_it(loaded):
    made = loaded.edits.new("work_item", "Dark scheme")
    assert loaded.entity(made.id)["title"] == "Dark scheme"
    assert logged(loaded) == [(made.id, "new", "created: Dark scheme")]


def test_body_set_replaces_the_text_unless_the_item_changed(loaded, project):
    seen = loaded.entity("WI-0002")["hash"]
    loaded.edits.body_set("WI-0002", "What it is.\n\nAnd why.", expect=seen)
    assert "What it is.\n\nAnd why." in szsdlc(project, "show", "WI-0002")
    assert logged(loaded) == [("WI-0002", "body_set", "text replaced (3 lines)")]
    with pytest.raises(sz_errors.StalePrecondition):
        loaded.edits.body_set("WI-0002", "Overwritten.", expect=seen)
    assert "Overwritten." not in szsdlc(project, "show", "WI-0002")


def test_a_list_splits_an_idea_into_two_linked_items(loaded, project):
    """The shape ✦ Refine applies: later operations name items that had no id when it was written."""
    applied = loaded.edits.apply([
        step("refine", ref="IDEA-0001", into="requirement", title="Colours follow the scheme",
             expect=loaded.entity("IDEA-0001")["hash"]),
        step("body_set", ref="$1", body="It costs $1.\n\n$2"),
        step("new", type="work_item", title="Add a dark scheme"),
        step("link", ref="$3", relation="implements", target="$1"),
        step("link", ref="$3", relation="parent", target="EPIC-0001"),
        step("tag", ref="$3", tags=["ui"]),
        step("set", ref="$3", assignments=["opened=2026-01-02"]),
    ])
    assert applied.refusal is None and [op for op, _ in applied.ran] == [
        "refine", "body_set", "new", "link", "link", "tag", "set"]
    req, item = applied.ran[0][1].id, applied.ran[2][1].id
    assert "It costs $1.\n\n$2" in szsdlc(project, "show", req)  # a placeholder only where an item is named
    made = loaded.entity(item)
    assert (made["parent"], made["tags"], made["fields"]["opened"]) == ("EPIC-0001", ["ui"], "2026-01-02")
    assert f"implements:\n    - {req}" in szsdlc(project, "show", item)
    assert loaded.entity("IDEA-0001")["status"] == "refined"
    assert [(ref, op) for ref, op, _ in logged(loaded)] == [
        ("IDEA-0001", "refine"), (req, "body_set"), (item, "new"), (item, "link"), (item, "link"),
        (item, "tag"), (item, "set")]


def test_an_item_already_there_needs_its_expect_once(loaded):
    """The list's own first write changes the item, so its hash can guard only that one."""
    applied = loaded.edits.apply([
        step("refine", ref="IDEA-0001", into="requirement", expect=loaded.entity("IDEA-0001")["hash"]),
        step("refine", ref="IDEA-0001", into="work_item", title="The work")])
    assert applied.refusal is None and len({result.id for _, result in applied.ran}) == 2


def test_a_list_stops_at_the_first_refusal_and_keeps_what_ran(loaded):
    applied = loaded.edits.apply([
        step("new", type="work_item", title="Kept"),
        step("link", ref="$1", relation="parent", target="REQ-0001"),  # a requirement parents nothing
        step("tag", ref="$1", tags=["never"]),
    ])
    assert [op for op, _ in applied.ran] == ["new"]
    assert isinstance(applied.refusal, sz_errors.BadInput)
    made = loaded.entity(applied.ran[0][1].id)  # the reload happened, refusal or not
    assert (made["title"], made["parent"], made["tags"]) == ("Kept", None, [])
    assert [op for _, op, _ in logged(loaded)] == ["new"]


def test_a_list_over_an_item_that_changed_writes_nothing(loaded, project):
    seen = loaded.entity("IDEA-0001")["hash"]
    szsdlc(project, "tag", "IDEA-0001", "later")  # behind the page's back
    before = on_disk(project)
    applied = loaded.edits.apply([step("refine", ref="IDEA-0001", into="work_item", expect=seen),
                                  step("tag", ref="$1", tags=["ui"])])
    assert applied.ran == () and isinstance(applied.refusal, sz_errors.StalePrecondition)
    assert on_disk(project) == before and logged(loaded) == []


FIRST = step("new", type="work_item", title="Never made")


@pytest.mark.parametrize("ops, says", [
    ([], "no operations"),
    ([FIRST, step("sync")], "'sync' cannot be applied"),
    ([FIRST, {"op": "tag"}], "no params"),
    ([FIRST, step("set", ref="$1", assignments=["status=closed"], force=True)], "'force' cannot be given"),
    ([FIRST, step("new", type="work_item", title="T", status="done")], "'status' cannot be given"),
    ([FIRST, step("tag", ref="$2", tags=["x"])], "not an earlier operation"),
    ([FIRST, step("tag", ref="$0", tags=["x"])], "not an earlier operation"),
    ([FIRST, step("tag", ref="$1", tags="x")], "a list of texts"),
    ([FIRST, step("tag", ref="$1", tags=[1])], "a list of texts"),
    ([FIRST, step("body_set", ref="$1", body=None)], "must be a text"),
    ([FIRST, step("body_set", ref="WI-0001", body="x")], "as expect"),
], ids=["empty", "op", "params", "force", "status", "itself", "zero", "not-a-list", "not-texts", "null", "expect"])
def test_a_malformed_list_is_refused_before_any_of_it_runs(loaded, project, ops, says):
    before = on_disk(project)
    with pytest.raises(sz_errors.BadInput, match=says):
        loaded.edits.apply(ops)
    assert on_disk(project) == before and logged(loaded) == []


def test_every_operation_a_list_may_hold_is_szsdlcs_and_is_logged():
    for op, params in APPLICABLE.items():
        assert params <= set(sz_ops.OPERATIONS[op].schema()) and op in LOGGED


# -- what an action leaves to finish (WI-0090) --------------------------------------
def missing(svc) -> list[str]:
    return [r["ref"] for r in svc.findings("proj")["rows"] if r["kind"] == "roadmap-missing"]


def test_a_move_that_leaves_a_finding_is_made_and_schedule_finishes_it(project):
    svc = service_for(project)
    for status in ("groomed", "ready"):
        out = svc.set("proj", "WI-0002", {"status": status}, expect=expect(svc, "WI-0002"))
    assert out["entity"]["status"] == "ready" and missing(svc) == ["WI-0002"]  # allowed, and reported
    out = svc.schedule("proj", "WI-0002", horizon="now", after="WI-0001", expect=expect(svc, "WI-0002"))
    assert out["entity"]["placement"] == {"roadmap": out["result"]["roadmap"], "horizon": "now", "position": 2}
    assert missing(svc) == []
    out = svc.schedule("proj", "WI-0002", horizon="now", top=True, expect=expect(svc, "WI-0002"))
    assert out["entity"]["placement"]["position"] == 1


def test_schedule_refusals_are_szsdlcs(project):
    svc = service_for(project)
    svc.set("proj", "WI-0002", {"status": "groomed"}, expect=expect(svc, "WI-0002"))
    seen = expect(svc, "WI-0002")
    with pytest.raises(Rejected):  # not at the status it is scheduled from
        svc.schedule("proj", "WI-0002", horizon="now", expect=seen)
    svc.set("proj", "WI-0002", {"status": "ready"}, expect=seen)
    with pytest.raises(Stale):
        svc.schedule("proj", "WI-0002", horizon="now", expect=seen)
    with pytest.raises(Invalid):
        svc.schedule("proj", "WI-0002", horizon="someday", expect=expect(svc, "WI-0002"))
    with pytest.raises(Invalid):
        svc.schedule("proj", "WI-0002", horizon="now", roadmap="nope", expect=expect(svc, "WI-0002"))
    with pytest.raises(Forbidden):
        service_for(project, read_only=True).schedule("proj", "WI-0002", horizon="now", expect=expect(svc, "WI-0002"))
    assert missing(svc) == ["WI-0002"]


def test_the_schedule_route_places_an_item(served):
    auth = {"X-Viewer-Token": token(served)}
    path = "/api/p/proj/entities/WI-0001/schedule"  # on the roadmap already: this moves it
    body = {"expect": hash_of(served, "WI-0001"), "horizon": "next", "top": True}
    assert call(served, "POST", path, {**body, "before": "EPIC-0001"}, auth)[0] == 400  # not offered here
    assert call(served, "POST", path, {k: v for k, v in body.items() if k != "horizon"}, auth)[0] == 400
    status, _, out = call(served, "POST", path, body, auth)
    assert status == 200 and out["entity"]["placement"]["horizon"] == "next" and out["result"]["entity"] == "WI-0001"


def test_the_schema_says_which_statuses_need_a_roadmap(project):
    """The descriptor's `needs_roadmap` agrees with what `szsdlc validate` then reports."""
    svc = service_for(project)
    kind = next(t for t in svc.schema("proj")["types"] if t["prefix"] == "WI")
    needs = {s["name"]: s["needs_roadmap"] for s in kind["workflow"]["statuses"]}
    maps = [m["name"] for m in svc.schema("proj")["roadmaps"]]
    assert needs["idea"] == needs["groomed"] == needs["done"] == needs["dropped"] == []
    assert needs["ready"] == needs["planning"] == maps
    for status in ("groomed", "ready", "planning"):
        svc.set("proj", "WI-0002", {"status": status}, expect=expect(svc, "WI-0002"))
        assert bool(needs[status]) == bool(missing(svc)), status


# -- who has it, and who reviews it (WI-0140) ----------------------------------------
def phased_service(phased) -> ViewerService:
    registry = Registry()
    registry.add(phased)
    return ViewerService(registry)


def test_an_item_goes_through_a_review(phased):
    svc = phased_service(phased)
    seen = lambda ref: svc.entity("phased", ref)["hash"]  # noqa: E731
    given = svc.assign("phased", "WI-0001", who="lin", queue=True, expect=seen("WI-0001"))["entity"]
    assert (given["status"], given["assignment"]["who"]) == ("groom.queued", "lin")
    begun = svc.assign("phased", "WI-0001", who="lin", expect=given["hash"])["entity"]
    assert begun["status"] == "groom.active"
    with pytest.raises(Rejected) as refused:  # somebody else's, and no reason given
        svc.unassign("phased", "WI-0001", who="ada", expect=begun["hash"])
    assert "assigned to lin" in str(refused.value)
    assert svc.unassign("phased", "WI-0001", who="ada", reason="on leave",
                        expect=begun["hash"])["entity"]["assignment"]["who"] is None

    with pytest.raises(Rejected) as refused:
        svc.review_claim("phased", "WI-0005", who="ada", expect=seen("WI-0005"))
    assert "ada executed it" in str(refused.value) and refused.value.fix
    back = svc.review_verdict("phased", "WI-0005", who="grace", verdict="request-changes",
                              at=["acme/app#7@1a2b3c4"], expect=seen("WI-0005"))["entity"]
    assert (back["status"], back["assignment"]["who"]) == ("revise.queued", "ada")
    assert back["review"]["commits"] == [{"pr": "acme/app#7", "at": "1a2b3c4"}]
    with pytest.raises(Stale):
        svc.review_update("phased", "WI-0005", at=["acme/app#7@5d6e7f8"], expect="0" * 64)
    now = svc.review_update("phased", "WI-0005", at=["acme/app#7@5d6e7f8"], expect=back["hash"])["entity"]
    assert now["review"]["commits"] == [{"pr": "acme/app#7", "at": "5d6e7f8"}]
    assert svc.review_leave("phased", "WI-0005", who="grace", expect=now["hash"])["entity"]["review"]["reviewers"] == []


def test_an_assignment_is_sent_at_once_with_what_was_unsent(remote, isolated_szsdlc):  # noqa: F811
    registry = Registry()
    pid = registry.add(remote.as_uri())
    svc = ViewerService(registry)
    out = svc.tag(pid, "WI-0002", ["mine"], expect=svc.entity(pid, "WI-0002")["hash"])
    assert out["changes"]["unsent"] and out["changes"]["edits"]
    out = svc.assign(pid, "WI-0002", who="ada", expect=out["entity"]["hash"])
    assert out["entity"]["assignment"]["who"] == "ada"
    assert out["changes"] == {"unsent": False, "edits": [], "outside": False}


def test_what_a_drop_sent_is_no_longer_listed_as_unsent(remote, isolated_szsdlc):  # noqa: F811
    registry = Registry()
    pid = registry.add(remote.as_uri())
    svc = ViewerService(registry)
    svc.tag(pid, "WI-0002", ["mine"], expect=svc.entity(pid, "WI-0002")["hash"])
    out = svc.drop(pid, "WI-0001", reason="not needed", expect=svc.entity(pid, "WI-0001")["hash"])
    assert out["changes"] == {"unsent": False, "edits": [], "outside": False}
    out = svc.tag(pid, "WI-0002", ["later"], expect=svc.entity(pid, "WI-0002")["hash"])
    assert [(e["ref"], e["summary"]) for e in out["changes"]["edits"]] == [("WI-0002", "tag +later")]


def test_a_list_that_sends_halfway_leaves_only_the_rest_unsent(remote, isolated_szsdlc):  # noqa: F811
    registry = Registry()
    loaded = registry.get(registry.add(remote.as_uri()))
    applied = loaded.edits.apply([  # the first closes an item, and is sent at once
        step("set", ref="WI-0001", assignments=["status=dropped"], expect=loaded.entity("WI-0001")["hash"]),
        step("tag", ref="WI-0002", tags=["later"], expect=loaded.entity("WI-0002")["hash"])])
    assert applied.refusal is None
    assert [e["ref"] for e in loaded.edits.changes()["edits"]] == ["WI-0002"]
