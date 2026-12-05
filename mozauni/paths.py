"""Where config, logs, and the sibling projects live.

A normal launch reads ``moza-lights`` and ``moza-ctrl`` next to this project.
A frozen exe reads the copies PyInstaller unpacked, and writes config next to
the exe so settings survive updates.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path


def frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def app_home() -> Path:
    """Writable directory: next to the exe, or the moza-uni project root."""
    override = os.environ.get("MOZA_UNI_HOME")
    if override:
        return Path(override)
    if frozen():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[1]


def config_dir() -> Path:
    return app_home() / "config"


def log_path() -> Path:
    return app_home() / "moza-uni.log"


def _bundle_root() -> Path:
    return Path(getattr(sys, "_MEIPASS", app_home()))


def bundled_config_dir() -> Path:
    if frozen():
        return _bundle_root() / "config"
    return Path(__file__).resolve().parents[1] / "config"


def lights_root() -> Path:
    if frozen():
        return _bundle_root() / "vendor" / "moza-lights"
    return Path(__file__).resolve().parents[2] / "moza-lights"


def ctrl_root() -> Path:
    if frozen():
        return _bundle_root() / "vendor" / "moza-ctrl"
    return Path(__file__).resolve().parents[2] / "moza-ctrl"


def tinypedal_source_root() -> Path:
    """The TinyPedal package Uni imports. It is not launched as its own program."""
    override = os.environ.get("TINYPEDAL_HOME")
    if override and (Path(override) / "tinypedal" / "__init__.py").is_file():
        return Path(override)
    if frozen():
        bundled = _bundle_root() / "vendor" / "TinyPedal"
        if (bundled / "tinypedal" / "__init__.py").is_file():
            return bundled
    return Path(__file__).resolve().parents[2] / "TinyPedal"


def tinypedal_data_root() -> Path:
    """Where overlay positions and the preset already live.

    The desktop install keeps the layouts you dragged into place. The source
    checkout is used when that folder is not there.
    """
    override = os.environ.get("TINYPEDAL_HOME")
    if override and (Path(override) / "settings" / "default.json").is_file():
        return Path(override)
    desktop = Path.home() / "Desktop" / "TinyPedal"
    if (desktop / "settings" / "default.json").is_file():
        return desktop
    return tinypedal_source_root()


def modules_dir() -> Path:
    """Folders such as ``modules/lmu-buttons``, each with its own ``module.py``."""
    if frozen():
        return _bundle_root() / "modules"
    return Path(__file__).resolve().parents[1] / "modules"


def ensure_import_paths() -> None:
    """Put both projects on ``sys.path`` so their packages import as usual."""
    for root in (str(lights_root()), str(ctrl_root())):
        if root not in sys.path:
            sys.path.insert(0, root)
