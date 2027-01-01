"""Agentic work (✦): something in the project drafted by an agent, for a person to review and apply.

The agent only proposes. Each action is a `Feature`: what the agent is told,
the one tool it answers through, and how a reviewed draft becomes szsdlc
operations. Everything else, from the turns to applying, is the same for all
of them and is here. `FEATURES` in `services/__init__.py` lists them.

This module defines the assistant it needs (`Assistant`) and imports none: the
composition root supplies one.
"""

from __future__ import annotations

import json
import threading
from collections import OrderedDict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol

from ..project import Project
from .errors import Conflict, Forbidden, Invalid, NotFound, Unavailable
from .viewer import ViewerService

#: How many conversations are remembered, so a reply can find what it is about.
MAX_SESSIONS = 50
#: How long a reply waits for the turn before it, which may have just been stopped and be closing.
BUSY_WAIT = 10.0


@dataclass(frozen=True)
class ProposalTool:
    """The tool an agent proposes through: a name, what it is for, and its input's JSON Schema."""
    name: str
    description: str
    schema: dict[str, Any]


class Feature(Protocol):
    """The contract of one agentic action. Writing one, and listing it, is all a new action needs here.

    `schema` is always the project's descriptor and `rows` its items. A draft
    is what the tool takes, and stays that shape all the way to the page and
    back, where a person may have edited it.
    """

    #: What the routes and the agent config call it.
    name: str
    #: Fixed, for every project: others on the computer the agent runs on can read them.
    instructions: str
    #: What the agent is asked when the person adds nothing.
    opening: str

    def subject(self, project: Project, ref: str) -> dict:
        """The item it is about. Raises a `ServiceError` when it cannot be used on that one."""

    def context(self, schema: dict, rows: list[dict], entity: dict) -> str:
        """What the agent works from. All that is the project's goes here, and nowhere else."""

    def tool(self, schema: dict, rows: list[dict]) -> ProposalTool:
        """The one tool it proposes through, allowing only what this project does."""

    def checked(self, schema: dict, rows: list[dict], draft: Mapping[str, Any]) -> dict:
        """The draft, tidied, from the agent or as a person edited it. Raises `Invalid` naming what is wrong."""

    def operations(self, schema: dict, entity: dict, draft: dict, expect: str) -> list[dict]:
        """A checked draft as szsdlc operations, `{op, params}`, the first one guarded by `expect`."""

    def left(self, project: Project, entity: dict, draft: dict, ran: list[dict]) -> dict:
        """The draft of what is still to do after `ran`, when szsdlc refused the operation after them."""


@dataclass(frozen=True)
class Brief:
    """What the agent is given for one turn of a feature. `context` is empty when it has it already."""
    feature: str
    instructions: str
    tool: ProposalTool
    context: str = ""


@dataclass(frozen=True)
class Turn:
    """One turn of an agent: the session to reply in, what it said, and each valid proposal, in order."""
    session: str
    text: str
    proposals: list[dict[str, Any]] = field(default_factory=list)


class Assistant(Protocol):
    """An agent that can only propose. It checks each proposal against the tool's schema."""

    def where(self, feature: str) -> str:
        """The name, for a person, of the computer that answers for the feature called `feature`."""

    def turn(self, brief: Brief, message: str, session: str | None = None,
             cancel: threading.Event | None = None) -> Turn:
        """Run one turn, continuing `session` when given, until it ends or `cancel` is set.

        Raises `Unavailable` when it cannot, or was cancelled.
        """


@dataclass
class _Conversation:
    pid: str
    feature: Feature
    ref: str
    #: Who drafts in it. Its session is theirs, so another assistant cannot go on with it.
    assistant: Assistant
    #: The context the agent was last given. It is given again once the project says something else.
    context: str = ""
    #: Held while a message is being answered: a session has one writer at a time.
    turn: threading.Lock = field(default_factory=threading.Lock)


class AssistService:
    """Has things drafted by an injected `Assistant`, and applies what a person reviewed."""

    def __init__(self, viewer: ViewerService, assistant: Assistant | None = None, features: Iterable[Feature] = (),
                 turn_on: str = "Restart it with --agent."):
        self.viewer = viewer
        self.assistant = assistant
        #: How a person turns agentic actions on, where they are off.
        self.turn_on = turn_on
        #: Whether a launcher is still turning them on, so a page that loads meanwhile asks again.
        self.pending = False
        self.features = {f.name: f for f in features}
        self._sessions: OrderedDict[str, _Conversation] = OrderedDict()
        self._lock = threading.Lock()

    @property
    def available(self) -> bool:
        return self.assistant is not None and not self.viewer.read_only

    def places(self) -> dict[str, str]:
        """By feature, the name of the computer that answers for it. Empty when none can be used."""
        assistant = None if self.viewer.read_only else self.assistant
        return {name: assistant.where(name) for name in self.features} if assistant else {}

    def use(self, assistant: Assistant | None) -> None:
        """Draft with `assistant` from now on, or not at all when it is None.

        A turn under way ends as it would have. The open conversations are
        forgotten, and a page goes on from its draft in a new one.
        """
        with self._lock:
            self.assistant = assistant
            self._sessions.clear()

    # -- the operations ---------------------------------------------------------
    def start(self, pid: str, feature: str, ref: str, *, note: str | None = None,
              draft: Mapping[str, Any] | None = None, on: str | None = None,
              cancel: threading.Event | None = None) -> dict:
        """A draft about `ref`, in a new conversation, with the person's `note` to steer it.

        `draft` is one they already have, from a conversation that is gone, to go on from.
        `on` is the computer they were told answers. When another one does by now, nothing is
        sent to it. A reply needs no such check: only who began a conversation goes on with it.
        """
        assistant = self.ensure_available()
        contract = self._feature(feature)
        if on is not None and on != (now := assistant.where(feature)):
            raise Conflict("It runs somewhere else now", f"This now runs on {now}, not on {on}. Nothing was sent.",
                           fix="Try again to send it there.")
        message = (note or "").strip() or contract.opening
        return self._turn(_Conversation(pid, contract, ref, assistant), message + _as_edited(draft), cancel=cancel)

    def reply(self, pid: str, session: str, message: str, *, draft: Mapping[str, Any] | None = None,
              cancel: threading.Event | None = None) -> dict:
        """Continue a draft. `draft` is it as the person has edited it, so their edits are kept."""
        assistant = self.ensure_available()
        if not message.strip():
            raise Invalid("Nothing to say", "Write what should change.")
        with self._lock:
            known = self._sessions.get(session)
            if known is None or known.pid != pid or known.assistant is not assistant:
                raise NotFound("No such draft", "This draft is no longer open here.", fix="Start a new draft.")
        if not known.turn.acquire(timeout=BUSY_WAIT):
            raise Conflict("Still working", "The last message is still being answered.", fix="Try again in a moment.")
        try:
            return self._turn(known, message.strip() + _as_edited(draft), session, cancel)
        finally:
            known.turn.release()

    def apply(self, pid: str, feature: str, ref: str, draft: Mapping[str, Any], *, expect: str) -> dict:
        """Do what the reviewed draft about `ref` says, refused if that changed since `expect`.

        When szsdlc refuses a step part way, `left` in the answer is what to
        give back to go on: the draft of what is not done, and the new `expect`.
        """
        self.ensure_available()
        contract, project = self._feature(feature), self.viewer.project(pid)
        about = contract.subject(project, ref)
        tidy = contract.checked(project.schema, project.rows(), draft)
        out = self.viewer.apply(pid, contract.operations(project.schema, about, tidy, expect))
        out["left"] = None
        if out["refusal"]:
            project = self.viewer.project(pid)
            out["left"] = {"expect": project.entity(about["id"])["hash"],
                           "draft": contract.left(project, about, tidy, out["ran"])}
        return out

    # -- one turn ---------------------------------------------------------------
    def ensure_available(self) -> Assistant:
        """The assistant to use. Refused when nothing may be edited, or when no agent was configured."""
        self.viewer.ensure_can_edit()
        assistant = self.assistant
        if assistant is None:
            raise Forbidden("Agentic actions are not configured", "This viewer has no agent to use.",
                            fix=self.turn_on)
        return assistant

    def _feature(self, name: str) -> Feature:
        if name not in self.features:
            raise NotFound("No such agentic action", name)
        return self.features[name]

    def _turn(self, about: _Conversation, message: str, session: str | None = None,
              cancel: threading.Event | None = None) -> dict:
        project = self.viewer.project(about.pid)
        contract, schema = about.feature, project.schema
        entity = contract.subject(project, about.ref)
        rows = project.rows()
        # Drafting from what the project says now: the item's hash goes back with the draft, for Apply to check.
        about_now = contract.context(schema, rows, entity)
        told = session is not None and about.context == about_now
        brief = Brief(contract.name, contract.instructions, contract.tool(schema, rows), "" if told else about_now)
        turn = about.assistant.turn(brief, message, session, cancel)
        about.context = about_now
        if session is None and not turn.proposals and not turn.text.strip():
            raise Unavailable("No draft came back", "The agent ended its turn without an answer.", fix="Try again.")
        with self._lock:
            if session is not None and session != turn.session:
                self._sessions.pop(session, None)
            self._sessions[turn.session] = about
            self._sessions.move_to_end(turn.session)
            while len(self._sessions) > MAX_SESSIONS:
                self._sessions.popitem(last=False)
        # The last proposal stands. None is a turn that only talked: the draft there is stays.
        draft = contract.checked(schema, rows, turn.proposals[-1]) if turn.proposals else None
        ops = contract.operations(schema, entity, draft, entity["hash"]) if draft else None
        return {"session": turn.session, "text": turn.text, "ref": entity["id"], "expect": entity["hash"],
                "draft": draft, "ops": ops}


def _as_edited(draft: Mapping[str, Any] | None) -> str:
    return "\n\nThe draft as it stands now, with my edits:\n" + data(draft) if draft else ""


def data(value: Any) -> str:
    """A value as the agent reads it."""
    return json.dumps(value, ensure_ascii=False, indent=1)
