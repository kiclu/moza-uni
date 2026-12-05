"""Draw TinyPedal's overlays inside Uni.

Qt has to run on the same thread as the settings window. Uni pumps Qt from
the tkinter loop. There is no second process and no TinyPedal tray icon.
"""

from __future__ import annotations

import io
import logging
import os
import sys
import threading

from mozauni.paths import tinypedal_data_root, tinypedal_source_root
from mozauni.tinypedal_bridge import missing_reason

log = logging.getLogger("mozauni.tinypedal")

_lock = threading.Lock()
_root = None
_queued = False
_booted = False
_qt = False
_running = False
_error = ""
_pane = None


def attach(root) -> None:
    """Call once the tk window exists, on the main thread."""
    global _root
    _root = root
    root.after(16, _pump)
    if _queued:
        root.after(0, _start_body)


def running() -> bool:
    return _running


def last_error() -> str:
    return _error


def request_start() -> None:
    global _queued
    with _lock:
        _queued = True
    root = _root
    if root is None:
        return
    root.after(0, _start_body)


def request_stop() -> None:
    """Unload the overlays. Safe to call from the thread that is quitting Uni."""
    root = _root
    if root is None or threading.current_thread() is threading.main_thread():
        _stop_body()
        return
    done = threading.Event()

    def job() -> None:
        try:
            _stop_body()
        finally:
            done.set()

    root.after(0, job)
    done.wait(timeout=20)


def request_reload() -> None:
    """Read the preset again. Call from the settings window's thread."""
    if not _running:
        return
    _reload_body()


def embed_settings(frame) -> str:
    """Put TinyPedal's settings tabs inside a Uni page.

    This does not connect to the sim, and it does not create a tray icon.
    TinyPedal's tray is created only by its own main window, which Uni never opens.
    """
    if os.environ.get("MOZA_UNI_SKIP_TINYPEDAL_UI"):
        return ""
    reason = missing_reason()
    if reason:
        return reason
    try:
        _ensure_booted()
        _mount(frame)
    except Exception as exc:
        log.exception("could not open TinyPedal settings")
        return str(exc).strip() or exc.__class__.__name__
    return ""


def _pump() -> None:
    root = _root
    if _qt:
        try:
            from PySide6.QtWidgets import QApplication
            app = QApplication.instance()
            if app is not None:
                app.processEvents()
        except Exception:
            log.debug("overlay pump failed", exc_info=True)
    if root is not None:
        try:
            root.after(16, _pump)
        except Exception:
            pass


def _start_body() -> None:
    global _queued, _booted, _running, _error
    with _lock:
        _queued = False
    if _running:
        return
    reason = missing_reason()
    if reason:
        _error = reason
        log.error("%s", reason)
        return
    try:
        _close_standalone()
        _ensure_booted()
        _load()
        _running = True
        _error = ""
        log.info("overlays are running inside Uni")
    except Exception as exc:
        _running = False
        _error = str(exc).strip() or exc.__class__.__name__
        log.exception("overlays failed to start")


def _stop_body() -> None:
    global _running
    if not _booted:
        _running = False
        return
    try:
        import tinypedal
        tinypedal.close()
    except Exception:
        log.exception("overlays failed to stop")
    _running = False
    log.info("overlays stopped")


def _reload_body() -> None:
    import tinypedal
    tinypedal.reload(reload_preset=True)


def _ensure_booted() -> None:
    global _booted
    if not _booted:
        _boot()
        _booted = True


def _mount(frame) -> None:
    """Parent the settings tabs into ``frame``. One pane for the life of the process."""
    global _pane
    from PySide6.QtCore import Qt
    log.info("creating TinyPedal settings tabs")
    from tinypedal.ui.app import TabView

    if _pane is None:
        from PySide6.QtWidgets import QApplication
        from tinypedal.ui._style import set_style_palette, set_style_window

        set_style_palette("Dark")
        pane = TabView(None)
        pane.setStyleSheet(set_style_window(QApplication.font().pointSize()))
        pane.setWindowFlag(Qt.WindowType.FramelessWindowHint, True)
        pane.setAttribute(Qt.WidgetAttribute.WA_NativeWindow, True)
        _pane = pane
        log.info("TinyPedal settings tabs created")
    pane = _pane
    _reparent(pane, frame)
    log.info("TinyPedal settings placed in the Uni window")
    frame.bind("<Configure>", lambda _event, pane=pane, frame=frame: _place(pane, frame), add="+")
    _place(pane, frame)


def _reparent(pane, frame) -> None:
    import ctypes
    from ctypes import wintypes

    hwnd = int(pane.winId())
    parent = int(frame.winfo_id())
    user32 = ctypes.windll.user32
    GWL_STYLE = -16
    WS_CHILD = 0x40000000
    WS_POPUP = 0x80000000
    WS_VISIBLE = 0x10000000
    user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
    user32.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
    user32.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
    user32.SetParent.argtypes = [wintypes.HWND, wintypes.HWND]
    style = user32.GetWindowLongPtrW(hwnd, GWL_STYLE)
    style = (style & ~WS_POPUP) | WS_CHILD | WS_VISIBLE
    user32.SetWindowLongPtrW(hwnd, GWL_STYLE, style)
    user32.SetParent(hwnd, parent)
    pane.show()
    _place(pane, frame)


def _place(pane, frame) -> None:
    import ctypes
    width = max(int(frame.winfo_width()), 200)
    height = max(int(frame.winfo_height()), 200)
    pane.setGeometry(0, 0, width, height)
    ctypes.windll.user32.MoveWindow(int(pane.winId()), 0, 0, width, height, True)


def _boot() -> None:
    """Import TinyPedal and load its settings. No tray, no sim connection.

    TinyPedal's files are relative to its own folder. That folder also holds
    the separate program's Qt 5 libraries. Leaving Uni's working directory
    there makes the packaged app load those libraries and abort, so the
    directory is only used while the paths are resolved.
    """
    data = tinypedal_data_root()
    source = tinypedal_source_root()
    previous = os.getcwd()
    os.chdir(data)
    try:
        for folder in (source, source / "thirdparty"):
            entry = str(folder)
            if entry not in sys.path:
                sys.path.insert(0, entry)
        os.environ["PYSIDE_OVERRIDE"] = "6"
        os.environ["RUN_FROM_SOURCE"] = "TRUE"
        sys.dont_write_bytecode = True

        import tinypedal
        tinypedal.override_pyside_version(6)
        _use_bundled_qt()

        from tinypedal import paths
        from tinypedal.constant import FILE
        from tinypedal.log_handler import set_logging_level

        path_global = paths.global_config_path()
        if tinypedal.logger:
            raise RuntimeError("overlays were already started")
        tinypedal.logger = logging.getLogger("tinypedal")
        tinypedal.log_stream = io.StringIO()
        set_logging_level(
            tinypedal.logger,
            path_global,
            FILE.LOG_APP,
            False,
            tinypedal.log_stream,
            1,
        )
        tinypedal._init_globals(False, path_global)
        _pin_paths(data, source)
    finally:
        os.chdir(previous)
    _init_qt()


def _use_bundled_qt() -> None:
    """Load Qt from the copy shipped with this program, not from another folder."""
    from pathlib import Path

    import PySide6
    from PySide6.QtCore import QCoreApplication

    plugins = Path(PySide6.__file__).resolve().parent / "plugins"
    if not plugins.is_dir():
        return
    os.environ["QT_PLUGIN_PATH"] = str(plugins)
    os.environ["QT_QPA_PLATFORM_PLUGIN_PATH"] = str(plugins / "platforms")
    QCoreApplication.setLibraryPaths([str(plugins)])


def _pin_paths(data, source) -> None:
    """Store TinyPedal's folders as absolute paths so Uni can leave that directory."""
    import os

    import tinypedal
    from tinypedal.constant import FILE

    user_path = tinypedal.cfg.user.config["user_path"]
    for key, value in user_path.items():
        if not isinstance(value, str) or not value:
            continue
        absolute = value if os.path.isabs(value) else os.path.abspath(value)
        if not absolute.endswith(("\\", "/")):
            absolute += "\\"
        try:
            setattr(tinypedal.cfg.path, key.replace("_path", ""), absolute)
        except AttributeError:
            continue
    images = data / "images"
    if not images.is_dir():
        images = source / "images"
    prefix = str(images) + os.sep
    for name in (
        "IMAGE_ICON",
        "IMAGE_TINYPEDAL",
        "IMAGE_COMPASS",
        "IMAGE_INSTRUMENT",
        "IMAGE_STEERING_WHEEL",
        "IMAGE_WEATHER",
    ):
        filename = os.path.basename(str(getattr(FILE, name)))
        setattr(type(FILE), name, prefix + filename)


def _init_qt() -> None:
    global _qt
    import tinypedal
    from tinypedal import ui

    tinypedal.logger.info("STARTING inside MOZA Uni")
    from PySide6.QtWidgets import QApplication
    if QApplication.instance() is None:
        try:
            ui.init(bool(tinypedal.cfg.application["enable_high_dpi_scaling"]))
        except Exception:
            log.info("high DPI setup failed, opening settings without it", exc_info=True)
            if QApplication.instance() is None:
                ui.init(False)
    tinypedal.cfg.set_next_to_load()
    tinypedal.cfg.load_user()
    tinypedal.cfg.save()
    _qt = True


def _load() -> None:
    from mozauni.telemetry import active, install_lmu_feed
    telemetry = active()
    if telemetry is not None:
        install_lmu_feed(telemetry)
    import tinypedal
    tinypedal.api.connect()
    tinypedal.api.start()
    tinypedal._load_modules()


def _close_standalone() -> None:
    """The old tray app draws the same overlays. Close it before Uni takes them."""
    try:
        import psutil
    except ImportError:
        return
    for proc in psutil.process_iter(["name"]):
        name = (proc.info.get("name") or "").lower()
        if name != "tinypedal.exe":
            continue
        log.info("closing the separate TinyPedal program")
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except psutil.TimeoutExpired:
            proc.kill()
