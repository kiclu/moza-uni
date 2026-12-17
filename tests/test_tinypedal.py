"""TinyPedal preset edits. Nothing here starts TinyPedal or opens the wheel."""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from mozauni.paths import seed_tinypedal_data, tinypedal_source_root
from mozauni.tinypedal_bridge import (
    missing_reason, module_names, read_view, save_view, widget_label, widget_names,
)


class PresetTest(unittest.TestCase):
    def test_a_partial_preset_keeps_keys_the_page_does_not_edit(self) -> None:
        root = Path(self._dir("root"))
        widget = root / "tinypedal" / "widget"
        widget.mkdir(parents=True)
        (widget / "fuel.py").write_text("# widget\n", encoding="utf-8")
        (widget / "_base.py").write_text("# skip\n", encoding="utf-8")
        (root / "run.py").write_text("# entry\n", encoding="utf-8")
        preset = root / "settings" / "default.json"
        preset.parent.mkdir()
        preset.write_text(json.dumps({
            "overlay": {"fixed_position": False, "auto_hide": True, "vr_compatibility": True},
            "fuel": {"enable": False, "opacity": 0.4},
            "preset": {"api_name": "Le Mans Ultimate", "version": "1"},
        }), encoding="utf-8")
        appdata = Path(self._dir("app"))

        view = read_view(root, appdata)
        self.assertEqual(widget_names(root), ["fuel"])
        self.assertFalse(view["widgets"]["fuel"])
        self.assertTrue(view["auto_hide"])
        self.assertFalse(view["show_window"])
        view["widgets"]["fuel"] = True
        view["lock"] = True
        view["api"] = "rFactor 2"
        view["show_window"] = True
        save_view(root, view, appdata)

        saved = json.loads(preset.read_text(encoding="utf-8"))
        self.assertTrue(saved["fuel"]["enable"])
        self.assertEqual(saved["fuel"]["opacity"], 0.4)
        self.assertTrue(saved["overlay"]["fixed_position"])
        self.assertTrue(saved["overlay"]["vr_compatibility"])
        self.assertEqual(saved["preset"]["version"], "1")
        self.assertEqual(saved["preset"]["api_name"], "rFactor 2")
        config = json.loads((appdata / "TinyPedal" / "config.json").read_text(encoding="utf-8"))
        self.assertTrue(config["application"]["show_at_startup"])
        self.assertEqual(widget_label("fuel_delta"), "Fuel Delta")

    def test_a_missing_checkout_is_explained(self) -> None:
        root = Path(self._dir("empty"))
        self.assertIn("not found", missing_reason(root).lower())

    def test_a_preset_without_source_files_still_lists_overlays(self) -> None:
        root = Path(self._dir("preset"))
        preset = root / "settings" / "default.json"
        preset.parent.mkdir(parents=True)
        preset.write_text(json.dumps({
            "overlay": {"fixed_position": False},
            "fuel": {"enable": True},
            "api_lmu": {"enable": True},
            "module_fuel": {"enable": True},
        }), encoding="utf-8")
        names = widget_names(root)
        self.assertIn("fuel", names)
        self.assertNotIn("api_lmu", names)
        self.assertNotIn("module_fuel", names)
        self.assertEqual(module_names(root), ["module_fuel"])
        view = read_view(root, Path(self._dir("app")))
        self.assertTrue(view["found"])
        self.assertTrue(view["widgets"]["fuel"])

    def test_the_overlay_code_lives_in_this_repo(self) -> None:
        root = tinypedal_source_root()
        self.assertEqual(root.name, "TinyPedal")
        self.assertEqual(root.parent.name, "vendor")
        self.assertTrue((root / "tinypedal" / "widget" / "laps_and_position.py").is_file())
        self.assertTrue((root / "thirdparty" / "pyLMUSharedMemory" / "lmu_data.py").is_file())

    def test_a_desktop_layout_is_copied_once(self) -> None:
        legacy = Path(self._dir("legacy"))
        settings = legacy / "settings"
        settings.mkdir(parents=True)
        (settings / "default.json").write_text('{"fuel": {"enable": true}}', encoding="utf-8")
        (legacy / "deltabest").mkdir()
        (legacy / "deltabest" / "spa.csv").write_text("lap", encoding="utf-8")
        appdata = Path(self._dir("appdata"))
        (appdata / "config.json").write_text('{"application": {}}', encoding="utf-8")
        (appdata / "shortcuts.json").write_text("{}", encoding="utf-8")
        dest = Path(self._dir("dest"))

        seed_tinypedal_data(dest, legacy, appdata)
        self.assertEqual(
            json.loads((dest / "settings" / "default.json").read_text(encoding="utf-8")),
            {"fuel": {"enable": True}},
        )
        self.assertEqual((dest / "deltabest" / "spa.csv").read_text(encoding="utf-8"), "lap")
        self.assertTrue((dest / "config.json").is_file())

        (dest / "settings" / "default.json").write_text('{"fuel": {"enable": false}}', encoding="utf-8")
        (settings / "default.json").write_text('{"fuel": {"enable": true}}', encoding="utf-8")
        seed_tinypedal_data(dest, legacy, appdata)
        self.assertFalse(
            json.loads((dest / "settings" / "default.json").read_text(encoding="utf-8"))["fuel"]["enable"]
        )

    def _dir(self, name: str) -> str:
        import tempfile
        return tempfile.mkdtemp(prefix=f"moza-uni-tp-{name}-")
