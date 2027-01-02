"""One project's writes, through szsdlc's own operations and nothing else.

The viewer never writes a file. Every change is an operation of szsdlc's
operation layer (`szsdlc.ops`), called in-process, so every gate, invariant and
refusal is exactly the CLI's. This module only adds what a long-running viewer
needs around them:

- **one writer at a time per project:** mutations, sends and refreshes take the
  project's lock, which loads already take, so a request never reads half a
  write;
- **the precondition:** every entity write passes the content hash the page
  was drawn from as `expect`, so a change made since (by an agent, the CLI or
  a refresh) is refused rather than overwritten;
- **a reload after each write,** forced, so the response and the next read
  agree;
- **the edit log:** what this viewer did since its last send, for the list of
  unsent changes. Whether anything is unsent is the sdlc backend's to say
  (`has_unsent_changes`); the log only names what this viewer did;
- **a list of operations, applied in order** (`apply`), for a change a person
  reviewed as a whole.

Migrating a project (WI-0162) goes through here too: it is szsdlc's `migrate`
operation, asked first for its plan and questions, then to apply.

Framework-free: no HTTP here. A refusal is raised as the `szsdlc.errors` class
szsdlc raised.
"""

from __future__ import annotations

import datetime as _dt
import re
import threading
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from szsdlc import backend as sz_backend
from szsdlc import errors as sz_errors
from szsdlc import migrate as sz_migrate
from szsdlc import ops as sz_ops

if TYPE_CHECKING:  # pragma: no cover
    from .project import Project

#: The record a send makes. A git backend uses it as the commit subject.
SEND_REASON = "szsdlc-ui-win95: send changes"

#: The operations a list may hold, and the params each may carry. Left out on
#: purpose: `set`'s `force` and `new`'s `status`, which step around the workflow.
APPLICABLE: dict[str, frozenset[str]] = {
    "refine": frozenset({"ref", "into", "title", "expect"}),
    "new": frozenset({"type", "title"}),
    "set": frozenset({"ref", "assignments", "expect"}),
    "tag": frozenset({"ref", "tags", "expect"}),
    "link": frozenset({"ref", "relation", "target", "expect"}),
    "body_set": frozenset({"ref", "body", "expect"}),
}
#: The params that name an item. Only these take a placeholder, so a `$1`
#: written in a title or a body stays what its author wrote.
ITEM_PARAMS = ("ref", "target")
#: The params that hold a list of texts; every other one is a text.
LIST_PARAMS = ("assignments", "tags")
#: `$2`: the item the second operation of the list made or changed.
PLACEHOLDER = re.compile(r"\$([0-9]+)")


@dataclass(frozen=True)
class Edit:
    """One change this viewer made: when, to what, and in words."""
    at: str
    ref: str
    op: str
    summary: str

    def to_dict(self) -> dict:
        return {"at": self.at, "ref": self.ref, "op": self.op, "summary": self.summary}


@dataclass(frozen=True)
class Applied:
    """What a list of operations came to: each `(op, result)` that ran, and the refusal that stopped it."""
    ran: tuple[tuple[str, Any], ...]
    refusal: sz_errors.SzsdlcError | None = None


def describe_set(result: Any) -> str:
    """A `set` in words: `status ready → designing`, `due (not set) → 2026-12-01`."""
    parts = []
    for change in result.changes:
        text = f"{change.field} {_plain(change.before)} → {_plain(change.after)}"
        parts.append(text + (" (forced)" if change.forced else ""))
    return "; ".join(parts)


def describe_tags(op: str, tags: list[str]) -> str:
    """A `tag` or `untag` in words: `tag +ui +api`, `untag −ui`."""
    sign = "+" if op == "tag" else "−"
    return " ".join([op, *(sign + t for t in tags)])


def describe_capture(text: str, width: int = 60) -> str:
    """A capture in words: `captured: <its first line>`, clipped."""
    first = next((line.strip() for line in text.splitlines() if line.strip()), "")
    return "captured: " + (first if len(first) <= width else first[: width - 1] + "…")


def describe_body(body: str) -> str:
    """A `body_set` in words: `text replaced (3 lines)`."""
    lines = len(body.strip().splitlines())
    return f"text replaced ({lines} line{'' if lines == 1 else 's'})"


def _plain(value: Any) -> str:
    return "(not set)" if value in (None, "") else str(value)


#: Each logged operation, as the item it is listed under and what it did in words.
LOGGED: dict[str, Callable[[Mapping[str, Any], Any], tuple[str, str]]] = {
    "set": lambda params, result: (result.id, describe_set(result)),
    "tag": lambda params, result: (result.id, describe_tags("tag", list(params["tags"]))),
    "untag": lambda params, result: (result.id, describe_tags("untag", list(params["tags"]))),
    "capture": lambda params, result: (result.id, describe_capture(params["text"])),
    "new": lambda params, result: (result.id, f"created: {params['title']}"),
    "refine": lambda params, result: (result.source, f"refined into {result.id}"),
    # One line, as szsdlc's journal has it.
    "drop": lambda params, result: (result.id, f"dropped: {' '.join(params['reason'].split())}"),
    "schedule": lambda params, result: (result.entity, f"scheduled: {result.horizon} #{result.index + 1}"),
    "link": lambda params, result: (result.id, f"{result.relation} {result.target}"),
    "body_set": lambda params, result: (result.id, describe_body(result.body)),
}


class Edits:
    """The writes for one project, and what they left unsent."""

    def __init__(self, project: Project):
        self.project = project
        self._log: list[Edit] = []
        self._log_lock = threading.Lock()

    # -- writes ---------------------------------------------------------------
    def set(self, ref: str, values: dict[str, str], *, expect: str,
            force: bool = False, reason: str | None = None) -> Any:
        """`szsdlc set`: each `field=value`, in order, through the workflow."""
        return self._mutate("set", {"ref": ref, "assignments": [f"{k}={v}" for k, v in values.items()],
                                    "expect": expect, "force": force, "reason": reason})

    def tag(self, ref: str, tags: list[str], *, expect: str) -> Any:
        return self._mutate("tag", {"ref": ref, "tags": list(tags), "expect": expect})

    def untag(self, ref: str, tags: list[str], *, expect: str) -> Any:
        return self._mutate("untag", {"ref": ref, "tags": list(tags), "expect": expect})

    def capture(self, text: str, type_name: str | None = None) -> Any:
        """`szsdlc capture`: a thought into the intake type (named when there are several).

        No `expect`: nothing exists yet that could have changed since it was read.
        """
        return self._mutate("capture", {"text": text, "type": type_name})

    def new(self, type_name: str, title: str) -> Any:
        """`szsdlc new`: an item of a non-intake type, at its workflow's first status.

        No `expect`, as with `capture`.
        """
        return self._mutate("new", {"type": type_name, "title": title})

    def body_set(self, ref: str, body: str, *, expect: str) -> Any:
        """`szsdlc body set`: the item's whole text, below the frontmatter."""
        return self._mutate("body_set", {"ref": ref, "body": body, "expect": expect})

    def refine(self, ref: str, into: str, title: str | None = None, *, expect: str) -> Any:
        """`szsdlc refine`: an idea into a new entity of type `into`; the idea is marked completed."""
        return self._mutate("refine", {"ref": ref, "into": into, "title": title, "expect": expect})

    def drop(self, ref: str, reason: str, *, expect: str) -> Any:
        """`szsdlc drop`: abandon an item, with a reason, through the same checked move as `set`."""
        return self._mutate("drop", {"ref": ref, "reason": reason, "expect": expect})

    def schedule(self, ref: str, horizon: str, *, expect: str, roadmap: str | None = None,
                 after: str | None = None, top: bool = False) -> Any:
        """`szsdlc schedule`: place an item on a roadmap, last in the horizon unless `after` or `top` says."""
        return self._mutate("schedule", {"ref": ref, "horizon": horizon, "roadmap": roadmap, "after": after,
                                         "top": top, "expect": expect})

    def link(self, ref: str, relation: str, target: str) -> Any:
        """`szsdlc link`: one relation from `ref` to `target`.

        No `expect`: used right after the entity was made, by this same request.
        """
        return self._mutate("link", {"ref": ref, "relation": relation, "target": target})

    def apply(self, ops: Sequence[Mapping[str, Any]]) -> Applied:
        """Run a list of `{op, params}` in order, stopping at the first refusal.

        For a change a person reviewed as a whole. `$n` as an item stands for
        what the list's nth operation made or changed, so a later one can name
        an item that has no id yet.

        The list is checked before anything runs, and a malformed one is
        raised. Once it runs, a refusal comes back in the result: what ran is
        kept, and in the log while it is unsent, as any edit is. No other write
        by this viewer lands in between.
        """
        _check(ops)
        ran: list[tuple[str, Any]] = []
        refusal = None
        with self.project.lock:
            try:
                for entry in ops:
                    params = {k: _filled(v, ran) if k in ITEM_PARAMS else v for k, v in entry["params"].items()}
                    ran.append((entry["op"], self._call(entry["op"], params)))
            except sz_errors.SzsdlcError as err:
                refusal = err
            finally:
                self.project.reload()
        return Applied(tuple(ran), refusal)

    def _mutate(self, op: str, params: dict) -> Any:
        with self.project.lock:
            try:
                return self._call(op, params)
            finally:
                # Reloaded even after a refusal: a refusal writes nothing, but
                # it may have been about a change made behind the page's back.
                self.project.reload()

    # Assignments and reviews (WI-0140). szsdlc sends these at once, and with
    # them everything unsent, so whoever else looks sees them.
    def assign(self, ref: str, who: str, *, expect: str, step: str | None = None, queue: bool = False) -> Any:
        """`szsdlc assignee set`: give an item to `who`, to start now, or later with `queue`."""
        return self._share("assignee_set", {"ref": ref, "who": who, "step": step, "queue": queue, "expect": expect})

    def unassign(self, ref: str, who: str, *, expect: str, reason: str | None = None) -> Any:
        """`szsdlc assignee clear`: `who` lets an item go; a `reason` takes it from somebody else."""
        return self._share("assignee_clear", {"ref": ref, "who": who, "force": reason is not None, "reason": reason,
                                              "expect": expect})

    def review_claim(self, ref: str, who: str, *, expect: str, step: str | None = None) -> Any:
        """`szsdlc review claim`: `who` starts reviewing an item."""
        return self._share("review_claim", {"ref": ref, "who": who, "step": step, "expect": expect})

    def review_verdict(self, ref: str, who: str, verdict: str, at: Sequence[str], *, expect: str) -> Any:
        """`szsdlc review verdict`: `who` finishes a review of the commits in `at`."""
        return self._share("review_verdict", {"ref": ref, "who": who, "verdict": verdict, "at": list(at),
                                              "expect": expect})

    def review_update(self, ref: str, at: Sequence[str], without: Sequence[str] = (), *, expect: str) -> Any:
        """`szsdlc review update`: the pull requests' commits now, and those no longer part of it."""
        return self._share("review_update", {"ref": ref, "at": list(at), "without": list(without), "expect": expect})

    def review_leave(self, ref: str, who: str, *, expect: str) -> Any:
        """`szsdlc review leave`: `who` gives up a review."""
        return self._share("review_leave", {"ref": ref, "who": who, "expect": expect})

    def _share(self, op: str, params: dict) -> Any:
        """One operation that szsdlc sends itself, so nothing of it is left to list as unsent."""
        with self.project.lock:
            try:
                return sz_ops.call(op, params, str(self.project.sdlc_root))
            finally:
                self._forget_sent()
                self.project.reload()

    def _call(self, op: str, params: dict) -> Any:
        """One operation, and its line in the log; the caller holds the lock and reloads."""
        try:
            result = sz_ops.call(op, params, str(self.project.sdlc_root))
            ref, summary = LOGGED[op](params, result)
            self._record(ref, op, summary)
            return result
        finally:
            self._forget_sent()

    def send(self) -> Any:
        """`szsdlc sync`, once: render, then send unsent changes and take in others'.

        One record for everything since the last send (REQ-0014). A refusal
        keeps the changes, and the log, to send next time.
        """
        with self.project.lock:
            try:
                result = sz_ops.call("sync", {}, str(self.project.sdlc_root))
            finally:
                self.project.reload()
        self.clear()
        return result

    # -- migrating the project (WI-0162) -----------------------------------------
    def plan_migration(self, to: int | None, answers: Mapping[str, str]) -> Any:
        """`szsdlc migrate`: what it would do, or the questions to answer first. Writes nothing."""
        with self.project.lock:
            return sz_ops.call("migrate", {"to": to, "answers": dict(answers)}, str(self.project.sdlc_root))

    def migrate(self, to: int | None, answers: Mapping[str, str], who: str | None) -> Any:
        """`szsdlc migrate --apply`. szsdlc sends what is unsent first, and then the result."""
        return self._share("migrate", {"apply": True, "to": to, "answers": dict(answers), "who": who})

    def finish_migration(self) -> Any:
        """Finish one that was cut short; None when there is none."""
        with self.project.lock:
            try:
                return finish_migration(self.project.sdlc_root)
            finally:
                self._forget_sent()
                self.project.reload()

    # -- what is unsent ---------------------------------------------------------
    def _record(self, ref: str, op: str, summary: str) -> None:
        stamp = _dt.datetime.now(_dt.UTC).isoformat(timespec="seconds")
        with self._log_lock:
            self._log.append(Edit(stamp, ref, op, summary))

    def _forget_sent(self) -> None:
        """Forget the log when nothing is left unsent, after every operation.

        szsdlc sends some of them itself, such as a drop, and everything unsent
        with them. It may also send before it refuses. A project kept in place
        has nothing to send, so its log stays.
        """
        if sz_backend.relocates(self.project.backend) and not self.changes()["unsent"]:
            self.clear()

    def clear(self) -> None:
        """Forget the log: everything in it was sent, or replaced by a refresh."""
        with self._log_lock:
            self._log.clear()

    def log(self) -> list[Edit]:
        with self._log_lock:
            return list(self._log)

    def changes(self) -> dict:
        """`{unsent, edits, outside}`: the backend's word on unsent state, and what this viewer did.

        `outside` is set when the backend has unsent changes this viewer's log
        does not hold: made by the CLI, an agent or an earlier viewer run.
        """
        try:
            unsent = bool(self.project.backend.has_unsent_changes())
        except Exception:  # noqa: BLE001 - an unreadable state is shown as nothing unsent, never a failed request
            unsent = False
        edits = self.log() if unsent else []
        return {"unsent": unsent, "edits": [e.to_dict() for e in edits], "outside": unsent and not edits}

    # -- findings ---------------------------------------------------------------
    def findings(self, limit: int = 0) -> dict:
        """`szsdlc validate`, as data: counts, and the findings most severe first (all of them for 0)."""
        with self.project.lock:
            result = sz_ops.call("validate", {"limit": limit}, str(self.project.sdlc_root))
        return {"errors": result.errors, "warnings": result.warnings, "total": result.total,
                "rows": [row.to_dict() for row in result.rows]}


def finish_migration(sdlc_root: Path) -> Any:
    """Finish the migration of the project at `sdlc_root` that was cut short; None when there is none.

    Asked first, because the same operation would otherwise start a new
    migration, which nobody has seen the plan of.
    """
    try:
        sz_migrate.check_finished(sdlc_root)
    except sz_errors.MigrationUnfinished:
        return sz_ops.call("migrate", {"apply": True}, str(sdlc_root))
    return None


def _check(ops: Sequence[Mapping[str, Any]]) -> None:
    """Refuse a list of operations that could not run as written, before any of it does."""
    if not ops:
        raise sz_errors.BadInput("There are no operations to apply.")
    guarded: set[str] = set()
    for number, entry in enumerate(ops, start=1):
        op, params = entry.get("op"), entry.get("params")
        if op not in APPLICABLE:
            raise sz_errors.BadInput(f"Operation {number}: {op!r} cannot be applied from a list.",
                                     fix=f"use one of: {', '.join(APPLICABLE)}")
        where = f"Operation {number} ({op})"
        if not isinstance(params, Mapping):
            raise sz_errors.BadInput(f"{where} has no params.")
        for name, value in params.items():
            if name not in APPLICABLE[op]:
                raise sz_errors.BadInput(f"{where}: {name!r} cannot be given in a list.",
                                         fix=f"use {', '.join(sorted(APPLICABLE[op]))}")
            if name in LIST_PARAMS:
                if not isinstance(value, list) or not all(isinstance(text, str) for text in value):
                    raise sz_errors.BadInput(f"{where}: {name} must be a list of texts.")
            elif not isinstance(value, str):
                raise sz_errors.BadInput(f"{where}: {name} must be a text.")
            found = PLACEHOLDER.fullmatch(value) if name in ITEM_PARAMS else None
            if found and not 1 <= int(found[1]) < number:
                raise sz_errors.BadInput(f"{where}: {value} is not an earlier operation of the list.")
        ref = params.get("ref")
        if ref is not None and not PLACEHOLDER.fullmatch(ref):
            # An item that was there before: a change to it since it was read
            # must be refused. Checked once, as the list's own writes change it.
            if params.get("expect"):
                guarded.add(ref)
            elif ref not in guarded:
                raise sz_errors.BadInput(f"{where}: writing {ref} needs the hash it was read with, as expect.")


def _filled(value: str, ran: Sequence[tuple[str, Any]]) -> str:
    """`$n` as the id the nth operation gave; anything else as it is."""
    found = PLACEHOLDER.fullmatch(value)
    return ran[int(found[1]) - 1][1].id if found else value
