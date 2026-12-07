"""Wheel lights. Standalone entry: ``py -3 modules/wheel-lights``.

Inside Uni the wheelbase module owns the serial port. This module paints
the LEDs through a hook on that connection. On its own it opens the port.
"""

from __future__ import annotations

import importlib
import importlib.util
import logging
import sys
import threading
import time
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

    def on_session(self, sim: str, car: str, car_class: str) -> None:
        """When lights owns the port (hardware off), FrameDriver still applies
        profiles from its sim read. This hook is a no-op so a disabled lights
        module never blocks hardware or ctrl session apply.
        """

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
            if self._shared_port():
                self._run_attached(main, cfg)
            else:
                main.run(cfg, None, None, str(hostconfig.lights_path()))
        except KeyboardInterrupt:
            log.info("lights module stopped")
        else:
            log.info("lights module stopped")

    def _shared_port(self) -> bool:
        try:
            return hostconfig.module_enabled("hardware")
        except (KeyError, TypeError):
            return False

    def _run_attached(self, main, cfg: dict) -> None:
        """Paint LEDs on the wheelbase module's port.

        The hardware module writes session profiles. This path only follows the
        host session copy for LED logic, so a missed HostLMU wiring cannot
        leave the wheel on the idle animation during a live race.
        """
        link = None
        deadline = time.monotonic() + 30.0
        while not self._stopping() and time.monotonic() < deadline:
            link = self.bus.read("wheel")
            if link is not None:
                break
            time.sleep(0.05)
        if link is None or self._stopping():
            log.error("wheelbase connection was not ready; lights stayed off")
            return
        # Hardware already applies profiles; do not write them a second time.
        session = dict(cfg.get("session") or {})
        session["apply_profile"] = False
        cfg = dict(cfg)
        cfg["session"] = session
        driver = main.FrameDriver(cfg, str(hostconfig.lights_path()))
        if self.host is not None:
            from mozauni.session_profile import HostSimBridge
            driver.sim.close()
            driver.sim = HostSimBridge(self.host.telemetry, cfg)
        driver.open()
        # Hardware opens the wheel without the lights LED map. Standalone
        # lights used to apply that in _connect; without it the KS button
        # order stays identity and buttons 4/5 and 6/7 light each other.
        mapped: list = []

        def hook(wheel, now: float) -> None:
            if not mapped or mapped[0] is not wheel:
                main._apply_wheel_config(wheel, cfg)
                mapped.clear()
                mapped.append(wheel)
            driver.step(wheel, now)

        link.add_hook(hook)
        try:
            while not self._stopping():
                time.sleep(0.1)
        finally:
            link.remove_hook(hook)
            wheel = link.wheel
            if wheel is not None:
                try:
                    wheel.clear()
                except Exception:
                    log.debug("could not clear the wheel lights", exc_info=True)
            driver.close()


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
