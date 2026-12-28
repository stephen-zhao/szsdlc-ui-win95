"""Ship pystray as plain source files, not inside the program's archive.

It is LGPL-3.0: whoever has the app may replace pystray with their own version,
and in the bundle's `_internal/pystray/` they can.
"""

from PyInstaller.utils.hooks import collect_submodules

hiddenimports = collect_submodules("pystray")
module_collection_mode = "py"
