"""Claude Code on another computer, through this computer's own `ssh`.

The far account needs sh, bash, zsh or fish as its shell, and Claude Code installed and logged in
there by its owner. Nothing else is installed on it, and no credential goes
either way. `ssh` is the system's, so the person's SSH config, keys and agent
apply; it is told never to ask for anything, since nobody would see it ask.

The Agent SDK speaks to the far `claude` as to a near one, over a transport
whose command ends in `REMOTE`, a small script that finds `claude` as a login
shell there would and ends it when the connection goes.
"""

from __future__ import annotations

import re
import shlex
import subprocess
from collections.abc import Sequence
from typing import Any

from claude_agent_sdk import ClaudeSDKClient

from .contract import AssistantError
from .process import NO_WINDOW, ProcessTransport, claude_arguments, stopped
from .runners import Connection

#: No prompts, no forwarding of any kind, and a dead connection is noticed in under a minute. Never a shared
#: connection (ControlMaster), since the person's own terminals would then end with ours.
OPTIONS = ("-T", "-a", "-x", "-o", "BatchMode=yes", "-o", "ConnectTimeout=15", "-o", "ServerAliveInterval=15",
           "-o", "ServerAliveCountMax=3", "-o", "ClearAllForwardings=yes", "-o", "RemoteCommand=none",
           "-o", "ControlPath=none")
NO_CLAUDE, NO_DIRECTORY = 97, 98

# Runs on the far computer: program, directory and time limit first, then claude's own arguments.
# No single quotes in either script: they are quoted once more for each shell on the way.
# The echo ends whatever line a profile left open, so that ours start on their own.
FIND = """
echo
trap : TERM
unset CLAUDECODE
PATH="$PATH:$HOME/.local/bin:$HOME/.claude/local:/opt/homebrew/bin:/usr/local/bin"; export PATH
program=$1; directory=$2; limit=$3; shift 3
case $program in "~/"*) program=$HOME/${program#??};; esac
case $directory in "") directory=$HOME;; "~/"*) directory=$HOME/${directory#??};; "~") directory=$HOME;; esac
"""
PRESENT = f"""
cd "$directory" || exit {NO_DIRECTORY}
command -v "$program" >/dev/null 2>&1 || exit {NO_CLAUDE}
"""
# `kill 0` ends everything started here. It runs when claude has ended, when the connection is gone (its
# input ends, and a turn in progress would otherwise go on), and at the limit. `exec` lets claude see that
# its input ended, so it can end by itself first. Only claude is heard on stderr, not the shell reporting what
# it ended.
REMOTE = FIND + PRESENT + """
exec 3>&2 2>/dev/null
{ { sleep "$limit"; kill 0; } >/dev/null 3>&- & cat; exec >/dev/null; sleep 3; kill 0; } |
{ "$program" "$@" 2>&3; status=$?; trap "" TERM; kill 0; exit $status; }
"""
#: Says what the far computer is, whether or not claude is on it, and then which claude.
SYSTEM, VERSION = "agent-gateway system: ", "agent-gateway claude: "
PROBE = FIND + f"""
echo "{SYSTEM}$(uname -s) $(uname -m)"
""" + PRESENT + f"""
version=$("$program" "$@" </dev/null) || exit $?
echo "{VERSION}$version"
"""
# The account's own shell reads its profile first, since that is where a PATH, a proxy or a login is set.
# (csh cannot: it takes no text of several lines in quotes.)
LOGIN = 'exec "${SHELL:-/bin/sh}" -lc "$1"'


def remote_command(program: str, directory: str, limit: float, arguments: Sequence[str], script: str = REMOTE) -> str:
    """The far command line, as one string that sh, bash, zsh and fish all read the same way."""
    run = shlex.join(["exec", "sh", "-c", script, "sh", program, directory, str(int(limit)), *arguments])
    return shlex.join(["exec", "sh", "-c", LOGIN, "sh", run])


def no_ssh() -> AssistantError:
    return AssistantError("This computer has no ssh program.", "Install OpenSSH's client, then try again.")


class Ssh:
    """Claude Code on the computer that `ssh HOST` reaches.

    `name` is what messages call that computer. `claude` is its program there
    (default: the one a login shell finds), and `directory` where it starts.
    """

    def __init__(self, name: str, host: str, claude: str = "claude", directory: str = "",
                 ssh: Sequence[str] = ("ssh",)):
        if not host or host.startswith("-") or re.search(r"\s", host):
            raise ValueError("host is not one that ssh can be given")
        self.name = name
        self.host = host
        self.claude = claude
        self.directory = directory
        self.ssh = tuple(ssh)
        self.login_fix = (f"Log in on {name}: connect to it with ssh, run claude there, and use /login. A login made "
                          "at its own screen may not be readable over SSH, as on a Mac.")

    def command(self, remote: str) -> list[str]:
        return [*self.ssh, *OPTIONS, "--", self.host, remote]

    def connect(self, options: Any, timeout: float) -> Connection:
        # The far limit is only for when nothing here is left to end the turn, so it comes later.
        remote = remote_command(self.claude, self.directory, timeout + 60, claude_arguments(options))
        transport = ProcessTransport(self.command(remote))

        async def why() -> AssistantError | None:
            if transport.missing:
                return no_ssh()
            code, said = await transport.outcome()
            ours = code in (255, NO_CLAUDE, NO_DIRECTORY)  # a reason of its own, whoever was first
            if transport.silent and not ours:
                return AssistantError(f"Claude Code on {self.name} did not answer.",
                                      "Connect to it with ssh and run claude there, to see whether it starts.")
            return self.explain(code, said, transport.answered)

        return Connection(ClaudeSDKClient(options, transport=transport), why)

    def probe(self) -> tuple[str, str]:
        remote = remote_command(self.claude, self.directory, 0, ["--version"], PROBE)
        try:
            ended = subprocess.run(self.command(remote), stdin=subprocess.DEVNULL, capture_output=True, text=True,
                                   encoding="utf-8", errors="replace", timeout=90, check=False,
                                   creationflags=NO_WINDOW)
        except FileNotFoundError as err:
            raise no_ssh() from err
        except subprocess.TimeoutExpired as err:
            raise AssistantError(f"{self.name} did not answer within 90 seconds.") from err
        found = {key: line.removeprefix(key).strip() for line in ended.stdout.splitlines()
                 for key in (SYSTEM, VERSION) if line.startswith(key)}
        if ended.returncode or not {SYSTEM, VERSION} <= set(found):
            raise self.explain(ended.returncode, ended.stderr, False) or AssistantError(
                f"{self.name} answered, but not as a shell would.",
                "The account there needs sh, bash, zsh or fish as its shell.")
        return found[SYSTEM], found[VERSION]

    def explain(self, code: int | None, said: str, answered: bool) -> AssistantError | None:
        """What went wrong, from how `ssh` ended (255 is its own failure) and what it said."""
        name, by_hand = self.name, "Connect once with ssh in a terminal on this computer"
        if code == NO_CLAUDE:
            return AssistantError(f"Claude Code was not found on {name}.",
                                  f"Install it there, or name its program for {name} in the agent config.")
        if code == NO_DIRECTORY:
            return AssistantError(f"The directory set for {name} is not there.", "Change it in the agent config.")
        if code is not None and code < 0:  # ssh itself was ended
            return AssistantError(f"The connection to {name} was lost.", "Try again.")
        if code != 255:
            return stopped(name, code, said)
        if answered:
            return AssistantError(f"The connection to {name} was lost.", "Try again.")
        for pattern, what, fix in (
            (r"IDENTIFICATION HAS CHANGED",
             f"{name} has a different SSH host key than before, so it may not be the same computer.",
             "Find out why it changed before you connect to it again."),
            (r"Host key verification failed", f"{name}'s SSH host key is not known here.",
             f"{by_hand}, and accept its key if it is the right one."),
            (r"Permission denied|Too many authentication failures", f"{name} did not accept an SSH key.",
             f"{by_hand}: it has to work without asking. A key with a passphrase has to be in the SSH agent."),
            (r"Could not resolve hostname", f"{name}'s host name was not found.",
             "Check its host in the agent config, and in your SSH config."),
        ):
            if re.search(pattern, said, re.IGNORECASE):
                return AssistantError(what, fix)
        return AssistantError(f"{name} could not be reached.", f"Check that it is on and on the network. {by_hand} to "
                                                               "see what it says.")
