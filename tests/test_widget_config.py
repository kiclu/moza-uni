"""Widget config opens without TinyPedal's main window."""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["PYSIDE_OVERRIDE"] = "6"

_VENDOR = Path(__file__).resolve().parents[1] / "vendor" / "TinyPedal"
sys.path.insert(0, str(_VENDOR))
sys.path.insert(0, str(_VENDOR / "thirdparty"))

import tinypedal

tinypedal.override_pyside_version(6)

from PySide6.QtWidgets import QApplication, QMainWindow, QWidget
from tinypedal.ui._common import BaseDialog, _dialog_parent


class WidgetConfigTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def test_a_dialog_without_a_main_window_is_shown(self) -> None:
        def launch() -> None:
            dialog = BaseDialog(None)
            dialog.setWindowTitle("Penalty")
            dialog.resize(320, 200)
            dialog.open()

        launch()
        import gc
        gc.collect()
        self.app.processEvents()
        visible = [
            widget for widget in self.app.topLevelWidgets()
            if isinstance(widget, BaseDialog) and widget.isVisible()
        ]
        self.assertEqual(len(visible), 1)
        self.assertIsNone(visible[0].parent())
        visible[0].close()
        self.app.processEvents()

    def test_a_main_window_stays_the_parent(self) -> None:
        window = QMainWindow()
        child = QWidget(window)
        self.assertIs(child, _dialog_parent(child))
        window.close()

    def test_a_native_child_does_not_own_the_dialog(self) -> None:
        host = QWidget()
        host.setWindowTitle("host")
        host.resize(100, 100)
        host.show()
        pane = QWidget()
        pane.resize(50, 50)
        pane.show()
        self.app.processEvents()
        import ctypes
        user32 = ctypes.windll.user32
        set_parent = user32.SetParent
        set_parent.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        set_parent.restype = ctypes.c_void_p
        set_parent(int(pane.winId()), int(host.winId()))
        get_style = user32.GetWindowLongPtrW
        get_style.restype = ctypes.c_ssize_t
        get_style.argtypes = [ctypes.c_void_p, ctypes.c_int]
        style = get_style(int(pane.winId()), -16)
        user32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
        user32.SetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_ssize_t]
        user32.SetWindowLongPtrW(int(pane.winId()), -16, style | 0x40000000)
        if get_style(int(pane.winId()), -16) == 0:
            self.skipTest("this Qt platform has no native window style")
        self.assertIsNone(_dialog_parent(pane))
        dialog = BaseDialog(pane)
        self.assertIsNone(dialog.parent())
        dialog.close()
        pane.close()
        host.close()
        self.app.processEvents()
