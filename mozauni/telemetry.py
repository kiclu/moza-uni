"""The host's copy of Le Mans Ultimate.

Only this thread opens the game's telemetry block. Modules read ``common``
for the shared fields, ``state`` for the lights' normalized frame, and
``block`` for the raw bytes TinyPedal already knows how to read.

Add a field to :class:`Common` when another module needs something new.
"""

from __future__ import annotations

import logging
import threading
from dataclasses import dataclass

log = logging.getLogger("mozauni.telemetry")

_active: "Telemetry | None" = None


def active() -> "Telemetry | None":
    return _active

# How long a failed read can last before the copy is cleared.
_HOLD_TICKS = 100
_TICK = 0.01


@dataclass(frozen=True)
class Common:
    """Shared fields. Modules treat this as read-only."""

    connected: bool = False
    sim: str = ""
    car: str = ""
    car_class: str = ""
    track: str = ""
    session: str = ""
    rpm: float = 0.0
    max_rpm: float = 0.0
    gear: int = 0
    speed_kmh: float = 0.0
    ignition_on: bool = False


def common_from(state) -> Common:
    session = getattr(state, "session_type", None)
    name = getattr(session, "name", "") or ""
    if name == "UNKNOWN":
        name = ""
    return Common(
        connected=True,
        sim=str(getattr(state, "sim", "") or ""),
        car=str(getattr(state, "car_model", "") or ""),
        car_class=str(getattr(state, "car_class", "") or ""),
        track=str(getattr(state, "track", "") or ""),
        session=name.lower(),
        rpm=float(getattr(state, "rpm", 0.0) or 0.0),
        max_rpm=float(getattr(state, "max_rpm", 0.0) or 0.0),
        gear=int(getattr(state, "gear", 0) or 0),
        speed_kmh=float(getattr(state, "speed_kmh", 0.0) or 0.0),
        ignition_on=bool(getattr(state, "ignition_on", False)),
    )


class Telemetry:
    """One copy of the game, updated on a host thread."""

    def __init__(self, on_common=None) -> None:
        self._lock = threading.Lock()
        self._common = Common()
        self._state = None
        self._block = b""
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._on_common = on_common
        self._published: tuple[str, str, str] | None = None

    def start(self) -> None:
        global _active
        _active = self
        if self._thread is not None and self._thread.is_alive():
            return
        # Import on this thread before the worker and the lights module both
        # import ``sims``. Doing it from two threads deadlocks on ``sims.acc``
        # and the copy never starts, so lights and the overlay stay idle.
        from mozauni.paths import ensure_import_paths
        ensure_import_paths()
        import sims.acc  # noqa: F401
        import sims.lmu  # noqa: F401
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="moza-telemetry", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        thread = self._thread
        if thread is not None and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=3)

    def common(self) -> Common:
        with self._lock:
            return self._common

    def state(self):
        """Last normalized frame, or ``None`` when LMU has no car."""
        with self._lock:
            return self._state

    def block(self) -> bytes:
        """Last consistent copy of the game's mapping. Empty when there is none."""
        with self._lock:
            return self._block

    def _store(self, state, block: bytes, common: Common, *, keep_block: bool = False) -> None:
        with self._lock:
            self._state = state
            if not keep_block:
                self._block = block
            self._common = common
        identity = (common.sim, common.car, common.car_class) if common.connected else ("", "", "")
        if identity != self._published:
            self._published = identity
            callback = self._on_common
            if callback is not None:
                try:
                    callback(common)
                except Exception:
                    log.debug("session publish failed", exc_info=True)

    def _run(self) -> None:
        from mozauni.paths import ensure_import_paths
        ensure_import_paths()
        from sims.lmu import LMUSource

        source = LMUSource()
        misses = 0
        log.info("telemetry copy started")
        try:
            while not self._stop.is_set():
                try:
                    state, raw = source.read_frame()
                except Exception:
                    log.debug("telemetry read failed", exc_info=True)
                    state, raw = None, None
                if state is None:
                    misses += 1
                    if misses >= _HOLD_TICKS:
                        self._store(None, b"", Common())
                else:
                    misses = 0
                    self._store(state, raw or b"", common_from(state), keep_block=not raw)
                self._stop.wait(_TICK)
        finally:
            source.close()
            log.info("telemetry copy stopped")


def use_host_lmu(telemetry: Telemetry) -> None:
    """Make the lights' LMU source read the host copy instead of the game."""
    import sims

    class HostLMU:
        name = "lmu"
        label = "Le Mans Ultimate"
        available = True
        unavailable_reason = ""

        def read(self):
            return telemetry.state()

        def close(self) -> None:
            return None

    sims.SOURCES["lmu"] = HostLMU


def install_lmu_feed(telemetry: Telemetry) -> None:
    """TinyPedal reads the host copy. It does not open the game's mapping."""
    import ctypes

    from pyLMUSharedMemory.lmu_mmap import MMapControl

    if getattr(MMapControl, "_moza_host_feed", False):
        return

    original_create = MMapControl.create

    def create(self, access_mode: int = 0) -> None:
        if self._mmap_name != "LMU_Data":
            return original_create(self, access_mode)
        size = ctypes.sizeof(self._struct)
        self._mmap_buffer = _Closeable(size)
        self._live = bytearray(size)
        self._buffer = bytearray(size)
        _pull(self, telemetry)
        self._realtime = self._struct.from_buffer(self._live)
        self.data = self._struct.from_buffer(self._buffer)
        self.update = lambda: _pull(self, telemetry)

    MMapControl.create = create
    MMapControl._moza_host_feed = True


class _Closeable(bytearray):
    def close(self) -> None:
        return None


def _pull(mmap, telemetry: Telemetry) -> None:
    block = telemetry.block()
    if not block:
        return
    live = mmap._live
    n = min(len(live), len(block))
    live[:n] = block[:n]
    realtime = getattr(mmap, "_realtime", None)
    if realtime is None:
        mmap._buffer[:n] = live[:n]
        return
    if (
        realtime.generic.events.SME_UPDATE_SCORING
        or realtime.generic.events.SME_UPDATE_TELEMETRY
    ) and realtime.scoring.scoringInfo.mNumVehicles == realtime.telemetry.activeVehicles:
        mmap._buffer[:n] = live[:n]
