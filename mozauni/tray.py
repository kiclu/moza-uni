"""Tray icon. Quit, the log, and each module switch live here.

Double-click opens Settings. Closing the settings window leaves this icon
running, same as moza-lights left a windowless process you quit from the tray.
"""

from __future__ import annotations

import logging
import os
import subprocess
import threading
from typing import Callable, Optional

from mozauni.settings_model import overview_line

log = logging.getLogger("mozauni.tray")

try:
    import pystray
    from PIL import Image, ImageDraw
except ImportError:  # pragma: no cover
    pystray = None  # type: ignore
    Image = ImageDraw = None  # type: ignore


def available() -> bool:
    return pystray is not None and Image is not None


def _build_image() -> "Image.Image":
    """LED-strip glyph, the same idea as moza-lights, with a second row for
    the control module so the two apps are distinguishable in the tray."""
    size = 64
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle((2, 2, size - 3, size - 3), radius=14,
                           fill=(24, 24, 28, 255), outline=(70, 70, 78, 255), width=2)
    colors = [
        (235, 235, 240), (235, 235, 240),
        (245, 200, 60), (245, 160, 40),
        (240, 90, 30), (220, 40, 40),
    ]
    _dots(draw, colors, y0=16, y1=28)
    _dots(draw, [(90, 170, 255)] * 6, y0=36, y1=48)
    return img


def _dots(draw, colors, y0: int, y1: int) -> None:
    size = 64
    n = len(colors)
    margin, gap = 10, 3
    usable = size - 2 * margin - (n - 1) * gap
    width = max(4, usable // n)
    x = margin
    for color in colors:
        draw.rounded_rectangle((x, y0, x + width, y1), radius=2, fill=color + (255,))
        x += width + gap


class TrayIcon:
    def __init__(self, supervisor, on_settings: Callable[[], None],
                 on_quit: Callable[[], None], log_file: str) -> None:
        self._supervisor = supervisor
        self._on_settings = on_settings
        self._on_quit = on_quit
        self._log_file = log_file
        self._icon: Optional["pystray.Icon"] = None
        self._thread: Optional[threading.Thread] = None

    def start(self) -> bool:
        if not available():
            print("[tray] pystray/Pillow not installed - no tray icon "
                  "(pip install pystray Pillow)")
            return False
        if self._icon is not None:
            return True
        self._icon = pystray.Icon(
            "moza-uni", _build_image(), "MOZA Uni", self._menu(),
        )
        self._thread = threading.Thread(
            target=self._icon.run, name="moza-uni-tray", daemon=True,
        )
        self._thread.start()
        return True

    def _menu(self):
        sup = self._supervisor
        return pystray.Menu(
            pystray.MenuItem("Settings", self._settings, default=True),
            pystray.MenuItem(lambda _item: self._overview(), None, enabled=False),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(
                "Wheelbase", lambda: self._toggle("hardware"),
                checked=lambda _item: sup.hardware.enabled(),
            ),
            pystray.MenuItem(
                "Wheel lights", lambda: self._toggle("lights"),
                checked=lambda _item: sup.lights.enabled(),
            ),
            pystray.MenuItem(
                "Media", lambda: self._toggle("media"),
                checked=lambda _item: sup.media.enabled(),
            ),
            pystray.MenuItem(
                "LMU buttons", lambda: self._toggle("ctrl"),
                checked=lambda _item: sup.ctrl.enabled(),
            ),
            pystray.MenuItem(
                "Overlays", lambda: self._toggle("tinypedal"),
                checked=lambda _item: sup.tinypedal.enabled(),
            ),
            pystray.MenuItem(
                "Spotter", lambda: self._toggle("crewchief"),
                checked=lambda _item: sup.crewchief.enabled(),
            ),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Open log", self._open_log),
            pystray.MenuItem("Quit", self._quit),
        )

    def _settings(self, _icon, _item) -> None:
        self._on_settings()

    def _overview(self) -> str:
        sup = self._supervisor
        return overview_line(
            sup.lights.status(), sup.lights.enabled(),
            sup.ctrl.status(), sup.ctrl.enabled(),
            sup.media.status(), sup.media.enabled(),
            sup.tinypedal.status(), sup.tinypedal.enabled(),
            sup.crewchief.status(), sup.crewchief.enabled(),
        )

    def _toggle(self, name: str) -> None:
        module = self._supervisor.by_name(name)
        module.set_enabled(not module.enabled())
        self.set_title("MOZA Uni — " + self._overview())

    def _open_log(self, _icon, _item) -> None:
        path = self._log_file
        try:
            if not os.path.exists(path):
                open(path, "a", encoding="utf-8").close()
            os.startfile(path)  # type: ignore[attr-defined]
        except Exception:
            try:
                subprocess.Popen(["notepad.exe", path])
            except Exception:
                pass

    def _quit(self, icon, _item) -> None:
        try:
            self._on_quit()
        finally:
            icon.stop()

    def set_title(self, title: str) -> None:
        icon = self._icon
        if icon is not None:
            try:
                icon.title = title
            except Exception:
                pass

    def notify(self, title: str, message: str) -> None:
        icon = self._icon
        if icon is None:
            return
        try:
            icon.notify(message, title)
        except Exception:
            log.warning("could not show tray notification", exc_info=True)

    def stop(self) -> None:
        icon = self._icon
        self._icon = None
        if icon is not None:
            try:
                icon.stop()
            except Exception:
                pass
        thread = self._thread
        self._thread = None
        if thread is not None and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=2.0)
