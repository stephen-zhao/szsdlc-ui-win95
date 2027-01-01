"""The licence files of everything the bundle carries, for PyInstaller's `datas`."""

from __future__ import annotations

import re
import sys
import sysconfig
from importlib import metadata
from pathlib import Path

from packaging.requirements import Requirement

LICENCE = re.compile(r"(LICEN[CS]E|COPYING|NOTICE|AUTHORS)([.\-_].*)?", re.IGNORECASE)


def normalised(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def distributions(root: str, extras: tuple[str, ...] = ()) -> dict[str, metadata.Distribution]:
    """`root` and everything it needs on this platform, by normalised name."""
    found: dict[str, metadata.Distribution] = {}
    done: set[tuple[str, tuple[str, ...]]] = set()
    waiting = [(root, tuple(extras))]
    while waiting:
        wanted = waiting.pop()
        if wanted in done:
            continue
        done.add(wanted)
        name, extras = wanted
        dist = metadata.distribution(name)
        found[normalised(dist.metadata["Name"])] = dist
        for line in dist.requires or ():
            need = Requirement(line)
            if need.marker is None or any(need.marker.evaluate({"extra": extra}) for extra in ("", *extras)):
                waiting.append((need.name, tuple(sorted(need.extras))))
    return found


def python_licence() -> Path:
    """Python's own licence, which also covers the libraries it is built with."""
    for folder in (Path(sys.base_prefix), Path(sysconfig.get_path("stdlib"))):
        for name in ("LICENSE.txt", "LICENSE"):
            if (folder / name).is_file():
                return folder / name
    raise SystemExit("licences: this Python carries no licence file to ship")


def collect(carried: dict[str, metadata.Distribution]) -> list[tuple[str, str]]:
    """`(file, folder in the bundle)` for every licence. A package without one stops the build."""
    datas = [(str(python_licence()), "licences/python")]
    missing = []
    for name, dist in sorted(carried.items()):
        files = [Path(str(dist.locate_file(f))) for f in dist.files or () if LICENCE.fullmatch(f.name)]
        files = [f for f in files if f.is_file()]
        if not files:
            missing.append(name)
        datas += [(str(f), f"licences/{name}") for f in files]
    if missing:
        raise SystemExit(f"licences: no licence file found for {', '.join(missing)}")
    return datas


def leave_out_claude(names: list[str]) -> None:
    """Stop the build when Claude Code's own program gets in: the app runs the one a person installed.

    It is ten times the size of the app, and is Anthropic's to hand out.
    """
    found = [name for name in names if re.split(r"[/\\]", name)[-1].lower() in ("claude", "claude.exe")]
    if found:
        raise SystemExit(f"bundle: Claude Code's own program must not be in it: {', '.join(found)}")


def check(modules: list[str], carried: dict[str, metadata.Distribution]) -> None:
    """Stop the build when it bundles a package whose licence it does not carry."""
    owners = metadata.packages_distributions()
    strays = set()
    for top in {re.split(r"[./\\]", module)[0] for module in modules}:
        names = {normalised(name) for name in owners.get(top, ())}
        if names and not names & set(carried):
            strays |= names
    if strays:
        raise SystemExit(f"licences: bundled without a licence: {', '.join(sorted(strays))}")
