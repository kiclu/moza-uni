"""Shared session identity and wheelbase profile apply.

``SessionBroker`` always publishes ``(sim, car, class)`` on the host bus and
calls each enabled module's ``on_session`` hook, so every module that keeps
per-sim / per-class / per-car profiles can load them at session start without
depending on another module being on.

``SessionProfiles`` writes the matching wheelbase profile on the serial port
the hardware module owns. Lights may still paint from the same session; a
disabled lights module must not block this path.
"""

from __future__ import annotations

import logging
import sys
import threading
from types import SimpleNamespace

log = logging.getLogger("mozauni.session")


class SessionProfiles:
    """Watch session identity and write the matching profile to the wheelbase."""

    def __init__(
        self,
        cfg: dict,
        *,
        telemetry=None,
        profile_path: str | None = None,
        bus=None,
    ) -> None:
        self.cfg = cfg
        self.telemetry = telemetry
        self.profile_path = profile_path or cfg.get("profile_path")
        self.bus = bus
        self._acc = None
        self._applied_pair: tuple[str, str, str] | None = None
        self._applied_key: tuple[str, str, str] | None = None
        self._live = ("", "", "")
        self._was_live = False

    @property
    def live(self) -> tuple[str, str, str]:
        return self._live

    def close(self) -> None:
        acc = self._acc
        self._acc = None
        if acc is not None:
            try:
                acc.close()
            except Exception:
                log.debug("ACC session source close failed", exc_info=True)

    def tick(self, wheel) -> None:
        """Send the car / class / sim profile when the live session changes."""
        sc = self.cfg.get("session") or {}
        state = self._read_state()
        if state is None:
            self._was_live = False
            return
        sim = str(getattr(state, "sim", "") or "")
        car = str(getattr(state, "car_model", "") or "")
        car_class = str(getattr(state, "car_class", "") or "")
        if not sim:
            self._was_live = False
            return
        pair = (sim, car, car_class)
        self._live = pair
        if self.bus is not None:
            self.bus.publish("session", pair)
        if not self._was_live and self.cfg.get("enable_ffb", True):
            enable_ffb = getattr(wheel, "enable_ffb", None)
            if callable(enable_ffb):
                try:
                    enable_ffb()
                    log.info("force feedback re-armed for live session")
                except Exception:
                    log.warning("could not re-arm force feedback", exc_info=True)
        self._was_live = True
        if not sc.get("enabled", True) or not sc.get("apply_profile", True):
            return
        if pair == self._applied_pair and self._applied_key is not None:
            return
        from moza.profiles import active_key, entry_label, load_library, select_profile
        from moza.session import apply_profile, send_rotary_modes

        try:
            library = load_library(self.profile_path or None)
        except (OSError, ValueError) as exc:
            log.warning("profile was not applied: %s", exc)
            self._applied_pair = pair
            return
        key = active_key(library, sim, car, car_class)
        self._applied_pair = pair
        if not key[0] or key == self._applied_key:
            return
        profile = select_profile(library, sim, car, car_class)
        if not profile:
            return
        try:
            apply_profile(wheel, profile)
        except Exception as exc:
            log.warning("profile was not applied: %s", exc)
            return
        if self.cfg.get("enable_ffb", True):
            enable_ffb = getattr(wheel, "enable_ffb", None)
            if callable(enable_ffb):
                try:
                    enable_ffb()
                except Exception:
                    log.warning("force feedback re-arm after profile apply failed", exc_info=True)
        hold = _rotary_hold()
        if hold:
            try:
                send_rotary_modes(wheel, hold)
                log.info("rotary modes %s", hold)
            except Exception as exc:
                log.warning("rotary modes were not applied: %s", exc)
        self._applied_key = key
        label = sim if key[1] == "sim" else f"{sim} / {entry_label(key[1], key[2])}"
        log.info("profile applied for %s", label)
        if self.bus is not None:
            self.bus.publish("profile-loaded", label)

    def _read_state(self):
        """Prefer the shared bus session, then host LMU, then ACC."""
        if self.bus is not None:
            seen = self.bus.read("session")
            if isinstance(seen, tuple) and len(seen) >= 3 and seen[0]:
                return SimpleNamespace(
                    sim=str(seen[0] or ""),
                    car_model=str(seen[1] or ""),
                    car_class=str(seen[2] or ""),
                )
        if self.telemetry is not None:
            state = self.telemetry.state()
            if state is not None:
                return state
            common = self.telemetry.common()
            if common.connected and common.sim:
                return SimpleNamespace(
                    sim=common.sim,
                    car_model=common.car,
                    car_class=common.car_class,
                )
        return self._read_acc()

    def _read_acc(self):
        names = [str(name).lower() for name in (self.cfg.get("sims") or ())]
        if "acc" not in names:
            return None
        if self._acc is None:
            try:
                from sims.acc import ACCSource
            except Exception:
                log.debug("ACC session source unavailable", exc_info=True)
                return None
            src = ACCSource()
            if not src.available:
                return None
            self._acc = src
        try:
            return self._acc.read()
        except Exception:
            log.debug("ACC session read failed", exc_info=True)
            return None


class SessionBroker:
    """Publish live sim / car / class for every module, independent of hardware.

    Runs next to host telemetry. LMU comes from the host copy; ACC is opened
    here when LMU is idle. Enabled modules receive ``on_session``; disabled
    ones are skipped so they cannot block the others.
    """

    def __init__(self, host, cfg: dict | None = None) -> None:
        self.host = host
        self.cfg = cfg or {}
        self._bridge = HostSimBridge(host.telemetry, self.cfg)
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._last: tuple[str, str, str] | None = None

    @property
    def live(self) -> tuple[str, str, str]:
        return self._last or ("", "", "")

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(
            target=self._run, name="moza-session", daemon=True,
        )
        self._thread.start()

    def stop(self, timeout: float = 2.0) -> None:
        self._stop.set()
        thread = self._thread
        if thread is not None and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=timeout)
        self._bridge.close()

    def _run(self) -> None:
        log.info("session broker started")
        try:
            while not self._stop.is_set():
                self._tick()
                self._stop.wait(0.1)
        finally:
            log.info("session broker stopped")

    def _tick(self) -> None:
        state = self._bridge.read()
        if state is None:
            pair = ("", "", "")
        else:
            pair = (
                str(getattr(state, "sim", "") or ""),
                str(getattr(state, "car_model", "") or ""),
                str(getattr(state, "car_class", "") or ""),
            )
        if pair == self._last:
            return
        self._last = pair
        try:
            self.host.bus.publish("session", pair)
        except Exception:
            log.debug("session bus publish failed", exc_info=True)
        modules = list(getattr(self.host, "_modules", {}).values())
        for module in modules:
            try:
                if not module.enabled():
                    continue
                module.on_session(*pair)
            except Exception:
                log.exception(
                    "on_session failed for %s", getattr(module, "name", module),
                )


class HostSimBridge:
    """SimManager stand-in so attached lights read the host session copy.

    LMU comes from the host telemetry thread. ACC is opened here only when the
    host has no car, so a disabled lights module is not required for profiles.
    """

    def __init__(self, telemetry, cfg: dict | None = None) -> None:
        self.telemetry = telemetry
        self.cfg = cfg or {}
        self._acc = None
        self.active = None
        self.sources = [_Source("lmu", "Le Mans Ultimate")]
        names = [str(name).lower() for name in (self.cfg.get("sims") or ("lmu", "acc"))]
        if "acc" in names:
            try:
                from sims.acc import ACCSource
            except Exception:
                log.debug("ACC bridge unavailable", exc_info=True)
            else:
                src = ACCSource()
                if src.available:
                    self._acc = src
                    self.sources.append(src)

    @property
    def available(self) -> bool:
        return True

    def read(self):
        state = self.telemetry.state() if self.telemetry is not None else None
        if state is not None:
            self.active = self.sources[0]
            return state
        if self.telemetry is not None:
            common = self.telemetry.common()
            if common.connected and common.sim:
                self.active = self.sources[0]
                return SimpleNamespace(
                    sim=common.sim,
                    car_model=common.car,
                    car_class=common.car_class,
                    max_rpm=common.max_rpm,
                    rpm=common.rpm,
                    gear=common.gear,
                    speed_kmh=common.speed_kmh,
                    ignition_on=common.ignition_on,
                )
        if self._acc is not None:
            state = self._acc.read()
            if state is not None:
                self.active = self._acc
                return state
        self.active = None
        return None

    def close(self) -> None:
        if self._acc is not None:
            try:
                self._acc.close()
            except Exception:
                log.debug("ACC bridge close failed", exc_info=True)
            self._acc = None
        self.active = None


class _Source:
    def __init__(self, name: str, label: str) -> None:
        self.name = name
        self.label = label
        self.available = True


def _rotary_hold():
    lights = sys.modules.get("moza_lights_main")
    if lights is None:
        return None
    hold = getattr(lights, "_rotary_hold", None)
    return list(hold) if hold else None
