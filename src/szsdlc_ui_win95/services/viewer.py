"""The viewer's operations: reading projects, opening and refreshing one, and editing one through szsdlc."""

from __future__ import annotations

import mimetypes
import posixpath
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import szsdlc
from szsdlc import errors as sz_errors
from szsdlc import ops as sz_ops

from .. import __version__, locations
from ..edits import finish_migration
from ..errors import UnsentChanges
from ..project import Project, ProjectError
from ..registry import Registry
from .errors import Conflict, Forbidden, Invalid, NotFound, Rejected, ServiceError, Stale

#: Content types never served from a store as themselves: they would be active content.
ACTIVE = ("text/html", "image/svg+xml", "application/xhtml+xml")


@dataclass(frozen=True)
class Raw:
    """A file's bytes and the content type to serve them as."""
    data: bytes
    content_type: str


class ViewerService:
    """Every operation the viewer offers, over the projects one viewer serves.

    Constructed with what it needs (the registry, whether opening projects is
    allowed, and whether editing is), so any interface can drive it and a test
    can build one directly.
    """

    def __init__(self, registry: Registry, *, allow_open: bool = True, read_only: bool = False):
        self.registry = registry
        self.allow_open = allow_open
        self.read_only = read_only

    # -- the viewer ----------------------------------------------------------
    def meta(self) -> dict:
        return {"viewer": "szsdlc-ui-win95", "version": __version__,
                "szsdlc_version": szsdlc.__version__, "readonly": self.read_only}

    def projects(self) -> list[dict]:
        return self.registry.listing()

    def skipped_projects(self) -> list[dict]:
        """The projects this launch should serve but could not open, and why."""
        return [skipped.to_dict() for skipped in self.registry.skipped.values()]

    def ensure_can_open(self) -> None:
        """Refuse when this viewer was started with --no-open; asked first, before anything is read."""
        if not self.allow_open:
            raise Forbidden("Opening projects is disabled",
                            "This viewer was started with --no-open; restart it with the project as an argument.")

    def open_project(self, location: str, asset_root: str | None = None, *, finish: bool = False) -> dict:
        """Open a project: a folder here, or where a backend keeps one, such as a repository URL.

        With `finish`, a migration of it that was cut short is finished first;
        without that, such a project does not open.
        """
        self.ensure_can_open()
        if finish:
            self.ensure_can_edit()
        where = location.strip()
        if not where:
            raise Invalid("No location given", "Name a folder on this computer, or a repository URL.")
        try:
            if finish:
                root = locations.resolve(where).root
                _through_szsdlc(lambda: finish_migration(root), title="Cannot finish migrating")
                asset_root = asset_root or self.registry.skipped_asset_root(where)
            pid = self.registry.add(where, Path(asset_root) if asset_root else None, persist=True)
        except ProjectError as err:
            raise Invalid("Cannot open that project", str(err),
                          fix=err.fix or "Give a folder on this computer that holds a szsdlc project, or where one "
                              "is kept, such as https://host/org/repo.git.", refusal=err.refusal) from None
        return self.registry.summary(pid, self.registry.get(pid))

    def known(self, pid: str) -> Project:
        """The project, or NotFound; nothing is re-read."""
        project = self.registry.get(pid)
        if project is None:
            raise NotFound("No such project", pid)
        return project

    def refresh(self, pid: str, *, replace: bool = False) -> dict:
        """Take the sdlc backend's latest, sending nothing. Opens nothing, so --no-open does not apply."""
        project = self.known(pid)
        try:
            result = project.refresh_from_backend(replace=replace)
        except UnsentChanges as err:
            raise Conflict("Unsent changes would be replaced", str(err),
                           fix="Refresh anyway to replace them, or send them first.") from None
        except ProjectError as err:
            raise Invalid("Cannot refresh", str(err), fix=err.fix) from None
        return {**result, "project": self.registry.summary(pid, project)}

    # -- one project's reads --------------------------------------------------
    def project(self, pid: str) -> Project:
        """The project, re-read first if its files changed."""
        project = self.registry.get(pid)
        if project is None:
            raise NotFound("No such project", f"This viewer has no project `{pid}`.")
        project.refresh()
        return project

    def info(self, pid: str) -> dict:
        return {**self.project(pid).info(), "readonly": self.read_only}

    def schema(self, pid: str) -> dict:
        return self.project(pid).schema

    def entities(self, pid: str) -> list[dict]:
        return self.project(pid).rows()

    def entity(self, pid: str, ref: str) -> dict:
        found = self.project(pid).entity(ref)
        if not found:
            raise NotFound("No such entity", ref)
        return found

    def roadmaps(self, pid: str) -> Any:
        return self.project(pid).roadmaps

    def docs(self, pid: str) -> Any:
        return self.project(pid).store_docs

    def doc(self, pid: str, root: str, path: str, fallback: bool = False) -> dict:
        return self.project(pid).doc(root, path, fallback)

    def raw(self, pid: str, root: str, path: str) -> Raw | None:
        """A file's bytes, contained to its root, never as active content; None when there is none."""
        p = self.project(pid).roots.safe_path(root, posixpath.normpath(path))
        if not p or not p.is_file():
            return None
        ctype = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
        if ctype in ACTIVE or ctype.endswith("javascript"):
            ctype = "text/plain; charset=utf-8"
        return Raw(p.read_bytes(), ctype)

    # -- one project's edits, through szsdlc's operations ----------------------
    def ensure_can_edit(self) -> None:
        """Refuse when this viewer was started with --read-only; asked first, before anything is read."""
        if self.read_only:
            raise Forbidden("Editing is disabled",
                            "This viewer was started with --read-only; restart it without the flag to edit.")

    def set(self, pid: str, ref: str, values: dict[str, str], *, expect: str,
            force: bool = False, reason: str | None = None) -> dict:
        """Set fields and the status through `szsdlc set`, refused if the item changed since `expect`."""
        project = self._editable(pid)
        if not values:
            raise Invalid("Nothing to set", "Name at least one field and its value.")
        result = _through_szsdlc(lambda: project.edits.set(ref, values, expect=expect, force=force, reason=reason))
        return self._after_edit(project, result)

    def tag(self, pid: str, ref: str, tags: list[str], *, expect: str, add: bool = True) -> dict:
        """Add (`szsdlc tag`) or remove (`szsdlc untag`) tags, refused if the item changed since `expect`."""
        project = self._editable(pid)
        cleaned = [t.strip() for t in tags if t and t.strip()]
        if not cleaned:
            raise Invalid("No tag given", "Name at least one tag.")
        write = project.edits.tag if add else project.edits.untag
        result = _through_szsdlc(lambda: write(ref, cleaned, expect=expect))
        return self._after_edit(project, result)

    def capture(self, pid: str, text: str, *, type_name: str | None = None) -> dict:
        """Capture a thought into an intake type through `szsdlc capture`; szsdlc refuses an empty one."""
        project = self._editable(pid)
        result = _through_szsdlc(lambda: project.edits.capture(text, type_name))
        return self._after_edit(project, result)

    def refine(self, pid: str, ref: str, *, into: str, expect: str, title: str | None = None,
               parent: str | None = None) -> dict:
        """Refine an idea through `szsdlc refine`, then link the new entity to `parent`.

        The relation is the project's own parent relation, never the caller's.
        A refused link does not undo the refine: it comes back as
        `link_refusal`, next to the new entity, with the same three parts as
        any refusal: the problem, the fix as text, the refusal as data.
        """
        project = self._editable(pid)
        made = _through_szsdlc(lambda: project.edits.refine(ref, into, title or None, expect=expect))
        linked = refused = None
        if parent:
            relation = project.schema["parent_relation"]
            try:
                linked = project.edits.link(made.id, relation, parent)
            except sz_errors.SzsdlcError as err:
                refused = {"problem": err.problem, "fix": err.fix or None, "refusal": sz_ops.refusal_to_data(err)}
        out = self._after_edit(project, made)
        out["link"] = linked.to_dict() if linked else None
        out["link_refusal"] = refused
        return out

    def drop(self, pid: str, ref: str, *, reason: str, expect: str) -> dict:
        """Abandon an item through `szsdlc drop`, refused if it changed since `expect`; szsdlc refuses an empty reason."""
        project = self._editable(pid)
        result = _through_szsdlc(lambda: project.edits.drop(ref, reason, expect=expect))
        return self._after_edit(project, result)

    def schedule(self, pid: str, ref: str, *, horizon: str, expect: str, roadmap: str | None = None,
                 after: str | None = None, top: bool = False) -> dict:
        """Place an item on a roadmap through `szsdlc schedule`, refused if it changed since `expect`."""
        project = self._editable(pid)
        if roadmap is not None and roadmap not in project.cfg.roadmaps:
            raise Invalid("No such roadmap", f"This project has no roadmap `{roadmap}`.")
        result = _through_szsdlc(lambda: project.edits.schedule(ref, horizon, expect=expect, roadmap=roadmap,
                                                                after=after, top=top))
        return self._after_edit(project, result, result.entity)

    # -- who has it, and who reviews it (WI-0140) --------------------------------
    def assign(self, pid: str, ref: str, **asked) -> dict:
        """Give an item to somebody through `szsdlc assignee set`; in a step with phases that moves it too."""
        return self._shared(pid, "assign", ref, asked)

    def unassign(self, pid: str, ref: str, **asked) -> dict:
        """Let an item go through `szsdlc assignee clear`; szsdlc wants a reason for somebody else's."""
        return self._shared(pid, "unassign", ref, asked)

    def review_claim(self, pid: str, ref: str, **asked) -> dict:
        """Start reviewing an item through `szsdlc review claim`."""
        return self._shared(pid, "review_claim", ref, asked)

    def review_verdict(self, pid: str, ref: str, **asked) -> dict:
        """Give a verdict through `szsdlc review verdict`; szsdlc moves the item once everyone has."""
        return self._shared(pid, "review_verdict", ref, asked)

    def review_update(self, pid: str, ref: str, **asked) -> dict:
        """Tell szsdlc of new commits through `szsdlc review update`."""
        return self._shared(pid, "review_update", ref, asked)

    def review_leave(self, pid: str, ref: str, **asked) -> dict:
        """Give up a review through `szsdlc review leave`."""
        return self._shared(pid, "review_leave", ref, asked)

    def _shared(self, pid: str, write: str, ref: str, asked: dict) -> dict:
        project = self._editable(pid)
        return self._after_edit(project, _through_szsdlc(lambda: getattr(project.edits, write)(ref, **asked)))

    def apply(self, pid: str, ops: list[dict]) -> dict:
        """Run a reviewed list of `{op, params}` in order, up to the first refusal.

        Nothing is undone: when some of it ran, the answer holds what did,
        `made` (the ids of the new items) and the refusal that stopped the
        rest. When none of it ran, the refusal is raised, as for one edit.
        """
        project = self._editable(pid)

        def run():
            applied = project.edits.apply(ops)
            if applied.refusal and not applied.ran:
                raise applied.refusal
            return applied

        applied = _through_szsdlc(run)
        out = self._after_edit(project, applied.ran[0][1])
        del out["result"]
        err = applied.refusal
        out.update(ran=[{"op": op, "result": result.to_dict()} for op, result in applied.ran],
                   made=[result.id for op, result in applied.ran if op in ("refine", "new")],
                   refusal=err and {"problem": err.problem, "fix": err.fix, "refusal": sz_ops.refusal_to_data(err)})
        return out

    def send(self, pid: str) -> dict:
        """Send unsent changes, once, through `szsdlc sync`: one record for all of them."""
        project = self._editable(pid)
        result = _through_szsdlc(project.edits.send, title="Could not send changes")
        return {"changed": list(result.changed), "arrived": result.incoming, "sent": result.outgoing,
                "changes": project.edits.changes()}

    def migrate(self, pid: str, *, to: int | None = None, answers: dict[str, str] | None = None,
                who: str | None = None, apply: bool = False, finish: bool = False) -> dict:
        """Migrate the project through `szsdlc migrate`, or plan that.

        A plan holds the questions to answer first. Asked again with the
        answers, it may bring up more. `finish` only finishes a migration that
        was cut short; its result is null when somebody else already has.
        """
        edits = self._editable(pid).edits
        if finish:
            run = edits.finish_migration
        elif apply:
            def run():
                return edits.migrate(to, answers or {}, who)
        else:
            def run():
                return edits.plan_migration(to, answers or {})
        result = _through_szsdlc(run, title="Cannot migrate")
        return {"result": result.to_dict() if result else None, "changes": edits.changes()}

    def changes(self, pid: str) -> dict:
        """Whether the project has unsent changes, and the ones this viewer made."""
        return self.known(pid).edits.changes()

    def findings(self, pid: str) -> dict:
        """`szsdlc validate`, as data."""
        project = self.project(pid)
        return _through_szsdlc(project.edits.findings, title="Cannot validate")

    def _editable(self, pid: str):
        self.ensure_can_edit()
        return self.known(pid)

    def _after_edit(self, project, result, ref: str | None = None) -> dict:
        """The post-state: the operation's result, the item as it is now, what is unsent, the finding counts."""
        found = project.entity(ref or result.id) or {}
        try:
            counts = project.edits.findings(limit=1)  # the counts cover every finding
            findings = {"errors": counts["errors"], "warnings": counts["warnings"]}
        except sz_errors.SzsdlcError:
            findings = None
        return {"result": result.to_dict(), "entity": found, "changes": project.edits.changes(),
                "findings": findings}


#: How each szsdlc refusal class is refused here, with the title a person sees.
REFUSALS: dict[str, tuple[type[ServiceError], str]] = {
    "stale_precondition": (Stale, "Changed on disk"),
    "refused": (Rejected, "Not allowed"),
    "unknown_reference": (NotFound, "No such entity"),
    "needs_migrating": (Rejected, "This project has to be migrated first"),
}


def _through_szsdlc(run, *, title: str = "Not a valid change"):
    """Run a szsdlc operation, turning its refusal into the service's, with the refusal kept as data."""
    try:
        return run()
    except sz_errors.SzsdlcError as err:
        data = sz_ops.refusal_to_data(err)
        cls, named = REFUSALS.get(data["class"], (Invalid, title))
        raise cls(named if data["class"] in REFUSALS else title, err.problem, fix=err.fix, refusal=data) from None
