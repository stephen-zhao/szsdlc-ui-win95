"""WI-0081: what the Windows build ships. The build itself runs on Windows, in CI."""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path

import pytest

WINDOWS = Path(__file__).resolve().parents[1] / "windows"
pytestmark = pytest.mark.skipif(not WINDOWS.is_dir(), reason="windows/ is not in the source distribution")
APP = "zhaostephen-szsdlc-ui-win95"


@pytest.fixture
def licences():
    spec = importlib.util.spec_from_file_location("licences", WINDOWS / "licences.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_every_package_the_app_needs_ships_its_licence(licences):
    carried = licences.distributions(APP)
    assert {"fastapi", "uvicorn", "pydantic", "zhaostephen-szsdlc", APP} <= set(carried)
    assert "pytest" not in carried  # an extra nobody asked for
    folders = {folder for _, folder in licences.collect(carried)}
    assert folders == {f"licences/{name}" for name in (*carried, "python")}


def test_a_bundled_package_without_its_licence_stops_the_build(licences):
    carried = licences.distributions(APP)
    licences.check(["fastapi.routing", "json", "szsdlc_ui_win95.desktop", "yaml/_yaml.so"], carried)
    with pytest.raises(SystemExit, match="pytest"):
        licences.check(["fastapi", "_pytest.config"], carried)


def test_the_agent_extra_ships_its_licences_and_not_claude_codes_program(licences):
    pytest.importorskip("claude_agent_sdk")
    carried = licences.distributions(APP, extras=("agent",))
    assert {"claude-agent-sdk", "mcp", "jsonschema"} <= set(carried)
    assert {folder for _, folder in licences.collect(carried)} >= {"licences/claude-agent-sdk", "licences/mcp"}
    licences.leave_out_claude(["claude_agent_sdk/py.typed", "licences/claude-agent-sdk/LICENSE", "python313.dll"])
    for name in ("claude_agent_sdk\\_bundled\\claude.exe", "claude_agent_sdk/_bundled/claude"):
        with pytest.raises(SystemExit, match="must not be in it"):
            licences.leave_out_claude(["python313.dll", name])


def test_the_installer_and_the_bundle_name_the_same_program():
    script = (WINDOWS / "installer.iss").read_text(encoding="utf-8")
    app = re.search(r'#define App "(.+)"', script).group(1)
    assert f'NAME = "{app}"' in (WINDOWS / "szsdlc-ui-win95.spec").read_text(encoding="utf-8")
    # How a new version finds the one it replaces: changing it would install the two side by side.
    assert "AppId={{E9BE6E9C-65A3-4B71-9D2D-72B049A7C389}" in script
