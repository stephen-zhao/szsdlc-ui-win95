from __future__ import annotations

import os
import time

import pytest

from szsdlc_ui_win95.project import Project, ProjectError, norm_id, plain, pluralize


def test_schema_comes_from_szsdlc_config(project):
    p = Project(project)
    s = p.schema
    assert s["source"] == "szsdlc"
    assert s["parent_relation"] == "parent"
    assert s["dependency_relation"] == "depends_on" and s["dependency_source"] == "convention"
    wi = next(t for t in s["types"] if t["prefix"] == "WI")
    assert wi["label"] == "Work item" and wi["plural"] == "Work items"
    assert wi["flags"]["tracks_progress"] and wi["flags"]["actionable"] and not wi["flags"]["can_parent"]
    states = {st["name"]: st for st in wi["workflow"]["statuses"]}
    assert wi["workflow"]["initial"] == "idea"
    assert states["done"]["terminal"] and not states["ready"]["terminal"]
    assert states["dropped"]["abandoned"]
    assert states["designed"]["requires_artifact"] == ["design.md"]
    assert states["planned"]["requires_artifact"] == ["plan.md"]
    assert states["ready"]["count"] == 1
    assert wi["progress_artifact"] == "plan.md"
    rel = {r["name"]: r for r in s["relations"]}
    assert rel["implements"]["inverse"] == "implemented_by"
    assert rel["implements"]["source_types"][:1] == ["WI"] and rel["implements"]["target_types"] == ["REQ"]
    epic = next(t for t in s["types"] if t["prefix"] == "EPIC")
    assert [d["kind"] for d in epic["derived"]] == ["aggregate_progress"]


def test_the_schema_passes_on_steps_phases_and_labels(phased):
    flow = {t["prefix"]: t["workflow"] for t in Project(phased).schema["types"]}
    steps = {s["name"]: s for s in flow["WI"]["steps"]}
    assert list(steps) == ["groom", "design", "execute", "review", "revise", "merge", "done", "dropped"]
    assert steps["review"]["phases"] == [{"phase": "queued", "status": "review.queued"},
                                         {"phase": "active", "status": "review.active"}]
    assert steps["done"]["phases"] == [] and steps["design"]["to"] == ["execute", "dropped"]
    statuses = {s["name"]: s for s in flow["WI"]["statuses"]}
    assert [statuses[f"design.{p}"]["label"] for p in ("queued", "active", "finished")] == ["To design", "designing", "designed"]
    assert statuses["design.active"]["step"] == "design" and statuses["design.active"]["phase"] == "active"
    # A step is checked at its `finished`, or on the way out if it has none.
    assert statuses["design.finished"]["requires_artifact"] == ["design.md"]
    assert statuses["design.finished"]["leaving"]["requires_artifact"] == []
    assert statuses["review.active"]["leaving"]["requires_artifact"] == ["plan.md"]
    # An item has to be on the roadmap to leave `groom`.
    assert statuses["groom.finished"]["leaving"]["needs_roadmap"] == ["roadmap"]
    assert statuses["groom.finished"]["needs_roadmap"] == [] and statuses["design.queued"]["needs_roadmap"] == ["roadmap"]
    # A flat status is a step of its own, labelled with its name.
    assert [s["name"] for s in flow["EPIC"]["steps"]] == [s["name"] for s in flow["EPIC"]["statuses"]]
    assert all(s["step"] == s["label"] == s["name"] and s["phase"] is None for s in flow["EPIC"]["statuses"])


def test_who_has_an_item_and_who_reviews_it(phased):
    p = Project(phased)
    kind = next(t for t in p.schema["types"] if t["prefix"] == "WI")
    steps = {s["name"]: s for s in kind["workflow"]["steps"]}
    assert [steps[n]["holder"] for n in ("design", "review", "revise", "merge")] == ["assignee", "reviewers", "author", "owner"]
    assert steps["design"]["doing"] == "designing" and steps["review"]["doing"] == "review"
    assert kind["assignable"] and {f["name"] for f in kind["fields"] if f["managed"]} >= {"assignee", "reviews"}
    assert p.schema["people"] == ["ada", "grace"]
    held, reviewed = p.entity("WI-0004"), p.entity("WI-0005")
    assert held["assignment"]["who"] == "ada" and not held["assignment"]["stale"] and not held["review"]["open"]
    assert reviewed["assignment"]["who"] is None and reviewed["assignment"]["author"] == "ada"
    assert [(r["who"], r["phase"]) for r in reviewed["review"]["reviewers"]] == [("grace", "active")]
    assert reviewed["review"]["workers"] == ["ada"]
    epic = p.entity("EPIC-0001")  # its workflow has no reviewers' step
    assert epic["review"] is None


def test_a_config_szsdlc_cannot_read_says_the_viewer_may_be_too_old(project):
    config = project / ".szsdlc" / "config.yml"
    config.write_text(config.read_text(encoding="utf-8") + "\nfrom_the_future: true\n", encoding="utf-8")
    with pytest.raises(ProjectError) as excinfo:
        Project(project)
    assert "from_the_future" in str(excinfo.value)
    assert "update the viewer" in excinfo.value.fix


def test_rows_carry_traits_placement_and_authored_relations(project):
    p = Project(project)
    rows = {r["id"]: r for r in p.rows()}
    wi = rows["WI-0001"]
    assert wi["progress"]["done"] == 2 and wi["progress"]["total"] == 3
    assert wi["progress"]["source"].endswith("/plan.md")
    assert wi["placement"] == {"roadmap": "roadmap", "horizon": "now", "position": 1}
    assert wi["parent"] == "EPIC-0001" and wi["tags"] == ["ui"]
    assert ["implements", "REQ-0001"] in wi["relations"]
    assert rows["EPIC-0001"]["children"] == 2
    assert rows["IDEA-0001"]["layout"] == "section"
    assert rows["REQ-0001"]["progress"] is None  # a type that does not track progress has none, not 0/0


def test_entity_detail_has_derived_inverses_and_documents(project, asset_root):
    p = Project(project, asset_root)
    req = p.entity("req-1")
    assert req["derived"] == {"covered": True, "delivered": False}
    assert {"direction": "in", "kind": "implements", "inverse": "implemented_by", "id": "WI-0001", "resolved": True} in req["relations"]
    epic = p.entity("EPIC-0001")
    assert epic["derived"]["progress"]["children"] == 2 and epic["derived"]["progress"]["percent"] == 0
    assert sorted(epic["children_ids"]) == ["WI-0001", "WI-0002"]
    docs = {d["name"]: d for d in p.entity("WI-0001")["documents"]}
    assert docs["entity.md"]["kind"] == "record"
    assert docs["plan.md"]["kind"] == "artifact" and docs["design.md"]["kind"] == "artifact"
    assert docs["../../docs/guide.md"]["root"] == "assets" and docs["../../docs/guide.md"]["exists"]
    assert docs["../../requirements/REQ-0001-every-view-follows-traits.md"]["entity"] == "REQ-0001"
    assert docs["https://example.org/spec"]["kind"] == "link"
    assert p.entity("WI-9999") is None


def test_an_asset_reference_without_an_asset_root_says_so(project):
    docs = {d["name"]: d for d in Project(project).entity("WI-0001")["documents"]}
    assert docs["docs/guide.md"]["exists"] is False and docs["docs/guide.md"]["root"] == "assets?"


def test_doc_reading_is_contained(project, asset_root):
    p = Project(project, asset_root)
    d = p.doc("sdlc", "epics/EPIC-0001-ship-the-viewer.md")
    assert d["exists"] and d["kind"] == "markdown" and d["entity"] == "EPIC-0001"
    assert d["frontmatter"]["id"] == "EPIC-0001" and d["raw"].startswith("---")
    assert p.doc("assets", "docs/guide.md")["text"].startswith("# Guide")
    assert p.doc("sdlc", "docs/guide.md", fallback=True)["root"] == "assets"
    assert p.doc("sdlc", "../assets/docs/guide.md")["exists"] is False
    (project / ".git").mkdir()
    (project / ".git" / "config").write_text("[core]\n")
    assert p.doc("sdlc", ".git/config")["exists"] is False
    (project / "blob.bin").write_bytes(b"\x00\x01binary")
    assert p.doc("sdlc", "blob.bin")["kind"] == "binary"


def test_store_documents_list_generated_views_first(project):
    docs = Project(project).store_docs
    assert docs and docs[0]["generated"]
    assert any(d["path"] == "views/board.md" for d in docs)


def test_a_nested_store_is_its_own_project(project, tmp_path):
    import shutil
    from conftest import szsdlc
    built = tmp_path / "inner"  # szsdlc refuses to init inside a project, so build it beside, then move it in
    built.mkdir()
    szsdlc(built, "init")
    szsdlc(built, "new", "epic", "--title", "Inner epic")
    szsdlc(built, "render")
    inner = project / "examples" / "inner"
    inner.parent.mkdir()
    shutil.move(str(built), str(inner))
    p = Project(project)
    assert not any(d["path"].startswith("examples/") for d in p.store_docs)
    assert len(p.store_model) == 5
    assert Project(inner / "epics").sdlc_root == inner.resolve()


def test_refresh_reloads_and_keeps_the_last_good_model_on_failure(project):
    p = Project(project)
    epic = project / "epics" / "EPIC-0001-ship-the-viewer.md"
    epic.write_text(epic.read_text().replace("Ship the viewer", "Ship it"), encoding="utf-8")
    bump = time.time() + 5
    os.utime(epic, (bump, bump))
    p.refresh()
    assert p.entity("EPIC-0001")["title"] == "Ship it" and p.load_error is None
    cfg = project / ".szsdlc" / "config.yml"
    cfg.write_text("entity_types: [not, a, mapping]\n", encoding="utf-8")
    os.utime(cfg, (bump + 5, bump + 5))
    p.refresh()
    assert p.load_error and p.entity("EPIC-0001")["title"] == "Ship it"
    assert p.info()["load_error"] == p.load_error


def test_info_and_snapshot_hide_local_paths(project, asset_root):
    p = Project(project, asset_root)
    info = p.info()
    assert info["backend"]["kind"] == "workdir" and "readonly" not in info  # the service says whether editing is on
    assert info["unparseable"] == [] and info["duplicates"] == []
    snap = p.snapshot()
    assert snap["project"]["sdlc_root"] == "proj" and snap["project"]["asset_root"] == "assets"
    assert "assets:docs/guide.md" in snap["docs"]
    assert set(snap["details"]) == {r["id"] for r in snap["entities"]}
    assert snap["project"]["readonly"] is True  # a snapshot cannot be edited


def test_not_a_project():
    with pytest.raises(ProjectError, match="not a szsdlc project"):
        Project("/")


def test_helpers():
    assert norm_id("wi-42") == norm_id("WI-0042") == "WI-42" and norm_id("nope") is None
    assert [pluralize(x) for x in ("Work item", "Hypothesis", "Story", "Day", "Box")] == ["Work items", "Hypotheses", "Stories", "Days", "Boxes"]
    from szsdlc.graph import Aggregate
    from szsdlc.model import Progress
    out = plain(Aggregate(children=2, terminal=1, tasks=Progress(3, 4)))
    assert out["percent"] == 50 and out["tasks"]["done"] == 3



def test_the_old_root_ids_are_still_accepted(project, asset_root):
    """`store` and `code` were the root ids before WI-0069; copied links and old callers still use them."""
    p = Project(project, asset_root)
    assert p.doc("code", "docs/guide.md")["root"] == "assets"
    assert p.doc("store", "epics/EPIC-0001-ship-the-viewer.md")["root"] == "sdlc"
    assert p.doc("store", "docs/guide.md", fallback=True)["root"] == "assets"


def test_payloads_speak_the_glossary(project, asset_root):
    """No payload says "code root" or a bare "store" any more (WI-0069)."""
    p = Project(project, asset_root)
    info = p.info()
    assert info["sdlc_root"] == str(project.resolve()) and info["asset_root"] == str(asset_root.resolve())
    assert info["sdlc_store_dir"] == str(project.resolve())  # workdir: the store dir is the sdlc root
    assert not {"store", "code_root"} & set(info)
    docs = p.entity("WI-0001")["documents"]
    assert {d["root"] for d in docs if d.get("root")} <= {"sdlc", "assets", "assets?", "web"}
