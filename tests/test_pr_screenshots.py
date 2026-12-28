"""The Screenshots comment that CI posts on a pull request (WI-0106)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[1] / ".github" / "pr_screenshots.py"
FOLDER = ".github/pr-screenshots/claude/some-branch"


class Repository:
    def __init__(self, root: Path):
        self.root = root
        self.git("init", "-q", "-b", "main")
        self.commit({"README.md": "x"})
        self.git("checkout", "-q", "-b", "branch")

    def git(self, *args: str) -> str:
        return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args], cwd=self.root,
                              check=True, capture_output=True, text=True).stdout.strip()

    def commit(self, files: dict[str, str | None]) -> str:
        for name, content in files.items():
            path = self.root / name
            if content is None:
                path.unlink()
            else:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content)
        self.git("add", "--all")
        self.git("commit", "-q", "--allow-empty", "-m", "c")
        return self.git("rev-parse", "HEAD")

    def comment(self) -> str:
        return subprocess.run([sys.executable, str(SCRIPT), "main", "HEAD", "owner/repo"], cwd=self.root,
                              check=True, capture_output=True, text=True).stdout


@pytest.fixture
def repository(tmp_path) -> Repository:
    return Repository(tmp_path)


def url(commit: str, name: str) -> str:
    return f"(https://raw.githubusercontent.com/owner/repo/{commit}/{FOLDER}/{name})"


def test_no_screenshots_no_comment(repository):
    repository.commit({"src.py": "x", f"{FOLDER}/notes.txt": "x"})
    assert repository.comment() == ""


def test_pairs_share_a_row_and_show_after_the_folder_is_deleted(repository):
    names = ["menu-after.png", "menu-before.png", "new-window.png", "tray-before.png"]
    repository.commit({f"{FOLDER}/menu-before.png": "older"})
    newest = repository.commit({f"{FOLDER}/{name}": name for name in names})
    repository.commit({f"{FOLDER}/{name}": None for name in names})

    comment = repository.comment()
    [row] = [line for line in comment.splitlines() if "menu-before.png" in line]
    assert row.index(url(newest, "menu-before.png")) < row.index(url(newest, "menu-after.png"))
    for name in ("new-window.png", "tray-before.png"):  # no partner: a line of its own
        [line] = [line for line in comment.splitlines() if name in line]
        assert url(newest, name) in line and not line.startswith("|")


def test_images_the_base_has_are_not_this_pull_requests(repository):
    repository.git("checkout", "-q", "main")
    repository.commit({f"{FOLDER}/theirs.png": "x"})
    repository.git("checkout", "-q", "branch")
    repository.git("merge", "-q", "main")
    assert repository.comment() == ""


@pytest.mark.skipif(sys.platform == "win32", reason="Windows refuses these file names")
def test_a_file_name_cannot_put_anything_else_in_the_comment(repository):
    repository.commit({f"{FOLDER}/fine.png": "x",
                       f"{FOLDER}/a](https:evil.example?q=secret) ![b.png": "x",
                       f"{FOLDER}/<img src=x>\n@someone.png": "x"})
    comment = repository.comment()
    assert "fine.png" in comment and "Not shown: 2 " in comment
    assert not any(text in comment for text in ("evil", "<img", "@someone"))
