"""WI-0081: the viewer as a desktop app. No console, one copy at a time, and a clean way to stop it."""

from __future__ import annotations

import json
import os
import socket
import struct
import subprocess
import sys
import threading

import pytest

from conftest import szsdlc
from test_server import call
from szsdlc_ui_win95 import desktop
from szsdlc_ui_win95.registry import Registry
from szsdlc_ui_win95.server import make_server
from szsdlc_ui_win95.web.server import Server


@pytest.fixture
def folder(tmp_path, monkeypatch):
    """The app's per-user folder, away from this machine's own; and any free port."""
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    monkeypatch.setattr(desktop, "PORT", 0)
    monkeypatch.setattr(desktop, "START_TIMEOUT", 10)
    monkeypatch.setattr(desktop, "STOP_TIMEOUT", 10)
    path = desktop.data_dir()
    path.mkdir(parents=True)
    return path


@pytest.fixture
def browsed(monkeypatch):
    """The addresses a browser was opened at."""
    urls: list[str] = []
    monkeypatch.setattr(desktop.webbrowser, "open", urls.append)
    return urls


@pytest.fixture
def running(folder, browsed):
    """A copy running in this process; its exit code lands in the list yielded beside it."""
    codes: list[int] = []
    thread = threading.Thread(target=lambda: codes.append(desktop.main([])), daemon=True)
    thread.start()
    found = desktop.wait_for(lambda: desktop.Instance.read(folder), 10)
    assert found, "the copy did not start"
    yield found, codes, thread
    desktop.main(["--quit"])
    thread.join(10)


def test_a_launch_serves_and_opens_the_browser_at_it(running, folder, browsed):
    found, _, _ = running
    assert found.answers() and found.pid == os.getpid()
    assert desktop.wait_for(lambda: browsed, 5) == [found.url]


def test_a_second_launch_opens_the_browser_at_the_first(running, folder, browsed):
    found, _, _ = running
    desktop.wait_for(lambda: browsed, 5)
    assert desktop.main([]) == 0
    assert browsed == [found.url, found.url]
    assert desktop.Instance.read(folder) == found  # still the first copy
    assert desktop.main(["--no-browser"]) == 0 and len(browsed) == 2


def test_quit_stops_the_running_copy_and_leaves_nothing_behind(running, folder):
    found, codes, thread = running
    assert desktop.main(["--quit"]) == 0
    thread.join(10)
    assert codes == [0] and not found.answers()
    assert not desktop.Instance.file(folder).exists()
    assert desktop.main(["--quit"]) == 0  # nothing running is success


def test_a_crashed_copys_record_does_not_stop_the_next_launch(folder, browsed):
    desktop.Instance("http://127.0.0.1:9/", "gone", 1).write(folder)
    assert desktop.Instance.read(folder) is None  # recorded, but nothing answers
    thread = threading.Thread(target=desktop.main, args=([],), daemon=True)
    thread.start()
    try:
        assert desktop.wait_for(lambda: desktop.Instance.read(folder), 10)
    finally:
        assert desktop.main(["--quit"]) == 0
        thread.join(10)


def test_another_viewer_on_the_recorded_port_is_not_taken_for_this_one(folder):
    other = make_server(Registry(), port=0)
    thread = threading.Thread(target=other.serve_forever, daemon=True)
    thread.start()
    try:
        url = f"http://127.0.0.1:{other.server_port}/"
        desktop.Instance(url, "another-launch", 1).write(folder)
        assert desktop.Instance.read(folder) is None
        desktop.Instance(url, "", 1).write(folder)
        assert desktop.Instance.read(folder) is None  # an empty token matches nothing
        desktop.Instance(url, other.token, 1).write(folder)
        assert desktop.Instance.read(folder)
    finally:
        other.shutdown()
        other.server_close()


@pytest.mark.parametrize("text", ["", "not json", "[]", '{"url": "x"}'])
def test_a_damaged_record_is_no_copy(folder, text):
    desktop.Instance.file(folder).write_text(text, encoding="utf-8")
    assert desktop.Instance.read(folder) is None


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has no POSIX modes; %LOCALAPPDATA% is the user's own")
def test_the_record_is_readable_by_its_owner_alone(folder):
    desktop.Instance("http://127.0.0.1:9/", "secret", 1).write(folder)
    assert desktop.Instance.file(folder).stat().st_mode & 0o777 == 0o600


def test_a_copy_that_holds_the_lock_but_never_answers_is_reported(folder, browsed, monkeypatch, capsys):
    monkeypatch.setattr(desktop, "START_TIMEOUT", 0.2)
    monkeypatch.setattr(desktop, "STOP_TIMEOUT", 0.2)
    held = desktop.Lock(folder / "viewer.lock")
    assert held.acquire()
    try:
        assert desktop.main([]) == 1 and browsed == []
        assert "does not answer" in capsys.readouterr().err
        assert desktop.main(["--quit"]) == 1
        assert "did not stop" in capsys.readouterr().err
    finally:
        held.release()


def test_a_taken_port_falls_back_to_a_free_one(monkeypatch):
    first = make_server(Registry(), port=0)
    monkeypatch.setattr(desktop, "PORT", first.server_port)
    try:
        second = desktop.listen(Registry())
        assert second.server_port != first.server_port
        second.server_close()
    finally:
        first.server_close()


def test_without_a_console_output_goes_to_the_log(folder, monkeypatch):
    monkeypatch.setattr(sys, "stdout", None)
    monkeypatch.setattr(sys, "stderr", None)
    desktop.log_to_file(folder)
    print("hello")
    print("trouble", file=sys.stderr)
    sys.stdout.close()
    assert (folder / "viewer.log").read_text(encoding="utf-8") == "hello\ntrouble\n"


def test_a_long_log_starts_over(folder, monkeypatch):
    (folder / "viewer.log").write_text("x" * (desktop.LOG_LIMIT + 1), encoding="utf-8")
    monkeypatch.setattr(sys, "stdout", None)
    monkeypatch.setattr(sys, "stderr", None)
    desktop.log_to_file(folder)
    print("new")
    sys.stdout.close()
    assert (folder / "viewer.log").read_text(encoding="utf-8") == "new\n"


def test_quit_needs_the_launch_token_and_a_launcher_that_allows_it():
    for can_quit, expected in ((True, 200), (False, 404)):
        server = make_server(Registry(), port=0, can_quit=can_quit)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            assert call(server, "POST", "/api/quit", {})[0] == 403  # no token
            token = {"X-Viewer-Token": server.token}
            assert call(server, "POST", "/api/quit", {}, {**token, "Origin": "http://evil.example"})[0] == 403
            assert thread.is_alive()
            assert call(server, "POST", "/api/quit", {}, token)[0] == expected
            thread.join(10 if can_quit else 0.3)
            assert thread.is_alive() is not can_quit
        finally:
            server.shutdown()
            server.server_close()


def test_the_server_outlives_a_connection_dropped_before_it_is_accepted(caplog):
    """Windows' usual event loop then stopped accepting any, and left a traceback in the app's log (WI-0165)."""
    busy, dropped = threading.Event(), threading.Event()

    async def app(scope, receive, send):
        if scope["path"] == "/busy":
            busy.set()
            dropped.wait(10)  # holds up the whole server, as work in its loop would
        await send({"type": "http.response.start", "status": 200, "headers": [(b"content-length", b"0")]})
        await send({"type": "http.response.body"})

    server = Server(app, "127.0.0.1", 0, token="")
    serving = threading.Thread(target=server.serve_forever, daemon=True)
    serving.start()
    holding = threading.Thread(target=call, args=(server, "GET", "/busy"))
    holding.start()
    try:
        assert busy.wait(10)
        for _ in range(3):
            with socket.create_connection(("127.0.0.1", server.server_port), timeout=10) as browser:
                reset_on_close = struct.pack("hh" if sys.platform == "win32" else "ii", 1, 0)
                browser.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, reset_on_close)
        dropped.set()
        holding.join(10)
        assert call(server, "GET", "/")[0] == 200
        assert [record.getMessage() for record in caplog.records if record.name == "asyncio"] == []
    finally:
        dropped.set()
        server.shutdown()
        serving.join(10)
        server.server_close()


def test_two_processes_end_to_end(tmp_path):
    """A real launch, a second one, and a quit, each its own process: the lock is the operating system's."""
    project = tmp_path / "proj"
    project.mkdir()
    szsdlc(project, "init")  # recorded by szsdlc, so the launch opens it
    env = {**os.environ, "LOCALAPPDATA": str(tmp_path / "local")}
    folder = tmp_path / "local" / desktop.APP

    def launch(*args, **kwargs):
        return subprocess.Popen([sys.executable, "-m", "szsdlc_ui_win95.desktop", *args], env=env, cwd=tmp_path,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, **kwargs)

    first = launch("--no-browser")
    try:
        found = desktop.wait_for(lambda: desktop.Instance.read(folder), 60)
        assert found
        if sys.platform != "win32":  # there, a virtual environment's python.exe starts the real one as a child
            assert found.pid == first.pid
        with desktop._local.open(f"{found.url}api/projects", timeout=10) as r:
            assert [p["name"] for p in json.load(r)] == ["proj"]
        second = launch("--no-browser")
        out, _ = second.communicate(timeout=60)
        assert second.returncode == 0 and f"already running at {found.url}" in out
        assert first.poll() is None
        stop = launch("--quit")
        assert stop.wait(timeout=60) == 0
        assert first.wait(timeout=10) == 0
    finally:
        first.kill()
        first.communicate()
