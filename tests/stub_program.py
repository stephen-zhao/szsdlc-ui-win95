"""Makes the stand-in for `claude` (stub_claude.py) a program. The tests use it, and windows/smoke.py."""

from __future__ import annotations

import os
import stat
import sys
from pathlib import Path

STUB = Path(__file__).with_name("stub_claude.py")


def make_program(folder: Path) -> Path:
    """An executable `claude` in `folder` that runs the stub with this Python. On Windows it needs distlib."""
    if os.name == "nt":  # the Agent SDK runs no .cmd there, so the stub becomes a program, as pip makes one
        from distlib.scripts import ScriptMaker

        source = folder / "source"
        source.mkdir()
        (source / "claude.py").write_text("#!python\n" + STUB.read_text(encoding="utf-8"), encoding="utf-8")
        ScriptMaker(str(source), str(folder)).make("claude.py")
        return folder / "claude.exe"
    exe = folder / "claude"
    exe.write_text(f'#!/bin/sh\nexec "{sys.executable}" -I "{STUB}" "$@"\n', encoding="utf-8")
    exe.chmod(exe.stat().st_mode | stat.S_IXUSR)
    return exe
