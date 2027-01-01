"""WI-0081: the tray icon. pystray is stood in for: a click cannot be made in a test, but its actions can be called."""

from __future__ import annotations

import subprocess
import sys
import threading
import types

import pytest
import szsdlc

from szsdlc_ui_win95 import __version__, tray

OTHER = "9.9.9"


@pytest.fixture
def icons(monkeypatch):
    """pystray and Pillow, stood in for as pystray's Windows backend behaves; yields the icons made."""
    made: list = []

    class Icon:
        def __init__(self, name, image, title, menu):
            self.image, self.title, self.menu = image, title, menu
            self.visible, self.notes, self.updates, self._stop = False, [], 0, threading.Event()
            made.append(self)

        def run(self, setup):
            thread = threading.Thread(target=setup, args=(self,), daemon=True)
            thread.start()
            assert self._stop.wait(20), "the icon was never stopped"
            thread.join(5)

        def stop(self):
            self._stop.set()

        def notify(self, message, title=None):
            assert self.visible and len(message) < 256, "Windows shows neither"
            self.notes.append(message)

        def update_menu(self):
            self.updates += 1

    def item(text, action, default=False, enabled=True):
        return types.SimpleNamespace(text=text, action=action, default=default, enabled=enabled)

    def menu(*items):
        return items
    menu.SEPARATOR = types.SimpleNamespace(text="-")

    class Image:
        def __enter__(self): return self
        def __exit__(self, *exc): return False
        def load(self): pass

    monkeypatch.setitem(sys.modules, "pystray", types.SimpleNamespace(Icon=Icon, Menu=menu, MenuItem=item))
    images = types.SimpleNamespace(open=lambda path: Image())
    monkeypatch.setitem(sys.modules, "PIL", types.SimpleNamespace(Image=images))
    return made


@pytest.fixture
def server():
    """A stand-in server thread, running until its event is set."""
    stop = threading.Event()
    thread = threading.Thread(target=stop.wait, daemon=True)
    thread.start()
    yield thread, stop
    stop.set()


def shown(made, tr, thread):
    """Run the tray as `desktop` does, on a thread of its own; returns that thread and the icon."""
    runner = threading.Thread(target=tr.run, args=(thread,), daemon=True)
    runner.start()
    for _ in range(200):
        if made and made[0].visible:
            break
        threading.Event().wait(0.02)
    return runner, made[0]


def test_the_menu_opens_shows_about_and_quits(icons, server, tmp_path, monkeypatch):
    thread, stop = server
    opened, boxes, boxed = [], [], threading.Event()
    monkeypatch.setattr(tray.webbrowser, "open", opened.append)
    monkeypatch.setattr(tray, "installed_szsdlc", lambda: None)
    monkeypatch.setattr(tray, "message_box", lambda text: (boxes.append(text), boxed.set()))
    runner, icon = shown(icons, tray.Tray("http://here/", stop.set, tmp_path / "told"), thread)
    items = {i.text: i for i in icon.menu}
    assert list(items) == ["Open", "About", "-", "Quit"]
    assert [t for t, i in items.items() if getattr(i, "default", False)] == ["Open"]  # what a left click does
    items["Open"].action(icon, items["Open"])
    assert opened == ["http://here/"]
    items["About"].action(icon, items["About"])
    assert boxed.wait(5) and __version__ in boxes[0] and szsdlc.__version__ in boxes[0]
    assert runner.is_alive()
    items["Quit"].action(icon, items["Quit"])  # stops the server, whose end takes the icon away
    runner.join(5)
    assert not thread.is_alive() and not runner.is_alive()


class Agents:
    """What the tray needs of `AgentSetup`."""

    def __init__(self):
        self.state, self.did = "Off", []

    def edit(self):
        self.did.append("edit")

    def check(self):
        self.did.append("check")


def test_the_menu_says_how_agentic_actions_are_and_changes_them(icons, server, tmp_path, monkeypatch):
    thread, stop = server
    opened = []
    monkeypatch.setattr(tray.webbrowser, "open", opened.append)
    monkeypatch.setattr(tray, "installed_szsdlc", lambda: None)
    agents = Agents()
    tr = tray.Tray("http://here/", stop.set, tmp_path / "told", agents)
    agents.on_change("Too early to show. " + "x" * 300)
    runner, icon = shown(icons, tr, thread)
    for _ in range(100):
        if icon.notes:
            break
        threading.Event().wait(0.02)
    assert len(icon.notes) == 1 and icon.notes[0].startswith("Too early to show.")

    sub = next(i for i in icon.menu if i.text == "✦ Agentic actions").action
    assert not sub[0].enabled and sub[0].text(None) == "Off"
    items = {i.text: i for i in sub[1:]}
    items["Settings…"].action(icon, None)
    items["Check and turn on…"].action(icon, None)
    assert agents.did == ["edit", "check"]

    before, agents.state = icon.updates, "On: the build box"
    agents.on_change(None)
    assert icon.updates == before + 1 and sub[0].text(None) == "On: the build box" and len(icon.notes) == 1
    agents.on_change("Something is wrong")
    assert icon.notes[-1] == "Something is wrong"
    agents.on_ready()
    assert opened == ["http://here/"]
    stop.set()
    runner.join(5)


def test_another_szsdlc_version_is_told_once(icons, tmp_path, monkeypatch):
    told, version = tmp_path / "told", [OTHER]
    monkeypatch.setattr(tray, "installed_szsdlc", lambda: version[0])

    def launch():
        icons.clear()
        stop = threading.Event()
        thread = threading.Thread(target=stop.wait, daemon=True)
        thread.start()
        tr = tray.Tray("http://here/", stop.set, told)
        runner = threading.Thread(target=tr.run, args=(thread,), daemon=True)
        runner.start()
        threading.Event().wait(0.3)
        stop.set()
        runner.join(5)
        return icons[0].notes

    notes = launch()
    assert len(notes) == 1 and OTHER in notes[0] and szsdlc.__version__ in notes[0]
    assert len(notes[0]) < 256  # Windows cuts a longer one
    assert launch() == []
    version[0] = "8.8.8"  # another mismatch is news again
    assert len(launch()) == 1
    version[0] = szsdlc.__version__
    assert launch() == []
    version[0] = "8.8.8"  # and so is one that came back
    assert len(launch()) == 1


def test_about_says_which_szsdlc_is_which():
    assert "not installed" in tray.about(None) and "stale" not in tray.about(None)
    assert "stale" not in tray.about(szsdlc.__version__)
    assert OTHER in tray.about(OTHER) and "stale" in tray.about(OTHER)


@pytest.mark.parametrize("out, code, version", [
    ("0.2.29\n", 0, "0.2.29"), ("szsdlc 1.2.3rc1\n", 0, "1.2.3rc1"), ("", 0, None), ("0.2.29\n", 1, None)])
def test_the_installed_version_is_read_from_the_command(monkeypatch, out, code, version):
    monkeypatch.setattr(tray.shutil, "which", lambda name: "/bin/szsdlc")
    monkeypatch.setattr(tray.subprocess, "run",
                        lambda cmd, **kw: subprocess.CompletedProcess(cmd, code, stdout=out, stderr=""))
    assert tray.installed_szsdlc() == version


def test_no_command_or_a_broken_one_is_no_version(monkeypatch):
    monkeypatch.setattr(tray.shutil, "which", lambda name: None)
    assert tray.installed_szsdlc() is None

    def broken(*args, **kwargs):
        raise subprocess.TimeoutExpired("szsdlc", 20)
    monkeypatch.setattr(tray.shutil, "which", lambda name: "/bin/szsdlc")
    monkeypatch.setattr(tray.subprocess, "run", broken)
    assert tray.installed_szsdlc() is None


def test_a_pystray_that_fails_to_load_does_not_stop_the_viewer(server, tmp_path, monkeypatch, capsys):
    """It picks its backend while loading, so more than ImportError can come out of the import."""
    (tmp_path / "pystray.py").write_text("raise RuntimeError('no display')", encoding="utf-8")
    monkeypatch.delitem(sys.modules, "pystray", raising=False)
    monkeypatch.syspath_prepend(tmp_path)
    assert tray.Tray("http://here/", lambda: None, tmp_path / "told").run(server[0]) is False
    assert "no display" in capsys.readouterr().err


def test_without_pystray_there_is_no_tray(server, tmp_path, monkeypatch):
    monkeypatch.setitem(sys.modules, "pystray", None)  # importing it fails
    assert tray.Tray("http://here/", lambda: None, tmp_path / "told").run(server[0]) is False


def test_an_icon_that_cannot_be_shown_does_not_stop_the_viewer(icons, server, tmp_path, monkeypatch, capsys):
    def refuse(self, setup):
        raise OSError("no taskbar")
    monkeypatch.setattr(sys.modules["pystray"].Icon, "run", refuse)
    assert tray.Tray("http://here/", lambda: None, tmp_path / "told").run(server[0]) is False
    assert server[0].is_alive() and "no taskbar" in capsys.readouterr().err


def test_the_icon_ships_with_the_package():
    assert tray.ICON.read_bytes()[:4] == b"\x00\x00\x01\x00"  # an .ico file


@pytest.mark.skipif(sys.platform != "win32", reason="the menu is Windows' own")
def test_the_real_menu_on_windows(server, tmp_path, monkeypatch):
    """What Windows is given to draw, and that choosing an item does what it says."""
    pytest.importorskip("pystray")
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32")
    user32.GetMenuStringW.argtypes = [wintypes.HMENU, wintypes.UINT, wintypes.LPWSTR, ctypes.c_int, wintypes.UINT]
    user32.GetMenuState.argtypes = [wintypes.HMENU, wintypes.UINT, wintypes.UINT]
    user32.GetMenuItemID.argtypes = [wintypes.HMENU, ctypes.c_int]
    user32.GetSubMenu.argtypes, user32.GetSubMenu.restype = [wintypes.HMENU, ctypes.c_int], wintypes.HMENU
    by_position, disabled = 0x400, 0x3

    def items(menu) -> list[str]:
        text = ctypes.create_unicode_buffer(100)
        return [text.value if user32.GetMenuStringW(menu, i, text, 100, by_position) else "-"
                for i in range(user32.GetMenuItemCount(wintypes.HMENU(menu)))]

    thread, stop = server
    monkeypatch.setattr(tray, "installed_szsdlc", lambda: None)
    agents = Agents()
    tr = tray.Tray("http://here/", stop.set, tmp_path / "told", agents)
    done: list = []

    def wait_until(true) -> bool:
        return any(true() or threading.Event().wait(0.05) for _ in range(100))

    def drive():
        try:
            for _ in range(500):
                if tr._icon:
                    break
                threading.Event().wait(0.02)
            icon = tr._icon
            assert items(icon._menu_handle[0]) == ["Open", "✦ Agentic actions", "About", "-", "Quit"]
            sub = user32.GetSubMenu(icon._menu_handle[0], 1)
            assert items(sub) == ["Off", "-", "Settings…", "Check and turn on…"]
            assert user32.GetMenuState(sub, 0, by_position) & disabled
            for position in (2, 3):
                icon._menu_handle[1][user32.GetMenuItemID(sub, position) - 1](icon)
                sub = user32.GetSubMenu(icon._menu_handle[0], 1)  # drawn anew after each choice
            assert agents.did == ["edit", "check"]
            agents.state = "On: the build box"
            agents.on_change("Agentic actions are off")
            assert items(user32.GetSubMenu(icon._menu_handle[0], 1))[0] == "On: the build box"
            # A check that ends while the menu is open: pystray then replaces the menu under it.
            from pystray._util import win32
            user32.FindWindowW.argtypes, user32.FindWindowW.restype = [wintypes.LPCWSTR] * 2, wintypes.HWND
            user32.PostMessageW(wintypes.HWND(icon._hwnd), win32.WM_NOTIFY, 0, win32.WM_RBUTTONUP)
            assert wait_until(lambda: user32.FindWindowW("#32768", None)), "the menu did not open"
            agents.state = "Off"
            agents.on_change(None)
            for _ in range(2):
                user32.keybd_event(0x1B, 0, 0, 0)
                user32.keybd_event(0x1B, 0, 2, 0)
                threading.Event().wait(0.3)
            assert wait_until(lambda: not user32.FindWindowW("#32768", None)), "the menu did not close"
            user32.PostMessageW(wintypes.HWND(icon._hwnd), win32.WM_NOTIFY, 0, win32.WM_RBUTTONUP)
            assert wait_until(lambda: user32.FindWindowW("#32768", None)), "the menu did not open again"
            assert items(user32.GetSubMenu(icon._menu_handle[0], 1))[0] == "Off"
            user32.keybd_event(0x1B, 0, 0, 0)
            user32.keybd_event(0x1B, 0, 2, 0)
            assert wait_until(lambda: not user32.FindWindowW("#32768", None))
            assert agents.did == ["edit", "check"], "nothing was chosen by it"
            done.append(None)
        except BaseException as err:  # noqa: BLE001 - told on the test's own thread
            done.append(err)
        finally:
            stop.set()

    threading.Thread(target=drive, daemon=True).start()
    assert tr.run(thread) is True  # the icon needs this thread
    if done[0] is not None:
        raise done[0]
