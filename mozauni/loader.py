"""Load standalone modules and let them share a few values.

Each module is a folder under ``modules/`` with ``module.py``. That file
exposes ``create(host)``. Modules do not import each other. Anything they
need to share is published on ``host.bus``.
"""

from __future__ import annotations

import importlib.util
import logging
import os
import threading
import traceback
from pathlib import Path

from mozauni import hostconfig
from mozauni.paths import modules_dir
from mozauni.telemetry import Telemetry

log = logging.getLogger("mozauni.modules")


class Bus:
    """Values one module publishes for the others to read."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._values: dict[str, object] = {}
        self._subs: dict[str, list] = {}

    def publish(self, key: str, value: object) -> None:
        with self._lock:
            self._values[key] = value
            listeners = list(self._subs.get(key, ()))
        for listener in listeners:
            try:
                listener(value)
            except Exception:
                log.exception("listener failed for %s", key)

    def read(self, key: str, default: object = None) -> object:
        with self._lock:
            return self._values.get(key, default)

    def subscribe(self, key: str, listener) -> None:
        with self._lock:
            self._subs.setdefault(key, []).append(listener)
            current = self._values.get(key, _MISSING)
        if current is not _MISSING:
            listener(current)


class Host:
    """What a module is given when it is created."""

    def __init__(self) -> None:
        self.bus = Bus()
        self.telemetry = Telemetry(on_common=self._publish_session)
        self._modules: dict[str, Module] = {}

    def _publish_session(self, common) -> None:
        """Tell modules the live sim / car / class as soon as telemetry sees it."""
        if common.connected and common.sim:
            self.bus.publish("session", (common.sim, common.car, common.car_class))
        else:
            self.bus.publish("session", ("", "", ""))

    def add(self, module: "Module") -> None:
        self._modules[module.name] = module

    def get(self, name: str) -> "Module | None":
        return self._modules.get(name)


class Module:
    """One switchable job. Subclasses implement ``_run`` and ``_signal_stop``."""

    name = ""
    label = ""

    def __init__(self, host: Host | None = None) -> None:
        self.host = host
        self.bus = host.bus if host is not None else Bus()
        self._thread: threading.Thread | None = None
        self._stop = False
        self._error = ""
        self._lock = threading.Lock()

    def mount_settings(self, parent) -> str:
        """Build this module's settings into a Uni page. Empty string means done."""
        return ""

    def on_session(self, sim: str, car: str, car_class: str) -> None:
        """Load this module's sim / class / car profile when the session changes.

        Default is a no-op. Modules that keep per-session profiles override
        this. The host session broker skips disabled modules.
        """

    def enabled(self) -> bool:
        return hostconfig.module_enabled(self.name)

    def set_enabled(self, enabled: bool) -> None:
        hostconfig.set_module_enabled(self.name, enabled)
        if enabled:
            self.start()
        else:
            self.stop_async()

    def is_alive(self) -> bool:
        thread = self._thread
        return thread is not None and thread.is_alive()

    def status(self) -> str:
        if self.is_alive():
            return "stopping" if self._stop else "running"
        if not self.enabled():
            return "disabled"
        if self._error:
            first = self._error.strip().splitlines()[-1]
            return f"error: {first}"
        return "stopped"

    def start(self) -> None:
        with self._lock:
            if self.is_alive() or not self.enabled():
                return
            self._stop = False
            self._error = ""
            self._thread = threading.Thread(
                target=self._guard, name=f"moza-{self.name}", daemon=True,
            )
            self._thread.start()

    def stop(self, timeout: float = 20.0) -> None:
        with self._lock:
            self._stop = True
            self._signal_stop()
            thread = self._thread
        if thread is not None and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=timeout)

    def stop_async(self) -> None:
        threading.Thread(target=self.stop, name=f"moza-{self.name}-stop", daemon=True).start()

    def restart(self) -> None:
        def work() -> None:
            self.stop()
            self.start()
        threading.Thread(target=work, name=f"moza-{self.name}-restart", daemon=True).start()

    def _guard(self) -> None:
        try:
            self._run()
        except Exception:
            self._error = traceback.format_exc()
            log.error("%s module failed:\n%s", self.name, self._error)

    def _run(self) -> None:
        raise NotImplementedError

    def _signal_stop(self) -> None:
        raise NotImplementedError

    def _stopping(self) -> bool:
        return self._stop


_MISSING = object()


def prepare_input() -> None:
    """Set SDL hints before any module opens the joystick.

    ``safe_ffb`` has to be decided before the first ``SDL_Init``. Changing it
    later needs a full restart of Uni, because another module may already
    have opened the joystick.
    """
    os.environ.setdefault("SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS", "1")
    try:
        lights = hostconfig.load_json(hostconfig.lights_path())
    except (OSError, ValueError):
        return
    if (lights.get("input") or {}).get("safe_ffb"):
        os.environ["SDL_DIRECTINPUT_ENABLED"] = "0"
        os.environ.setdefault("SDL_JOYSTICK_RAWINPUT", "1")
        os.environ.setdefault("SDL_JOYSTICK_WGI", "1")


def load_modules(host: Host, folder: Path | None = None) -> list[Module]:
    """Create every module under ``modules/`` that has a ``module.py``."""
    root = folder or modules_dir()
    found: list[Module] = []
    if not root.is_dir():
        log.error("module folder is missing: %s", root)
        return found
    for path in sorted(root.iterdir()):
        entry = path / "module.py"
        if not path.is_dir() or not entry.is_file():
            continue
        module = load_entry(entry, host)
        host.add(module)
        found.append(module)
    return found


def load_entry(entry: Path, host: Host) -> Module:
    spec = importlib.util.spec_from_file_location(f"moza_module_{entry.parent.name}", entry)
    if spec is None or spec.loader is None:
        raise ImportError(f"could not load {entry}")
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    create = getattr(loaded, "create", None)
    if create is None:
        raise ImportError(f"{entry} has no create(host)")
    module = create(host)
    if not isinstance(module, Module):
        raise TypeError(f"{entry} create(host) did not return a Module")
    return module


def run_standalone(entry: Path) -> None:
    """Start one module and wait until it stops. Used by each module's ``__main__``."""
    import time

    logging.basicConfig(level=logging.INFO, format="%(message)s")
    host = Host()
    module = load_entry(entry, host)
    host.add(module)
    hostconfig.set_module_enabled(module.name, True)
    host.telemetry.start()
    module.start()
    try:
        while module.is_alive():
            time.sleep(0.2)
    except KeyboardInterrupt:
        pass
    module.stop()
    host.telemetry.stop()
