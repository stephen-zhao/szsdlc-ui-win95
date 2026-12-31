"""agent_gateway.ssh: Claude Code on another computer (WI-0089).

Most tests go through a stand-in `ssh` that runs the far command here in a bare
environment, and a stand-in for `claude` installed only in that far home. The
last ones use a real sshd, where there is one.

The stand-in is never called `claude`: a computer that runs these tests may have
the real one on its PATH, which would then answer, on its owner's login.
"""

from __future__ import annotations

import asyncio
import getpass
import json
import os
import shlex
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import pytest

pytest.importorskip("claude_agent_sdk")

from claude_agent_sdk._internal.transport.subprocess_cli import (
    SubprocessCLITransport,  # noqa: E402
)
from claude_agent_sdk.types import ClaudeAgentOptions  # noqa: E402

from agent_gateway import (  # noqa: E402
    Assistant,
    AssistantError,
    Call,
    Feature,
    ProposalTool,
    process,  # noqa: E402
)
from agent_gateway.assistant import CANCELLED, Recorder  # noqa: E402
from agent_gateway.process import claude_arguments  # noqa: E402
from agent_gateway.ssh import Ssh, remote_command  # noqa: E402

TOOL = ProposalTool("propose_items", "Propose the items.", {
    "type": "object", "required": ["title"], "additionalProperties": False,
    "properties": {"title": {"type": "string"}, "tags": {"type": "array", "items": {"type": "string"}}}})
#: No real program has this name.
PROGRAM = "claude-stand-in-for-tests"
FEATURE = Feature("draft", "Don't guess: \"only\" propose. $HOME `id` \\n", [TOOL])
STAND_IN = (sys.executable, str(Path(__file__).with_name("stub_ssh.py")))
posix = pytest.mark.skipif(os.name == "nt", reason="the far side is a POSIX computer")


def install(home: Path, **env: str) -> Path:
    """The stand-in in ~/.local/bin of `home`, its setup known only to the login shell's profile."""
    program = home / ".local" / "bin" / PROGRAM
    program.parent.mkdir(parents=True, exist_ok=True)
    stub = Path(__file__).with_name("stub_claude.py")
    program.write_text(f'#!/bin/sh\nexec "{sys.executable}" -I "{stub}" "$@"\n', encoding="utf-8")
    program.chmod(0o755)
    env = {"STUB_LOG": str(home / "stub.json"), "STUB_PID": str(home / "stub.pid"), **env}
    exports = "".join(f"export {k}={shlex.quote(v)}\n" for k, v in env.items())
    for profile in (".profile", ".bash_profile", ".zprofile"):
        (home / profile).write_text(f"echo Welcome to the far computer\n{exports}", encoding="utf-8")
    return program


@pytest.fixture
def far(tmp_path, monkeypatch):
    """The far computer's home, with `claude` installed."""
    home = tmp_path / "far home"
    home.mkdir()
    install(home)
    monkeypatch.setenv("STUB_FAR_HOME", str(home))
    return home


def assistant(claude: str = PROGRAM, **kwargs) -> Assistant:
    return Assistant(Ssh("the build box", "me@box", claude=claude, ssh=STAND_IN, **kwargs))


def seen(home: Path) -> dict:
    return json.loads((home / "stub.json").read_text(encoding="utf-8"))


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def wait_for(what, seconds: float = 10) -> bool:
    until = time.monotonic() + seconds
    while time.monotonic() < until:
        if what():
            return True
        time.sleep(0.05)
    return False


# -- a turn ---------------------------------------------------------------------------
def test_a_turn_and_a_reply_pass_through(far):
    turn = assistant().turn(Feature("draft", FEATURE.instructions, [TOOL], "The idea.\n" * 20_000), "Refine it")
    assert (turn.session, turn.text) == ("stub-session-1", "Proposed: Refine with an agent")
    assert turn.calls == [Call("propose_items", {"title": "Refine with an agent"})], "the invalid one was answered"
    log = seen(far)
    assert (log["user"], log["context"]) == ("Refine it", ["The idea.\n" * 20_000])
    assert f"--system-prompt={FEATURE.instructions}" in log["argv"], "quoted safely for every shell on the way"
    refused = [a["response"] for a in log["answers"] if "behavior" in a.get("response", {})]
    assert refused[0]["behavior"] == "deny", "the permission gate works over the connection"

    again = assistant().turn(FEATURE, "Shorter", session=turn.session)
    assert again.calls == [Call("propose_items", {"title": "Retitled after the reply"})]
    assert "--resume=stub-session-1" in seen(far)["argv"]


def test_the_program_is_claude_unless_named():
    connection = Ssh("x", "box").connect(Assistant().options("Be brief.", Recorder([TOOL])), 300)
    command = connection.client._custom_transport.command
    far = shlex.split(shlex.split(command[-1])[-1])
    assert command[0] == "ssh" and far[far.index("sh", 4) + 1:][:3] == ["claude", "", "360"]


def test_ssh_never_asks_and_forwards_nothing(far):
    assistant().turn(FEATURE, "x")
    given = json.loads((far / "ssh.json").read_text(encoding="utf-8"))
    assert given[-3:-1] == ["--", "me@box"]
    options = given[:-3]
    assert {"-T", "-a", "-x", "BatchMode=yes", "ClearAllForwardings=yes", "ControlPath=none"} <= set(options)


@pytest.mark.parametrize("host", ["", "-oProxyCommand=calc", "a b", "a\nb"])
def test_a_host_cannot_be_an_option(host):
    with pytest.raises(ValueError, match="not one that ssh"):
        Ssh("x", host)


def test_the_arguments_are_what_the_sdk_would_pass():
    """The SDK applies the lockdown itself only to a local program, so a drift between the two shows here."""
    options = Assistant(model="some-model").options("Be brief.", Recorder([TOOL]), "s-1")

    def pairs(arguments):
        joined, rest = set(), list(arguments)
        while rest:
            flag = rest.pop(0)
            if "=" not in flag and rest and not rest[0].startswith("--"):
                flag += "=" + rest.pop(0)
            joined.add(flag)
        return joined

    from dataclasses import replace

    options = replace(options, permission_prompt_tool_name="stdio", cli_path="claude")
    local = SubprocessCLITransport(prompt="", options=options)._build_command()
    assert pairs(claude_arguments(options)) == pairs(local[1:])
    assert isinstance(options, ClaudeAgentOptions)


@posix
@pytest.mark.parametrize("shell", ["sh", "bash", "zsh", "dash", "fish"])
def test_whatever_shell_the_far_account_has(far, monkeypatch, shell):
    found = shutil.which(shell)
    if found is None:
        pytest.skip(f"no {shell} here")
    monkeypatch.setenv("STUB_FAR_SHELL", found)
    if shell == "fish":
        config = far / ".config" / "fish" / "config.fish"
        config.parent.mkdir(parents=True)
        config.write_text(f"set -x STUB_LOG '{far / 'stub.json'}'\n", encoding="utf-8")
    assert assistant().turn(FEATURE, "x").calls
    assert f"--system-prompt={FEATURE.instructions}" in seen(far)["argv"]


@posix
def test_it_starts_where_it_is_told(far):
    (far / "work here").mkdir()
    program = far / "elsewhere" / PROGRAM
    program.parent.mkdir()
    shutil.move(far / ".local/bin" / PROGRAM, program)
    text = program.read_text(encoding="utf-8").replace("exec ", 'pwd > "$HOME/pwd"\nexec ')
    program.write_text(text, encoding="utf-8")
    assert assistant(claude=f"~/elsewhere/{PROGRAM}", directory="~/work here").turn(FEATURE, "x").calls
    assert (far / "pwd").read_text(encoding="utf-8").strip() == str(far / "work here")


# -- ending ---------------------------------------------------------------------------
@posix
def test_stop_ends_the_far_program(far):
    install(far, STUB_HANG="1")
    cancel, pid = threading.Event(), far / "stub.pid"
    threading.Thread(target=lambda: wait_for(pid.exists) and cancel.set(), daemon=True).start()
    began = time.monotonic()
    with pytest.raises(AssistantError, match=CANCELLED):
        assistant().turn(FEATURE, "x", cancel=cancel)
    assert time.monotonic() - began < 20
    assert wait_for(lambda: not alive(int(pid.read_text(encoding="utf-8"))))


@posix
def test_nothing_is_left_after_a_turn(far):
    began = time.monotonic()
    assistant().turn(FEATURE, "x")
    assert time.monotonic() - began < 3, "it does not wait for the watchdog"
    session = subprocess.run(["ps", "-eo", "pid,args"], capture_output=True, text=True, check=True).stdout
    assert str(far) not in session


@posix
def test_the_far_side_stops_by_itself_at_the_limit(far):
    """Nothing here is left to end it: this computer went to sleep, say."""
    install(far, STUB_HANG="1")
    command = remote_command(PROGRAM, "", 1, [])
    process = subprocess.Popen([*STAND_IN, "box", command], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL)
    process.stdin.write(b'{"type": "user", "message": {"content": "x"}}\n')
    process.stdin.flush()
    try:
        assert process.wait(10) != 0
    finally:
        process.stdin.close()


# -- what went wrong ------------------------------------------------------------------
@pytest.mark.parametrize("said, why, fix", [
    ("ssh: Could not resolve hostname box: Name or service not known", "host name was not found", "agent config"),
    ("ssh: connect to host box port 22: Connection refused", "could not be reached", "on the network"),
    ("ssh: connect to host box port 22: Connection timed out", "could not be reached", "on the network"),
    ("me@box: Permission denied (publickey).", "did not accept an SSH key", "SSH agent"),
    ("Host key verification failed.", "host key is not known here", "accept its key"),
    ("@ WARNING: REMOTE HOST IDENTIFICATION HAS CHANGED! @\nHost key verification failed.", "may not be the same",
     "Find out why"),
], ids=["name", "refused", "timeout", "key", "unknown-host", "changed-host"])
def test_ssh_failing_says_which_computer_and_what_to_do(far, monkeypatch, said, why, fix):
    monkeypatch.setenv("STUB_SSH_FAILS", said)
    began = time.monotonic()
    with pytest.raises(AssistantError) as caught:
        assistant().turn(FEATURE, "x")
    assert "the build box" in str(caught.value) and why in str(caught.value) and fix in caught.value.fix
    assert "me@box" not in str(caught.value) + caught.value.fix, "a name the person chose, not the address"
    assert time.monotonic() - began < 10


@posix
def test_no_claude_there(far):
    (far / ".local/bin" / PROGRAM).unlink()
    with pytest.raises(AssistantError, match="Claude Code was not found on the build box") as caught:
        assistant().turn(FEATURE, "x")
    assert "Install it there" in caught.value.fix


@posix
def test_no_such_directory_there(far):
    with pytest.raises(AssistantError, match="directory set for the build box is not there"):
        assistant(directory="~/gone").turn(FEATURE, "x")


@posix
@pytest.mark.parametrize("does, says, fix", [
    ("echo \"error: unknown option '--strict-mcp-config'\" >&2; exit 1", "too old", "claude update"),
    ("echo 'Something broke' >&2; exit 3", "on the build box stopped: Something broke", ""),
], ids=["old", "other"])
def test_a_claude_that_stops_at_once(far, does, says, fix):
    (far / ".local/bin" / PROGRAM).write_text(f"#!/bin/sh\n{does}\n", encoding="utf-8")
    with pytest.raises(AssistantError, match=says) as caught:
        assistant().turn(FEATURE, "x")
    assert fix in caught.value.fix


@posix
def test_not_logged_in_there_says_how(far):
    install(far, STUB_FAIL="Not logged in · Please run /login")
    turn = assistant().turn(FEATURE, "x")
    assert turn.is_error and "Not logged in" in turn.text
    assert "Log in on the build box" in turn.fix and "/login" in turn.fix


def test_a_failed_turn_that_talks_about_logging_in_is_not_a_missing_login(far):
    turn = assistant().turn(FEATURE, "!fail I read the idea about the /login page and token authentication.")
    assert turn.is_error and "/login page" in turn.text and turn.fix == ""


@posix
def test_the_reason_is_kept_when_it_is_read_late(far, monkeypatch):
    """What was said on the side can still be on its way when the program has ended."""
    (far / ".local/bin" / PROGRAM).write_text("#!/bin/sh\necho 'Something broke' >&2; exit 3\n", encoding="utf-8")
    listen = process.ProcessTransport._listen

    async def late(self):
        await asyncio.sleep(0.5)
        await listen(self)

    monkeypatch.setattr(process.ProcessTransport, "_listen", late)
    with pytest.raises(AssistantError, match="stopped: Something broke"):
        assistant().turn(FEATURE, "x")


def given_up_on(runner: Ssh, after: float = 0.5) -> str:
    """Why, when the SDK gives up on its own first message and closes. Its wait is a minute, so it is played here."""
    connection = runner.connect(Assistant().options("x", Recorder([TOOL])), 300)

    async def give_up():
        transport = connection.client._custom_transport
        await transport.connect()
        await asyncio.sleep(after)
        await transport.close()
        return await connection.why()

    return str(asyncio.run(give_up()))


def test_an_ssh_that_hangs_says_so(monkeypatch):
    monkeypatch.setattr(process, "CLOSE_GRACE", 0.5)
    deaf = (sys.executable, "-c", "import time; time.sleep(60)")
    assert "Claude Code on the build box did not answer" in given_up_on(Ssh("the build box", "box", ssh=deaf))


@posix
def test_a_far_claude_that_hangs_says_so(far):
    """Closing ends it by itself, and that says nothing of why."""
    (far / ".local/bin" / PROGRAM).write_text("#!/bin/sh\nexec sleep 200\n", encoding="utf-8")
    runner = Ssh("the build box", "me@box", claude=PROGRAM, ssh=STAND_IN)
    assert "Claude Code on the build box did not answer" in given_up_on(runner)


def test_a_reason_ssh_gave_stands_even_when_it_was_closed_first(far, monkeypatch):
    monkeypatch.setenv("STUB_SSH_FAILS", "me@box: Permission denied (publickey).")
    assert "did not accept an SSH key" in given_up_on(Ssh("the build box", "me@box", ssh=STAND_IN), after=0)


@posix
def test_a_profile_that_ends_without_a_newline(far):
    for profile in (".profile", ".bash_profile", ".zprofile"):
        with (far / profile).open("a", encoding="utf-8") as fh:
            fh.write("printf Welcome\n")
    runner = Ssh("the build box", "me@box", claude=PROGRAM, ssh=STAND_IN)
    assert runner.probe()[1] == "0.0.0 (stand-in)"
    assert Assistant(runner, timeout=10).turn(FEATURE, "x").calls


def test_no_ssh_here():
    with pytest.raises(AssistantError, match="no ssh program") as caught:
        Assistant(Ssh("the build box", "box", claude=PROGRAM, ssh=("no-such-ssh",))).turn(FEATURE, "x")
    assert "OpenSSH" in caught.value.fix


# -- a real connection ------------------------------------------------------------------
@pytest.fixture
def sshd(tmp_path):
    """A real sshd for this account, on this computer only: the command line that reaches it."""
    server = shutil.which("sshd") or shutil.which("sshd", path="/usr/sbin:/usr/local/sbin")
    keygen = shutil.which("ssh-keygen")
    if os.name == "nt" or not (server and keygen and shutil.which("ssh")):
        if os.environ.get("SZUI_REQUIRE_SSHD"):
            pytest.fail("SZUI_REQUIRE_SSHD is set but there is no sshd here")
        pytest.skip("no sshd here")
    for key in ("host", "mine"):
        subprocess.run([keygen, "-q", "-t", "ed25519", "-N", "", "-f", str(tmp_path / key)], check=True)
    shutil.copy(tmp_path / "mine.pub", tmp_path / "authorized")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    config = tmp_path / "sshd_config"
    config.write_text(f"Port {port}\nListenAddress 127.0.0.1\nHostKey {tmp_path / 'host'}\nPidFile none\n"
                      f"AuthorizedKeysFile {tmp_path / 'authorized'}\nStrictModes no\nPasswordAuthentication no\n"
                      f"KbdInteractiveAuthentication no\nUsePAM no\n", encoding="utf-8")
    if os.geteuid() == 0:
        Path("/run/sshd").mkdir(exist_ok=True)
    log = (tmp_path / "sshd.log").open("w")
    process = subprocess.Popen([server, "-D", "-e", "-f", str(config)], stderr=log)

    def listening():
        with socket.socket() as probe:
            return probe.connect_ex(("127.0.0.1", port)) == 0

    client = ("ssh", "-F", "none", "-p", str(port), "-i", str(tmp_path / "mine"), "-o", "IdentitiesOnly=yes",
              "-o", f"UserKnownHostsFile={tmp_path / 'known'}")
    try:
        assert wait_for(listening), "sshd did not start"
        yield client
    finally:
        process.terminate()
        process.wait()
        log.close()


def over(client, program: Path, accept: str = "accept-new") -> Assistant:
    return Assistant(Ssh("the build box", f"{getpass.getuser()}@127.0.0.1", claude=str(program),
                         ssh=(*client, "-o", f"StrictHostKeyChecking={accept}")))


def far_program(tmp_path, **env: str) -> Path:
    """`claude` for the account sshd logs in to, which is this one, so its profile is left alone."""
    env = {"STUB_LOG": str(tmp_path / "stub.json"), "STUB_PID": str(tmp_path / "stub.pid"), **env}
    program = tmp_path / PROGRAM
    stub = Path(__file__).with_name("stub_claude.py")
    program.write_text("#!/bin/sh\n" + "".join(f"export {k}={shlex.quote(v)}\n" for k, v in env.items())
                       + f'exec "{sys.executable}" -I "{stub}" "$@"\n', encoding="utf-8")
    program.chmod(0o755)
    return program


def test_a_turn_over_a_real_connection(sshd, tmp_path):
    program = far_program(tmp_path)
    with pytest.raises(AssistantError, match="host key is not known here"):
        over(sshd, program, accept="yes").turn(FEATURE, "x")
    turn = over(sshd, program).turn(Feature("draft", FEATURE.instructions, [TOOL], "The idea.\n" * 20_000), "Refine it")
    assert turn.calls == [Call("propose_items", {"title": "Refine with an agent"})]
    assert f"--system-prompt={FEATURE.instructions}" in seen(tmp_path)["argv"]


def test_a_dropped_connection_ends_the_far_program(sshd, tmp_path, monkeypatch):
    program, pid = far_program(tmp_path, STUB_HANG="1"), tmp_path / "stub.pid"
    started = []
    connect = process.ProcessTransport.connect

    async def remember(self):
        await connect(self)
        started.append(self._process)

    monkeypatch.setattr(process.ProcessTransport, "connect", remember)

    def drop():
        assert wait_for(pid.exists)
        started[0].kill()

    threading.Thread(target=drop, daemon=True).start()
    with pytest.raises(AssistantError, match="connection to the build box was lost"):
        over(sshd, program).turn(FEATURE, "x")
    assert wait_for(lambda: not alive(int(pid.read_text(encoding="utf-8"))))


def test_the_persons_own_connections_are_left_alone(sshd, tmp_path):
    """With ControlMaster in their SSH config, ours would become the one their terminals share, and end with us."""
    with tempfile.TemporaryDirectory() as short:  # a socket's path has to be short
        socket_path = Path(short) / "s"
        config = tmp_path / "ssh_config"
        config.write_text(f"ControlMaster auto\nControlPath {socket_path}\nControlPersist 30\n", encoding="utf-8")
        client = tuple(str(config) if part == "none" else part for part in sshd)
        try:
            assert over(client, far_program(tmp_path)).turn(FEATURE, "x").calls
            assert not socket_path.exists()
        finally:
            if socket_path.exists():
                subprocess.run([*client, "-O", "exit", "127.0.0.1"], check=False, capture_output=True)


def test_a_refused_key_over_a_real_connection(sshd, tmp_path):
    (tmp_path / "authorized").write_text("", encoding="utf-8")
    with pytest.raises(AssistantError, match="did not accept an SSH key"):
        over(sshd, far_program(tmp_path)).turn(FEATURE, "x")
