"""Supporting documents: finding the ones an item mentions, and reading them safely.

Two kinds of root exist, named as szsdlc's glossary names them. The **project sdlc root**
(root id `sdlc`) holds the project's `.szsdlc/` and its records. A **project
asset root** (root id `assets`) holds the code and other assets the project
describes: the same directory for a `workdir` project, and the directory the
viewer was pointed at when the records are kept elsewhere. Every path is
contained to its root, `.git` is never read, and nothing is ever served as
active content.
"""

from __future__ import annotations

import datetime as _dt
import posixpath
import re
from pathlib import Path

import yaml

MD_LINK_RE = re.compile(r"(?<!!)\[([^\]\n]*)\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
CODE_PATH_RE = re.compile(r"`([A-Za-z0-9_.][\w.\-/]*\.(?:md|markdown|txt|ya?ml|json|toml|py|ts|js|sh|cfg|ini))`")
URL_RE = re.compile(r"(?<![(\[<\"'])\bhttps?://[^\s)<>\]\"']+")
MAX_TEXT_BYTES = 2_000_000


def jsonify(value):
    """YAML scalars to JSON ones: dates become ISO strings, tuples lists."""
    if isinstance(value, (_dt.date, _dt.datetime)):
        return value.isoformat()
    if isinstance(value, dict):
        return {str(k): jsonify(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [jsonify(v) for v in value]
    return value


def split_frontmatter(text: str) -> tuple[dict | None, str]:
    """(frontmatter, body). A file without a valid leading block is all body."""
    lines = text.splitlines(keepends=True)
    if not lines or lines[0].strip() != "---":
        return None, text
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            try:
                data = yaml.safe_load("".join(lines[1:i])) or {}
            except yaml.YAMLError:
                return None, text
            if not isinstance(data, dict):
                return None, text
            return data, "".join(lines[i + 1:]).lstrip("\n")
    return None, text


def references(text: str) -> list[str]:
    """Document references in Markdown, in order of first mention.

    Markdown links, URLs, and backticked paths. A backticked path counts only
    when it has a directory or is prose (`.md`, `.txt`): a bare `git.py` in a
    design note names code, not a document to read.
    """
    found = []
    for m in MD_LINK_RE.finditer(text):
        target = m.group(2).split("#")[0]
        if target and not target.startswith(("mailto:", "#")):
            found.append(target)
    found += [m.group(1) for m in CODE_PATH_RE.finditer(text)
              if "/" in m.group(1) or m.group(1).lower().endswith((".md", ".markdown", ".txt"))]
    found += [m.group(0).rstrip(".,;:") for m in URL_RE.finditer(text)]
    return list(dict.fromkeys(found))


#: The root ids before WI-0069, still accepted on input (`?root=`, copied links).
LEGACY_ROOTS = {"store": "sdlc", "code": "assets", "code?": "assets?"}


def normalize_root(root: str) -> str:
    """A root id in today's words: `sdlc` or `assets`, whatever spelling arrived."""
    return LEGACY_ROOTS.get(root, root)


class Roots:
    """The places a document can live, and safe access to them.

    One project sdlc root, and any number of project asset roots, all under the
    one root id `assets` (WI-0073): a document is found in the first asset root
    that holds it, in the order given, and the result names which one did.
    """

    def __init__(self, sdlc_root: Path, asset_roots):
        self.sdlc_root = sdlc_root
        if isinstance(asset_roots, (str, Path)):
            asset_roots = [asset_roots]
        self.asset_roots = [Path(a) for a in (asset_roots or [])]

    @property
    def asset_root(self) -> Path | None:
        """The first asset root, or None."""
        return self.asset_roots[0] if self.asset_roots else None

    def bases(self, root: str) -> list[Path]:
        """The directories a root id names, in lookup order."""
        root = normalize_root(root)
        return [self.sdlc_root] if root == "sdlc" else list(self.asset_roots) if root == "assets" else []

    def base(self, root: str) -> Path | None:
        bases = self.bases(root)
        return bases[0] if bases else None

    @staticmethod
    def _inside(base: Path, rel: str) -> Path | None:
        if not rel or rel.startswith("..") or "\x00" in rel:
            return None
        p = (base / rel).resolve()
        try:
            inside = p.relative_to(base.resolve())
        except ValueError:
            return None
        if ".git" in inside.parts:
            return None
        return p

    def locate(self, root: str, rel: str) -> tuple[Path, Path] | None:
        """`(base, file)` for the first base of `root` holding `rel` as a file, contained to that base."""
        for base in self.bases(root):
            p = self._inside(base, rel)
            if p is not None and p.is_file():
                return base, p
        return None

    def safe_path(self, root: str, rel: str) -> Path | None:
        """The file `rel` names under `root`, or None if it escapes, is in .git, or the root is unset.

        With several asset roots, the first that holds it; else where it would be in the first.
        """
        found = self.locate(root, rel)
        if found:
            return found[1]
        base = self.base(root)
        return self._inside(base, rel) if base is not None else None

    def _which(self, base: Path) -> dict:
        """Which asset root held a document, when there is more than one to tell apart."""
        return {"asset_root": base.name} if len(self.asset_roots) > 1 and base in self.asset_roots else {}

    def resolve(self, ref: str, mentioned_in: str | None) -> dict:
        """Where a reference lands: next to its mention, then the sdlc root, then each asset root in order."""
        # A link relative to its file means the same path under either root:
        # for a workdir project the two are one directory, and when the records
        # are kept elsewhere the asset root mirrors the paths documents were
        # written against.
        paths = []
        if mentioned_in and not ref.startswith("/"):
            paths.append(posixpath.normpath(posixpath.join(posixpath.dirname(mentioned_in), ref)))
        paths.append(posixpath.normpath(ref.lstrip("/")))
        paths = list(dict.fromkeys(paths))
        roots = ["sdlc"] + (["assets"] if self.asset_roots else [])
        for root in roots:
            for path in paths:
                found = self.locate(root, path)
                if found:
                    base, p = found
                    return {"root": root, "path": path, "exists": True, "size": p.stat().st_size, **self._which(base)}
        return {"root": "assets" if self.asset_roots else "assets?", "path": paths[0], "exists": False}

    def read(self, root: str, rel: str, fallback: bool = False) -> dict:
        """One document as the API returns it. Front matter is split out; `raw` is the whole file."""
        root = normalize_root(root)
        rel = posixpath.normpath(str(rel).lstrip("/"))
        found = self.locate(root, rel)
        if found is None and fallback and root == "sdlc" and self.asset_roots:
            root, found = "assets", self.locate("assets", rel)
        if found is None:
            return {"root": root, "path": rel, "exists": False, "asset_root": bool(self.asset_roots)}
        base, p = found
        which = self._which(base)
        raw = p.read_bytes()
        if b"\x00" in raw[:4096] or len(raw) > MAX_TEXT_BYTES:
            return {"root": root, "path": rel, "exists": True, "kind": "binary", "size": len(raw), **which}
        text = raw.decode("utf-8", errors="replace")
        markdown = p.suffix.lower() in (".md", ".markdown")
        front, body = split_frontmatter(text) if markdown else (None, text)
        return jsonify({"root": root, "path": rel, "exists": True, "kind": "markdown" if markdown else "text",
                        "size": len(raw), "frontmatter": front, "text": body, "raw": text, **which})
