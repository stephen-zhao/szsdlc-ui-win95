# The desktop app as one folder: Python, szsdlc and the viewer, with no console.
#
#   uv sync --no-dev --extra windows --extra agent --group installer
#   uv run --no-sync pyinstaller --noconfirm windows/szsdlc-ui-win95.spec
#
# writes dist/szsdlc-ui-win95/, which windows/installer.iss wraps. `--no-dev`
# matters: PyInstaller bundles whatever optional imports it finds installed,
# test tools included, and `licences.check` then stops the build. It builds on
# Linux too (without the tray), which is how to check what it carries.
import sys
from importlib import metadata
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

sys.path.insert(0, SPECPATH)
import licences

from szsdlc_ui_win95 import __version__

NAME = "szsdlc-ui-win95"
root = Path(SPECPATH).parent

carried = licences.distributions("zhaostephen-szsdlc-ui-win95", extras=("windows", "agent"))
carried["pyinstaller"] = metadata.distribution("pyinstaller")  # its bootloader is in the program

version = None
if sys.platform == "win32":
    # What Windows shows for the program: its properties, and who a notification is from.
    from PyInstaller.utils.win32.versioninfo import (FixedFileInfo, StringFileInfo, StringStruct, StringTable,
                                                     VarFileInfo, VarStruct, VSVersionInfo)
    numbers = (*map(int, __version__.split(".")), 0)
    version = VSVersionInfo(
        ffi=FixedFileInfo(filevers=numbers, prodvers=numbers),
        kids=[StringFileInfo([StringTable("040904B0", [
            StringStruct("FileDescription", "szsdlc Viewer"), StringStruct("ProductName", "szsdlc Viewer"),
            StringStruct("FileVersion", __version__), StringStruct("ProductVersion", __version__),
            StringStruct("OriginalFilename", f"{NAME}.exe"),
        ])]), VarFileInfo([VarStruct("Translation", [0x0409, 1200])])])

a = Analysis(
    [str(Path(SPECPATH) / "launch.py")],
    datas=[
        *collect_data_files("szsdlc_ui_win95"),  # the page and the icon
        *collect_data_files("szsdlc"),           # its defaults, schemas and templates
        *licences.collect(carried),
    ],
    hiddenimports=collect_submodules("szsdlc"),  # some are only imported when used
    hookspath=[str(Path(SPECPATH) / "hooks")],
    excludes=["tkinter", "setuptools", "pkg_resources", "_distutils_hack"],
)
licences.check([name for name, _, _ in (*a.pure, *a.binaries)], carried)
licences.leave_out_claude([name for name, _, _ in (*a.binaries, *a.datas)])
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts,
    exclude_binaries=True,
    name=NAME,
    icon=str(root / "src" / "szsdlc_ui_win95" / "icon.ico"),
    version=version,
    console=False,
    upx=False,  # packed programs are what virus scanners flag
)
COLLECT(exe, a.binaries, a.datas, name=NAME, upx=False)
