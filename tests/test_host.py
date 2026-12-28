"""Host config, settings round-trip, and the window, with both modules left off.

Nothing here opens the wheel or vJoy.
"""

from __future__ import annotations

import copy
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path

from mozauni import hostconfig
from mozauni.paths import ensure_import_paths
from mozauni.settings_model import (
    CTRL_FIELDS, LIGHTS_FIELDS, apply_control_edit, apply_fields, control_to_form,
    display_value, source_summary, validate_ctrl,
)


def _form_values(data: dict, fields) -> dict:
    values = {}
    for spec in fields:
        value = display_value(spec, data)
        if spec.kind == "bool":
            values[spec.key] = bool(value)
        else:
            values[spec.key] = "" if value is None else str(value)
    return values


class HomeTest(unittest.TestCase):
    def setUp(self) -> None:
        self._old = os.environ.get("MOZA_UNI_HOME")
        self.home = Path(tempfile.mkdtemp(prefix="moza-uni-test-"))
        os.environ["MOZA_UNI_HOME"] = str(self.home)

    def tearDown(self) -> None:
        if self._old is None:
            os.environ.pop("MOZA_UNI_HOME", None)
        else:
            os.environ["MOZA_UNI_HOME"] = self._old
        shutil.rmtree(self.home, ignore_errors=True)

    def test_first_run_copies_defaults_and_modules_can_be_disabled(self) -> None:
        created = hostconfig.ensure_config()
        self.assertTrue(created)
        self.assertTrue(hostconfig.lights_path().is_file())
        self.assertTrue(hostconfig.ctrl_path().is_file())
        self.assertTrue(hostconfig.module_enabled("lights"))
        self.assertTrue(hostconfig.module_enabled("media"))
        self.assertFalse(hostconfig.module_enabled("tinypedal"))
        media = json.loads(hostconfig.media_path().read_text(encoding="utf-8"))
        self.assertEqual(media["controls"]["media_up"], 4)
        self.assertEqual(media["controls"]["media_down"], 6)
        self.assertEqual(media["controls"]["media_left"], 7)
        self.assertEqual(media["controls"]["media_right"], 5)
        self.assertEqual(media["controls"]["media_play_pause"], 0)
        self.assertEqual(media["controls"]["media_modifier"], 32)
        hostconfig.set_module_enabled("lights", False)
        hostconfig.set_module_enabled("media", False)
        hostconfig.set_module_enabled("ctrl", False)
        self.assertFalse(hostconfig.module_enabled("lights"))
        self.assertFalse(hostconfig.module_enabled("media"))
        self.assertFalse(hostconfig.module_enabled("ctrl"))
        self.assertFalse(hostconfig.module_enabled("tinypedal"))
        # A second launch must not reset the switches or the copied stick bindings.
        self.assertFalse(hostconfig.ensure_config())
        self.assertFalse(hostconfig.module_enabled("lights"))
        self.assertFalse(hostconfig.module_enabled("media"))
        again = json.loads(hostconfig.media_path().read_text(encoding="utf-8"))
        self.assertEqual(again["controls"]["media_up"], 4)

    def test_disabled_modules_do_not_start(self) -> None:
        hostconfig.save_host({
            "show_on_start": False,
            "modules": {
                "lights": {"enabled": False},
                "media": {"enabled": False},
                "ctrl": {"enabled": False},
            },
        })
        from mozauni.modules import CtrlModule, LightsModule, MediaModule, TinyPedalModule
        lights = LightsModule()
        media = MediaModule()
        ctrl = CtrlModule()
        tinypedal = TinyPedalModule()
        lights.start()
        media.start()
        ctrl.start()
        tinypedal.start()
        self.assertFalse(lights.is_alive())
        self.assertFalse(media.is_alive())
        self.assertFalse(ctrl.is_alive())
        self.assertFalse(tinypedal.is_alive())
        self.assertEqual(lights.status(), "disabled")
        self.assertEqual(media.status(), "disabled")
        self.assertEqual(ctrl.status(), "disabled")
        self.assertEqual(tinypedal.status(), "disabled")
        lights.stop()
        media.stop()
        ctrl.stop()
        tinypedal.stop()

    def test_modules_are_separate_folders_on_one_bus(self) -> None:
        from mozauni.loader import Host, load_entry
        from mozauni.paths import modules_dir

        host = Host()
        loaded = []
        for folder in sorted(path for path in modules_dir().iterdir() if path.is_dir()):
            entry = folder / "module.py"
            self.assertTrue(entry.is_file(), folder.name)
            self.assertTrue((folder / "__main__.py").is_file(), folder.name)
            module = load_entry(entry, host)
            host.add(module)
            loaded.append(module.name)
        self.assertEqual(
            loaded, ["crewchief", "hardware", "ctrl", "media", "tinypedal", "lights"],
        )
        buttons = host.get("ctrl")
        from mozauni.telemetry import Common
        host.telemetry._store(None, b"", Common(
            connected=True, sim="lmu", car="oreca 07", car_class="LMP2",
        ))
        self.assertEqual(buttons._session(), ("oreca 07", "LMP2"))
        host.telemetry._store(None, b"", Common(connected=True, sim="acc"))
        self.assertEqual(buttons._session(), ("", ""))
        host.telemetry._store(None, b"", Common())
        self.assertIsNone(buttons._session())


class SettingsRoundTripTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        ensure_import_paths()

    def test_lights_form_keeps_the_led_map_and_blank_port(self) -> None:
        data = json.loads(Path("config/lights.json").read_text(encoding="utf-8"))
        out = apply_fields(data, LIGHTS_FIELDS, _form_values(data, LIGHTS_FIELDS))
        self.assertIsNone(out["port"])
        self.assertEqual(out["update_hz"], 60)
        self.assertEqual(out["leds"]["buttons"], data["leds"]["buttons"])
        self.assertEqual(out["sims"], ["lmu", "acc"])
        self.assertEqual(out["controls"]["brightness_modifier"], data["controls"]["brightness_modifier"])

    def test_ctrl_form_stays_valid_and_button_edits_stick(self) -> None:
        data = json.loads(Path("config/ctrl.json").read_text(encoding="utf-8"))
        out = apply_fields(data, CTRL_FIELDS, _form_values(data, CTRL_FIELDS))
        self.assertEqual(validate_ctrl(out), [])
        self.assertEqual(source_summary({"type": "button", "button": None}), "unassigned")
        control = copy.deepcopy(out["controls"][0])
        values = control_to_form(control)
        values["inc"] = "4"
        values["dec"] = "5"
        apply_control_edit(control, values)
        self.assertEqual(control["source"]["inc"], 4)
        self.assertEqual(control["source"]["dec"], 5)
        self.assertIn("dec 5 / inc 4", source_summary(control["source"]))


class StatusTextTest(unittest.TestCase):
    def test_status_is_plain_language(self) -> None:
        from mozauni.settings_model import describe_status
        self.assertEqual(describe_status("running", True), "Running")
        self.assertEqual(describe_status("disabled", False), "Off")
        self.assertEqual(
            describe_status("error: no game controller matching 'R3'", True),
            "The wheel was not found",
        )
        self.assertIn("vJoy", describe_status("error: the vJoy driver is not enabled", True))


class ProfileLibraryTest(unittest.TestCase):
    def test_each_sim_has_a_profile_and_a_car_is_optional(self) -> None:
        ensure_import_paths()
        from moza.profiles import active_key, normalize_library, select_profile, store_profile

        legacy = {
            "base": {"steering_angle_deg": 900},
            "presets": {"wheel": {"indicatorLedEffects": [1]}},
        }
        library = normalize_library(legacy)
        self.assertEqual(select_profile(library, "lmu")["base"]["steering_angle_deg"], 900)
        self.assertEqual(select_profile(library, "acc", "ferrari_296_gt3", "gt3")["base"]["steering_angle_deg"], 900)
        self.assertEqual(active_key(library, "lmu", "ferrari 499p", "hypercar"), ("lmu", "sim", ""))
        self.assertIsNone(select_profile(library, "iracing"))

        car = copy.deepcopy(select_profile(library, "lmu"))
        car["base"]["steering_angle_deg"] = 540
        store_profile(library, "lmu", car, kind="car", key="Ferrari 499P")
        group = copy.deepcopy(select_profile(library, "lmu"))
        group["base"]["steering_angle_deg"] = 720
        store_profile(library, "lmu", group, kind="class", key="GT3")
        self.assertEqual(active_key(library, "lmu", "ferrari 499p", "hypercar"), ("lmu", "car", "ferrari 499p"))
        self.assertEqual(select_profile(library, "lmu", "ferrari 499p", "hypercar")["base"]["steering_angle_deg"], 540)
        self.assertEqual(active_key(library, "lmu", "porsche 911 gt3", "gt3"), ("lmu", "class", "gt3"))
        self.assertEqual(select_profile(library, "lmu", "porsche 911 gt3", "gt3")["base"]["steering_angle_deg"], 720)
        self.assertEqual(select_profile(library, "lmu", "oreca 07", "lmp2")["base"]["steering_angle_deg"], 900)
        self.assertEqual(select_profile(library, "acc")["base"]["steering_angle_deg"], 900)
        self.assertEqual(select_profile(library, "lmu")["presets"]["wheel"]["indicatorLedEffects"], [1])


class WindowTest(unittest.TestCase):
    def setUp(self) -> None:
        self._old = os.environ.get("MOZA_UNI_HOME")
        self.home = Path(tempfile.mkdtemp(prefix="moza-uni-gui-"))
        os.environ["MOZA_UNI_HOME"] = str(self.home)
        os.environ["MOZA_UNI_SKIP_TINYPEDAL_UI"] = "1"
        hostconfig.ensure_config()
        hostconfig.set_module_enabled("lights", False)
        hostconfig.set_module_enabled("media", False)
        hostconfig.set_module_enabled("ctrl", False)

    def tearDown(self) -> None:
        if self._old is None:
            os.environ.pop("MOZA_UNI_HOME", None)
        else:
            os.environ["MOZA_UNI_HOME"] = self._old
        os.environ.pop("MOZA_UNI_SKIP_TINYPEDAL_UI", None)
        shutil.rmtree(self.home, ignore_errors=True)

    def test_window_loads_both_configs(self) -> None:
        import tkinter as tk
        from mozauni.gui import SettingsApp
        from mozauni.supervisor import Supervisor

        root = tk.Tk()
        root.withdraw()
        try:
            app = SettingsApp(root, Supervisor(), tray_ok=True)
            root.update_idletasks()
            app._show_page("lights")
            app._show_page("media")
            app._show_page("lmu")
            app._show_page("tinypedal")
            app._show_page("crewchief")
            app._show_page("base")
            lights = app.lights_form.collect()
            self.assertEqual(lights["brightness"]["level"], 15)
            self.assertEqual(lights["leds"]["rpm_count"], 10)
            app._toggle_binding_group("Systems")
            labels = _labels(root)
            self.assertIn("Wheel lights", labels)
            self.assertIn("Pit limiter", labels)
            self.assertIn("Save lights", labels)
            limiter = next(row for row in app._rows if row.control_id == "limiter")
            limiter.button.set("7")
            ctrl = app._collect_ctrl()
            saved = next(item for item in ctrl["controls"] if item["id"] == "limiter")
            self.assertEqual(saved["source"]["button"], 7)
            self.assertEqual(validate_ctrl(ctrl), [])
            self.assertEqual(app._profile_var.get(), "Default")
            self.assertIn("Save profile", labels)
            app._toggle_binding_group("Traction")
            self.assertIn("Traction control", _labels(root))
            app._ensure_profile("class", "gt3")
            app._toggle_binding_group("Brakes")
            bias = next(row for row in app._rows if row.control_id == "brake_bias")
            bias.dec.set("3")
            bias.inc.set("4")
            mapped = app._collect_ctrl()
            self.assertEqual(mapped["controls"][next(
                i for i, item in enumerate(mapped["controls"]) if item["id"] == "limiter"
            )]["source"]["button"], 7)
            gt3 = mapped["class_maps"]["gt3"]
            self.assertTrue(any(item.get("channel") == "brake_bias" for item in gt3))
            self.assertFalse(any(item.get("id") == "limiter" for item in gt3))
            self.assertEqual(validate_ctrl(mapped), [])
            self.assertIn("Media", labels)
            self.assertIn("Save media", labels)
            app._media_up.set("11")
            media = app._collect_media()
            self.assertEqual(media["controls"]["media_up"], 11)
            self.assertEqual(media["controls"]["media_play_pause"], 0)
            self.assertEqual(media["input"]["device_name"], "wheel")
            self.assertIn("Base", labels)
            self.assertIn("Wheel", labels)
            self.assertIn("Pedals", labels)
            self.assertEqual(app.devices._profile_var.get(), "Le Mans Ultimate · Default")
            self.assertIn("Save profile", labels)
            self.assertEqual(app.devices.collect()["base"]["steering_angle_deg"], 900)
            app.devices._meters["steering_angle_deg"].set(1080)
            app.devices._meters["max_torque_percent"].set(80)
            edited = app.devices.collect()
            self.assertEqual(edited["base"]["steering_angle_deg"], 1080)
            self.assertEqual(edited["base"]["max_torque_percent"], 80)
            self.assertIn("indicatorLedEffects", edited["presets"]["wheel"])
            app.devices._switch_to("lmu", "car", "Ferrari 499P")
            app.devices._meters["steering_angle_deg"].set(540)
            app.devices.apply()
            saved = json.loads(hostconfig.profile_path().read_text(encoding="utf-8"))
            self.assertEqual(saved["sims"]["lmu"]["cars"]["ferrari 499p"]["base"]["steering_angle_deg"], 540)
            self.assertEqual(saved["sims"]["lmu"]["profile"]["base"]["steering_angle_deg"], 900)
            self.assertEqual(saved["sims"]["acc"]["profile"]["base"]["steering_angle_deg"], 900)
            self.assertIn("indicatorLedEffects", saved["sims"]["lmu"]["profile"]["presets"]["wheel"])
            app.devices._switch_to("lmu", "class", "GT3")
            app.devices._meters["steering_angle_deg"].set(720)
            app.devices.apply()
            saved = json.loads(hostconfig.profile_path().read_text(encoding="utf-8"))
            self.assertEqual(saved["sims"]["lmu"]["classes"]["gt3"]["base"]["steering_angle_deg"], 720)
            self.assertEqual(saved["sims"]["lmu"]["cars"]["ferrari 499p"]["base"]["steering_angle_deg"], 540)
            app.hide()
            self.assertEqual(root.state(), "withdrawn")
        finally:
            root.destroy()


def _labels(widget) -> set[str]:
    found = set()
    try:
        text = widget.cget("text")
    except Exception:
        text = ""
    if text:
        found.add(text)
    for child in widget.winfo_children():
        found.update(_labels(child))
    return found


if __name__ == "__main__":
    unittest.main()
