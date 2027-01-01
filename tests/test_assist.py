"""AssistService: an idea drafted by an agent, reviewed by a person, applied through szsdlc (WI-0088).

The assistant is a stand-in, so nothing here needs Claude Code or a key.
"""

from __future__ import annotations

import json
import re
import threading
import time
from pathlib import Path

import pytest

from conftest import refuse_tag, szsdlc
from szsdlc_ui_win95 import services
from szsdlc_ui_win95.project import Project
from szsdlc_ui_win95.registry import Registry
from szsdlc_ui_win95.services import (AssistService, Conflict, Forbidden, Invalid, NotFound, Stale, Turn, Unavailable,
                                      ViewerService)
from szsdlc_ui_win95.services import FEATURES, assist, refine
from test_frontend import DEFAULT_TYPES


def item(**given) -> dict:
    return {"type": "work_item", "title": "Add a dark scheme", "body": "What it is.\n\n## Done when\n\nIt is dark.",
            **given}


class Scripted:
    """An assistant that answers with the turns it was given, and keeps what it was asked."""

    def __init__(self, *turns: Turn):
        self.turns = list(turns)
        self.asked: list[dict] = []

    def where(self, feature) -> str:
        return "the test's computer"

    def turn(self, brief, message, session=None, cancel=None) -> Turn:
        self.asked.append({"feature": brief.feature, "instructions": brief.instructions, "context": brief.context,
                           "message": message, "tool": brief.tool, "session": session})
        return self.turns.pop(0)


def drafted(*items, session="s-1", text="Here is a draft.") -> Turn:
    return Turn(session, text, [{"items": list(items)}])


def service(project, *turns, **kwargs) -> tuple[AssistService, Scripted]:
    registry = Registry()
    registry.add(project)
    agent = Scripted(*turns)
    return AssistService(ViewerService(registry, **kwargs), agent, FEATURES), agent


# -- a draft -----------------------------------------------------------------------
def test_a_draft_comes_back_as_items_and_the_operations_they_mean(project):
    svc, _ = service(project, drafted(
        item(parent="EPIC-0001", tags=["ui"], fields={"opened": "2026-01-02"}),
        item(type="requirement", title="Colours follow the scheme")))
    out = svc.start("proj", "refine", "IDEA-0001")
    assert (out["session"], out["text"], out["ref"]) == ("s-1", "Here is a draft.", "IDEA-0001")
    assert out["expect"] == Project(project).entity("IDEA-0001")["hash"]
    assert out["draft"]["items"][0] == item(parent="EPIC-0001", tags=["ui"], fields={"opened": "2026-01-02"})
    assert [(o["op"], o["params"].get("ref")) for o in out["ops"]] == [
        ("refine", "IDEA-0001"), ("body_set", "$1"), ("set", "$1"), ("tag", "$1"), ("link", "$1"),
        ("refine", "IDEA-0001"), ("body_set", "$6")]
    assert out["ops"][0]["params"]["expect"] == out["expect"] and "expect" not in out["ops"][5]["params"]


def test_drafting_changes_nothing(project):
    before = {p: p.read_bytes() for p in project.rglob("*") if p.is_file()}
    svc, _ = service(project, drafted(item()))
    svc.start("proj", "refine", "IDEA-0001")
    assert {p: p.read_bytes() for p in project.rglob("*") if p.is_file()} == before


def test_the_agent_is_told_what_the_project_allows(project):
    svc, agent = service(project, drafted(item()))
    svc.start("proj", "refine", "IDEA-0001", note="  Keep it small. ")
    asked = agent.asked[0]
    assert (asked["message"], asked["session"]) == ("Keep it small.", None)
    told = asked["context"]
    for expected in ("maybe a dark scheme", "EPIC-0001", "Ship the viewer", '"ui"', "implements", "The question this"):
        assert expected in told, expected
    assert "assignee" not in told and "forced_reason" not in told  # szsdlc writes those


def test_the_instructions_are_the_same_for_every_project(project):
    """They go on a command line, so nothing of the project's may be in them."""
    svc, agent = service(project, drafted(item()))
    svc.start("proj", "refine", "IDEA-0001", note="Keep it small")
    assert agent.asked[0]["instructions"] == refine.ROLE


def test_a_reply_gives_the_project_again_only_when_it_changed(project):
    svc, agent = service(project, *[drafted(item())] * 4)
    svc.start("proj", "refine", "IDEA-0001")
    svc.reply("proj", "s-1", "Shorter")
    szsdlc(project, "capture", "Something else")  # nothing the agent was told
    svc.reply("proj", "s-1", "Shorter still")
    assert [bool(a["context"]) for a in agent.asked] == [True, False, False]

    # The idea says something else now. The draft that comes back may be applied to it, so the agent must know.
    szsdlc(project, "body", "set", "IDEA-0001", "Now it is about sounds.")
    svc.viewer.refresh("proj")
    out = svc.reply("proj", "s-1", "Again")
    assert "Now it is about sounds." in agent.asked[3]["context"]
    assert out["expect"] == Project(project).entity("IDEA-0001")["hash"]


def test_a_reply_that_failed_gives_the_change_again(project):
    svc, agent = service(project, drafted(item()), drafted(item()))
    svc.start("proj", "refine", "IDEA-0001")
    szsdlc(project, "body", "set", "IDEA-0001", "Now it is about sounds.")
    svc.viewer.refresh("proj")
    answer = agent.turn

    def fails(feature, *_args):
        assert "sounds" in feature.context
        raise Unavailable("The agent did not answer", "It broke.")

    agent.turn = fails
    with pytest.raises(Unavailable):
        svc.reply("proj", "s-1", "Again")
    agent.turn = answer
    svc.reply("proj", "s-1", "Again")
    assert "sounds" in agent.asked[1]["context"]


def test_the_last_proposal_of_a_turn_stands(project):
    first, second = {"items": [item(title="First")]}, {"items": [item(title="Second")]}
    svc, _ = service(project, Turn("s-1", "Changed my mind.", [first, second]))
    assert [i["title"] for i in svc.start("proj", "refine", "IDEA-0001")["draft"]["items"]] == ["Second"]


def test_only_a_live_idea_is_drafted_from(project):
    svc, agent = service(project)
    with pytest.raises(NotFound):
        svc.start("proj", "refine", "IDEA-0009")
    with pytest.raises(Invalid, match="not something captured"):
        svc.start("proj", "refine", "WI-0001")
    szsdlc(project, "drop", "IDEA-0001", "--reason", "no")
    with pytest.raises(Invalid, match="is dropped"):
        svc.start("proj", "refine", "IDEA-0001")
    assert agent.asked == []  # no turn was spent on any of them


def test_a_turn_with_no_answer_is_reported(project):
    svc, _ = service(project, Turn("s-1", " "))
    with pytest.raises(Unavailable):
        svc.start("proj", "refine", "IDEA-0001")


# -- the schema, through the gateway's own check -------------------------------------
@pytest.mark.parametrize("given, says", [
    (item(), None),
    (item(parent="EPIC-0001", tags=["ui"], fields={"opened": "2026-01-02"}), None),
    (item(type="spike", fields={"question": "Which one?"}), None),
    (item(type="ticket"), "items/0/type: 'ticket' is not one of"),
    (item(type="idea"), "items/0/type: 'idea' is not one of"),
    (item(parent="EPIC-0099"), "items/0/parent: 'EPIC-0099' is not one of"),
    (item(parent="REQ-0001"), "items/0/parent: 'REQ-0001' is not one of"),
    (item(type="requirement", parent="EPIC-0001"), "items/0/parent: 'EPIC-0001'"),  # it takes no parent
    (item(fields={"question": "?"}), "items/0/fields: Additional properties are not allowed ('question'"),
    (item(fields={"assignee": "me"}), "items/0/fields: Additional properties are not allowed ('assignee'"),
    (item(fields={"opened": "soon"}), "items/0/fields/opened: 'soon' is not a 'date'"),
    (item(fields={"opened": "2026-02-30"}), "items/0/fields/opened: '2026-02-30' is not a 'date'"),
    (item(title=" "), "items/0/title: ' ' does not match"),
], ids=["plain", "full", "own-field", "type", "intake", "no-such-parent", "wrong-parent", "no-parent", "other-field",
        "assignee", "date", "impossible-date", "title"])
def test_the_schema_names_what_is_wrong_so_the_agent_can_fix_it(project, given, says):
    pytest.importorskip("jsonschema")
    from agent_gateway.assistant import validation_errors
    loaded = Project(project)
    tool = refine.proposal_tool(loaded.schema, loaded.rows())
    problems = validation_errors(tool.schema, {"items": [given]})
    assert not problems if says is None else len(problems) == 1 and problems[0].startswith(says), problems


def test_a_closed_item_is_not_offered_as_a_parent_but_a_person_may_pick_it(project):
    szsdlc(project, "new", "epic", "--title", "Finished", "--status", "closed")
    loaded = Project(project)
    kind = next(t for t in loaded.schema["types"] if t["name"] == "work_item")
    ids = [[r["id"] for r in refine.parents_for(loaded.schema, loaded.rows(), kind, open_only=o)] for o in (True, False)]
    assert ids == [["EPIC-0001"], ["EPIC-0001", "EPIC-0002"]]
    assert refine.checked(loaded.schema, loaded.rows(), [item(parent="EPIC-0002")])


# -- a reply -------------------------------------------------------------------------
def test_a_reply_continues_the_session_with_the_persons_edits(project):
    svc, agent = service(project, drafted(item()), drafted(item(title="Smaller")))
    svc.start("proj", "refine", "IDEA-0001")
    out = svc.reply("proj", "s-1", "Make it smaller", draft={"items": [item(title="As I edited it")]})
    assert out["draft"]["items"][0]["title"] == "Smaller" and agent.asked[1]["session"] == "s-1"
    assert agent.asked[1]["message"].startswith("Make it smaller\n") and "As I edited it" in agent.asked[1]["message"]


def test_a_reply_that_only_talks_leaves_the_draft_alone(project):
    svc, _ = service(project, drafted(item()), Turn("s-1", "Because it is one piece of work."))
    svc.start("proj", "refine", "IDEA-0001")
    out = svc.reply("proj", "s-1", "Why one item?")
    assert (out["text"], out["draft"], out["ops"]) == ("Because it is one piece of work.", None, None)


def test_a_session_that_moves_on_is_followed(project):
    svc, agent = service(project, drafted(item()), drafted(item(), session="s-2"), drafted(item(), session="s-2"))
    svc.start("proj", "refine", "IDEA-0001")
    assert svc.reply("proj", "s-1", "Again")["session"] == "s-2"
    svc.reply("proj", "s-2", "And again")
    with pytest.raises(NotFound):
        svc.reply("proj", "s-1", "The old one")


def test_a_reply_needs_a_message_and_a_draft_of_that_project(project):
    svc, _ = service(project, drafted(item()))
    svc.start("proj", "refine", "IDEA-0001")
    with pytest.raises(Invalid):
        svc.reply("proj", "s-1", "  ")
    for pid, session in (("proj", "s-9"), ("other", "s-1")):
        with pytest.raises(NotFound):
            svc.reply(pid, session, "Hello")


def test_one_message_at_a_time_and_a_failed_one_frees_the_session(project, monkeypatch):
    svc, agent = service(project, drafted(item()))
    svc.start("proj", "refine", "IDEA-0001")
    seen = []

    monkeypatch.setattr(assist, "BUSY_WAIT", 0.05)

    def turn(feature, message, session=None, cancel=None):
        with pytest.raises(Conflict) as refused:
            svc.reply("proj", "s-1", "Meanwhile")
        seen.append(refused.value.title)
        raise Unavailable("The agent did not answer", "It stopped.")

    agent.turn = turn
    for _ in range(2):  # the second gets through to the agent, so the first freed it
        with pytest.raises(Unavailable):
            svc.reply("proj", "s-1", "First")
    assert seen == ["Still working"] * 2


def test_a_reply_right_after_a_stopped_one_waits_for_it_to_close(project):
    svc, agent = service(project, drafted(item()), drafted(item(title="Next")))
    svc.start("proj", "refine", "IDEA-0001")
    answer, stopping = agent.turn, threading.Event()

    def stopped(*_args):
        agent.turn = answer
        stopping.set()
        time.sleep(0.3)  # its program is still closing
        raise Unavailable("The agent did not answer", "The turn was cancelled.")

    agent.turn = stopped
    first = threading.Thread(target=lambda: pytest.raises(Unavailable, svc.reply, "proj", "s-1", "First"))
    first.start()
    assert stopping.wait(5)
    assert svc.reply("proj", "s-1", "Second")["draft"]["items"][0]["title"] == "Next"
    first.join(5)


def test_a_new_conversation_goes_on_from_the_draft_there_is(project):
    """The viewer restarted: the agent is given the person's edited items, not only their message."""
    svc, agent = service(project, drafted(item(title="Shorter"), session="s-2"))
    out = svc.start("proj", "refine", "IDEA-0001", note="Make it shorter", draft={"items": [item(title="As I edited it")]})
    asked = agent.asked[0]
    assert asked["session"] is None and out["session"] == "s-2"
    assert asked["message"].startswith("Make it shorter\n") and "As I edited it" in asked["message"]


def test_old_drafts_are_forgotten(project, monkeypatch):
    monkeypatch.setattr(assist, "MAX_SESSIONS", 1)
    svc, _ = service(project, drafted(item()), drafted(item(), session="s-2"))
    svc.start("proj", "refine", "IDEA-0001")
    svc.start("proj", "refine", "IDEA-0001")
    with pytest.raises(NotFound):
        svc.reply("proj", "s-1", "Hello?")


# -- applying -------------------------------------------------------------------------
def test_applying_makes_the_reviewed_items(project):
    svc, _ = service(project)
    seen = Project(project).entity("IDEA-0001")["hash"]
    out = svc.apply("proj", "refine", "IDEA-0001", {"items": [
        item(title="  Edited\ntitle ", parent="EPIC-0001", tags=["ui"], fields={"opened": "2026-01-02"}),
        item(type="requirement", title="Colours follow the scheme", body="")]}, expect=seen)
    work, rule = out["made"]
    assert out["refusal"] is None and out["entity"]["id"] == work and len(out["ran"]) == 6
    made = Project(project).entity(work)
    assert (made["title"], made["parent"], made["tags"]) == ("Edited title", "EPIC-0001", ["ui"])
    assert made["fields"]["opened"] == "2026-01-02" and "It is dark." in made["body"]
    for ref in (work, rule):
        assert "refined_from: IDEA-0001" in szsdlc(project, "show", ref)
    assert Project(project).entity("IDEA-0001")["status"] == "refined"


def test_a_refusal_part_way_keeps_what_ran_and_gives_back_the_rest(project, monkeypatch):
    svc, _ = service(project)
    seen = Project(project).entity("IDEA-0001")["hash"]
    refuse_tag(monkeypatch, "nope")
    first, second, third = (item(title=t, body=f"The text of {t}.") for t in ("One", "Two", "Three"))
    second.update(tags=["nope"], parent="EPIC-0001")
    out = svc.apply("proj", "refine", "IDEA-0001", {"items": [first, second, third]}, expect=seen)
    assert [r["op"] for r in out["ran"]] == ["refine", "body_set"] * 2 and len(out["made"]) == 2
    assert "nope is not allowed" in out["refusal"]["problem"] and out["refusal"]["refusal"]["class"] == "bad_input"
    # Its text was written before the step that was refused.
    assert "The text of Two." in Project(project).entity(out["made"][1])["body"]

    left = out["left"]["draft"]
    assert [(i["title"], i["made"], i["body"]) for i in left["items"]] == [
        ("Two", out["made"][1], "The text of Two."), ("Three", None, "The text of Three.")]

    # Corrected and applied again: the one there is finished, not made twice.
    left["items"][0]["tags"] = ["ui"]
    done = svc.apply("proj", "refine", "IDEA-0001", left, expect=out["left"]["expect"])
    assert done["refusal"] is None and done["left"] is None and done["entity"]["id"] == out["made"][1]
    rows = Project(project).rows()
    assert sorted(r["title"] for r in rows if r["title"] in ("One", "Two", "Three")) == ["One", "Three", "Two"]
    two = next(r for r in rows if r["title"] == "Two")
    assert (two["id"], two["parent"], two["tags"]) == (out["made"][1], "EPIC-0001", ["ui"])


def test_going_on_is_refused_when_what_was_made_changed(project, monkeypatch):
    svc, _ = service(project)
    refuse_tag(monkeypatch, "nope")
    out = svc.apply("proj", "refine", "IDEA-0001", {"items": [item(tags=["nope"])]},
                    expect=Project(project).entity("IDEA-0001")["hash"])
    szsdlc(project, "tag", out["made"][0], "later")
    again = [{**out["left"]["draft"]["items"][0], "tags": ["ui"]}]
    with pytest.raises(Stale):
        svc.apply("proj", "refine", "IDEA-0001", {"items": again}, expect=out["left"]["expect"])
    for wrong, says in (({"made": "WI-0099"}, "no WI-0099 of its type"), ({"made": "EPIC-0001"}, "no EPIC-0001"),
                        ({"expect": None}, "needs its hash")):
        with pytest.raises(Invalid, match=says):
            svc.apply("proj", "refine", "IDEA-0001", {"items": [{**again[0], **wrong}]}, expect=out["left"]["expect"])


def test_nothing_is_made_from_an_idea_that_changed(project):
    svc, _ = service(project)
    seen = Project(project).entity("IDEA-0001")["hash"]
    szsdlc(project, "tag", "IDEA-0001", "later")
    with pytest.raises(Stale):
        svc.apply("proj", "refine", "IDEA-0001", {"items": [item()]}, expect=seen)
    assert len(Project(project).rows()) == 5


@pytest.mark.parametrize("items, says", [
    ([], "1 to 8 items"), ("x", "1 to 8 items"), ([item()] * 9, "1 to 8 items"), (["x"], "not an item"),
    ([item(title=" ")], "no title"), ([item(type="idea")], "no type 'idea'"), ([item(tags="ui")], "a list of them"),
    ([item(fields={"n": 1})], "every value is a text"), ([item(body=3)], "every value is a text"),
    ([item(), item(fields={"nope": "x"})], "Item 2: a work item has no field 'nope'"),
    ([item(fields={"opened": "2026-02-30"})], "Item 1: opened is '2026-02-30', which is not a valid date"),
    ([item(status="done")], "Item 1 has 'status', which is not part of an item"),
    ([item(parent="REQ-0001")], "REQ-0001 cannot be the parent of a work item"),
])
def test_an_invalid_draft_is_refused_before_anything_is_made(project, items, says):
    svc, _ = service(project)
    with pytest.raises(Invalid, match=re.escape(says)):
        svc.apply("proj", "refine", "IDEA-0001", {"items": items}, expect=Project(project).entity("IDEA-0001")["hash"])
    assert len(Project(project).rows()) == 5


# -- when it is offered -----------------------------------------------------------------
def test_without_an_agent_or_read_only_everything_is_refused(project):
    ready, _ = service(project)
    assert ready.available
    unset = AssistService(ready.viewer)
    locked, _ = service(project, read_only=True)
    for svc, title in ((unset, "Agentic actions are not configured"), (locked, "Editing is disabled")):
        assert not svc.available
        for run in (lambda: svc.start("proj", "refine", "IDEA-0001"), lambda: svc.reply("proj", "s", "x"),
                    lambda: svc.apply("proj", "refine", "IDEA-0001", {"items": [item()]}, expect="h")):
            with pytest.raises(Forbidden) as refused:
                run()
            assert refused.value.title == title


def test_the_service_names_no_entity_type_and_no_agent(project):
    """Rule 1, and no agent or model named: only the composition root knows which one runs."""
    source = "".join(Path(module.__file__).read_text(encoding="utf-8") for module in (assist, refine))
    assert not set(re.findall(r"""['"]([A-Za-z_]+)['"]""", source)) & set(DEFAULT_TYPES)
    assert not re.search(r"claude|anthropic|\bopus\b|\bsonnet\b", source, re.I)


def test_it_works_for_a_project_with_other_types(tmp_path):
    """Everything comes from the descriptor: a project whose types and parent relation are its own."""
    root = tmp_path / "lab"
    (root / ".szsdlc").mkdir(parents=True)
    states = {"initial": "new", "states": {"new": {"to": ["used", "binned"]}, "used": {"terminal": True},
                                           "binned": {"terminal": True, "abandoned": True}}}
    def kind(prefix, **more):
        return {"prefix": prefix, "title": more.pop("title"), "dir": prefix.lower(), "layout": "file",
                "workflow": states, **more}
    config = {"entity_types": {"_replace": True, "hunch": kind("H", title="Hunch", intake=True),
                               "study": kind("ST", title="Study", can_parent=True),
                               "trial": kind("TR", title="Trial", fields={"dose": {"type": "integer"}})},
              "relations": {"_replace": True,
                            "within": {"inverse": "holds", "source_types": ["trial"], "cardinality": "one"},
                            "from_hunch": {"inverse": "led_to", "source_types": ["trial", "study"],
                                           "target_types": ["hunch"], "cardinality": "one"}},
              "parent_relation": "within", "roadmaps": {"_replace": True}, "views": {"_replace": True},
              "records": {"_replace": True}, "standards": {"_replace": True}}
    (root / ".szsdlc" / "config.yml").write_text(json.dumps(config), encoding="utf-8")  # YAML reads JSON
    szsdlc(root, "new", "study", "--title", "Sleep")
    szsdlc(root, "capture", "caffeine matters")
    draft = {"type": "trial", "title": "No coffee", "body": "Try it.", "parent": "ST-0001", "fields": {"dose": "3"}}
    svc, _ = service(root, drafted(draft))
    out = svc.start("lab", "refine", "H-0001")
    done = svc.apply("lab", "refine", "H-0001", out["draft"], expect=out["expect"])
    assert done["refusal"] is None
    made = Project(root).entity(done["made"][0])
    assert (made["type"], made["parent"], made["fields"]["dose"]) == ("TR", "ST-0001", 3)


@pytest.mark.parametrize("spec, good, bad", [
    ({"type": "date"}, ["2024-02-29"], ["2026-02-29", "soon"]), ({"type": "integer"}, ["3", "-1"], ["3.5", "three"]),
    ({"type": "number"}, ["3.5"], ["1,5"]), ({"type": "boolean"}, ["true", "False"], ["yes"]),
    ({"type": "string", "enum": ["low", 2]}, ["low", "2"], ["high"]), ({"type": "string"}, ["anything"], []),
], ids=["date", "integer", "number", "boolean", "choice", "text"])
def test_a_value_is_read_as_szsdlc_set_reads_it(spec, good, bad):
    spec = {"enum": None, **spec}
    assert all(refine._fits(spec, v) for v in good) and not any(refine._fits(spec, v) for v in bad)


def test_the_services_export_what_a_composition_root_needs():
    assert {"Assistant", "AssistService", "ProposalTool", "Turn", "Unavailable"} <= set(services.__all__)


# -- another assistant while it runs ---------------------------------------------------
def test_actions_can_be_turned_on_moved_and_off_in_a_running_viewer(project):
    svc, first = service(project, drafted(item()))
    second = Scripted(drafted(item(title="From the second"), session="s-2"))
    second.where = lambda feature: "another computer"
    svc.start("proj", "refine", "IDEA-0001")
    svc.use(second)
    assert svc.places() == {"refine": "another computer"}
    with pytest.raises(NotFound):  # its session is on the first computer; the page then starts a new one
        svc.reply("proj", "s-1", "Smaller")
    out = svc.start("proj", "refine", "IDEA-0001", note="Smaller", draft={"items": [item(title="As I edited it")]})
    assert out["session"] == "s-2" and "As I edited it" in second.asked[0]["message"] and len(first.asked) == 1
    svc.use(None)
    assert not svc.available and svc.places() == {}
    with pytest.raises(Forbidden):
        svc.start("proj", "refine", "IDEA-0001")


def test_nothing_is_sent_to_a_computer_the_person_was_not_told_of(project):
    svc, agent = service(project, drafted(item()))
    with pytest.raises(Conflict, match="not on an old name. Nothing was sent"):
        svc.start("proj", "refine", "IDEA-0001", on="an old name")
    assert not agent.asked
    assert svc.start("proj", "refine", "IDEA-0001", on="the test's computer")["draft"]


def test_a_turn_under_way_ends_with_the_assistant_it_began_with(project):
    svc, first = service(project)
    second = Scripted()

    def swapped(brief, message, session=None, cancel=None):
        svc.use(second)
        return drafted(item())
    first.turn = swapped
    assert svc.start("proj", "refine", "IDEA-0001")["draft"]["items"] and not second.asked
    with pytest.raises(NotFound):
        svc.reply("proj", "s-1", "Smaller")
