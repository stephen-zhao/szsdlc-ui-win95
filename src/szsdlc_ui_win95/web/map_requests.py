"""Mapping in: HTTP requests to what the service takes.

The write guard (same origin, the launch token, a small JSON body), validation
against the wire model, query parameters, and wire-model requests turned into
service arguments. The mirror of `map_responses`; a refusal here is raised as
`Refused` with its problem.
"""

from __future__ import annotations

import json
import secrets
from http import HTTPStatus
from typing import Any, Callable
from urllib.parse import urlparse

from fastapi import Request
from pydantic import BaseModel, ValidationError

from .map_responses import Refused, problem
from .wire_model import (AssignRequest, AssistApplyRequest, AssistReplyRequest, AssistStartRequest, CaptureRequest,
                         DropRequest, MigrateRequest, OpenProjectRequest, RefineRequest, RefreshRequest, ReviewClaimRequest,
                         ReviewLeaveRequest, ReviewUpdateRequest, ReviewVerdictRequest, ScheduleRequest, SetRequest,
                         TagRequest, UnassignRequest)

#: KiB. A whole draft holds the text of several items, so its routes take more than one edit does.
MAX_BODY = 64
MAX_DRAFT = 1024


def write_guard(allowed_hosts: frozenset[str], token: str, limit: int = MAX_BODY) -> Callable[[Request], Any]:
    """The dependency every write takes: same origin, this launch's token, a JSON body of up to `limit` KiB, in order."""
    async def write_body(request: Request) -> dict:
        origin = request.headers.get("origin")
        if origin and urlparse(origin).hostname not in allowed_hosts:
            raise Refused(problem(HTTPStatus.FORBIDDEN, "Cross-origin request",
                                  "Requests must come from the viewer's own page."))
        if not secrets.compare_digest(request.headers.get("x-viewer-token", ""), token):
            raise Refused(problem(HTTPStatus.FORBIDDEN, "Missing launch token",
                                  "Reload the viewer page to pick up this launch's token."))
        too_large = problem(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "Body too large", f"Bodies are limited to {limit} KiB.")
        if int(request.headers.get("content-length") or 0) > limit * 1024:
            raise Refused(too_large)
        raw = await request.body()
        if len(raw) > limit * 1024:
            raise Refused(too_large)
        try:
            body = json.loads(raw or b"{}")
        except ValueError:
            raise Refused(problem(HTTPStatus.BAD_REQUEST, "Not JSON", "Send a JSON object.")) from None
        return body if isinstance(body, dict) else {}
    return write_body


def validated(model: type[BaseModel], body: dict) -> Any:
    """`body` as `model`, or the viewer's 400 (never FastAPI's 422)."""
    try:
        return model.model_validate(body)
    except ValidationError as err:
        raise Refused(problem(HTTPStatus.BAD_REQUEST, "Not a valid request", str(err).splitlines()[0])) from None


def body_schema(model: type[BaseModel]) -> dict:
    """Describe a request body the write guard reads raw, so it still appears in /api/openapi.json."""
    return {"requestBody": {"required": False, "content": {"application/json": {"schema": model.model_json_schema()}}}}


def query(request: Request, key: str, default: str = "") -> str:
    """A query parameter's first value, as the viewer has always read them."""
    values = request.query_params.getlist(key)
    return values[0] if values else default


def open_project_args(body: dict) -> dict:
    """An Open project body as the service's keyword arguments.

    `store` and `code_root` are the 0.1 names for `location` and `asset_root`.
    """
    asked = validated(OpenProjectRequest, body)
    return {"location": asked.location or asked.store or "", "asset_root": asked.asset_root or asked.code_root,
            "finish": asked.finish}


def refresh_args(body: dict) -> bool:
    """A Refresh body as `replace`."""
    return validated(RefreshRequest, body).replace


def _as_szsdlc_value(value: Any) -> str:
    """A JSON value as `szsdlc set` reads it: `true`/`false` for a bool."""
    return ("true" if value else "false") if isinstance(value, bool) else str(value)


def set_args(body: dict) -> dict:
    """A Set body as the service's keyword arguments."""
    asked = validated(SetRequest, body)
    return {"values": {k: _as_szsdlc_value(v) for k, v in asked.values.items()}, "expect": asked.expect,
            "force": asked.force, "reason": asked.reason}


def tag_args(body: dict) -> dict:
    """A Tag or Untag body as the service's keyword arguments."""
    asked = validated(TagRequest, body)
    return {"tags": list(asked.tags), "expect": asked.expect}


def capture_args(body: dict) -> dict:
    """A Capture body as the service's keyword arguments."""
    asked = validated(CaptureRequest, body)
    return {"text": asked.text, "type_name": asked.type}


def refine_args(body: dict) -> dict:
    """A Refine body as the service's keyword arguments."""
    asked = validated(RefineRequest, body)
    return {"into": asked.into, "expect": asked.expect, "title": asked.title, "parent": asked.parent}


def drop_args(body: dict) -> dict:
    """A Drop body as the service's keyword arguments."""
    asked = validated(DropRequest, body)
    return {"reason": asked.reason, "expect": asked.expect}


def schedule_args(body: dict) -> dict:
    """A Schedule body as the service's keyword arguments."""
    asked = validated(ScheduleRequest, body)
    return {"horizon": asked.horizon, "expect": asked.expect, "roadmap": asked.roadmap, "after": asked.after,
            "top": asked.top}


def assign_args(body: dict) -> dict:
    """An Assign body as the service's keyword arguments."""
    return validated(AssignRequest, body).model_dump()


def unassign_args(body: dict) -> dict:
    """An Unassign body as the service's keyword arguments."""
    return validated(UnassignRequest, body).model_dump()


def review_claim_args(body: dict) -> dict:
    """A review's Claim body as the service's keyword arguments."""
    return validated(ReviewClaimRequest, body).model_dump()


def review_verdict_args(body: dict) -> dict:
    """A review's Verdict body as the service's keyword arguments."""
    return validated(ReviewVerdictRequest, body).model_dump()


def review_update_args(body: dict) -> dict:
    """A review's Update body as the service's keyword arguments."""
    return validated(ReviewUpdateRequest, body).model_dump()


def review_leave_args(body: dict) -> dict:
    """A review's Leave body as the service's keyword arguments."""
    return validated(ReviewLeaveRequest, body).model_dump()


def migrate_args(body: dict) -> dict:
    """A Migrate body as the service's keyword arguments."""
    return validated(MigrateRequest, body).model_dump()


def assist_start_args(body: dict) -> dict:
    """The body that starts a draft as the service's keyword arguments."""
    asked = validated(AssistStartRequest, body)
    return {"note": asked.note, "draft": asked.draft}


def assist_reply_args(body: dict) -> dict:
    """A reply to a draft as the service's keyword arguments."""
    asked = validated(AssistReplyRequest, body)
    return {"message": asked.message, "draft": asked.draft}


def assist_apply_args(body: dict) -> dict:
    """An Apply body as the service's keyword arguments."""
    asked = validated(AssistApplyRequest, body)
    return {"draft": asked.draft, "expect": asked.expect}
