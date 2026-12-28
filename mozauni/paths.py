"""Where config, logs, and the sibling projects live.

A normal launch reads ``moza-lights`` and ``moza-ctrl`` next to this project.
A frozen exe reads the copies PyInstaller unpacked, and writes config next to
the exe so settings survive updates.
"""

from __future__ import annotations

import os
import shutil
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
        project = _dev_project()
        if project is not None:
            live = project.parent / "moza-lights"
            if (live / "moza" / "__init__.py").is_file():
                return live
        return _bundle_root() / "vendor" / "moza-lights"
    return Path(__file__).resolve().parents[2] / "moza-lights"


def _dev_project() -> Path | None:
    """The moza-uni checkout, when this exe is the one built into its dist folder."""
    exe_dir = Path(sys.executable).resolve().parent
    project = exe_dir.parent
    if (project / "mozauni" / "__init__.py").is_file():
        return project
    return None


def ctrl_root() -> Path:
    if frozen():
        return _bundle_root() / "vendor" / "moza-ctrl"
    return Path(__file__).resolve().parents[2] / "moza-ctrl"


def tinypedal_source_root() -> Path:
    """The TinyPedal package shipped inside Uni.

    A frozen exe reads the copy unpacked next to the bootloader. A source
    launch reads ``vendor/TinyPedal`` in this repo. ``TINYPEDAL_HOME`` still
    wins when it points at a checkout.
    """
    override = os.environ.get("TINYPEDAL_HOME")
    if override and (Path(override) / "tinypedal" / "__init__.py").is_file():
        return Path(override)
    if frozen():
        project = _dev_project()
        if project is not None:
            live = project / "vendor" / "TinyPedal"
            if (live / "tinypedal" / "__init__.py").is_file():
                return live
        bundled = _bundle_root() / "vendor" / "TinyPedal"
        if (bundled / "tinypedal" / "__init__.py").is_file():
            return bundled
    local = Path(__file__).resolve().parents[1] / "vendor" / "TinyPedal"
    if (local / "tinypedal" / "__init__.py").is_file():
        return local
    return Path(__file__).resolve().parents[2] / "TinyPedal"


def tinypedal_data_root() -> Path:
    """Overlay positions, presets, and TinyPedal's own config.

    This lives with Uni's config, not in a separate TinyPedal install. The
    first call copies an existing Desktop layout and the AppData config in
    when those files are not here yet.
    """
    override = os.environ.get("TINYPEDAL_HOME")
    if override and (Path(override) / "settings" / "default.json").is_file():
        return Path(override)
    root = _tinypedal_data_dir()
    seed_tinypedal_data(root)
    return root


def _tinypedal_data_dir() -> Path:
    """Writable TinyPedal data, shared by a source launch and this repo's exe."""
    if frozen():
        exe_dir = Path(sys.executable).resolve().parent
        project = exe_dir.parent
        if (project / "mozauni" / "__init__.py").is_file():
            return project / "config" / "tinypedal"
    return config_dir() / "tinypedal"


_TINYPEDAL_LAYOUT_DIRS = (
    "deltabest",
    "trackmap",
    "pacenotes",
    "tracknotes",
    "checkpoints",
    "carsetups",
    "brandlogo",
)


def seed_tinypedal_data(
    dest: Path,
    legacy: Path | None = None,
    appdata: Path | None = None,
) -> None:
    """Copy a previous TinyPedal install into ``dest`` without overwriting it."""
    dest.mkdir(parents=True, exist_ok=True)
    legacy = Path.home() / "Desktop" / "TinyPedal" if legacy is None else legacy
    if legacy.is_dir() and legacy.resolve() != dest.resolve():
        preset = legacy / "settings" / "default.json"
        if preset.is_file() and not (dest / "settings" / "default.json").is_file():
            _copy_tree(legacy / "settings", dest / "settings")
        for name in _TINYPEDAL_LAYOUT_DIRS:
            source = legacy / name
            target = dest / name
            if source.is_dir() and not target.exists():
                _copy_tree(source, target)
    if appdata is None:
        base = os.environ.get("APPDATA", "")
        appdata = Path(base) / "TinyPedal" if base else dest
    if appdata.is_dir() and appdata.resolve() != dest.resolve():
        for name in ("config.json", "shortcuts.json"):
            source = appdata / name
            target = dest / name
            if source.is_file() and not target.exists():
                shutil.copy2(source, target)


def _copy_tree(source: Path, target: Path) -> None:
    shutil.copytree(
        source,
        target,
        dirs_exist_ok=True,
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo", "*.backup-*"),
    )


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
