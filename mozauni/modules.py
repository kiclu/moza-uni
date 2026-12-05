"""Run moza-lights and moza-ctrl on background threads, one switch each."""

from __future__ import annotations

import importlib
import logging
import os
import sys
import threading
import traceback

from mozauni import hostconfig
from mozauni.paths import ensure_import_paths

log = logging.getLogger("mozauni.modules")

_lights_main = None
_lights_lock = threading.Lock()


def prepare_input() -> None:
    """Set SDL hints before either module initialises the joystick subsystem.

    ``safe_ffb`` has to be decided before the first ``SDL_Init``. Changing it
    later needs a full restart of MOZA Uni, because the other module may
    already have opened the joystick.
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


def _load_lights_main():
    """Import moza-lights' ``main`` once, under a name that won't clash."""
    global _lights_main
    with _lights_lock:
        if _lights_main is not None:
            return _lights_main
        ensure_import_paths()
        import importlib.util
        path = __import__("mozauni.paths", fromlist=["lights_root"]).lights_root() / "main.py"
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


class Module:
    """One switchable background job."""

    name = ""
    label = ""

    def __init__(self) -> None:
        self._thread: threading.Thread | None = None
        self._stop = False
        self._error = ""
        self._lock = threading.Lock()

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


class LightsModule(Module):
    name = "lights"
    label = "Lights"

    def __init__(self) -> None:
        super().__init__()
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


class CtrlModule(Module):
    name = "ctrl"
    label = "Controls"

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
        self._lmu = None
        try:
            run_forever(
                cfg, stop=self._stopping, session=self._session, on_inputs=self._push_rotary_modes,
            )
        finally:
            source = getattr(self, "_lmu", None)
            if source is not None:
                source.close()
                self._lmu = None
        log.info("controls module stopped")

    def _push_rotary_modes(self, encoders) -> None:
        """Put each rotary in the mode selected for it: Absolute or Increment."""
        modes = []
        for encoder in encoders:
            index = _encoder_index(getattr(encoder, "id", ""))
            if index is None:
                continue
            hardware = 0 if getattr(encoder, "mode", "") in ("position", "shift") else 1
            modes.append((index, hardware))
        if not modes:
            return
        module = sys.modules.get("moza_lights_main")
        if module is None or not hasattr(module, "request_rotary_modes"):
            return
        module.request_rotary_modes(modes)
        log.info("rotary modes %s", modes)

    def _session(self) -> tuple[str, str] | None:
        """``(car, class)`` while LMU has a car. ``None`` means the reading is unknown."""
        module = sys.modules.get("moza_lights_main")
        if module is not None and hasattr(module, "live_session"):
            try:
                sim, car, car_class = module.live_session()
            except Exception:
                return None
            if sim == "lmu":
                return (car or "", car_class or "")
            if sim:
                return ("", "")
            return None
        return self._read_lmu_session()

    def _read_lmu_session(self) -> tuple[str, str] | None:
        if getattr(self, "_lmu", None) is None:
            from sims.lmu import LMUSource
            self._lmu = LMUSource()
        state = self._lmu.read()
        if state is None:
            return None
        return (state.car_model or "", state.car_class or "")


def _encoder_index(encoder_id: str) -> int | None:
    text = str(encoder_id or "")
    if not text.startswith("encoder_"):
        return None
    try:
        number = int(text.split("_", 1)[1])
    except (IndexError, ValueError):
        return None
    if 1 <= number <= 5:
        return number - 1
    return None


class MediaModule(Module):
    """Volume and track controls. Reads the wheel's buttons, never the light port."""

    name = "media"
    label = "Media"

    def _signal_stop(self) -> None:
        return None

    def _run(self) -> None:
        import time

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
