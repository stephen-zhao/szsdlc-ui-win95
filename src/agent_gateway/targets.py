"""The computers a feature may run on, from a config file, and the gateway that runs turns on them.

A caller names a target. What that means (a host, a program, a directory) is
in the file and nowhere else, so no request can point the gateway at another
computer or program. A file looks like this:

    default = "build box"            # optional; else the first target

    [targets."build box"]            # the name is what people see
    kind = "ssh"
    host = "buildbox"                # as `ssh` takes it: a name from ~/.ssh/config, or user@host
    claude = "~/.local/bin/claude"   # optional; else the one a login shell there finds
    directory = "~/work"             # optional; else the home directory

    [targets.here]
    kind = "local"                   # this computer; claude and directory as above

    [features]                       # optional: a feature that runs elsewhere than the default
    refine = "here"
"""

from __future__ import annotations

import os
import shutil
import threading
import tomllib
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from .assistant import Assistant
from .contract import AssistantError, Feature, Turn
from .runners import Local, Runner, find_claude

KINDS = {"local": {"kind", "claude", "directory"}, "ssh": {"kind", "host", "claude", "directory"}}


class ConfigError(Exception):
    """The targets cannot be used as written; the message says where and why."""


class NoTarget(ConfigError):
    """No target is listed at all."""


class Gateway:
    """Runs a feature's turns on the target configured for it."""

    def __init__(self, targets: Mapping[str, Runner], default: str | None = None,
                 features: Mapping[str, str] | None = None, **limits: Any):
        if not targets:
            raise NoTarget("there is no target: add a [targets.NAME] table")
        self.targets = dict(targets)
        self.default = default or next(iter(self.targets))
        self.features = dict(features or {})
        for where, name in (("default", self.default), *((f"features.{f}", t) for f, t in self.features.items())):
            if name not in self.targets:
                raise ConfigError(f"{where} names {name!r}, which is not one of the targets: {', '.join(self.targets)}")
        self._assistants = {name: Assistant(runner, **limits) for name, runner in self.targets.items()}

    def target_for(self, feature: str) -> str:
        """The name of the target a feature runs on."""
        return self.features.get(feature, self.default)

    def turn(self, feature: Feature, message: str, session: str | None = None,
             cancel: threading.Event | None = None, *, target: str | None = None) -> Turn:
        """One turn, on the feature's own target unless another is named."""
        name = target or self.target_for(feature.name)
        if name not in self._assistants:
            raise AssistantError(f"There is no target called {name!r}.", "Add it to the agent config.")
        return self._assistants[name].turn(feature, message, session, cancel)


def load(path: Path) -> Gateway:
    """The gateway a config file describes, or `ConfigError`. Nothing is connected to."""
    try:
        config = tomllib.loads(path.read_text(encoding="utf-8-sig"))  # Notepad may put a mark in front
    except (OSError, UnicodeDecodeError) as err:
        raise ConfigError(f"cannot be read: {getattr(err, 'strerror', None) or err}") from err
    except tomllib.TOMLDecodeError as err:
        raise ConfigError(f"is not valid TOML: {err}") from err
    _only(config, {"default", "targets", "features"}, "the file")
    tables, features, default = config.get("targets", {}), config.get("features", {}), config.get("default")
    if not isinstance(tables, dict) or not all(isinstance(t, dict) for t in tables.values()):
        raise ConfigError("targets has to hold a table for each target: [targets.NAME]")
    if not isinstance(features, dict):
        raise ConfigError("features has to be a table: [features]")
    for where, value in (("default", default if default is not None else "-"),
                         *((f"features.{f}", t) for f, t in features.items())):
        if not isinstance(value, str) or not value:
            raise ConfigError(f"{where} has to be the name of a target")
    return Gateway({name: _runner(name, table) for name, table in tables.items()}, default, features)


def _only(table: Mapping[str, Any], known: set[str], where: str) -> None:
    unknown = sorted(set(table) - known)
    if unknown:
        raise ConfigError(f"{where} has {unknown[0]!r}, which is not a setting; use {', '.join(sorted(known))}")


def _runner(name: str, table: Mapping[str, Any]) -> Runner:
    where, kind = f"targets.{name}", table.get("kind")
    if not name.strip():
        raise ConfigError("a target has no name")
    if not isinstance(kind, str) or kind not in KINDS:
        raise ConfigError(f"{where}: kind has to be one of {', '.join(KINDS)}")
    _only(table, KINDS[kind], where)
    for key, value in table.items():
        if not isinstance(value, str) or not value.strip():
            raise ConfigError(f"{where}: {key} has to be a text")
    if kind == "local":
        directory = os.path.expanduser(table["directory"]) if "directory" in table else None
        if directory is not None and not os.path.isdir(directory):
            raise ConfigError(f"{where}: its directory is not there")
        program = find(table["claude"]) if "claude" in table else None
        if program is None and "claude" in table:
            raise ConfigError(f"{where}: claude is not a program that can be run")
        return Local(program, directory, name)
    from .ssh import Ssh

    if "host" not in table:
        raise ConfigError(f"{where}: an ssh target needs a host")
    try:
        return Ssh(name, table["host"], table.get("claude", "claude"), table.get("directory", ""))
    except ValueError as err:
        raise ConfigError(f"{where}: {err}") from err


def find(program: str) -> str | None:
    """The full path of a program on this computer, named by path or as the PATH has it. None when there is none."""
    found = find_claude() if program == "claude" else None
    program = os.path.expanduser(program)
    if found is None and os.path.dirname(program):
        found = shutil.which(program)
    elif found is None:
        # Folder by folder: given only a name, Windows would search the current directory first, which somebody
        # else may have filled. npm's script for `claude` is found too, and refused later with what to do.
        folders = [p for p in os.environ.get("PATH", "").split(os.pathsep) if os.path.isabs(p)]
        found = next(filter(None, (shutil.which(os.path.join(folder, program)) for folder in folders)), None)
    return str(Path(found).absolute()) if found else None
