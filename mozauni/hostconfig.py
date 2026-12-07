"""The small host file: which modules run, and whether the window opens."""

from __future__ import annotations

import json
import os
import shutil
import threading
from datetime import datetime
from pathlib import Path
from typing import Callable

from mozauni.paths import app_home, bundled_config_dir, config_dir, lights_root

_lock = threading.Lock()

HOST_NAME = "host.json"
LIGHTS_NAME = "lights.json"
CTRL_NAME = "ctrl.json"
MEDIA_NAME = "media.json"
PROFILE_NAME = "profile.json"

MODULE_NAMES = ("hardware", "lights", "media", "ctrl", "tinypedal", "crewchief")

DEFAULT_HOST = {
    "show_on_start": True,
    "modules": {
        "hardware": {"enabled": True},
        "lights": {"enabled": True},
        "media": {"enabled": True},
        "ctrl": {"enabled": True},
        "tinypedal": {"enabled": False},
        "crewchief": {"enabled": False},
    },
}


def ensure_config() -> bool:
    """Copy bundled defaults into the writable config dir if a file is missing.

    Returns True when ``host.json`` was created on this call (first run).
    """
    dest = config_dir()
    dest.mkdir(parents=True, exist_ok=True)
    src = bundled_config_dir()
    created_host = False
    for name in (HOST_NAME, LIGHTS_NAME, CTRL_NAME):
        target = dest / name
        if target.exists():
            continue
        bundled = src / name
        if bundled.is_file() and bundled.resolve() != target.resolve():
            shutil.copy2(bundled, target)
        elif name == HOST_NAME:
            _write_json(target, DEFAULT_HOST)
        if name == HOST_NAME:
            created_host = True
    _ensure_profile()
    _ensure_media()
    return created_host


def _ensure_media() -> None:
    """Music bindings, copied once from the lights file so nothing is lost."""
    dest = config_dir()
    dest.mkdir(parents=True, exist_ok=True)
    target = dest / MEDIA_NAME
    if target.exists():
        return
    lights: dict = {}
    lights_file = dest / LIGHTS_NAME
    if lights_file.is_file():
        try:
            with open(lights_file, "r", encoding="utf-8-sig") as fh:
                loaded = json.load(fh)
            if isinstance(loaded, dict):
                lights = loaded
        except (OSError, ValueError):
            lights = {}
    _write_json(target, default_media(lights))


def default_media(lights: dict) -> dict:
    """The media file, using the stick bindings already saved for the lights."""
    controls = lights.get("controls") if isinstance(lights.get("controls"), dict) else {}
    media_controls: dict = {}
    for key in (
        "media_modifier", "media_hat", "media_up", "media_down", "media_left",
        "media_right", "media_play_pause", "media_volume_repeat",
        "media_volume_app", "media_volume_step",
    ):
        if key in controls:
            media_controls[key] = controls[key]
    media_controls.setdefault("media_volume_repeat", 0.12)
    media_controls.setdefault("media_volume_step", 0.04)
    media_controls.setdefault("media_volume_app", "spotify")
    if media_controls.get("media_modifier") is None and controls.get("brightness_modifier") is not None:
        media_controls["media_modifier"] = controls["brightness_modifier"]
    src_input = lights.get("input") if isinstance(lights.get("input"), dict) else {}
    return {
        "update_hz": lights.get("update_hz", 60) or 60,
        "input": {
            "device_name": src_input.get("device_name", "wheel"),
            "device_index": src_input.get("device_index"),
        },
        "controls": media_controls,
    }


def _ensure_profile() -> None:
    """The Pit House preset Uni writes to the base, wheel and pedals."""
    dest = config_dir()
    dest.mkdir(parents=True, exist_ok=True)
    target = dest / PROFILE_NAME
    if target.exists():
        return
    src = lights_root() / "moza" / "data" / "profile.json"
    if src.is_file() and src.resolve() != target.resolve():
        shutil.copy2(src, target)
        return
    _write_json(target, {"base": {}, "wheel": {}, "pedals": {}})


def host_path():
    return config_dir() / HOST_NAME


def lights_path():
    return config_dir() / LIGHTS_NAME


def ctrl_path():
    return config_dir() / CTRL_NAME


def media_path():
    _ensure_media()
    return config_dir() / MEDIA_NAME


def profile_path():
    _ensure_profile()
    return config_dir() / PROFILE_NAME


def load_host() -> dict:
    path = host_path()
    try:
        with open(path, "r", encoding="utf-8-sig") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    modules = data.get("modules")
    if not isinstance(modules, dict):
        modules = {}
        data["modules"] = modules
    for name in MODULE_NAMES:
        entry = modules.get(name)
        if not isinstance(entry, dict):
            entry = {}
            modules[name] = entry
        fallback = bool(DEFAULT_HOST["modules"].get(name, {}).get("enabled", True))
        entry["enabled"] = bool(entry.get("enabled", fallback))
    data["show_on_start"] = bool(data.get("show_on_start", True))
    return data


def save_host(data: dict) -> None:
    _write_json(host_path(), data)


def update_host(mutator: Callable[[dict], None]) -> dict:
    with _lock:
        data = load_host()
        mutator(data)
        save_host(data)
        return data


def module_enabled(name: str) -> bool:
    return bool(load_host()["modules"][name]["enabled"])


def set_module_enabled(name: str, enabled: bool) -> None:
    def mutate(data: dict) -> None:
        data["modules"][name]["enabled"] = bool(enabled)
    update_host(mutate)


def show_on_start() -> bool:
    return bool(load_host().get("show_on_start", True))


def set_show_on_start(value: bool) -> None:
    def mutate(data: dict) -> None:
        data["show_on_start"] = bool(value)
    update_host(mutate)


def load_json(path) -> dict:
    with open(path, "r", encoding="utf-8-sig") as fh:
        data = json.load(fh)
    if not isinstance(data, dict):
        raise ValueError(f"{path} must be a JSON object")
    return data


def save_json(path, data: dict) -> None:
    _write_json(path, data)


def backup_configs() -> Path:
    """Copy the current config files into ``backups/<time>/config``."""
    dest = app_home() / "backups" / datetime.now().strftime("%Y%m%d-%H%M%S") / "config"
    dest.mkdir(parents=True, exist_ok=True)
    src = config_dir()
    if src.is_dir():
        for item in src.iterdir():
            if item.is_file():
                shutil.copy2(item, dest / item.name)
    return dest.parent


def copy_named(source: Path, dest: Path, names: tuple[str, ...]) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    for name in names:
        file = Path(source) / name
        if file.is_file():
            shutil.copy2(file, dest / name)


def _write_json(path, data: dict) -> None:
    path = os.fspath(path)
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    text = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    os.replace(tmp, path)
