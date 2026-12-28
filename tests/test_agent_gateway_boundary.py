"""agent_gateway stays separable (WI-0088, WI-0089): it never imports szsdlc or the viewer."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

import agent_gateway

PACKAGE = Path(agent_gateway.__file__).parent
FORBIDDEN = {"szsdlc", "szsdlc_ui_win95"}


def roots(path: Path) -> set[str]:
    found: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom) and not node.level and node.module:
            found.add(node.module.split(".")[0])
    return found


def test_agent_gateway_imports_neither_szsdlc_nor_the_viewer():
    for path in PACKAGE.rglob("*.py"):
        leaked = roots(path) & FORBIDDEN
        assert not leaked, f"agent_gateway/{path.relative_to(PACKAGE)} imports {sorted(leaked)}"


def test_the_check_sees_a_violation():
    bad = PACKAGE / "_boundary_probe.py"
    bad.write_text("import szsdlc\n", encoding="utf-8")
    try:
        with pytest.raises(AssertionError, match="szsdlc"):
            test_agent_gateway_imports_neither_szsdlc_nor_the_viewer()
    finally:
        bad.unlink()
