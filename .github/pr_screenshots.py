"""The Markdown of a pull request's Screenshots comment, or nothing when it has none.

Run by `.github/workflows/screenshots.yml`:

    python .github/pr_screenshots.py <base> <head> <owner/repository>

The images are the PNGs under `.github/pr-screenshots/` in the newest commit of
`base..head` that has any, so they still show once a later commit deletes them.

Agents in cloud sessions have images removed from what they post, so that text
they were fed cannot leak data through an image's address. This posts for them,
so it must not undo that: every address is built here, from files committed to
this repository, and nothing the pull request says is repeated.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import PurePosixPath

FOLDER = ".github/pr-screenshots"
#: Safe in a URL, a table cell and an image's description, with nothing to escape.
SAFE = re.compile(r"[A-Za-z0-9._/-]+")


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], check=True, capture_output=True, text=True, encoding="utf-8").stdout


def _images(commit: str) -> dict[str, str]:
    """Path to blob id, for each PNG in the folder at `commit`."""
    listed = _git("ls-tree", "-r", "-z", commit, "--", f"{FOLDER}/")
    entries = (entry.split("\t", 1) for entry in listed.split("\0") if entry)
    return {path: about.split()[2] for about, path in entries if path.lower().endswith(".png")}


def find(base: str, head: str) -> tuple[str, list[str]]:
    """The newest commit of `base..head` with images the base lacks, and their paths."""
    known = _images(base).items()
    for commit in _git("rev-list", "--topo-order", f"{base}..{head}").split():
        if paths := sorted(path for path, blob in _images(commit).items() if (path, blob) not in known):
            return commit, paths
    return "", []


def comment(repository: str, commit: str, paths: list[str]) -> str:
    safe = [path for path in paths if SAFE.fullmatch(path)]

    def image(path: str) -> str:
        name = PurePosixPath(path).name
        return f"![{name}](https://raw.githubusercontent.com/{repository}/{commit}/{path})<br>`{name}`"

    pairs = [(path, after) for path in safe if path.endswith("-before.png")
             and (after := path.removesuffix("-before.png") + "-after.png") in safe]
    paired = {path for pair in pairs for path in pair}
    lines = ["## Screenshots", "", f"From {commit}."]
    if pairs:
        lines += ["", "| Before | After |", "| --- | --- |"]
        lines += [f"| {image(before)} | {image(after)} |" for before, after in pairs]
    for path in safe:
        if path not in paired:
            lines += ["", image(path)]
    if skipped := len(paths) - len(safe):
        lines += ["", f"Not shown: {skipped} with a name that has other characters than "
                      "letters, digits, `.`, `_` and `-`."]
    return "\n".join(lines) + "\n"


def main(argv: list[str]) -> int:
    base, head, repository = argv
    commit, paths = find(base, head)
    if paths:
        sys.stdout.write(comment(repository, commit, paths))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
