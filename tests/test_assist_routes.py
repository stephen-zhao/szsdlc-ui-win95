"""The routes of agentic work (✦): draft, reply and apply over HTTP, and their guards (WI-0088)."""

from __future__ import annotations

import http.client
import threading
from contextlib import contextmanager

import pytest

from conftest import refuse_tag, szsdlc
from szsdlc_ui_win95.project import Project
from szsdlc_ui_win95.registry import Registry
from szsdlc_ui_win95.server import make_server
from szsdlc_ui_win95.services import AssistService, Turn, Unavailable
from szsdlc_ui_win95.web.map_requests import MAX_DRAFT
from szsdlc_ui_win95.web.wire_model import AssistApplyResponse, AssistTurnResponse
from test_assist import Scripted, drafted, item
from test_server import call, token

REFINE = "/api/p/proj/entities/IDEA-0001/assist/refine"
REPLY = "/api/p/proj/assist/s-1/reply"
APPLY = REFINE + "/apply"


@contextmanager
def serving(project, *turns, **kwargs):
    """A running viewer whose agent answers with `turns`: (post, agent, server)."""
    registry = Registry()
    registry.add(project)
    agent = kwargs.pop("assistant") if "assistant" in kwargs else Scripted(*turns)
    server = make_server(registry, "127.0.0.1", 0, assistant=agent, **kwargs)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def post(path, body, headers=None):
        return call(server, "POST", path, body, {"X-Viewer-Token": token(server), **(headers or {})})

    try:
        yield post, agent, server
    finally:
        server.shutdown()
        server.server_close()


def bodies(expect="h") -> dict[str, dict]:
    return {REFINE: {}, REPLY: {"message": "Smaller"}, APPLY: {"expect": expect, "draft": {"items": [item()]}}}


def test_draft_reply_and_apply(project):
    with serving(project, drafted(item()), drafted(item(title="Smaller", tags=["ui"]))) as (post, agent, _):
        status, resp, draft = post(REFINE, {"note": "Keep it small"})
        assert status == 200 and resp.getheader("Content-Type").startswith("application/json")
        assert agent.asked[0]["message"] == "Keep it small"
        assert draft["draft"]["items"][0]["title"] == "Add a dark scheme" and draft["ops"][0]["op"] == "refine"

        edited = {**draft["draft"]["items"][0], "title": "As I edited it"}
        status, _, again = post(REPLY, {"message": "Smaller", "draft": {"items": [edited]}})
        assert status == 200 and "As I edited it" in agent.asked[1]["message"]
        assert len(Project(project).rows()) == 5  # nothing is written until it is applied

        # The answer's draft and expect go back as they came.
        status, _, out = post(APPLY, {k: again[k] for k in ("expect", "draft")})
        assert status == 200 and out["refusal"] is None
        assert out["entity"]["id"] == out["made"][0] and out["entity"]["title"] == "Smaller"
        for model, answer in ((AssistTurnResponse, draft), (AssistTurnResponse, again), (AssistApplyResponse, out)):
            assert set(answer) == set(model.model_validate(answer).model_dump()), model  # described as it is


def test_a_name_that_is_out_of_date_is_a_409_and_sends_nothing(project):
    with serving(project, drafted(item())) as (post, agent, _):
        status, _, problem = post(REFINE, {"on": "an old name"})
        assert status == 409 and "not on an old name" in problem["detail"] and not agent.asked
        assert post(REFINE, {"on": "the test's computer"})[0] == 200


def test_an_answer_put_together_while_they_are_turned_on_has_the_page_ask_again(project, monkeypatch):
    with serving(project, assistant=None) as (_, _, server):
        server.assist.pending = True
        places = AssistService.places

        def turned_on_meanwhile(self):
            before = places(self)
            self.use(Scripted())
            self.pending = False
            return before
        monkeypatch.setattr(AssistService, "places", turned_on_meanwhile)
        first = call(server, "GET", "/api/meta")[2]
        assert (first["agentic"], first["agents_pending"]) == (False, True)
        assert call(server, "GET", "/api/meta")[2]["agentic"]


def test_a_reply_that_only_talks_has_no_draft(project):
    with serving(project, drafted(item()), Turn("s-1", "One piece of work.")) as (post, _, _server):
        post(REFINE, {})
        status, _, out = post(REPLY, {"message": "Why one?"})
        assert status == 200 and (out["text"], out["draft"], out["ops"]) == ("One piece of work.", None, None)
        AssistTurnResponse.model_validate(out)


@pytest.mark.parametrize("path", [REFINE, REPLY, APPLY], ids=["refine", "reply", "apply"])
def test_every_route_keeps_the_guards(project, path):
    body = bodies()[path]
    with serving(project) as (post, agent, server):
        assert call(server, "POST", path, body)[0] == 403  # no launch token
        assert post(path, body, {"Origin": "http://evil.example"})[0] == 403
        assert post(path, b"x" * (MAX_DRAFT * 1024 + 1))[0] == 413
        assert post(path, b"not json")[0] == 400
        assert post(path, {**body, "model": "x"})[0] == 400  # nothing it does not know
        assert post(path.replace("/proj/", "/nope/"), body)[0] == 404
        assert agent.asked == []


@pytest.mark.parametrize("options, title", [
    ({"read_only": True}, "Editing is disabled"), ({"assistant": None}, "Agentic actions are not configured"),
    ({"read_only": True, "assistant": None}, "Editing is disabled"),
], ids=["read-only", "no-agent", "both"])
def test_read_only_and_no_agent_are_refused_before_anything_is_read(project, options, title):
    with serving(project, **options) as (post, agent, _):
        for path in bodies():
            status, resp, out = post(path.replace("/proj/", "/nope/"), {"bad": 1})
            assert (status, out["title"]) == (403, title), path
            assert resp.getheader("Content-Type") == "application/problem+json"
        assert agent is None or agent.asked == []


@pytest.mark.parametrize("path, body", [
    (REFINE, {"note": 3}), (REFINE, {"on": 3}), (REPLY, {}), (REPLY, {"message": "x", "draft": [item()]}),
    (REPLY, {"message": " "}), (APPLY, {"draft": {"items": [item()]}}), (APPLY, {"expect": "h"}),
    (APPLY, {"expect": "h", "draft": {}}), (APPLY, {"expect": "h", "draft": {"items": [{"title": "no type"}]}}),
    (APPLY, {"expect": "h", "draft": {"items": [item(status="done")]}}), (APPLY, {"expect": "h", "draft": {"items": []}}),
    (APPLY, {"expect": "h", "draft": {"items": [item()], "ops": [{"op": "drop", "params": {"ref": "WI-0001"}}]}}),
], ids=["note", "on", "no-message", "bad-draft", "blank", "no-expect", "no-draft", "no-items", "no-type", "status", "empty",
        "operations"])
def test_a_bad_body_is_400(project, path, body):
    with serving(project, drafted(item())) as (post, _, _server):
        post(REFINE, {})
        assert post(path, body)[0] == 400
    assert len(Project(project).rows()) == 5


def test_refusals_are_problems(project):
    with serving(project) as (post, _, _server):
        assert post(REFINE.replace("IDEA-0001", "IDEA-0009"), {})[0] == 404
        assert post(REFINE.replace("IDEA-0001", "WI-0001"), {})[0] == 400  # not captured
        assert post(REPLY, {"message": "Hello?"})[0] == 404  # no such draft
        status, _, out = post(APPLY, bodies("stale")[APPLY])
        assert status == 409 and out["refusal"]["class"] == "stale_precondition"
    assert len(Project(project).rows()) == 5


def test_a_list_refused_part_way_is_not_an_error(project, monkeypatch):
    """What ran stays, so the answer is a 200 that names it, and the refusal beside it."""
    seen = Project(project).entity("IDEA-0001")["hash"]
    refuse_tag(monkeypatch, "nope")
    with serving(project) as (post, _, _server):
        status, _, out = post(APPLY, {"expect": seen, "draft": {"items": [item(tags=["nope"])]}})
        assert status == 200 and [r["op"] for r in out["ran"]] == ["refine", "body_set"] and len(out["made"]) == 1
        assert out["refusal"]["refusal"]["class"] == "bad_input"
        AssistApplyResponse.model_validate(out)
        # What is left goes back as it came, once corrected.
        left = out["left"]
        left["draft"]["items"][0]["tags"] = []
        left["draft"]["items"][0]["parent"] = "EPIC-0001"
        status, _, done = post(APPLY, left)
        assert status == 200 and done["left"] is None and done["made"] == []
        assert done["entity"]["id"] == out["made"][0] and done["entity"]["parent"] == "EPIC-0001"


def test_a_long_draft_fits(project):
    """Several items' text is more than one edit's, so these routes take more (and an edit still does not)."""
    long = item(body="A long line.\n" * 8000)
    with serving(project, drafted(item()), drafted(long)) as (post, _, _server):
        draft = post(REFINE, {"draft": {"items": [long]}})[2]
        again = post(REPLY, {"message": "Go on", "draft": {"items": [long]}})[2]
        assert post(APPLY, {"expect": draft["expect"], "draft": again["draft"]})[0] == 200
        assert post("/api/p/proj/capture", {"text": long["body"]})[0] == 413


def test_the_agent_is_stopped_when_the_page_stops_waiting(project):
    started, stopped = threading.Event(), threading.Event()

    class Slow:
        def turn(self, feature, message, session=None, cancel=None):
            started.set()
            if cancel.wait(10):
                stopped.set()
            raise Unavailable("The agent did not answer", "The turn was cancelled.")

    with serving(project, assistant=Slow()) as (_post, _, server):
        page = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=10)
        page.request("POST", REFINE, body=b"{}", headers={"X-Viewer-Token": token(server)})
        assert started.wait(5) and not stopped.wait(0.5)  # it works for as long as the page waits
        page.close()
        assert stopped.wait(5)


def test_an_agent_that_does_not_answer_is_a_502_with_its_reason(project):
    class Away:
        def turn(self, *args, **kwargs):
            raise Unavailable("The agent did not answer", "It is not signed in.", fix="Sign in.")

    with serving(project, assistant=Away()) as (post, _, _server):
        status, _, out = post(REFINE, {})
    assert (status, out["title"], out["detail"], out["fix"]) == (
        502, "The agent did not answer", "It is not signed in.", "Sign in.")


def test_the_viewer_answers_others_while_an_agent_works(project):
    """A turn takes a minute; reading and editing do not wait for it."""
    started, finish = threading.Event(), threading.Event()

    class Slow:
        def turn(self, *args, **kwargs):
            started.set()
            assert finish.wait(20)
            return drafted(item())

    answered = []
    with serving(project, assistant=Slow()) as (post, _, server):
        drafting = threading.Thread(target=lambda: answered.append(post(REFINE, {})[0]))
        drafting.start()
        try:
            assert started.wait(10)
            seen = call(server, "GET", "/api/p/proj/entities/WI-0002")[2]["hash"]
            assert post("/api/p/proj/entities/WI-0002/tag", {"expect": seen, "tags": ["later"]})[0] == 200
            assert answered == []
        finally:
            finish.set()
            drafting.join(10)
    assert answered == [200]


def test_an_idea_changed_since_its_draft_is_not_applied(project):
    with serving(project, drafted(item())) as (post, _, _server):
        draft = post(REFINE, {})[2]
        szsdlc(project, "tag", "IDEA-0001", "later")
        assert post(APPLY, {k: draft[k] for k in ("expect", "draft")})[0] == 409


def test_the_api_description_names_the_routes(project):
    with serving(project) as (_post, _, server):
        paths = call(server, "GET", "/api/openapi.json")[2]["paths"]
    for path in ("/api/p/{pid}/entities/{ref}/assist/{feature}", "/api/p/{pid}/assist/{session}/reply",
                 "/api/p/{pid}/entities/{ref}/assist/{feature}/apply"):
        assert "requestBody" in paths[path]["post"], path
