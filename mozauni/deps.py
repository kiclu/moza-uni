"""Imports the frozen build has to see.

PyInstaller follows this module. The pieces that are missing on a given
machine stay optional so the settings window can still open and explain why
a module did not start.
"""

from __future__ import annotations


def preload() -> None:
    for name in (
        "serial",
        "serial.tools.list_ports",
        "sdl2",
        "sdl2dll",
        "pystray",
        "PIL",
        "PIL.Image",
        "PIL.ImageDraw",
        "customtkinter",
        "darkdetect",
        "pycaw",
        "pycaw.pycaw",
        "comtypes",
        "pyaccsharedmemory",
    ):
        try:
            __import__(name)
        except Exception:
            pass
