"""Media keys from the wheel stick. Standalone entry: ``py -3 modules/media``."""

from __future__ import annotations

import logging
import time
import traceback

from mozauni import hostconfig
from mozauni.loader import Module, prepare_input
from mozauni.paths import ensure_import_paths

log = logging.getLogger("mozauni.modules")


def create(host) -> "Media":
    return Media(host)


class Media(Module):
    """Volume and track controls. Reads the wheel's buttons, never the light port."""

    name = "media"
    label = "Media"

    def _signal_stop(self) -> None:
        return None

    def _run(self) -> None:
        ensure_import_paths()
        prepare_input()
        from media_control import MediaControl
        from wheel_input import WheelInput

        cfg = hostconfig.load_json(hostconfig.media_path())
        try:
            lights = hostconfig.load_json(hostconfig.lights_path())
        except (OSError, ValueError):
            lights = {}
        safe_ffb = bool((lights.get("input") or {}).get("safe_ffb", False))
        src = cfg.get("input") or {}
        controls = WheelInput(
            device_name=src.get("device_name", "wheel"),
            device_index=src.get("device_index"),
            safe_ffb=safe_ffb,
            source="media",
        )
        media = MediaControl(cfg)
        if not controls.available:
            raise RuntimeError("PySDL2 is not installed")
        hz = float(cfg.get("update_hz", 60) or 60)
        period = 1.0 / hz
        log.info("media module starting")
        try:
            if media.enabled:
                src_name = f"hat {media.hat}" if media.hat is not None else "buttons"
                log.info("media listening (%s), hold %s", src_name, media.mod)
            else:
                log.info("media has no buttons configured")
            while not self._stopping():
                loop_start = time.monotonic()
                try:
                    pressed = controls.poll()
                    if media.enabled:
                        media.update(pressed, controls.poll_hats(), loop_start)
                except Exception:
                    log.debug("media poll error:\n%s", traceback.format_exc())
                deadline = loop_start + period
                while not self._stopping() and time.monotonic() < deadline:
                    time.sleep(0.01)
        finally:
            controls.close()
        log.info("media module stopped")
