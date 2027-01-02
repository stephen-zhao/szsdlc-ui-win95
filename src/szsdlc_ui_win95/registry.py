"""The projects one viewer serves.

A project is one project sdlc root, plus its project asset roots, keyed by a stable, URL-safe
id derived from its name. Selecting a project belongs to the interface: every
operation underneath acts on exactly one project and never learns others exist.
"""

from __future__ import annotations

import re
import sys
import threading
from dataclasses import dataclass
from pathlib import Path

import yaml
from szsdlc import backend as sz_backend

from . import locations
from .project import Project, ProjectError


def slug(text: str) -> str:
    """Lowercase letters, digits and single hyphens, so `<id>--<ENTITY>` stays unambiguous."""
    return re.sub(r"[^a-z0-9]+", "-", str(text).lower()).strip("-") or "project"


@dataclass(frozen=True)
class Skipped:
    """A project that should have opened and did not: shown beside the others, or it would seem to have vanished."""
    name: str
    #: Fit to show: credentials masked.
    location: str
    problem: str
    fix: str | None
    #: A migration of it was cut short: once that is finished, it opens.
    unfinished: bool = False
    #: Its entry in the projects file, kept so that saving does not forget it.
    entry: dict | None = None

    def to_dict(self) -> dict:
        return {"name": self.name, "location": self.location, "problem": self.problem, "fix": self.fix,
                "unfinished": self.unfinished}


class Registry:
    def __init__(self, excludes=(), projects_file: Path | None = None):
        self.excludes = tuple(excludes)
        self.projects_file = projects_file
        self.projects: dict[str, Project] = {}
        #: What did not open, by the key `add` looks a location up with.
        self.skipped: dict[str, Skipped] = {}
        self._lock = threading.Lock()

    def add(self, location, asset_root=None, persist: bool = False) -> str:
        """Open a project from any location and return its id. Opening it again returns the same id.

        A location is a folder on this computer (or any folder inside a
        project), or a place a backend keeps one, such as a git URL. Two
        locations name the same project when their project sdlc roots are equal;
        two projects can share a project sdlc store dir (one clone, two
        subdirectories), so that never decides it.
        """
        key = _key(location)
        if asset_root is not None:
            asset_root = Path(asset_root).expanduser().resolve()
            if not asset_root.is_dir():
                raise ProjectError(f"asset root {asset_root} is not a directory")
        with self._lock:
            for pid, p in self.projects.items():
                if key in (p.location, str(p.start), str(p.sdlc_root)):
                    self.skipped.pop(key, None)
                    return pid
            project = Project(key, asset_root, self.excludes)
            for opened in (key, str(project.sdlc_root)):
                self.skipped.pop(opened, None)
            for pid, p in self.projects.items():
                if p.sdlc_root == project.sdlc_root:
                    return pid
            base = slug(project.info()["name"])
            pid, n = base, 2
            while pid in self.projects:
                pid, n = f"{base}-{n}", n + 1
            self.projects[pid] = project
        if persist:
            self.save()
        return pid

    def skip(self, location, err: ProjectError, *, name: str | None = None, entry: dict | None = None) -> None:
        """Record a project that could not be opened. One in the projects file keeps its entry there."""
        key = _key(location)
        shown = locations.display(key)
        with self._lock:
            known = self.skipped.get(key)
            unfinished = (err.refusal or {}).get("class") == "migration_unfinished"
            self.skipped[key] = Skipped(name or shown, shown, str(err), err.fix, unfinished,
                                        entry or (known.entry if known else None))

    def skipped_asset_root(self, location) -> str | None:
        """The asset root a person named for a project that did not open, so that opening it after all keeps it."""
        skipped = self.skipped.get(_key(location))
        entry = (skipped and skipped.entry) or {}
        return entry.get("asset_root") or entry.get("code_root")

    def get(self, pid: str) -> Project | None:
        return self.projects.get(pid)

    def summary(self, pid: str, project: Project, *, public: bool = False) -> dict:
        info = project.info()
        return {
            "id": pid, "name": info["name"],
            "sdlc_root": project.sdlc_root.name if public else info["sdlc_root"],
            "sdlc_store_dir": project.sdlc_store_dir.name if public else info["sdlc_store_dir"],
            "asset_root": (project.asset_root.name if project.asset_root else None) if public else info["asset_root"],
            "asset_roots": [{"path": path.name if public else str(path), "exists": exists}
                            for path, exists in project.asset_roots],
            "backend": info["backend"], "schema_source": info["schema_source"], "szsdlc_version": info["szsdlc_version"],
            "entity_count": info["entity_count"], "type_count": len(project.schema["types"]),
            "unparseable": len(info["unparseable"]), "load_error": info["load_error"],
            "remote": project.remote, "update_warning": info["update_warning"],
            "last_refreshed": None if public else project.last_refreshed,  # a snapshot is never refreshed
            "location": (info["location"] if project.remote else project.sdlc_root.name) if public else info["location"],
        }

    def listing(self) -> list[dict]:
        return [self.summary(pid, p) for pid, p in self.projects.items()]

    # -- where projects come from -------------------------------------------
    def add_registered(self) -> None:
        """Every project sdlc store szsdlc has recorded, through its public listing (WI-0063).

        A store szsdlc reports as gone is skipped quietly: it waits for
        `szsdlc backend prune`, not for the viewer.
        """
        for store in sz_backend.project_sdlc_stores():
            if not store.exists:
                continue
            try:
                self.add(store.project_sdlc_root)
            except ProjectError as err:
                self.skip(store.project_sdlc_root, err, name=locations.store_name(store.project_sdlc_store_dir))
                print(f"  skipped recorded project sdlc store {store.project_sdlc_root}: {err}", file=sys.stderr)

    def load(self) -> None:
        if not self.projects_file or not self.projects_file.is_file():
            return
        data = yaml.safe_load(self.projects_file.read_text(encoding="utf-8")) or []
        for entry in data if isinstance(data, list) else []:
            entry = entry if isinstance(entry, dict) else {"location": entry}
            where = entry.get("location") or entry.get("store")  # `store` is the 0.1 spelling
            if not where:
                print(f"  skipped an entry in {self.projects_file}: it names no location", file=sys.stderr)
                continue
            try:
                assets = entry.get("asset_root") or entry.get("code_root")  # `code_root` is the 0.1 spelling
                self.add(where, Path(assets) if assets else None)
            except ProjectError as err:
                self.skip(where, err, entry=entry)
                print(f"  skipped a project in {self.projects_file}: {err}", file=sys.stderr)

    def save(self) -> None:
        if not self.projects_file:
            return
        # A remote project is saved by its location, so it reopens on a machine that never cloned it.
        # Only an asset root a person named is saved: recorded ones are read from szsdlc each time.
        rows = [{"location": p.location if p.remote else str(p.start),
                 **({"asset_root": str(p.asset_root_override)} if p.asset_root_override else {})}
                for p in self.projects.values()]
        # One that did not open this time (git missing, a drive not mounted) is still the person's.
        rows += [skipped.entry for skipped in self.skipped.values() if skipped.entry]
        self.projects_file.parent.mkdir(parents=True, exist_ok=True)
        self.projects_file.write_text(yaml.safe_dump(rows, sort_keys=False), encoding="utf-8")


def _key(location) -> str:
    """What tells one location from another: the text of a remote one, the resolved path of a folder."""
    text = str(location).strip()
    return text if locations.is_remote(text) else str(Path(text).expanduser().resolve())
