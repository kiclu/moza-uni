"""Turn form values into the lights and ctrl JSON files.

The GUI and the tests both go through here, so a bad number is rejected before
it is written.
"""

from __future__ import annotations

import copy
import json
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Field:
    section: str
    key: str
    label: str
    kind: str
    default: object = None
    options: tuple[str, ...] = field(default_factory=tuple)


LIGHTS_FIELDS: tuple[Field, ...] = (
    Field("Connection", "port", "COM port (blank = auto)", "opt_str"),
    Field("Connection", "model_override", "Wheel model (blank = auto)", "opt_str"),
    Field("Connection", "update_hz", "Update rate (Hz)", "int", 60),
    Field("Connection", "sims", "Sims, in priority order", "csv", ("lmu", "acc")),
    Field("Connection", "rpm_indicator_mode", "RPM indicator mode (1 = telemetry)", "int", 1),
    Field("Session", "session.enabled", "Keep the base session awake", "bool", True),
    Field("Session", "session.apply_profile", "Write the saved profile on connect", "bool", True),
    Field("Session", "enable_ffb", "Re-arm force feedback on connect", "bool", True),
    Field("Serial", "serial.dtr", "Assert DTR on open", "bool", False),
    Field("Serial", "serial.rts", "Assert RTS on open", "bool", False),
    Field("Shift kick", "shift_kick.enabled", "Enabled", "bool", True),
    Field("Shift kick", "shift_kick.intensity", "Intensity (0-5)", "int", 2),
    Field("Shift kick", "shift_kick.debounce_ms", "Debounce (ms)", "int", 100),
    Field("Shift kick", "shift_kick.vibrate_on_neutral", "Kick on shifts into neutral", "bool", False),
    Field("Brightness", "brightness.level", "Level (0-15)", "int", 15),
    Field("Brightness", "brightness.step", "Step", "int", 1),
    Field("Brightness", "brightness.min", "Minimum", "int", 1),
    Field("Brightness", "brightness.max", "Maximum", "int", 15),
    Field("Input", "input.device_name", "Controller name contains", "str", "wheel"),
    Field("Input", "input.device_index", "Controller index (blank = match by name)", "opt_int"),
    Field("Input", "input.safe_ffb", "Safe FFB (RawInput; restart Uni after changing)", "bool", False),
    Field("Wheel buttons", "controls.brightness_modifier", "Brightness modifier", "int", 33),
    Field("Wheel buttons", "controls.brightness_up", "Brightness up", "int", 46),
    Field("Wheel buttons", "controls.brightness_down", "Brightness down", "int", 45),
    Field("Wheel buttons", "controls.shift_kick_modifier", "Shift-kick modifier (blank = brightness modifier)", "opt_int"),
    Field("Wheel buttons", "controls.shift_kick_up", "Shift-kick up (blank = off)", "opt_int"),
    Field("Wheel buttons", "controls.shift_kick_down", "Shift-kick down (blank = off)", "opt_int"),
    Field("Wheel buttons", "controls.radio_button", "Radio latch button (blank = off)", "opt_int"),
    Field("Logging", "logging.level", "Log level", "choice", "INFO",
          ("DEBUG", "INFO", "WARNING", "ERROR")),
)

CTRL_FIELDS: tuple[Field, ...] = (
    Field("Wheel", "wheel.name", "Controller name contains", "str", "R3"),
    Field("vJoy", "vjoy.device_id", "vJoy device number (usually 1)", "int", 1),
    Field("Timing", "output.tap_ms", "How long each click is held (ms)", "int", 40),
    Field("Timing", "output.gap_ms", "Pause between clicks (ms)", "int", 70),
    Field("Timing", "output.max_steps", "Most clicks in one move", "int", 80),
    Field("Timing", "output.resync", "When the current value is unknown (to_min or refuse)", "choice", "to_min",
          ("to_min", "refuse")),
    Field("Game", "lmu.player_dir", "Le Mans Ultimate player folder (blank = find it)", "opt_str"),
    Field("Game", "lmu.binding_slot", "primary replaces the wheel binding, alternative adds a second", "choice", "primary",
          ("primary", "alternative")),
    Field("Game", "lmu.device_key", "vJoy device key (blank = find it)", "opt_str"),
    Field("Game", "lmu.include_pit_menu", "Pit menu arrows (auto, yes, or no)", "choice", "auto",
          ("auto", "yes", "no")),
    Field("Setups", "layers.names", "Setup names, in order", "csv", ("base",)),
    Field("Setups", "layers.initial", "Setup active at startup", "str", "base"),
    Field("Setups", "layers.wrap", "Dial wraps past the ends", "bool", True),
)

# Hidden on the Lights page until "More settings". Everyday fields are separate.
LIGHTS_ADVANCED: tuple[Field, ...] = (
    Field("Connection", "port", "COM port, if the wrong device is chosen", "opt_str"),
    Field("Connection", "model_override", "Wheel model, if it is detected wrong", "opt_str"),
    Field("Connection", "update_hz", "How often the lights update (per second)", "int", 60),
    Field("Session", "session.enabled", "Keep the wheelbase awake", "bool", True),
    Field("Session", "session.apply_profile", "Send the saved profile when connecting", "bool", True),
    Field("Session", "enable_ffb", "Turn force feedback back on when connecting", "bool", True),
    Field("Serial", "serial.dtr", "Assert DTR (only if the wheel resets on connect)", "bool", False),
    Field("Serial", "serial.rts", "Assert RTS (only if the wheel resets on connect)", "bool", False),
    Field("Shift kick", "shift_kick.debounce_ms", "Ignore a second shift within this many ms", "int", 100),
    Field("Wheel", "input.device_name", "Wheel name contains", "str", "wheel"),
    Field("Wheel", "input.device_index", "Wheel index (blank = match the name)", "opt_int"),
    Field("Wheel", "input.safe_ffb", "Read buttons in a way that never touches force feedback", "bool", False),
    Field("Shift kick", "controls.shift_kick_modifier", "Hold button for the rumble adjustment (blank = brightness hold)", "opt_int"),
    Field("Shift kick", "controls.shift_kick_up", "Button that strengthens the rumble (blank = off)", "opt_int"),
    Field("Shift kick", "controls.shift_kick_down", "Button that weakens the rumble (blank = off)", "opt_int"),
    Field("Radio", "controls.radio_button", "Button that blinks the radio light (blank = off)", "opt_int"),
    Field("Logging", "logging.level", "How much to write to the log", "choice", "INFO",
          ("DEBUG", "INFO", "WARNING", "ERROR")),
)

LAYER_NAMES = {"base": "Dry", "wet": "Wet", "quali": "Qualifying"}

CHANNEL_NAMES = {
    "traction_control": "Traction control",
    "traction_control_cut": "TC cut",
    "traction_control_slip": "TC slip",
    "abs": "ABS",
    "brake_bias": "Brake bias",
    "brake_migration": "Brake migration",
    "motor_map": "Engine map",
    "regeneration": "Regeneration",
    "front_arb": "Front anti-roll bar",
    "rear_arb": "Rear anti-roll bar",
    "mixture": "Mixture",
}

TAP_NAMES = {
    "wipers": "toggle the wipers",
    "speed_limiter": "toggle the pit limiter",
    "headlights": "toggle the headlights",
    "headlights_pulse": "flash the headlights",
    "ignition": "toggle the ignition",
    "starter": "press the starter",
    "tc_override": "hold TC override",
}

# id -> (title, one sentence, group)
BINDINGS = {
    "layer_knob": ("Setup dial", "One button for the previous setup, one for the next.", "Setups"),
    "layer_switch": ("Setup switch", "One button per setup, in order: Dry, Wet, Qualifying.", "Setups"),
    "next_layer": ("Next setup", "Each press moves to the next setup.", "Setups"),
    "wet_button": ("Wet button", "One press loads the wet recipe.", "Setups"),
    "dry_button": ("Dry button", "One press loads the dry recipe.", "Setups"),
    "quali_button": ("Qualifying button", "Loads the qualifying recipe. This one listens for a keyboard key.", "Setups"),
    "tc_knob": ("Traction control dial", "The car jumps to wherever you leave the dial.", "While driving"),
    "tc_axis": ("Traction control axis", "An analog axis, split into steps.", "While driving"),
    "bias_encoder": ("Brake bias dial", "Each click moves the brake bias one step.", "While driving"),
    "tc_override": ("TC override", "Hold it to suppress traction control. Releasing brings TC back.", "While driving"),
    "limiter": ("Pit limiter", "One press toggles the speed limiter.", "While driving"),
}

BINDING_GROUPS = ("Traction", "Brakes", "Power", "Balance", "Systems", "Other")

MACRO_NAMES = {"wet": "Wet recipe", "dry": "Dry recipe", "quali": "Qualifying recipe"}


def get_path(data: dict, key: str):
    cur = data
    for part in key.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return None
        cur = cur[part]
    return cur


def set_path(data: dict, key: str, value) -> None:
    parts = key.split(".")
    cur = data
    for part in parts[:-1]:
        nxt = cur.get(part)
        if not isinstance(nxt, dict):
            nxt = {}
            cur[part] = nxt
        cur = nxt
    cur[parts[-1]] = value


def display_value(spec: Field, data: dict) -> object:
    """Value a widget should show. Missing keys fall back to the field default."""
    found = get_path(data, spec.key)
    if found is None and spec.kind != "opt_int" and spec.kind != "opt_str":
        # Distinguish a stored null (opt_*) from a missing key.
        if not _path_exists(data, spec.key):
            found = spec.default
    elif found is None and not _path_exists(data, spec.key):
        found = spec.default
    if spec.kind == "csv":
        if isinstance(found, (list, tuple)):
            return ", ".join(str(item) for item in found)
        return "" if found is None else str(found)
    if spec.kind == "bool":
        return bool(found)
    if found is None:
        return ""
    return found


def _path_exists(data: dict, key: str) -> bool:
    cur = data
    parts = key.split(".")
    for part in parts[:-1]:
        if not isinstance(cur, dict) or part not in cur:
            return False
        cur = cur[part]
    return isinstance(cur, dict) and parts[-1] in cur


def coerce(spec: Field, raw) -> object:
    """Parse one widget value. ``raw`` is a bool for checkboxes, otherwise text."""
    if spec.kind == "bool":
        return bool(raw)
    text = "" if raw is None else str(raw).strip()
    if spec.kind == "opt_str":
        return text or None
    if spec.kind == "str":
        if not text:
            raise ValueError(f"{spec.label} cannot be blank")
        return text
    if spec.kind == "opt_int":
        if not text:
            return None
        return _int(spec.label, text)
    if spec.kind == "int":
        return _int(spec.label, text)
    if spec.kind == "float":
        if not text:
            raise ValueError(f"{spec.label} cannot be blank")
        try:
            return float(text)
        except ValueError as exc:
            raise ValueError(f"{spec.label} must be a number") from exc
    if spec.kind == "csv":
        items = [part.strip() for part in text.split(",") if part.strip()]
        if not items:
            raise ValueError(f"{spec.label} needs at least one value")
        return items
    if spec.kind == "choice":
        if text not in spec.options:
            raise ValueError(f"{spec.label} must be one of: {', '.join(spec.options)}")
        return text
    raise ValueError(f"unknown field kind {spec.kind}")


def apply_fields(data: dict, fields: tuple[Field, ...], values: dict) -> dict:
    """Return a copy of ``data`` with ``values`` written over the given fields."""
    out = copy.deepcopy(data)
    for spec in fields:
        if spec.key not in values:
            raise ValueError(f"missing value for {spec.label}")
        set_path(out, spec.key, coerce(spec, values[spec.key]))
    return out


def _int(label: str, text: str) -> int:
    try:
        return int(text, 10)
    except ValueError as exc:
        raise ValueError(f"{label} must be a whole number") from exc


def source_summary(source: dict) -> str:
    """One line describing where a ctrl binding listens."""
    if not isinstance(source, dict):
        return ""
    kind = source.get("type") or ""
    if kind == "button":
        return _blankable(f"button {source.get('button')}", source.get("button"))
    if kind == "button_pair":
        return f"dec {source.get('dec')} / inc {source.get('inc')}"
    if kind == "positions":
        buttons = source.get("buttons") or []
        return "positions " + ",".join(str(b) for b in buttons)
    if kind == "axis":
        return f"axis {source.get('axis')} ({source.get('zones')} zones)"
    if kind == "hat":
        return f"hat {source.get('hat')} {source.get('direction')}"
    if kind == "key":
        return _blankable(f"vk {source.get('vk')}", source.get("vk"))
    return kind


def _blankable(text: str, value) -> str:
    return "unassigned" if value is None else text


def layers_text(control: dict) -> str:
    layers = control.get("layers")
    if not layers:
        return "all"
    return ", ".join(str(item) for item in layers)


def parse_buttons(text: str) -> list[int] | None:
    text = text.strip()
    if not text:
        return None
    out = []
    for part in text.split(","):
        part = part.strip()
        if not part:
            continue
        out.append(int(part, 10))
    return out or None


def apply_control_edit(control: dict, values: dict) -> None:
    """Write the edit-dialog fields back onto one control object."""
    source = control.setdefault("source", {})
    source["type"] = values["type"]
    for key in ("button", "inc", "dec", "axis", "hat", "vk"):
        source[key] = _optional_int(values.get(key, ""))
    zones = values.get("zones", "")
    source["zones"] = int(zones, 10) if str(zones).strip() else 0
    direction = str(values.get("direction") or "").strip()
    source["direction"] = direction or None
    buttons = parse_buttons(str(values.get("buttons") or ""))
    source["buttons"] = buttons if buttons is not None else []

    layers = [part.strip() for part in str(values.get("layers") or "").split(",") if part.strip()]
    if layers:
        control["layers"] = layers
    else:
        control.pop("layers", None)

    channel = str(values.get("channel") or "").strip()
    if channel:
        control["channel"] = channel
    elif "channel" in control and control.get("type") not in ("absolute", "relative"):
        control.pop("channel", None)

    step = str(values.get("step") or "").strip()
    if step:
        control["step"] = int(step, 10)

    action = str(values.get("action") or "").strip()
    if action:
        control["action"] = action
    elif "action" in control:
        control.pop("action", None)

    on_press = str(values.get("on_press") or "").strip()
    if on_press:
        parsed = json.loads(on_press)
        if not isinstance(parsed, dict):
            raise ValueError("on_press must be a JSON object")
        control["on_press"] = parsed
    else:
        control.pop("on_press", None)


def _optional_int(raw) -> int | None:
    text = "" if raw is None else str(raw).strip()
    if not text or text.lower() == "none":
        return None
    return int(text, 10)


def control_to_form(control: dict) -> dict:
    source = control.get("source") or {}
    buttons = source.get("buttons") or []
    on_press = control.get("on_press")
    return {
        "type": source.get("type") or "button",
        "button": _show(source.get("button")),
        "inc": _show(source.get("inc")),
        "dec": _show(source.get("dec")),
        "axis": _show(source.get("axis")),
        "zones": _show(source.get("zones")),
        "hat": _show(source.get("hat")),
        "direction": source.get("direction") or "",
        "vk": _show(source.get("vk")),
        "buttons": ", ".join(str(b) for b in buttons),
        "layers": ", ".join(control.get("layers") or []),
        "channel": control.get("channel") or "",
        "step": _show(control.get("step")),
        "action": control.get("action") or "",
        "on_press": json.dumps(on_press, ensure_ascii=False) if on_press else "",
    }


def _show(value) -> str:
    return "" if value is None else str(value)


def validate_ctrl(data: dict) -> list[str]:
    """Return moza-ctrl's own config errors for ``data``."""
    from mozactrl.config import _build
    _cfg, errors = _build(data)
    return list(errors)


def describe_status(raw: str, enabled: bool) -> str:
    """Plain status for the home page and the tray."""
    if raw == "running":
        return "Running"
    if raw == "stopping":
        return "Stopping…"
    if not enabled or raw == "disabled":
        return "Off"
    if raw == "stopped":
        return "Not running"
    detail = raw.split(":", 1)[1].strip() if raw.startswith("error:") else raw.strip()
    for prefix in ("WheelError:", "RuntimeError:", "VJoyError:", "ConfigError:"):
        if detail.startswith(prefix):
            detail = detail[len(prefix):].strip()
    low = detail.lower()
    if "no game controller" in low or "not found" in low:
        return "The wheel was not found"
    if "not enabled" in low and "vjoy" in low:
        return "vJoy is turned off in Device Manager"
    if "busy" in low:
        return "Something else is already using vJoy"
    if "is missing" in low and "vjoy" in low:
        return "vJoy is installed but the device is missing"
    if "pysdl2" in low or "sdl" in low and "not installed" in low:
        return "The wheel reader is not installed"
    if any(word in low for word in ("access is denied", "permission", "could not open", "pit house")):
        return "The wheel port is busy. Close MOZA Pit House."
    if len(detail) > 120:
        detail = detail[:120] + "…"
    return "Problem: " + detail if detail else "Problem"


MEDIA_ADVANCED: tuple[Field, ...] = (
    Field("Wheel", "input.device_name", "Wheel name contains", "str", "wheel"),
    Field("Wheel", "input.device_index", "Wheel index (blank = match the name)", "opt_int"),
    Field("Stick", "controls.media_hat", "Left stick hat number (blank = the buttons above)", "opt_int"),
    Field("Volume", "controls.media_volume_repeat", "Seconds between volume steps while held", "float", 0.12),
    Field("Volume", "controls.media_volume_step", "Volume change per step (0 to 1)", "float", 0.04),
    Field("Timing", "update_hz", "How often the stick is read (per second)", "int", 60),
)


def overview_line(lights_status: str, lights_on: bool, ctrl_status: str, ctrl_on: bool,
                  media_status: str, media_on: bool,
                  tinypedal_status: str = "disabled", tinypedal_on: bool = False,
                  crewchief_status: str = "disabled", crewchief_on: bool = False) -> str:
    lights = describe_status(lights_status, lights_on)
    media = describe_status(media_status, media_on)
    ctrl = describe_status(ctrl_status, ctrl_on)
    overlays = describe_status(tinypedal_status, tinypedal_on)
    spotter = describe_status(crewchief_status, crewchief_on)
    return (
        f"Wheel lights: {lights}    ·    Media: {media}    ·    "
        f"LMU buttons: {ctrl}    ·    Overlays: {overlays}    ·    Spotter: {spotter}"
    )


def _pair_input(channel: str, title: str, sentence: str, group: str) -> dict:
    return {
        "id": channel,
        "type": "relative",
        "channel": channel,
        "step": 1,
        "title": title,
        "sentence": sentence,
        "group": group,
        "source": {"type": "button_pair", "dec": None, "inc": None},
    }


def _tap_input(control_id: str, action: str, title: str, sentence: str, group: str) -> dict:
    return {
        "id": control_id,
        "type": "button",
        "title": title,
        "sentence": sentence,
        "group": group,
        "source": {"type": "button", "button": None},
        "on_press": {"tap": action},
    }


def _hold_input(control_id: str, action: str, title: str, sentence: str, group: str) -> dict:
    return {
        "id": control_id,
        "type": "hold",
        "action": action,
        "title": title,
        "sentence": sentence,
        "group": group,
        "source": {"type": "button", "button": None},
    }


_CORE_GROUPS: tuple[tuple[str, list[dict]], ...] = (
    ("Traction", [
        _pair_input("traction_control", "Traction control", "Higher raises TC, lower reduces it.", "Traction"),
        _pair_input("traction_control_cut", "TC cut", "Higher raises the cut, lower reduces it.", "Traction"),
        _pair_input("traction_control_slip", "TC slip", "Higher raises the slip angle, lower reduces it.", "Traction"),
        _hold_input("tc_override", "tc_override", "TC override",
                    "Hold it to suppress traction control. Releasing brings TC back.", "Traction"),
    ]),
    ("Brakes", [
        _pair_input("abs", "ABS", "Higher raises ABS, lower reduces it.", "Brakes"),
        _pair_input("brake_bias", "Brake bias", "Higher moves the bias forward, lower moves it back.", "Brakes"),
        _pair_input("brake_migration", "Brake migration", "Higher moves it forward, lower moves it back.", "Brakes"),
    ]),
    ("Power", [
        _pair_input("motor_map", "Engine map", "Higher and lower step the engine map.", "Power"),
        _pair_input("regeneration", "Regeneration", "Higher and lower step regeneration.", "Power"),
        _pair_input("engine_brake", "Engine brake", "Higher and lower step the engine-brake map.", "Power"),
    ]),
    ("Balance", [
        _pair_input("front_arb", "Front anti-roll bar", "Higher stiffens the front bar, lower softens it.", "Balance"),
        _pair_input("rear_arb", "Rear anti-roll bar", "Higher stiffens the rear bar, lower softens it.", "Balance"),
    ]),
    ("Systems", [
        _tap_input("headlights", "headlights", "Headlights", "One press toggles the headlights.", "Systems"),
        _tap_input("headlights_pulse", "headlights_pulse", "Headlight flash", "One press flashes the headlights.", "Systems"),
        _tap_input("wipers", "wipers", "Wipers", "One press toggles the wipers.", "Systems"),
        _tap_input("limiter", "speed_limiter", "Pit limiter", "One press toggles the pit limiter.", "Systems"),
        _tap_input("ignition", "ignition", "Ignition", "One press toggles the ignition.", "Systems"),
        _tap_input("starter", "starter", "Starter", "One press engages the starter.", "Systems"),
    ]),
)

_GROUP_ORDER = (
    "Traction", "Brakes", "Power", "Balance", "Systems", "Gears",
    "Pit", "View", "Session", "Chat", "Camera",
)


def lmu_catalog(include_pit: str = "auto") -> list[tuple[str, list[dict]]]:
    """Every LMU input Uni can send on this vJoy device, with up and down kept together.

    Rows the device has no button for are left out, so saving cannot ask the
    wheel loop to press a button the game will never see.
    """
    from mozactrl.catalog import EXTRA_ACTIONS, PIT_ACTIONS, PlanError, build_plan_for_devices, pit_fits
    from mozactrl.hid_report import installed_button_counts

    counts = installed_button_counts() or [32]
    want_pit = include_pit == "yes" or (include_pit != "no" and pit_fits(counts[0]))
    try:
        plan = build_plan_for_devices(counts, include_pit_menu=want_pit, include_extra=True)
    except PlanError:
        plan = build_plan_for_devices(counts, include_pit_menu=False, include_extra=True)
    planned = {button.action.key for button in plan}

    groups: dict[str, list[dict]] = {name: list(rows) for name, rows in _CORE_GROUPS}
    seen_pairs: set[str] = set()
    for action in PIT_ACTIONS:
        if action.key not in planned:
            continue
        groups.setdefault(action.group or "Pit", []).append(_tap_input(
            action.key, action.key, action.title or action.lmu_name,
            "One press moves the pit menu.", action.group or "Pit",
        ))
    for action in EXTRA_ACTIONS:
        if action.key not in planned:
            continue
        group = action.group or "Other"
        title = action.title or action.lmu_name
        if action.channel and action.kind in ("up", "down"):
            if action.channel in seen_pairs:
                continue
            seen_pairs.add(action.channel)
            groups.setdefault(group, []).append(_pair_input(
                action.channel, title, "Higher and lower step this in the game.", group,
            ))
            continue
        if action.kind == "hold":
            row = _hold_input(
                action.key, action.key, title,
                "Hold it to send this in the game. Releasing stops it.", group,
            )
        else:
            row = _tap_input(
                action.key, action.key, title, "One press sends this in the game.", group,
            )
        groups.setdefault(group, []).append(row)

    ordered = [name for name in _GROUP_ORDER if groups.get(name)]
    ordered.extend(name for name in groups if name not in ordered and groups[name])
    return [(name, groups[name]) for name in ordered]


def _input_matches(template: dict, saved: dict) -> bool:
    if saved.get("id") == template.get("id"):
        return True
    if template.get("type") == "relative" and saved.get("channel") == template.get("channel"):
        source = saved.get("source") if isinstance(saved.get("source"), dict) else {}
        mapping = saved.get("map") if isinstance(saved.get("map"), dict) else {}
        return saved.get("type") == "relative" or source.get("type") == "button_pair" or mapping.get("type") == "increment"
    press = template.get("on_press") if isinstance(template.get("on_press"), dict) else {}
    saved_press = saved.get("on_press") if isinstance(saved.get("on_press"), dict) else {}
    if press.get("tap") and saved_press.get("tap") == press.get("tap"):
        return True
    if template.get("type") == "hold" and saved.get("action") == template.get("action"):
        return True
    return False


def has_saved_input(template: dict, controls: list) -> bool:
    return any(isinstance(item, dict) and _input_matches(template, item) for item in controls)


def adopt_input(template: dict, controls: list) -> dict:
    """Catalog row, with the wheel binding copied from a saved control for the same input."""
    matches = [item for item in controls if isinstance(item, dict) and _input_matches(template, item)]

    def _score(item: dict) -> int:
        source = item.get("source") if isinstance(item.get("source"), dict) else {}
        if source.get("button") is not None or item.get("map"):
            return 2
        if source.get("dec") is not None or source.get("inc") is not None:
            return 1
        return 0

    out = copy.deepcopy(template)
    if not matches:
        return out
    saved = max(matches, key=_score)
    if isinstance(saved.get("source"), dict):
        out["source"] = copy.deepcopy(saved["source"])
    if isinstance(saved.get("map"), dict):
        out["map"] = copy.deepcopy(saved["map"])
    return out


def same_binding(left: dict, right: dict) -> bool:
    """True when two controls listen the same way, whether or not a direct map was written out."""
    return _effective_binding(left) == _effective_binding(right)


def _effective_binding(control: dict) -> tuple:
    source = control.get("source") if isinstance(control.get("source"), dict) else {}
    mapping = control.get("map") if isinstance(control.get("map"), dict) else None
    if isinstance(mapping, dict) and mapping.get("type") == "direct":
        return ("direct", mapping.get("button"))
    if isinstance(mapping, dict):
        return ("map", json.dumps(mapping, sort_keys=True))
    if source.get("type") == "button":
        return ("direct", source.get("button"))
    if source.get("type") == "button_pair":
        return ("pair", source.get("dec"), source.get("inc"))
    return ("other", json.dumps(source, sort_keys=True))


def command_presets() -> list[tuple[str, dict]]:
    """Wheel commands that can be added. Each one becomes a vJoy button the game already understands."""
    rows: list[tuple[str, dict]] = []
    for key, label in CHANNEL_NAMES.items():
        rows.append((label, {
            "id": key,
            "type": "relative",
            "channel": key,
            "step": 1,
            "title": label,
            "sentence": "Each click moves this one step. Set both directions from the wheel.",
            "group": "While driving",
            "source": {"type": "button_pair", "dec": None, "inc": None},
        }))
    taps = (
        ("wipers", "Wipers", "One press toggles the wipers."),
        ("headlights", "Headlights", "One press toggles the headlights."),
        ("headlights_pulse", "Headlight flash", "One press flashes the headlights."),
        ("speed_limiter", "Pit limiter button", "One press toggles the pit limiter."),
        ("ignition", "Ignition", "One press toggles the ignition."),
        ("starter", "Starter", "One press engages the starter."),
    )
    for key, title, sentence in taps:
        rows.append((title, {
            "id": key,
            "type": "button",
            "title": title,
            "sentence": sentence,
            "group": "While driving",
            "source": {"type": "button", "button": None},
            "on_press": {"tap": key},
        }))
    rows.append(("TC override", {
        "id": "tc_override_hold",
        "type": "hold",
        "action": "tc_override",
        "title": "TC override",
        "sentence": "Hold it to suppress traction control. Releasing brings TC back.",
        "group": "While driving",
        "source": {"type": "button", "button": None},
    }))
    for key, title in MACRO_NAMES.items():
        rows.append((title, {
            "id": f"macro_{key}",
            "type": "button",
            "title": title,
            "sentence": "One press runs this recipe.",
            "group": "Setups",
            "source": {"type": "button", "button": None},
            "on_press": {"macro": key},
        }))
    rows.append(("Next setup", {
        "id": "next_setup",
        "type": "layer_cycle",
        "title": "Next setup",
        "sentence": "Each press moves to the next setup.",
        "group": "Setups",
        "source": {"type": "button", "button": None},
    }))
    return rows


def binding_info(control: dict) -> tuple[str, str, str]:
    """Title, sentence, and group for one control entry."""
    title = control.get("title")
    if title:
        group = str(control.get("group") or "While driving")
        if group not in BINDING_GROUPS:
            group = "Other"
        return str(title), str(control.get("sentence") or ""), group
    cid = str(control.get("id") or "")
    if cid in BINDINGS:
        title, sentence, group = BINDINGS[cid]
        return title, sentence, group
    title = cid.replace("_", " ").strip().capitalize() or "Button"
    kind = str(control.get("type") or "button")
    sentence = {
        "button": "One press.",
        "hold": "Active while the button is held.",
        "absolute": "Jumps straight to the position you set.",
        "relative": "Each click moves this by one step.",
        "layer_rotary": "Changes which setup is active.",
        "layer_cycle": "Moves to the next setup.",
    }.get(kind, "Wheel binding.")
    return title, sentence, "Other"


def layer_label(name: str) -> str:
    return LAYER_NAMES.get(name, name.replace("_", " ").capitalize())


def channel_label(key: str) -> str:
    return CHANNEL_NAMES.get(key, key.replace("_", " ").capitalize())


def macro_label(name: str) -> str:
    return MACRO_NAMES.get(name, name.replace("_", " ").capitalize() + " recipe")


def tap_label(key: str) -> str:
    return TAP_NAMES.get(key, key.replace("_", " "))


def optional_int_text(text: str, label: str) -> int | None:
    text = text.strip()
    if not text:
        return None
    try:
        return int(text, 10)
    except ValueError as exc:
        raise ValueError(f"{label}: type a button number, or use Set from wheel.") from exc


def required_int_text(text: str, label: str) -> int:
    value = optional_int_text(text, label)
    if value is None:
        raise ValueError(f"{label} needs a button number. Use Set from wheel, or type it.")
    return value


def format_macros(macros) -> str:
    if not isinstance(macros, dict):
        macros = {}
    return json.dumps(macros, indent=2, ensure_ascii=False) + "\n"


def parse_macros(text: str):
    parsed = json.loads(text) if text.strip() else {}
    if not isinstance(parsed, dict):
        raise ValueError("macros must be a JSON object")
    return parsed
