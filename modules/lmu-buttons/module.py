"""LMU wheel buttons through vJoy. Standalone entry: ``py -3 modules/lmu-buttons``."""

from __future__ import annotations

import logging
import sys

from mozauni import hostconfig
from mozauni.loader import Module, prepare_input
from mozauni.paths import ensure_import_paths
from mozauni.rotary import encoder_index

log = logging.getLogger("mozauni.modules")


def create(host) -> "Buttons":
    return Buttons(host)


class Buttons(Module):
    name = "ctrl"
    label = "LMU buttons"

    def __init__(self, host=None) -> None:
        super().__init__(host)
        # ``(car, class)`` from the host session broker; None when no sim is live.
        self._live_session: tuple[str, str] | None = None

    def on_session(self, sim: str, car: str, car_class: str) -> None:
        """Apply the matching class/car button map as soon as the session changes."""
        if sim:
            self._live_session = (str(car or ""), str(car_class or ""))
        else:
            self._live_session = None

    def _signal_stop(self) -> None:
        return None

    def _run(self) -> None:
        ensure_import_paths()
        prepare_input()
        from mozactrl.config import ConfigError, load_config
        from mozactrl.__main__ import run_forever

        path = str(hostconfig.ctrl_path())
        try:
            cfg = load_config(path)
        except ConfigError as exc:
            raise RuntimeError(str(exc)) from exc
        log.info("controls module starting")
        try:
            run_forever(
                cfg, stop=self._stopping, session=self._session, on_inputs=self._push_rotary_modes,
            )
        finally:
            log.info("controls module stopped")

    def _push_rotary_modes(self, encoders) -> None:
        """Ask the lights module to put each rotary in Absolute or Increment mode."""
        modes = []
        for encoder in encoders:
            index = encoder_index(getattr(encoder, "id", ""))
            if index is None:
                continue
            hardware = 0 if getattr(encoder, "mode", "") in ("position", "shift") else 1
            modes.append((index, hardware))
        if not modes:
            return
        send = self.bus.read("rotary-modes")
        if send is None:
            lights = sys.modules.get("moza_lights_main")
            send = getattr(lights, "request_rotary_modes", None) if lights is not None else None
        if send is None:
            return
        send(modes)
        log.info("rotary modes %s", modes)

    def _session(self) -> tuple[str, str] | None:
        """``(car, class)`` while a sim has a car. ``None`` means the reading is unknown."""
        if self._live_session is not None:
            return self._live_session
        if self.host is None:
            return None
        seen = self.bus.read("session")
        if isinstance(seen, tuple) and len(seen) >= 3 and seen[0]:
            return (str(seen[1] or ""), str(seen[2] or ""))
        common = self.host.telemetry.common()
        if not common.connected:
            return None
        if common.sim == "lmu":
            return (common.car, common.car_class)
        if common.sim:
            return ("", "")
        return None
