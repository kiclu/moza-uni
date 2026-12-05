"""Spotter. Standalone entry: ``py -3 modules/crewchief``.

Speaks with the CrewChief voice files already on this PC. There is no
CrewChief program and no CrewChief window. The cars come from the host's
telemetry copy.
"""

from __future__ import annotations

import importlib.util
import json
import logging
import queue
import time
from pathlib import Path

from mozauni.loader import Module
from mozauni.paths import config_dir

_HERE = Path(__file__).resolve().parent


def _sibling(name: str):
    spec = importlib.util.spec_from_file_location(f"moza_crewchief_{name}", _HERE / f"{name}.py")
    if spec is None or spec.loader is None:
        raise ImportError(name)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_spotter = _sibling("spotter")
_voice = _sibling("voice")
_events = _sibling("events")
_commands = _sibling("commands")
SessionSpotter = _spotter.SessionSpotter
Voice = _voice.Voice
sounds_root = _voice.sounds_root
Chief = _events.Chief
FEATURES = _events.FEATURES
SWITCHES = ("cars", "three_wide", *FEATURES)
NUMBERS = {
    "car_length": 4.5,
    "min_speed": 10.0,
    "max_closing": 12.0,
    "clear_ms": 150.0,
    "hold_repeat": 3.0,
    "gap_for_clear": 0.5,
}
Listener = _commands.Listener
reply = _commands.reply
read_frame = _events.read_frame

log = logging.getLogger("mozauni.crewchief")


def _say(voice, call, radio: str) -> None:
    if not call:
        return
    if isinstance(call, str):
        voice.play_many([call], radio=radio)
    else:
        voice.play_many(list(call), radio=radio)


def create(host) -> "Spotter":
    return Spotter(host)


class Spotter(Module):
    name = "crewchief"
    label = "Spotter"

    def _signal_stop(self) -> None:
        return None

    def _run(self) -> None:
        root = sounds_root()
        if root is None:
            raise RuntimeError("CrewChief voices were not found under %LOCALAPPDATA%\\CrewChiefV4\\Sounds\\voice")
        spotter = SessionSpotter()
        chief = Chief()
        voice = Voice(root)
        listener = Listener()
        live: dict = {}
        log.info("spotter listening, voice %s", root)
        try:
            while not self._stopping():
                options = _options()
                if options.get("commands", True):
                    listener.start()
                else:
                    listener.stop()
                voice.pack = options["voice"] if (root / options["voice"]).is_dir() else "spotter"
                block = b"" if self.host is None else self.host.telemetry.block()
                frame = read_frame(block)
                while True:
                    try:
                        phrase = listener.heard.get_nowait()
                    except queue.Empty:
                        break
                    if voice.hearing():
                        continue
                    if options.get("commands", True):
                        live["use"] = chief.use
                        clips, changes = reply(phrase, frame, voice.pack, live)
                        live.update(changes)
                        if clips:
                            live["last"] = clips
                            voice.play_many(clips, answer=True, radio="command")
                options.update(live)
                if not options.get("quiet"):
                    call = spotter.update(block, time.monotonic(), options) if options.get("cars", True) else None
                    radio = "spotter"
                    if call is None:
                        call = chief.update(block, options)
                        radio = "chief"
                    _say(voice, call, radio)
                time.sleep(0.05)
        finally:
            listener.stop()
            voice.close()


def _options() -> dict:
    path = config_dir() / "crewchief.json"
    data = {name: True for name in SWITCHES}
    data.update(NUMBERS)
    data["voice"] = "spotter"
    try:
        loaded = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        loaded = {}
    if isinstance(loaded, dict):
        for name in SWITCHES:
            if name in loaded:
                data[name] = bool(loaded[name])
        for name, default in NUMBERS.items():
            if name in loaded:
                try:
                    data[name] = float(loaded[name])
                except (TypeError, ValueError):
                    data[name] = default
        voice = loaded.get("voice")
        if isinstance(voice, str) and voice:
            data["voice"] = voice
    return data


def load_options() -> dict:
    return _options()


def save_options(voice: str, features: dict) -> None:
    path = config_dir() / "crewchief.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {name: bool(features.get(name, True)) for name in SWITCHES}
    for name, default in NUMBERS.items():
        try:
            data[name] = float(features.get(name, default))
        except (TypeError, ValueError):
            data[name] = default
    data["voice"] = voice or "spotter"
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
