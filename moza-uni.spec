# -*- mode: python ; coding: utf-8 -*-
# Single-file windowed build. The two sibling projects are unpacked next to
# the bootloader and imported from there, so each module still runs its own code.

import os
from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_data_files, collect_dynamic_libs

ROOT = Path(SPECPATH)
PROJECTS = ROOT.parent


def collect_tree(src: Path, dest_root: str):
    skip_dirs = {".git", "__pycache__", "captures", "docs", "tests", ".pytest_cache"}
    items = []
    for dirpath, dirnames, filenames in os.walk(src):
        dirnames[:] = [d for d in dirnames if d not in skip_dirs and not d.startswith(".")]
        for name in filenames:
            if not name.endswith((".py", ".json", ".txt")):
                continue
            full = Path(dirpath) / name
            rel_parent = full.relative_to(src).parent.as_posix()
            dest = dest_root if rel_parent == "." else f"{dest_root}/{rel_parent}"
            items.append((str(full), dest))
    return items


def collect_named(src: Path, dest_root: str, suffixes: tuple[str, ...]):
    items = []
    if not src.is_dir():
        return items
    for dirpath, dirnames, filenames in os.walk(src):
        dirnames[:] = [d for d in dirnames if d not in {".git", "__pycache__"} and not d.startswith(".")]
        for name in filenames:
            if not name.lower().endswith(suffixes):
                continue
            full = Path(dirpath) / name
            rel_parent = full.relative_to(src).parent.as_posix()
            dest = dest_root if rel_parent == "." else f"{dest_root}/{rel_parent}"
            items.append((str(full), dest))
    return items


datas = []
datas += collect_tree(ROOT / "modules", "modules")
datas += collect_tree(PROJECTS / "moza-lights", "vendor/moza-lights")
datas += collect_tree(PROJECTS / "moza-ctrl", "vendor/moza-ctrl")
_tp = ROOT / "vendor" / "TinyPedal"
if not (_tp / "tinypedal" / "__init__.py").is_file():
    _tp = PROJECTS / "TinyPedal"
datas += collect_tree(_tp, "vendor/TinyPedal")
datas += collect_named(_tp / "images", "vendor/TinyPedal/images", (".png", ".ico"))
for name in ("host.json", "lights.json", "ctrl.json", "media.json"):
    datas.append((str(ROOT / "config" / name), "config"))

binaries = []
try:
    binaries += collect_dynamic_libs("sdl2dll")
    datas += collect_data_files("sdl2dll")
except Exception:
    pass

hiddenimports = [
    "serial",
    "serial.tools",
    "serial.tools.list_ports",
    "sdl2",
    "sdl2.ext",
    "sdl2dll",
    "pystray",
    "pystray._win32",
    "PIL",
    "PIL.Image",
    "PIL.ImageDraw",
    "pycaw",
    "pycaw.pycaw",
    "winsound",
    "comtypes",
    "comtypes.client",
    "comtypes.gen.SpeechLib",
    "comtypes.gen._C866CA3A_32F7_11D2_9602_00C04F8EE628_0_5_4",
    "pyaccsharedmemory",
    "customtkinter",
    "darkdetect",
    "psutil",
    "PySide6",
    "PySide6.QtCore",
    "PySide6.QtGui",
    "PySide6.QtWidgets",
    "PySide6.QtMultimedia",
    # Dynamically loaded modules/ import these; Analysis does not see them.
    "mozauni.session_profile",
    "mozauni.telemetry",
    "mozauni.hostconfig",
    "mozauni.paths",
    "mozauni.loader",
    "mozauni.rotary",
]
try:
    pyside_datas, pyside_bins, pyside_hidden = collect_all("PySide6")
    datas += pyside_datas
    binaries += pyside_bins
    hiddenimports += pyside_hidden
except Exception:
    pass
try:
    ctk_datas, ctk_bins, ctk_hidden = collect_all("customtkinter")
    datas += ctk_datas
    binaries += ctk_bins
    hiddenimports += ctk_hidden
except Exception:
    pass

a = Analysis(
    [str(ROOT / "entry.py")],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["pytest", "matplotlib", "numpy", "pandas"],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    name="moza-uni",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
)
