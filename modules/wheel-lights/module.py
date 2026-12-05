"""Wheel lights. Standalone entry: ``py -3 modules/wheel-lights``."""

from __future__ import annotations

import importlib
import importlib.util
import logging
import sys
import threading
import traceback

from mozauni import hostconfig
from mozauni.loader import Module, prepare_input
from mozauni.paths import ensure_import_paths, lights_root

log = logging.getLogger("mozauni.modules")

_lights_main = None
_lights_lock = threading.Lock()


def create(host) -> "Lights":
    return Lights(host)


class Lights(Module):
    name = "lights"
    label = "Wheel lights"

    def __init__(self, host=None) -> None:
        super().__init__(host)
        self._main = None

    def _signal_stop(self) -> None:
        main = self._main
        if main is not None:
            main.set_running(False)

    def _run(self) -> None:
        ensure_import_paths()
        prepare_input()
        main = _load_lights_main()
        with self._lock:
            self._main = main
            if self._stop:
                return
            main.set_running(True)
        self.bus.publish("rotary-modes", main.request_rotary_modes)
        if self.host is not None:
            from mozauni.telemetry import use_host_lmu
            use_host_lmu(self.host.telemetry)
        try:
            _reload_led_logic()
        except Exception:
            self._error = traceback.format_exc()
            log.error("led_logic.py failed to reload:\n%s", self._error)
            return
        cfg = hostconfig.load_json(hostconfig.lights_path())
        cfg["profile_path"] = str(hostconfig.profile_path())
        cfg["run_media"] = False
        log.info("lights module starting")
        try:
            main.run(cfg, None, None, str(hostconfig.lights_path()))
        except KeyboardInterrupt:
            log.info("lights module stopped")
        else:
            log.info("lights module stopped")


def _load_lights_main():
    """Import moza-lights' ``main`` once, under a name that won't clash."""
    global _lights_main
    with _lights_lock:
        if _lights_main is not None:
            return _lights_main
        ensure_import_paths()
        path = lights_root() / "main.py"
        spec = importlib.util.spec_from_file_location("moza_lights_main", path)
        if spec is None or spec.loader is None:
            raise ImportError(f"could not load {path}")
        module = importlib.util.module_from_spec(spec)
        sys.modules["moza_lights_main"] = module
        try:
            spec.loader.exec_module(module)
        except Exception:
            sys.modules.pop("moza_lights_main", None)
            raise
        _lights_main = module
        return module


def _reload_led_logic() -> None:
    """Pick up edits to ``led_logic.py`` when the lights module starts again."""
    import led_logic
    importlib.reload(led_logic)
