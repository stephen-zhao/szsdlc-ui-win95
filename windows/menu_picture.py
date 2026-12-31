"""One-off for the pull request: a picture of the tray's real menu, printed as base64."""
import base64, ctypes, io, sys, tempfile, threading, time
from ctypes import wintypes
from pathlib import Path
from PIL import ImageGrab
from pystray._util import win32
from szsdlc_ui_win95 import tray

class Agents:
    state = "On: build box"
    def edit(self): pass
    def check(self): pass

stop = threading.Event(); server = threading.Thread(target=stop.wait, daemon=True); server.start()
tray.installed_szsdlc = lambda: None
tr = tray.Tray("http://here/", stop.set, Path(tempfile.mkdtemp()) / "told", Agents())
u = ctypes.WinDLL("user32")
def key(code):
    u.keybd_event(code, 0, 0, 0); u.keybd_event(code, 0, 2, 0); time.sleep(0.5)
def drive():
    while not tr._icon: time.sleep(0.05)
    time.sleep(1); u.SetCursorPos(700, 500)
    u.PostMessageW(wintypes.HWND(tr._icon._hwnd), win32.WM_NOTIFY, 0, win32.WM_RBUTTONUP)
    time.sleep(1.5); key(0x28); key(0x28); key(0x27); time.sleep(0.7)
    out = io.BytesIO(); ImageGrab.grab((380, 300, 980, 520)).save(out, "PNG")
    print("PICTURE " + base64.b64encode(out.getvalue()).decode(), flush=True)
    key(0x1B); key(0x1B); stop.set()
threading.Thread(target=drive, daemon=True).start()
tr.run(server)
