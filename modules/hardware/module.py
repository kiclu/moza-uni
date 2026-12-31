"""The wheelbase serial port, shared by every other module.

Lights, temperatures, and anything else that talks to the base register a
hook. This module is the only one that opens the port. Pit House has to be
closed, because the base allows one program on that port.

Session profiles for the base / wheel / pedals are applied here from the
host telemetry (and ACC when the host is idle), so a disabled lights module
does not block profile loading at session start.
"""

from __future__ import annotations

import logging
import time

from mozauni import hostconfig
from mozauni.loader import Module
from mozauni.paths import ensure_import_paths
from mozauni.session_profile import SessionProfiles

log = logging.getLogger("mozauni.hardware")


def create(host) -> "Hardware":
    return Hardware(host)


class Hardware(Module):
    name = "hardware"
    label = "Wheelbase"

    def __init__(self, host=None) -> None:
        super().__init__(host)
        self.link = None

    def _signal_stop(self) -> None:
        return None

    def _run(self) -> None:
        ensure_import_paths()
        from moza.link import WheelLink
        from moza.session import Session
        from moza.wheel import MozaWheel, WheelError

        cfg = _lights_config()
        cfg["profile_path"] = str(hostconfig.profile_path())
        link = WheelLink()
        self.link = link
        self.bus.publish("wheel", link)
        period = 1.0 / (float(cfg.get("update_hz", 60)) or 60.0)
        telemetry = self.host.telemetry if self.host is not None else None
        profiles = SessionProfiles(
            cfg, telemetry=telemetry, profile_path=cfg["profile_path"], bus=self.bus,
        )
        wheel = None
        try:
            while not self._stopping():
                wheel = _connect(cfg, self._stopping, MozaWheel, WheelError)
                if wheel is None:
                    return
                session = _session(wheel, cfg, Session)
                log.info("wheelbase connected on %s", wheel._port_name)
                _apply_wheel_config(wheel, cfg)
                try:
                    while not self._stopping():
                        now = time.monotonic()
                        if session is not None:
                            session.tick(now)
                        try:
                            profiles.tick(wheel)
                        except Exception:
                            log.exception("session profile tick failed")
                        link.fire(wheel, now)
                        elapsed = time.monotonic() - now
                        if elapsed < period:
                            time.sleep(period - elapsed)
                except WheelError as exc:
                    log.warning("wheelbase lost: %s", exc)
                    _close(wheel)
                    wheel = None
        finally:
            profiles.close()
            _close(wheel)
            link.wheel = None
            self.link = None
            self.bus.publish("wheel", None)
            log.info("wheelbase stopped")


def _lights_config() -> dict:
    try:
        return hostconfig.load_json(hostconfig.lights_path())
    except (OSError, ValueError):
        return {}


def _session(wheel, cfg: dict, session_type):
    sc = cfg.get("session") or {}
    if not sc.get("enabled", True):
        return None
    return session_type(wheel)


def _connect(cfg: dict, stop, wheel_type, error):
    port = cfg.get("port") or None
    model = cfg.get("model_override")
    sc = cfg.get("serial") or {}
    while not stop():
        wheel = wheel_type(
            port=port,
            model_override=model,
            dtr=bool(sc.get("dtr", False)),
            rts=bool(sc.get("rts", False)),
        )
        try:
            wheel.connect()
            return wheel
        except error as exc:
            log.warning("wheelbase: %s", exc)
            _close(wheel)
            deadline = time.monotonic() + 2.0
            while not stop() and time.monotonic() < deadline:
                time.sleep(0.1)
    return None


def _close(wheel) -> None:
    if wheel is None:
        return
    try:
        wheel.close()
    except Exception:
        log.debug("wheelbase close failed", exc_info=True)


def _apply_wheel_config(wheel, cfg: dict) -> None:
    """Restore firmware and motor state immediately after opening the wheel."""
    try:
        wheel.arm_live_leds()
    except Exception:
        log.debug("could not arm live LEDs", exc_info=True)
    brightness = cfg.get("brightness") or {}
    try:
        wheel.set_brightness(int(brightness.get("level", 15)))
    except Exception:
        log.debug("could not apply wheel brightness", exc_info=True)
    shift_kick = cfg.get("shift_kick") or {}
    if shift_kick.get("enabled", True):
        try:
            wheel.set_gearshift_vibration(int(shift_kick.get("intensity", 2)))
        except Exception:
            log.debug("could not apply gearshift vibration", exc_info=True)
    if cfg.get("enable_ffb", True):
        enable_ffb = getattr(wheel, "enable_ffb", None)
        if callable(enable_ffb):
            try:
                enable_ffb()
                log.info(
                    "sent wheelbase FFB re-arm command "
                    "(game USB FFB state is not verified)"
                )
            except Exception:
                log.warning("could not arm force feedback", exc_info=True)
