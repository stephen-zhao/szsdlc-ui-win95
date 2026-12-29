"""An agentic action is only its contract (WI-0089): a second one here, driven through the viewer's own routes."""

from __future__ import annotations

from test_assist import Scripted
from test_assist_routes import serving
from test_server import call

from szsdlc_ui_win95.project import Project
from szsdlc_ui_win95.services import FEATURES, Invalid, NotFound, ProposalTool, Turn


class Reword:
    """Rewrites an item's text: another item type, another draft and another operation than Refine's."""

    name = "reword"
    instructions = "Rewrite the text more clearly."
    opening = "Reword it."

    def subject(self, project, ref):
        entity = project.entity(ref)
        if not entity:
            raise NotFound("No such entity", ref)
        return entity

    def context(self, schema, rows, entity):
        return entity["body"]

    def tool(self, schema, rows):
        return ProposalTool("propose_text", "Propose the text.", {
            "type": "object", "required": ["text"], "properties": {"text": {"type": "string"}}})

    def checked(self, schema, rows, draft):
        if not isinstance(draft.get("text"), str) or set(draft) != {"text"}:
            raise Invalid("Not a valid draft", "It has no text.")
        return {"text": draft["text"].strip()}

    def operations(self, schema, entity, draft, expect):
        return [{"op": "body_set", "params": {"ref": entity["id"], "body": draft["text"], "expect": expect}}]

    def left(self, project, entity, draft, ran):
        return draft


ACTION = "/api/p/proj/entities/WI-0001/assist/reword"


def test_a_second_feature_needs_only_its_contract(project):
    agent = Scripted(Turn("s-1", "Clearer.", [{"text": " First. "}]), Turn("s-1", "Shorter.", [{"text": "Second."}]))
    with serving(project, assistant=agent, features=[*FEATURES, Reword()]) as (post, _, server):
        assert set(call(server, "GET", "/api/meta")[2]["agents"]) == {"refine", "reword"}
        status, _, first = post(ACTION, {})
        assert (status, first["draft"], first["ref"]) == (200, {"text": "First."}, "WI-0001")
        assert first["ops"][0]["op"] == "body_set"
        asked = agent.asked[0]
        assert (asked["feature"], asked["message"], asked["tool"].name) == ("reword", "Reword it.", "propose_text")

        _, _, second = post("/api/p/proj/assist/s-1/reply", {"message": "Shorter", "draft": {"text": "First, edited."}})
        assert "First, edited." in agent.asked[1]["message"] and second["draft"] == {"text": "Second."}

        assert post(ACTION + "/apply", {"expect": second["expect"], "draft": {"items": []}})[0] == 400
        status, _, out = post(ACTION + "/apply", {"expect": second["expect"], "draft": second["draft"]})
        assert (status, out["made"], out["left"]) == (200, [], None)
        assert post(ACTION + "/apply", {"expect": second["expect"], "draft": second["draft"]})[0] == 409
    assert Project(project).entity("WI-0001")["body"].strip().endswith("Second.")


def test_an_action_nobody_wrote_is_not_there(project):
    with serving(project) as (post, agent, _):
        assert post(ACTION, {})[0] == 404 and post(ACTION + "/apply", {"expect": "h", "draft": {}})[0] == 404
        assert agent.asked == []
