"""Base, wheel and pedal pages, laid out the way Pit House groups them.

The values are the saved profile Uni already writes on connect. Apply sends
that profile down the serial port the lights loop owns, so Pit House still
has to be closed and a second port is never opened.
"""

from __future__ import annotations

import copy
import sys
import tkinter as tk

import customtkinter as ctk

from mozauni import hostconfig
from mozauni.rotary import encoder_index as _encoder_index
from mozauni.gui import (
    BG, CARD, FIELD, LINE, MUTED, ORANGE, ORANGE_HOVER, RAISED, TEXT, quiet_slider,
)
from mozauni.paths import ensure_import_paths

ensure_import_paths()
from moza.profiles import (  # noqa: E402
    ensure_sim, entries, entry_label, normalize_library, store_profile,
)
from sims.classes import CLASS_LABELS, class_key  # noqa: E402

SIMS = (("lmu", "Le Mans Ultimate"), ("acc", "Assetto Corsa Competizione"))
_SIM_LABEL = dict(SIMS)
_SIM_ID = {label: name for name, label in SIMS}

EQ_BANDS = (
    ("5hz", "5"), ("10hz", "10"), ("15hz", "15"), ("25hz", "25"), ("30hz", "30"),
    ("40hz", "40"), ("50hz", "50"), ("60hz", "60"), ("80hz", "80"), ("100hz", "100"),
)

PADDLE_MODES = (("Buttons", 1), ("Combined", 2), ("Separate axes", 3))
ROTARY_MODES = (("Each position is a button", 0), ("Each click", 1))
HANDS_MODES = (("Mode 1", 1), ("Mode 2", 2))
LIGHT_MODES = (("Off", 0), ("Telemetry", 1), ("Always on", 2))
STANDBY_MODES = (
    ("Off", 0), ("Steady", 1), ("Breathing", 2), ("Colour cycle", 3),
    ("Rainbow", 4), ("Quicksand", 5), ("Pulse", 6),
)

_LINEAR_CURVE = (
    {"x": 0, "y": 0}, {"x": 20, "y": 20}, {"x": 40, "y": 40},
    {"x": 60, "y": 60}, {"x": 80, "y": 80}, {"x": 100, "y": 100},
)


def _labels(pairs: tuple[tuple[str, int], ...]) -> dict[int, str]:
    return {value: name for name, value in pairs}


class _Curve:
    """Draggable force or pedal curve. x is 0..100 across, y is 0..100 up."""

    def __init__(self, parent, points: list[dict], *, fixed_x: list[int] | None = None) -> None:
        self.points = points
        self.fixed_x = fixed_x
        self._drag: int | None = None
        self.canvas = tk.Canvas(parent, height=160, bg=CARD, highlightthickness=0, bd=0)
        self.canvas.pack(fill="x", pady=(4, 8))
        self.canvas.bind("<Button-1>", self._down)
        self.canvas.bind("<B1-Motion>", self._move)
        self.canvas.bind("<ButtonRelease-1>", lambda _e: self._set_drag(None))
        self.canvas.bind("<Configure>", lambda _e: self.redraw())

    def set_points(self, points: list[dict]) -> None:
        self.points = points
        self.redraw()

    def _set_drag(self, index: int | None) -> None:
        self._drag = index

    def _shown(self) -> list[tuple[int, int]]:
        out = []
        for index, point in enumerate(self.points):
            if self.fixed_x is not None:
                x = self.fixed_x[index]
            elif index == 0:
                x = 0
            elif index == len(self.points) - 1:
                x = 100
            else:
                x = int(point.get("x", 0))
            out.append((max(0, min(100, x)), max(0, min(100, int(point.get("y", 0))))))
        return out

    def _box(self) -> tuple[int, int, int, int]:
        width = max(80, int(self.canvas.winfo_width() or 640))
        height = max(80, int(self.canvas.winfo_height() or 160))
        return 28, 16, width - 16, height - 28

    def _pixel(self, x: int, y: int) -> tuple[int, int]:
        left, top, right, bottom = self._box()
        px = left + (right - left) * x / 100
        py = bottom - (bottom - top) * y / 100
        return int(px), int(py)

    def _value(self, event) -> tuple[float, float]:
        left, top, right, bottom = self._box()
        x = (event.x - left) / max(1, right - left) * 100
        y = (bottom - event.y) / max(1, bottom - top) * 100
        return max(0, min(100, x)), max(0, min(100, y))

    def redraw(self) -> None:
        canvas = self.canvas
        canvas.delete("all")
        left, top, right, bottom = self._box()
        for mark in (0, 25, 50, 75, 100):
            _px, py = self._pixel(0, mark)
            canvas.create_line(left, py, right, py, fill="#2A2A2A")
        shown = self._shown()
        if self.fixed_x is not None:
            coords = [self._pixel(0, 0)]
        else:
            coords = []
        coords.extend(self._pixel(x, y) for x, y in shown)
        if len(coords) >= 2:
            flat = [n for pair in coords for n in pair]
            canvas.create_line(*flat, fill=ORANGE, width=2, smooth=False)
        for index, (x, y) in enumerate(shown):
            px, py = self._pixel(x, y)
            canvas.create_oval(px - 6, py - 6, px + 6, py + 6, fill="#FFFFFF", outline=ORANGE, width=2)
            canvas.create_text(px, bottom + 12, text=str(x), fill=MUTED, font=("Segoe UI", 9))
        canvas.create_text(left, top - 2, text="100", fill=MUTED, font=("Segoe UI", 8), anchor="sw")

    def _down(self, event) -> None:
        shown = self._shown()
        best = None
        best_d = 18 ** 2
        for index, (x, y) in enumerate(shown):
            px, py = self._pixel(x, y)
            dist = (px - event.x) ** 2 + (py - event.y) ** 2
            if dist <= best_d:
                best, best_d = index, dist
        self._drag = best
        if best is not None:
            self._move(event)

    def _move(self, event) -> None:
        index = self._drag
        if index is None:
            return
        x, y = self._value(event)
        point = self.points[index]
        point["y"] = int(round(y))
        if self.fixed_x is None and 0 < index < len(self.points) - 1:
            left = int(self.points[index - 1].get("x", 0)) + 1
            right = 99 if index == len(self.points) - 2 else int(self.points[index + 1].get("x", 100)) - 1
            if index == len(self.points) - 2:
                right = 99
            point["x"] = int(max(left, min(right, round(x))))
        self.redraw()


class DevicePages:
    def __init__(self, app) -> None:
        self.app = app
        self._profile: dict = {}
        self._meters: dict[str, tk.IntVar] = {}
        self._readouts: dict[str, ctk.CTkLabel] = {}
        self._switches: dict[str, tk.BooleanVar] = {}
        self._choices: dict[str, tuple[tk.StringVar, dict[str, int]]] = {}
        self._eq: dict[str, tk.IntVar] = {}
        self._eq_readout: dict[str, ctk.CTkLabel] = {}
        self._curve: _Curve | None = None
        self._curve_points: list[dict] = []
        self._pedal_curves: dict[str, _Curve] = {}
        self._pedal_points: dict[str, list[dict]] = {}
        self._preset_labels: dict[str, ctk.CTkLabel] = {}
        self._profile_menus: list[ctk.CTkComboBox] = []
        self._profile_var = tk.StringVar(value=_profile_label("lmu", "sim", ""))
        self._profile_by_label: dict[str, tuple[str, str, str]] = {}
        self._library: dict = {}
        self._slot = ("lmu", "sim", "")
        self._loading_slot = False
        self.status = tk.StringVar(value="")

    def install(self) -> None:
        host = self.app._nav_host
        ctk.CTkFrame(host, height=1, fg_color=LINE).pack(fill="x", padx=18, pady=(12, 8))
        ctk.CTkLabel(host, text="DEVICES", font=self.app.font_small, text_color=MUTED, anchor="w").pack(anchor="w", padx=22, pady=(0, 4))
        self._built_pages: set[str] = set()
        for page_id, title in (("base", "Base"), ("wheel", "Wheel"), ("pedals", "Pedals")):
            self.app._nav_button(page_id, title)
        self.load()

    def ensure(self, name: str) -> None:
        if name in self._built_pages:
            return
        {"base": self._build_base, "wheel": self._build_wheel, "pedals": self._build_pedals}[name]()
        self._built_pages.add(name)
        self._fill_from_library()
        if name == "wheel":
            self.sync_rotary_choices()

    def load(self) -> None:
        try:
            raw = hostconfig.load_json(hostconfig.profile_path())
        except (OSError, ValueError):
            raw = {}
        self._library = normalize_library(raw if isinstance(raw, dict) else {})
        self._loading_slot = True
        try:
            self._fill_from_library()
        finally:
            self._loading_slot = False

    def _fill_from_library(self) -> None:
        sim, kind, key = self._slot
        entry = ensure_sim(self._library, sim)
        bucket = {"car": entry.get("cars"), "class": entry.get("classes")}.get(kind) or {}
        own = bool(key) and isinstance(bucket.get(key), dict)
        chosen = bucket.get(key) if own else entry.get("profile")
        self._profile = copy.deepcopy(chosen if isinstance(chosen, dict) else {})
        base = self._profile.get("base") or {}
        wheel = self._profile.get("wheel") or {}
        pedals = self._profile.get("pedals") or {}
        stored = ((self._profile.get("presets") or {}).get("pedals") or {})
        self._set_meter("steering_angle_deg", base.get("steering_angle_deg", 900))
        self._set_meter("game_steering_angle_deg", base.get("game_steering_angle_deg", 900))
        self._set_meter("game_ffb_percent", base.get("game_ffb_percent", 100))
        self._set_meter("max_torque_percent", base.get("max_torque_percent", 100))
        self._set_meter("max_wheel_speed_percent", base.get("max_wheel_speed_percent", 200))
        self._set_meter("interpolation", base.get("interpolation", 100))
        self._set_meter("road_filter", base.get("road_filter", 50))
        self._set_meter("damper_percent", base.get("damper_percent", 80))
        self._set_meter("friction_percent", base.get("friction_percent", 70))
        self._set_meter("inertia_percent", base.get("inertia_percent", 300))
        self._set_meter("spring_percent", base.get("spring_percent", 0))
        self._set_meter("speed_damping_percent", base.get("speed_damping_percent", 50))
        self._set_meter("speed_damping_start_kmh", base.get("speed_damping_start_kmh", 0))
        self._set_meter("soft_limit_strength_percent", base.get("soft_limit_strength_percent", 100))
        self._set_meter("soft_limit_game_force", base.get("soft_limit_game_force", 0))
        self._set_meter("game_spring_percent", base.get("game_spring_percent", 0))
        self._set_meter("game_damper_percent", base.get("game_damper_percent", 100))
        self._set_meter("game_inertia_percent", base.get("game_inertia_percent", 100))
        self._set_meter("game_friction_percent", base.get("game_friction_percent", 100))
        self._set_switch("ffb_reversal", base.get("ffb_reversal", False))
        self._set_switch("hands_off", base.get("hands_off", True))
        self._set_choice("hands_off_mode", HANDS_MODES, base.get("hands_off_mode", 2))
        eq = base.get("equalizer_percent") or {}
        for key, _label in EQ_BANDS:
            self._set_eq(key, eq.get(key, 100))
        self._curve_points = _curve_points(base.get("ffb_curve"))
        if self._curve is not None:
            self._curve.set_points(self._curve_points)
        self._set_choice("paddle_mode", PADDLE_MODES, wheel.get("paddle_mode", 2))
        modes = wheel.get("rotary_modes") if isinstance(wheel.get("rotary_modes"), list) else []
        for index in range(3):
            value = modes[index] if index < len(modes) else 1
            self._set_choice(f"rotary_mode_{index}", ROTARY_MODES, value)
        self._set_meter("clutch_bite_percent", wheel.get("clutch_bite_percent", 50))
        self._set_meter("rpm_brightness_percent", wheel.get("rpm_brightness_percent", 80))
        self._set_meter("button_brightness_percent", wheel.get("button_brightness_percent", 100))
        self._set_choice("rpm_mode", LIGHT_MODES, wheel.get("rpm_mode", 1))
        self._set_choice("button_mode", LIGHT_MODES, wheel.get("button_mode", 1))
        self._set_choice("rpm_standby", STANDBY_MODES, wheel.get("rpm_standby", 0))
        self._set_choice("button_standby", STANDBY_MODES, wheel.get("button_standby", 0))
        for name, curve_key, min_key, max_key in (
            ("throttle", "throttle_curve", "throttle_min", "throttle_max"),
            ("brake", "brake_curve", "brake_min", "brake_max"),
            ("clutch", "clutch_curve", "clutch_min", "clutch_max"),
        ):
            self._set_switch(f"{name}_reverse", pedals.get(f"{name}_reverse", 0))
            self._set_meter(min_key, stored.get(min_key, 0))
            self._set_meter(max_key, stored.get(max_key, 100))
            points = _pedal_points(pedals.get(curve_key))
            self._pedal_points[name] = points
            editor = self._pedal_curves.get(name)
            if editor is not None:
                editor.set_points(points)
        self._set_switch("brake_cut", pedals.get("brake_cut", 0))
        self._set_meter("brake_cut_threshold_percent", pedals.get("brake_cut_threshold_percent", 3))
        for key, label in self._preset_labels.items():
            label.configure(text=_preset_line(self._profile, key))
        self._rebuild_lists()
        self.status.set(_slot_status(sim, kind, key, bool(own)))

    def collect(self) -> dict:
        data = copy.deepcopy(self._profile) if isinstance(self._profile, dict) else {}
        base = data.setdefault("base", {})
        for key in (
            "steering_angle_deg", "game_steering_angle_deg", "game_ffb_percent", "max_torque_percent",
            "max_wheel_speed_percent", "interpolation", "road_filter", "damper_percent", "friction_percent",
            "inertia_percent", "spring_percent", "speed_damping_percent", "speed_damping_start_kmh",
            "soft_limit_strength_percent", "soft_limit_game_force", "game_spring_percent",
            "game_damper_percent", "game_inertia_percent", "game_friction_percent",
        ):
            if key in self._meters:
                base[key] = int(self._meters[key].get())
        if "ffb_reversal" in self._switches:
            base["ffb_reversal"] = bool(self._switches["ffb_reversal"].get())
        if "hands_off" in self._switches:
            base["hands_off"] = bool(self._switches["hands_off"].get())
        if "hands_off_mode" in self._choices:
            base["hands_off_mode"] = self._choice_value("hands_off_mode")
        if self._eq:
            base["equalizer_percent"] = {key: int(var.get()) for key, var in self._eq.items()}
        if self._curve is not None:
            base["ffb_curve"] = _export_curve(self._curve_points)
        wheel = data.setdefault("wheel", {})
        if "paddle_mode" in self._choices:
            wheel["paddle_mode"] = self._choice_value("paddle_mode")
        if "rotary_mode_0" in self._choices:
            wheel["rotary_modes"] = [self._choice_value(f"rotary_mode_{index}") for index in range(3)]
        for key in ("clutch_bite_percent", "rpm_brightness_percent", "button_brightness_percent"):
            if key in self._meters:
                wheel[key] = int(self._meters[key].get())
        for key in ("rpm_mode", "button_mode", "rpm_standby", "button_standby"):
            if key in self._choices:
                wheel[key] = self._choice_value(key)
        if "throttle_reverse" not in self._switches:
            return data
        pedals = data.setdefault("pedals", {})
        stored = data.setdefault("presets", {}).setdefault("pedals", {})
        for name in ("throttle", "brake", "clutch"):
            pedals[f"{name}_reverse"] = 1 if self._switches[f"{name}_reverse"].get() else 0
            stored[f"{name}_min"] = int(self._meters[f"{name}_min"].get())
            stored[f"{name}_max"] = int(self._meters[f"{name}_max"].get())
            points = self._pedal_points.get(name) or []
            curve = [int(point.get("y", 0)) for point in points]
            pedals[f"{name}_curve"] = curve
            for index, knot in enumerate(curve, start=1):
                stored[f"{name}_nonlinear{index}"] = knot
        pedals["brake_cut"] = 1 if self._switches["brake_cut"].get() else 0
        pedals["brake_cut_threshold_percent"] = int(self._meters["brake_cut_threshold_percent"].get())
        stored["brake_cut_enable"] = pedals["brake_cut"]
        stored["brake_cut_threshold_percent"] = pedals["brake_cut_threshold_percent"]
        return data

    def apply(self) -> None:
        data = self.collect()
        sim, kind, key = self._slot
        store_profile(self._library, sim, data, kind=kind, key=key)
        try:
            hostconfig.save_json(hostconfig.profile_path(), self._library)
        except OSError as exc:
            self.status.set(f"Could not save: {exc}")
            return
        self._profile = data
        self._rebuild_lists()
        if _remember_encoder_modes((data.get("wheel") or {}).get("rotary_modes")):
            supervisor = getattr(self.app, "supervisor", None)
            if supervisor is not None:
                supervisor.ctrl.restart()
            self._refresh_input_modes((data.get("wheel") or {}).get("rotary_modes") or [])
        sent = "Sent to the base, wheel and pedals."
        saved = "Saved. It is sent when wheel lights are running. Pit House has to stay closed."
        where = _slot_status(sim, kind, key, True)
        self.status.set(f"{sent if _push_profile(data) else saved} {where}")

    def sync_rotary_choices(self) -> None:
        """Show the Absolute / Increment choice that is saved for each rotary."""
        modes = _modes_from_ctrl()
        if not modes:
            return
        for index, mode in enumerate(modes[:3]):
            self._set_choice(f"rotary_mode_{index}", ROTARY_MODES, mode)

    def _refresh_input_modes(self, modes) -> None:
        labels = {0: "Absolute", 1: "Increment"}
        for row in getattr(self.app, "_encoder_vars", []):
            index = _encoder_index(row.get("id"))
            if index is None or index >= len(modes):
                continue
            row["mode"].set(labels.get(int(modes[index]), "Increment"))
            self.app._show_encoder_rows(row)

    # ----------------------------------------------------------------- widgets
    def _build_base(self) -> None:
        body = self._open("base", "Base", "base")
        card = self.app._card(body)
        self._section(card, "Steering", "Lock-to-lock angle, and the angle the game is told.")
        self._meter(card, "Maximum steering angle", "steering_angle_deg", 90, 2520, 10, "°")
        self._meter(card, "Maximum game steering angle", "game_steering_angle_deg", 90, 2520, 10, "°")

        card = self.app._card(body)
        self._section(card, "Force feedback", "Strength, torque and how quickly the wheel is allowed to move.")
        self._meter(card, "Force feedback strength", "game_ffb_percent", 0, 100, 1, "%")
        self._meter(card, "Maximum torque", "max_torque_percent", 0, 100, 1, "%")
        self._switch_row(card, "Force feedback reversal", "ffb_reversal")
        self._meter(card, "Maximum wheel speed", "max_wheel_speed_percent", 0, 200, 1, "%")
        self._meter(card, "Interpolation", "interpolation", 0, 100, 1, "%")
        self._meter(card, "Road sensitivity", "road_filter", 0, 100, 1, "%")

        card = self.app._card(body)
        self._section(card, "Mechanical", "Damper, friction, inertia and spring from the base itself.")
        self._meter(card, "Mechanical damper", "damper_percent", 0, 100, 1, "%")
        self._meter(card, "Mechanical friction", "friction_percent", 0, 100, 1, "%")
        self._meter(card, "Natural inertia", "inertia_percent", 0, 500, 1, "%")
        self._meter(card, "Mechanical spring", "spring_percent", 0, 100, 1, "%")
        self._meter(card, "Speed-dependent damping", "speed_damping_percent", 0, 100, 1, "%")
        self._meter(card, "Damping start speed", "speed_damping_start_kmh", 0, 400, 1, " km/h")

        card = self.app._card(body)
        self._section(card, "Soft limit", "The stop at the end of the steering angle.")
        self._meter(card, "Soft limit strength", "soft_limit_strength_percent", 0, 100, 1, "%")
        self._meter(card, "Game force kept past the stop", "soft_limit_game_force", 0, 20, 1, "%")

        card = self.app._card(body)
        self._section(card, "Hands-off protection", "Stops the wheel swinging when you let go.")
        self._switch_row(card, "Hands-off protection", "hands_off")
        self._choice(card, "Mode", "hands_off_mode", HANDS_MODES)

        card = self.app._card(body)
        self._section(card, "Road equalizer", "Gain at each frequency. 100 is unchanged. Drag a band up to add detail.")
        self._equalizer(card)

        card = self.app._card(body)
        self._section(card, "Force feedback curve", "Drag a point. The ends stay at 0% and 100% input.")
        self._curve_points = [dict(point) for point in _LINEAR_CURVE]
        self._curve = _Curve(card, self._curve_points)

        card = self.app._card(body)
        self._section(card, "Game effects", "How much of each game effect is allowed through.")
        self._meter(card, "Game spring", "game_spring_percent", 0, 100, 1, "%")
        self._meter(card, "Game damper", "game_damper_percent", 0, 100, 1, "%")
        self._meter(card, "Game inertia", "game_inertia_percent", 0, 100, 1, "%")
        self._meter(card, "Game friction", "game_friction_percent", 0, 100, 1, "%")

    def _build_wheel(self) -> None:
        body = self._open("wheel", "Wheel", "wheel")
        card = self.app._card(body)
        self._section(card, "Clutch paddles", "Buttons, one combined clutch, or two separate axes.")
        self._choice(card, "Paddle mode", "paddle_mode", PADDLE_MODES)
        self._meter(card, "Bite point", "clutch_bite_percent", 0, 100, 1, "%")

        card = self.app._card(body)
        self._section(
            card, "Rotaries",
            "Each position is a button keeps one button down for every stop. Each click sends a lower or higher pulse. "
            "This follows Absolute or Increment on the LMU page, and changing it here changes that too.",
        )
        for index, title in enumerate(("Rotary 1", "Rotary 2", "Rotary 3"), start=0):
            self._combo(card, title, f"rotary_mode_{index}", ROTARY_MODES)

        card = self.app._card(body)
        self._section(card, "Shift lights", "The RPM lamps. Telemetry follows the sim. Uni paints them while it is running.")
        self._meter(card, "Brightness", "rpm_brightness_percent", 0, 100, 1, "%")
        self._choice(card, "Mode", "rpm_mode", LIGHT_MODES)
        self._combo(card, "Standby", "rpm_standby", STANDBY_MODES)

        card = self.app._card(body)
        self._section(card, "Button lights", "The lamps in the buttons.")
        self._meter(card, "Brightness", "button_brightness_percent", 0, 100, 1, "%")
        self._choice(card, "Mode", "button_mode", LIGHT_MODES)
        self._combo(card, "Standby", "button_standby", STANDBY_MODES)

    def _build_pedals(self) -> None:
        body = self._open("pedals", "Pedals", "pedals")
        self._pedal_card(body, "Throttle", "throttle", cut=False)
        self._pedal_card(body, "Brake", "brake", cut=True)
        self._pedal_card(body, "Clutch", "clutch", cut=False)

    def _pedal_card(self, body, title: str, name: str, *, cut: bool) -> None:
        card = self.app._card(body)
        self._section(card, title, "Drag the curve. Reverse swaps the direction. Start and end are the usable travel.")
        self._switch_row(card, "Reverse", f"{name}_reverse")
        points = _pedal_points(None)
        self._pedal_points[name] = points
        self._pedal_curves[name] = _Curve(card, points, fixed_x=[20, 40, 60, 80, 100])
        self._meter(card, "Start of travel", f"{name}_min", 0, 100, 1, "%")
        self._meter(card, "End of travel", f"{name}_max", 0, 100, 1, "%")
        if cut:
            self._switch_row(card, "Brake cut", "brake_cut")
            self._meter(card, "Brake cut threshold", "brake_cut_threshold_percent", 0, 50, 1, "%")

    def _open(self, page_id: str, title: str, source_key: str):
        page = self.app._page(page_id)
        head = ctk.CTkFrame(page, fg_color=BG)
        head.pack(fill="x", padx=32, pady=(24, 6))
        ctk.CTkLabel(head, text=title, font=self.app.font_title, text_color=TEXT, anchor="w").pack(anchor="w")
        preset = ctk.CTkLabel(head, text="", font=self.app.font_body, text_color=ORANGE, anchor="w")
        preset.pack(anchor="w", pady=(4, 0))
        self._preset_labels[source_key] = preset
        ctk.CTkLabel(
            head, text="Each profile is a car, a class, or the default, and it belongs to one sim. A car profile is used first, then the class, then the default for that sim.",
            font=self.app.font_small, text_color=MUTED, anchor="w", justify="left", wraplength=760,
        ).pack(anchor="w", pady=(2, 0))
        row = ctk.CTkFrame(head, fg_color=BG)
        row.pack(fill="x", pady=(10, 0))
        menu = ctk.CTkComboBox(
            row, values=[_profile_label("lmu", "sim", "")], variable=self._profile_var, state="readonly",
            width=460, height=36, corner_radius=8, fg_color=FIELD, border_color=LINE,
            button_color="#3A3A3A", button_hover_color=ORANGE, dropdown_fg_color=CARD,
            dropdown_hover_color=RAISED, dropdown_text_color=TEXT, text_color=TEXT,
            font=self.app.font_body, command=self._on_profile_pick,
        )
        menu.pack(side="left")
        self._profile_menus.append(menu)
        self.app._ghost(row, "Save profile", self._save_profile_dialog, width=130).pack(side="left", padx=(8, 0))
        self.app._ghost(row, "Delete", self._remove_profile, width=90).pack(side="left", padx=(8, 0))
        body = self.app._scroll(page)
        bar = self.app._footer(page, "")
        ctk.CTkLabel(bar, textvariable=self.status, font=self.app.font_small, text_color=MUTED, anchor="w").pack(side="left")
        self.app._ghost(bar, "Revert", self.load, width=110).pack(side="right", padx=(8, 0))
        self.app._primary(bar, "Apply to the wheel", self.apply, width=190).pack(side="right")
        return body

    def _switch_to(self, sim: str, kind: str, key: str = "") -> None:
        sim_name = sim if sim in _SIM_LABEL else "lmu"
        if kind == "class":
            key = class_key(key)
        elif kind == "car":
            from moza.profiles import car_key
            key = car_key(key)
        else:
            kind, key = "sim", ""
        slot = (sim_name, kind, key)
        if slot == self._slot:
            self._rebuild_lists()
            return
        self._slot = slot
        self._loading_slot = True
        try:
            self._fill_from_library()
        finally:
            self._loading_slot = False

    def _rebuild_lists(self) -> None:
        sim, kind, key = self._slot
        rows: list[tuple[str, str, str]] = []
        for sim_id, _label in SIMS:
            for row_kind, row_key in entries(self._library, sim_id):
                rows.append((sim_id, row_kind, row_key))
        if kind in ("class", "car") and key and (sim, kind, key) not in rows:
            rows.append((sim, kind, key))
        labels = []
        self._profile_by_label = {}
        current = _profile_label(sim, kind, key)
        for row_sim, row_kind, row_key in rows:
            label = _profile_label(row_sim, row_kind, row_key)
            labels.append(label)
            self._profile_by_label[label] = (row_sim, row_kind, row_key)
            if (row_sim, row_kind, row_key) == (sim, kind, key):
                current = label
        self._loading_slot = True
        try:
            for menu in self._profile_menus:
                menu.configure(values=labels or [current])
                menu.set(current)
        finally:
            self._loading_slot = False

    def _on_profile_pick(self, label: str) -> None:
        if self._loading_slot:
            return
        picked = self._profile_by_label.get(label, ("lmu", "sim", ""))
        if picked == self._slot:
            return
        self._switch_to(*picked)

    def _save_profile_dialog(self) -> None:
        dialog = ctk.CTkToplevel(self.app.root)
        dialog.title("Save profile")
        dialog.configure(fg_color=BG)
        dialog.geometry("480x390")
        dialog.resizable(False, False)
        dialog.transient(self.app.root)
        from mozauni.gui import _dark_chrome
        _dark_chrome(dialog)
        ctk.CTkLabel(dialog, text="Save profile", font=self.app.font_head, text_color=TEXT, anchor="w").pack(
            anchor="w", padx=24, pady=(22, 4))
        ctk.CTkLabel(
            dialog, text="Store the base, wheel and pedals on screen. Apply to the wheel writes them and sends them.",
            font=self.app.font_small, text_color=MUTED, anchor="w", justify="left", wraplength=430,
        ).pack(anchor="w", padx=24, pady=(0, 12))
        sim_var = tk.StringVar(value=_SIM_LABEL.get(self._slot[0], "Le Mans Ultimate"))
        ctk.CTkComboBox(
            dialog, values=[label for _name, label in SIMS], variable=sim_var, state="readonly",
            width=280, height=36, corner_radius=8, fg_color=FIELD, border_color=LINE,
            button_color="#3A3A3A", button_hover_color=ORANGE, dropdown_fg_color=CARD,
            dropdown_hover_color=RAISED, dropdown_text_color=TEXT, text_color=TEXT, font=self.app.font_body,
        ).pack(anchor="w", padx=24, pady=(0, 12))
        mode = tk.StringVar(value="Car" if self._slot[1] == "car" else "Class" if self._slot[1] == "class" else "Default")
        fields = ctk.CTkFrame(dialog, fg_color=BG)
        class_name = self._slot[2] if self._slot[1] == "class" and self._slot[2] else "gt3"
        class_var = tk.StringVar(value=next((label for key, label in CLASS_LABELS if key == class_name), "GT3"))
        class_box = ctk.CTkComboBox(
            fields, values=[label for _key, label in CLASS_LABELS], variable=class_var, state="readonly",
            width=220, height=36, corner_radius=8, fg_color=FIELD, border_color=LINE,
            button_color="#3A3A3A", button_hover_color=ORANGE, dropdown_fg_color=CARD,
            dropdown_hover_color=RAISED, dropdown_text_color=TEXT, text_color=TEXT, font=self.app.font_body,
        )
        car_var = tk.StringVar(value=self._slot[2] if self._slot[1] == "car" else "")
        car_box = self.app._entry(fields, car_var, 280)

        def _show_fields(_value: str = "") -> None:
            class_box.pack_forget()
            car_box.pack_forget()
            if mode.get() == "Class":
                class_box.pack(anchor="w")
            elif mode.get() == "Car":
                car_box.pack(anchor="w")

        ctk.CTkSegmentedButton(
            dialog, values=["Default", "Class", "Car"], variable=mode, height=32,
            font=self.app.font_body, fg_color=FIELD, selected_color=ORANGE, selected_hover_color=ORANGE_HOVER,
            unselected_color=FIELD, unselected_hover_color=RAISED, text_color="#FFFFFF",
            command=_show_fields,
        ).pack(anchor="w", padx=24)
        fields.pack(fill="x", padx=24, pady=(12, 0))

        def _commit() -> None:
            profile = self.collect()
            sim = _SIM_ID.get(sim_var.get(), "lmu")
            chosen = mode.get()
            if chosen == "Class":
                self._keep_profile(sim, "class", class_var.get(), profile)
            elif chosen == "Car":
                if not car_var.get().strip():
                    return
                self._keep_profile(sim, "car", car_var.get(), profile)
            else:
                self._keep_profile(sim, "sim", "", profile)
            dialog.destroy()

        _show_fields()
        buttons = ctk.CTkFrame(dialog, fg_color=BG)
        buttons.pack(fill="x", padx=24, pady=18)
        self.app._ghost(buttons, "Cancel", dialog.destroy, width=110).pack(side="right")
        self.app._primary(buttons, "Save", _commit, width=110).pack(side="right", padx=(0, 8))
        dialog.lift()
        dialog.grab_set()

    def _keep_profile(self, sim: str, kind: str, key: str, profile: dict) -> None:
        store_profile(self._library, sim, profile, kind=kind, key=key)
        self._switch_to(sim, kind if kind != "sim" else "sim", key)
        self.status.set("Stored. Apply to the wheel saves it and sends it.")

    def _remove_profile(self) -> None:
        sim, kind, key = self._slot
        if kind == "sim":
            self.status.set("The sim profile stays. Remove a class or a car profile instead.")
            return
        entry = ensure_sim(self._library, sim)
        bucket = entry.get("cars") if kind == "car" else entry.get("classes")
        removed = bool(bucket) and key in bucket
        if removed:
            del bucket[key]
        self._switch_to(sim, "sim", "")
        if removed:
            self.status.set("Removed. Apply saves that. Cars without their own profile use the class, then the sim.")
        else:
            self.status.set("That profile was not saved yet.")

    def _section(self, parent, title: str, hint: str) -> None:
        ctk.CTkLabel(parent, text=title, font=self.app.font_head, text_color=TEXT, anchor="w").pack(anchor="w")
        ctk.CTkLabel(parent, text=hint, font=self.app.font_small, text_color=MUTED, anchor="w",
                     justify="left", wraplength=720).pack(anchor="w", pady=(2, 10))

    def _meter(self, parent, title: str, key: str, lo: int, hi: int, step: int, unit: str) -> None:
        block = ctk.CTkFrame(parent, fg_color=CARD)
        block.pack(fill="x", pady=(0, 10))
        row = ctk.CTkFrame(block, fg_color=CARD)
        row.pack(fill="x")
        ctk.CTkLabel(row, text=title, font=self.app.font_body, text_color=TEXT, anchor="w").pack(side="left")
        var = tk.IntVar(value=lo)
        self._meters[key] = var
        readout = ctk.CTkLabel(row, text=f"{lo}{unit}", font=self.app.font_head, text_color=ORANGE, anchor="e")
        readout.pack(side="right")
        self._readouts[key] = readout
        track = ctk.CTkFrame(block, fg_color=CARD, height=22)
        track.pack(fill="x", pady=(6, 0))
        steps = max(1, int(round((hi - lo) / step)))
        slider = ctk.CTkSlider(
            track, from_=lo, to=hi, number_of_steps=steps, height=16,
            progress_color=ORANGE, fg_color="#3A3A3A", button_color="#FFFFFF", button_hover_color="#FFFFFF",
            command=lambda value, var=var, readout=readout, unit=unit: self._on_meter(var, readout, unit, value),
        )
        slider.pack(fill="x")
        slider.set(lo)
        quiet_slider(slider)
        self.app._stretch(slider, track)
        slider._uni_key = key  # type: ignore[attr-defined]
        self._sliders = getattr(self, "_sliders", {})
        self._sliders[key] = slider

    def _on_meter(self, var: tk.IntVar, readout: ctk.CTkLabel, unit: str, value) -> None:
        number = int(round(float(value)))
        var.set(number)
        readout.configure(text=f"{number}{unit}")

    def _set_meter(self, key: str, value) -> None:
        try:
            number = int(round(float(value)))
        except (TypeError, ValueError):
            return
        var = self._meters.get(key)
        if var is None:
            return
        var.set(number)
        slider = getattr(self, "_sliders", {}).get(key)
        if slider is not None:
            slider.set(number)
        readout = self._readouts.get(key)
        if readout is not None:
            unit = readout.cget("text")
            suffix = "".join(ch for ch in unit if not ch.isdigit() and ch != "-")
            readout.configure(text=f"{number}{suffix}")

    def _switch_row(self, parent, title: str, key: str) -> None:
        row = ctk.CTkFrame(parent, fg_color=CARD)
        row.pack(fill="x", pady=(0, 8))
        ctk.CTkLabel(row, text=title, font=self.app.font_body, text_color=TEXT, anchor="w").pack(side="left")
        var = tk.BooleanVar(value=False)
        self._switches[key] = var
        self.app._switch(row, var).pack(side="right")

    def _set_switch(self, key: str, value) -> None:
        var = self._switches.get(key)
        if var is not None:
            var.set(bool(value) and value not in (0, "0"))

    def _choice(self, parent, title: str, key: str, options: tuple[tuple[str, int], ...]) -> None:
        row = ctk.CTkFrame(parent, fg_color=CARD)
        row.pack(fill="x", pady=(0, 8))
        ctk.CTkLabel(row, text=title, font=self.app.font_body, text_color=TEXT, anchor="w").pack(anchor="w", pady=(0, 6))
        labels = [name for name, _value in options]
        var = tk.StringVar(value=labels[0])
        self._choices[key] = (var, {name: value for name, value in options})
        ctk.CTkSegmentedButton(
            row, values=labels, variable=var, height=34, font=self.app.font_small,
            selected_color=ORANGE, selected_hover_color=ORANGE_HOVER,
            unselected_color=RAISED, unselected_hover_color="#333333",
            text_color="#FFFFFF",
        ).pack(anchor="w")

    def _combo(self, parent, title: str, key: str, options: tuple[tuple[str, int], ...]) -> None:
        row = ctk.CTkFrame(parent, fg_color=CARD)
        row.pack(fill="x", pady=(0, 8))
        ctk.CTkLabel(row, text=title, width=140, anchor="w", font=self.app.font_body, text_color=TEXT).pack(side="left")
        labels = [name for name, _value in options]
        var = tk.StringVar(value=labels[0])
        self._choices[key] = (var, {name: value for name, value in options})
        ctk.CTkComboBox(
            row, variable=var, values=labels, state="readonly", width=220, height=36,
            corner_radius=8, fg_color=FIELD, border_color=LINE, button_color="#3A3A3A",
            button_hover_color=ORANGE, dropdown_fg_color=CARD, dropdown_hover_color=RAISED,
            dropdown_text_color=TEXT, text_color=TEXT, font=self.app.font_body,
        ).pack(side="left")

    def _set_choice(self, key: str, options: tuple[tuple[str, int], ...], value) -> None:
        found = self._choices.get(key)
        if found is None:
            return
        var, _mapping = found
        label = _labels(options).get(int(value) if value is not None else 0, options[0][0])
        var.set(label)

    def _choice_value(self, key: str) -> int:
        var, mapping = self._choices[key]
        return int(mapping.get(var.get(), next(iter(mapping.values()))))

    def _equalizer(self, parent) -> None:
        row = ctk.CTkFrame(parent, fg_color=CARD)
        row.pack(fill="x", pady=(4, 0))
        for key, label in EQ_BANDS:
            column = ctk.CTkFrame(row, fg_color=CARD)
            column.pack(side="left", expand=True, fill="x")
            var = tk.IntVar(value=100)
            self._eq[key] = var
            readout = ctk.CTkLabel(column, text="100", font=self.app.font_small, text_color=ORANGE)
            readout.pack()
            self._eq_readout[key] = readout
            slider = ctk.CTkSlider(
                column, from_=0, to=200, number_of_steps=200, orientation="vertical",
                height=140, width=16, progress_color=ORANGE, fg_color="#3A3A3A",
                button_color="#FFFFFF", button_hover_color="#FFFFFF",
                command=lambda value, var=var, readout=readout: self._on_eq(var, readout, value),
            )
            slider.pack(pady=4)
            slider.set(100)
            quiet_slider(slider)
            self._eq_sliders = getattr(self, "_eq_sliders", {})
            self._eq_sliders[key] = slider
            ctk.CTkLabel(column, text=label, font=self.app.font_small, text_color=MUTED).pack()
        ctk.CTkLabel(parent, text="Hz", font=self.app.font_small, text_color=MUTED, anchor="e").pack(anchor="e")

    def _on_eq(self, var: tk.IntVar, readout: ctk.CTkLabel, value) -> None:
        number = int(round(float(value)))
        var.set(number)
        readout.configure(text=str(number))

    def _set_eq(self, key: str, value) -> None:
        try:
            number = int(round(float(value)))
        except (TypeError, ValueError):
            return
        number = max(0, min(200, number))
        var = self._eq.get(key)
        if var is not None:
            var.set(number)
        slider = getattr(self, "_eq_sliders", {}).get(key)
        if slider is not None:
            slider.set(number)
        readout = self._eq_readout.get(key)
        if readout is not None:
            readout.configure(text=str(number))


def _curve_points(raw) -> list[dict]:
    points = []
    if isinstance(raw, list):
        for item in raw[:6]:
            if isinstance(item, dict):
                points.append({"x": int(item.get("x", 0) or 0), "y": int(item.get("y", 0) or 0)})
    while len(points) < 6:
        template = _LINEAR_CURVE[len(points)]
        points.append({"x": template["x"], "y": template["y"]})
    points[0]["x"] = 0
    points[-1]["x"] = 100
    return points


def _export_curve(points: list[dict]) -> list[dict]:
    out = []
    for index, point in enumerate(points[:6]):
        x = 0 if index == 0 else (100 if index == 5 else int(point.get("x", 0)))
        out.append({"x": x, "y": int(point.get("y", 0))})
    return out


def _pedal_points(raw) -> list[dict]:
    values = []
    if isinstance(raw, list):
        for item in raw[:5]:
            try:
                values.append(int(round(float(item))))
            except (TypeError, ValueError):
                values.append(0)
    while len(values) < 5:
        values.append((len(values) + 1) * 20)
    return [{"x": x, "y": max(0, min(100, y))} for x, y in zip((20, 40, 60, 80, 100), values)]


def _profile_label(sim: str, kind: str, key: str = "") -> str:
    sim_name = _SIM_LABEL.get(sim, sim)
    if kind == "class" and key:
        return f"{sim_name} · {entry_label('class', key)}"
    if kind == "car" and key:
        return f"{sim_name} · {entry_label('car', key)}"
    return f"{sim_name} · Default"


def _slot_status(sim: str, kind: str, key: str, own: bool) -> str:
    name = _SIM_LABEL.get(sim, sim)
    if kind == "sim" or not key:
        return f"{name}, default."
    label = entry_label(kind, key)
    if own:
        return f"{name}, {label}."
    return f"{name}. No saved {label} yet, so these are the sim settings. Apply saves it."


def _preset_line(profile: dict, key: str) -> str:
    src = (profile.get("source") or {}).get(key) or {}
    devices = src.get("devices") or []
    device = str(devices[0]) if devices else ""
    name = str(src.get("name") or "")
    if device and name:
        return f"{device}   ·   {name}"
    return device or name or "Saved profile"


def _modes_from_ctrl() -> list[int] | None:
    """Hardware mode for rotary 1..3 from the profile that is driving."""
    try:
        raw = hostconfig.load_json(hostconfig.ctrl_path())
    except (OSError, ValueError):
        return None
    encoders = (raw.get("inputs") or {}).get("encoders") if isinstance(raw.get("inputs"), dict) else None
    module = sys.modules.get("moza_lights_main")
    if module is not None and hasattr(module, "live_session"):
        try:
            sim, _car, car_class = module.live_session()
        except Exception:
            sim, car_class = "", ""
        if sim == "lmu" and car_class:
            bucket = (raw.get("class_inputs") or {}).get(class_key(car_class))
            if isinstance(bucket, dict) and bucket.get("encoders"):
                encoders = bucket.get("encoders")
    if not isinstance(encoders, list):
        return None
    modes: dict[int, int] = {}
    for entry in encoders:
        if not isinstance(entry, dict):
            continue
        index = _encoder_index(str(entry.get("id") or ""))
        if index is None:
            continue
        modes[index] = 0 if str(entry.get("mode") or "") in ("position", "shift") else 1
    if not modes:
        return None
    return [modes.get(index, 1) for index in range(3)]


def _remember_encoder_modes(modes) -> bool:
    """Store the wheel's rotary modes as Absolute or Increment. True when one changed."""
    if not isinstance(modes, list) or not modes:
        return False
    try:
        raw = hostconfig.load_json(hostconfig.ctrl_path())
    except (OSError, ValueError):
        return False
    changed = False

    def visit(bucket) -> None:
        nonlocal changed
        if not isinstance(bucket, dict):
            return
        encoders = bucket.get("encoders")
        if not isinstance(encoders, list):
            return
        for entry in encoders:
            if not isinstance(entry, dict):
                continue
            index = _encoder_index(str(entry.get("id") or ""))
            if index is None or index >= len(modes):
                continue
            want = "position" if int(modes[index]) == 0 else "increment"
            if entry.get("mode") != want:
                entry["mode"] = want
                changed = True

    visit(raw.get("inputs") if isinstance(raw.get("inputs"), dict) else None)
    for bucket in (raw.get("class_inputs") or {}).values():
        visit(bucket)
    for bucket in (raw.get("car_inputs") or {}).values():
        visit(bucket)
    if not changed:
        return False
    hostconfig.save_json(hostconfig.ctrl_path(), raw)
    return True


def _push_profile(profile: dict) -> bool:
    module = sys.modules.get("moza_lights_main")
    if module is None or not hasattr(module, "request_profile"):
        return False
    try:
        return bool(module.request_profile(profile))
    except Exception:
        return False
