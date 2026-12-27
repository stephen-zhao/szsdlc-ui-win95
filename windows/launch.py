"""What the bundled program runs: the desktop launcher, after one repair to its process."""

import sys

from szsdlc_ui_win95 import desktop

if sys.platform == "win32":
    # PyInstaller's bootloader puts the bundle first when Windows looks for DLLs,
    # and every program started from here inherits that: git would load this
    # app's libraries instead of its own. So load what the app needs, then undo it
    # (PyInstaller: "Launching External Programs from the Frozen Application").
    import ctypes

    import PIL.Image  # noqa: F401
    import pystray  # noqa: F401
    import uvicorn  # noqa: F401

    ctypes.windll.kernel32.SetDllDirectoryW(None)

sys.exit(desktop.main())
