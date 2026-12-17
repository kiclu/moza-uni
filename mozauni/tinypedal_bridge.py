"""Read and write the overlay preset Uni draws itself.

The preset lives in Uni's config directory. The first read copies a Desktop
TinyPedal layout in so positions you already dragged stay put. Uni imports
the overlay code from its own vendor folder; it does not launch TinyPedal
as a second program.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from mozauni.paths import tinypedal_data_root, tinypedal_source_root

APIS = (
    "Le Mans Ultimate",
    "Assetto Corsa Competizione",
    "rFactor 2",
)

# Sections of the preset that are not overlays.
_RESERVED = {"preset", "overlay", "units", "pace_notes_playback"}


def preset_path(root: Path | None = None) -> Path:
    return (root or tinypedal_data_root()) / "settings" / "default.json"


def global_config_path(appdata: Path | None = None) -> Path:
    if appdata is not None:
        return appdata / "TinyPedal" / "config.json"
    return tinypedal_data_root() / "config.json"


def widget_names(root: Path | None = None) -> list[str]:
    """Overlay names. Source files win; a preset is the fallback."""
    root = root or tinypedal_source_root()
    names = _names_from_source(root)
    if not names:
        clone = tinypedal_source_root()
        if clone != root:
            names = _names_from_source(clone)
    if names:
        return names
    preset = _read(preset_path(root))
    found = []
    for key, value in preset.items():
        if key in _RESERVED or key.startswith(("api_", "module_")):
            continue
        if isinstance(value, dict) and "enable" in value:
            found.append(key)
    return sorted(found)


def _names_from_source(root: Path) -> list[str]:
    folder = root / "tinypedal" / "widget"
    if not folder.is_dir():
        return []
    return sorted(
        path.stem for path in folder.glob("*.py") if not path.name.startswith("_")
    )


def widget_label(name: str) -> str:
    return name.replace("_", " ").title()


def module_names(root: Path | None = None) -> list[str]:
    """Background module names. Source files win; a preset is the fallback."""
    root = root or tinypedal_source_root()
    folder = root / "tinypedal" / "module"
    if folder.is_dir():
        names = sorted(
            path.stem for path in folder.glob("*.py")
            if path.name not in {"__init__.py", "_base.py"} and not path.name.startswith("_")
        )
        if names:
            return names
    preset = _read(preset_path(root))
    return sorted(
        key for key, value in preset.items()
        if key.startswith("module_") and isinstance(value, dict) and "enable" in value
    )


def module_label(name: str) -> str:
    text = name[7:] if name.startswith("module_") else name
    return text.replace("_", " ").title()


def missing_reason(root: Path | None = None) -> str:
    """Why the overlays cannot be drawn, or an empty string when they can."""
    root = root or tinypedal_source_root()
    if not (root / "tinypedal" / "__init__.py").is_file():
        return f"TinyPedal was not found at {root}"
    shared = root / "thirdparty" / "pyLMUSharedMemory"
    if not any(shared.glob("*.py")):
        return "TinyPedal's shared-memory libraries are not downloaded yet"
    missing = []
    for name in ("PySide6", "psutil"):
        try:
            __import__(name)
        except ImportError:
            missing.append(name)
    if missing:
        return "Install " + " and ".join(missing) + " (py -3 -m pip install PySide6 psutil)"
    return ""


def read_view(root: Path | None = None, appdata: Path | None = None) -> dict:
    root = root or tinypedal_data_root()
    preset = _read(preset_path(root))
    overlay = preset.get("overlay") if isinstance(preset.get("overlay"), dict) else {}
    info = preset.get("preset") if isinstance(preset.get("preset"), dict) else {}
    widgets = {}
    for name in widget_names(root):
        block = preset.get(name)
        widgets[name] = bool(block.get("enable")) if isinstance(block, dict) else False
    modules = {}
    for name in module_names(root):
        block = preset.get(name)
        modules[name] = bool(block.get("enable")) if isinstance(block, dict) else False
    api = info.get("api_name") or APIS[0]
    if not isinstance(api, str) or not api:
        api = APIS[0]
    config = _read(global_config_path(appdata))
    application = config.get("application") if isinstance(config.get("application"), dict) else {}
    return {
        "found": preset_path(root).is_file() or (root / "tinypedal" / "__init__.py").is_file(),
        "lock": bool(overlay.get("fixed_position", False)),
        "auto_hide": bool(overlay.get("auto_hide", True)),
        "grid": bool(overlay.get("enable_grid_move", False)),
        "vr": bool(overlay.get("vr_compatibility", False)),
        "combined": bool(overlay.get("combined_mode", False)),
        "api": api,
        "show_window": bool(application.get("show_at_startup", False)) if config else False,
        "widgets": widgets,
        "modules": modules,
    }


def save_view(root: Path, view: dict, appdata: Path | None = None) -> None:
    """Merge the page into the preset TinyPedal already has.

    Missing keys stay absent so TinyPedal fills them from its own defaults
    the next time it loads the file.
    """
    path = preset_path(root)
    preset = _read(path)
    overlay = preset.get("overlay")
    if not isinstance(overlay, dict):
        overlay = {}
        preset["overlay"] = overlay
    for view_key, file_key in (
        ("lock", "fixed_position"),
        ("auto_hide", "auto_hide"),
        ("grid", "enable_grid_move"),
        ("vr", "vr_compatibility"),
        ("combined", "combined_mode"),
    ):
        if view_key in view:
            overlay[file_key] = bool(view[view_key])
    info = preset.get("preset")
    if not isinstance(info, dict):
        info = {}
        preset["preset"] = info
    info["api_name"] = str(view.get("api") or APIS[0])
    widgets = view.get("widgets") or {}
    if isinstance(widgets, dict):
        for name, enabled in widgets.items():
            block = preset.get(name)
            if not isinstance(block, dict):
                block = {}
                preset[name] = block
            block["enable"] = bool(enabled)
    modules = view.get("modules") or {}
    if isinstance(modules, dict):
        for name, enabled in modules.items():
            block = preset.get(name)
            if not isinstance(block, dict):
                block = {}
                preset[name] = block
            block["enable"] = bool(enabled)
    _write(path, preset)

    if "show_window" not in view:
        return
    config_path = global_config_path(appdata)
    config = _read(config_path)
    application = config.get("application")
    if not isinstance(application, dict):
        application = {}
        config["application"] = application
    application["show_at_startup"] = bool(view.get("show_window"))
    _write(config_path, config)


def _read(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _write(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8", newline="\n")
    os.replace(tmp, path)
