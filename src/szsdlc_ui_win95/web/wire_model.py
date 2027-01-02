"""The wire model: the HTTP request and response types. Operation `Foo` has `FooRequest`
and `FooResponse`.

They describe the API (`/api/openapi.json`) and validate request bodies.
Handlers render responses themselves, so the bytes stay exactly the viewer's.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, RootModel, StrictBool, StrictFloat, StrictInt, StrictStr


class ProjectSummary(BaseModel):
    """One project, as the project list and Open project report it."""
    model_config = ConfigDict(extra="allow")
    id: str
    name: str
    entity_count: int


class MetaResponse(BaseModel):
    viewer: str
    version: str
    szsdlc_version: str
    readonly: bool
    #: Whether agentic actions (✦) can be used: an agent is configured, and editing is on.
    agentic: bool
    #: By agentic action, the name of the computer that answers for it. Empty when none can be used.
    agents: dict[str, str]


class ListProjectsResponse(RootModel[list[ProjectSummary]]):
    """Every project this viewer serves."""


class SkippedProject(BaseModel):
    """A project this launch should serve but could not open."""
    name: str
    location: str
    problem: str
    fix: str | None = None
    #: A migration of it was cut short. Opened with `finish`, it opens.
    unfinished: bool


class ListSkippedProjectsResponse(RootModel[list[SkippedProject]]):
    """Every project that did not open, and why."""


class OpenProjectRequest(BaseModel):
    """A folder on this computer, or where a backend keeps a project."""
    model_config = ConfigDict(extra="ignore")
    location: str | None = None
    #: The 0.1 name for `location`, still accepted.
    store: str | None = None
    #: The project asset root: the code and other assets the project describes.
    asset_root: str | None = None
    #: The 0.1 name for `asset_root`, still accepted for one release.
    code_root: str | None = None
    #: Finish a migration of it that was cut short, which keeps it from opening.
    finish: StrictBool = False


class OpenProjectResponse(ProjectSummary):
    """The project just opened."""


class RefreshRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    #: Replace unsent changes rather than refuse (409).
    replace: StrictBool = False


class RefreshResponse(BaseModel):
    model_config = ConfigDict(extra="allow")
    arrived: bool
    replaced: bool
    note: str | None = None
    project: ProjectSummary


# -- edits ------------------------------------------------------------------
# Every edit names the content hash the page was drawn from (`expect`): szsdlc
# refuses the write if the item changed since.

class SetRequest(BaseModel):
    """Fields and the status, through `szsdlc set`."""
    model_config = ConfigDict(extra="forbid")
    expect: str
    #: field → value, applied in order. A bool or number is sent as szsdlc reads it.
    values: dict[str, StrictStr | StrictBool | StrictInt | StrictFloat]
    #: Override the workflow for a status; needs `reason`.
    force: StrictBool = False
    reason: str | None = None


class TagRequest(BaseModel):
    """Tags to add (`tag`) or remove (`untag`)."""
    model_config = ConfigDict(extra="forbid")
    expect: str
    tags: list[StrictStr]


class CaptureRequest(BaseModel):
    """A thought for `szsdlc capture`: its first line is the summary."""
    model_config = ConfigDict(extra="forbid")
    text: StrictStr
    #: The intake type's name, from the schema descriptor; needed when there are several.
    type: StrictStr | None = None


class RefineRequest(BaseModel):
    """An idea into a new entity, through `szsdlc refine`, then optionally `szsdlc link` to a parent."""
    model_config = ConfigDict(extra="forbid")
    expect: str
    #: The type to refine into, by name, from the schema descriptor.
    into: StrictStr
    #: The new entity's title; szsdlc uses the idea's summary when absent.
    title: StrictStr | None = None
    #: An entity to link the new one to by the project's parent relation.
    parent: StrictStr | None = None


class DropRequest(BaseModel):
    """Abandon an item, through `szsdlc drop`."""
    model_config = ConfigDict(extra="forbid")
    expect: str
    #: Why; szsdlc refuses an empty one.
    reason: StrictStr


class ScheduleRequest(BaseModel):
    """Place an item on a roadmap, through `szsdlc schedule`."""
    model_config = ConfigDict(extra="forbid")
    expect: str
    horizon: StrictStr
    #: Which roadmap; may be left out when the project has one.
    roadmap: StrictStr | None = None
    #: The item to place it after; last in the horizon when neither this nor `top` is given.
    after: StrictStr | None = None
    top: StrictBool = False


class AssignRequest(BaseModel):
    """Give an item to somebody, through `szsdlc assignee set`."""
    model_config = ConfigDict(extra="forbid")
    expect: str
    who: StrictStr
    #: The step to take it for, where that is not plain from its status.
    step: StrictStr | None = None
    #: To start later: the step's `queued`, not its `active`.
    queue: StrictBool = False


class UnassignRequest(BaseModel):
    """Let an item go, through `szsdlc assignee clear`."""
    model_config = ConfigDict(extra="forbid")
    expect: str
    #: Who is letting go.
    who: StrictStr
    #: Given only to take it from somebody else.
    reason: StrictStr | None = None


class ReviewClaimRequest(BaseModel):
    """Start reviewing an item, through `szsdlc review claim`."""
    model_config = ConfigDict(extra="forbid")
    expect: str
    who: StrictStr
    #: The review it is for, where several may follow.
    step: StrictStr | None = None


class ReviewVerdictRequest(BaseModel):
    """Finish a review, through `szsdlc review verdict`."""
    model_config = ConfigDict(extra="forbid")
    expect: str
    who: StrictStr
    #: One of the schema descriptor's `verdicts`.
    verdict: StrictStr
    #: Each pull request with the commit reviewed, as `owner/repo#7@1a2b3c4`.
    at: list[StrictStr]


class ReviewUpdateRequest(BaseModel):
    """New commits to review, through `szsdlc review update`."""
    model_config = ConfigDict(extra="forbid")
    expect: str
    #: As in a verdict.
    at: list[StrictStr]
    #: Pull requests that are no longer part of it.
    without: list[StrictStr] = []


class ReviewLeaveRequest(BaseModel):
    """Give up a review, through `szsdlc review leave`."""
    model_config = ConfigDict(extra="forbid")
    expect: str
    who: StrictStr


class Edit(BaseModel):
    """One change this viewer made since the last send."""
    at: str
    ref: str
    op: str
    summary: str


class ChangesResponse(BaseModel):
    """Whether the project has unsent changes, and the ones this viewer made."""
    unsent: bool
    edits: list[Edit]
    #: Unsent changes this viewer did not make (the CLI, an agent, an earlier run).
    outside: bool


class FindingCounts(BaseModel):
    errors: int
    warnings: int


class EditResponse(BaseModel):
    """The post-state of an edit."""
    #: szsdlc's own result for the operation.
    result: dict
    #: The item as it is now, with its new `hash`.
    entity: dict
    changes: ChangesResponse
    findings: FindingCounts | None = None


class LinkRefusal(BaseModel):
    """szsdlc's refusal of a link, in the parts a problem has: text for a person, data for a program."""
    problem: str
    fix: str | None = None
    refusal: dict


class RefineResponse(EditResponse):
    """The post-state of a refine: `entity` is the new entity."""
    #: The parent link's result, when one was asked for and made.
    link: dict | None = None
    #: szsdlc's refusal of the parent link: the new entity stays.
    link_refusal: LinkRefusal | None = None


# -- agentic work (✦) --------------------------------------------------------
# An agent drafts items from an idea; a person reviews them; applying makes them.

# A draft is an object whose shape is the feature's own, and its contract checks it (services/assist.py).


class AssistStartRequest(BaseModel):
    """Have something drafted about an item. Nothing is written."""
    model_config = ConfigDict(extra="forbid")
    #: The person's own words on what they want of it.
    note: StrictStr | None = None
    #: A draft to go on from, when the conversation it came from is gone.
    draft: dict[str, Any] | None = None


class AssistReplyRequest(BaseModel):
    """Ask for a change to a draft, or about it."""
    model_config = ConfigDict(extra="forbid")
    message: StrictStr
    #: The draft as the person has edited it, so a reply keeps their edits.
    draft: dict[str, Any] | None = None


class Operation(BaseModel):
    """One szsdlc operation. In `params`, `$n` is the item the nth operation of the list makes."""
    op: str
    params: dict


class AssistTurnResponse(BaseModel):
    """What the agent answered: words, and a draft unless it only talked."""
    #: To reply in.
    session: str
    text: str
    #: The item it is about, and its hash when this was drafted: pass both on to apply.
    ref: str
    expect: str
    #: The whole draft; null when this turn proposed nothing, and the last draft stands.
    draft: dict[str, Any] | None
    #: What applying the draft as it is would run, to show.
    ops: list[Operation] | None


class AssistApplyRequest(BaseModel):
    """Do what a reviewed draft says."""
    model_config = ConfigDict(extra="forbid")
    #: The item's hash when it was drafted.
    expect: StrictStr
    draft: dict[str, Any]


class AppliedOperation(BaseModel):
    op: str
    #: szsdlc's own result for the operation.
    result: dict


class ApplyRefusal(BaseModel):
    """The refusal that stopped a list part way; what ran before it stays."""
    problem: str
    fix: str | None = None
    #: szsdlc's refusal as data.
    refusal: dict


class AssistLeft(BaseModel):
    """What a refused Apply did not finish. Send it back to go on."""
    expect: str
    draft: dict[str, Any]


class AssistApplyResponse(BaseModel):
    """What was made. A list refused before anything ran is a problem instead."""
    #: The first item it made or finished, as it is now.
    entity: dict
    #: The ids of the new items, in order.
    made: list[str]
    ran: list[AppliedOperation]
    refusal: ApplyRefusal | None
    #: Null when everything ran.
    left: AssistLeft | None
    changes: ChangesResponse
    findings: FindingCounts | None = None


class QuitResponse(BaseModel):
    quitting: bool


class SendResponse(BaseModel):
    #: The views redrawn before sending.
    changed: list[str]
    #: Others' changes arrived: reload.
    arrived: bool
    #: Local changes were sent.
    sent: bool
    changes: ChangesResponse


class MigrateRequest(BaseModel):
    """Plan a migration of the whole project, or with `apply` carry it out."""
    model_config = ConfigDict(extra="forbid")
    #: The format to end in, one of the project's `formats`. Null for the newest.
    to: StrictInt | None = None
    #: Question id to answer, for every question so far.
    answers: dict[str, StrictStr] = {}
    #: Who gave the answers; needed to apply any.
    who: StrictStr | None = None
    apply: StrictBool = False
    #: Only finish a migration that was cut short; nothing else is looked at.
    finish: StrictBool = False


class MigrateResponse(BaseModel):
    #: szsdlc's own result: the steps, the open questions, and whether it was applied.
    #: Null when there was no migration to finish.
    result: dict | None
    changes: ChangesResponse


class Finding(BaseModel):
    level: str
    kind: str
    ref: str
    message: str
    fix: str | None = None


class FindingsResponse(FindingCounts):
    total: int
    rows: list[Finding]
