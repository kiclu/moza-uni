"""A missed telemetry frame must not look like a new race start."""

from __future__ import annotations

import unittest

from mozauni.paths import ensure_import_paths

ensure_import_paths()

from sims import SimManager  # noqa: E402


class _Source:
    label = "Le Mans Ultimate"
    available = True

    def __init__(self) -> None:
        self.frames = []

    def read(self):
        return self.frames.pop(0)

    def close(self) -> None:
        return None


class SessionHoldTest(unittest.TestCase):
    def _manager(self) -> tuple[SimManager, _Source]:
        manager = SimManager({"sims": []})
        source = _Source()
        manager.sources = [source]
        return manager, source

    def test_one_missed_frame_keeps_the_session(self) -> None:
        manager, source = self._manager()
        live = object()
        source.frames = [live, None]
        self.assertIs(manager.read(), live)
        self.assertIs(manager.read(), live)
        self.assertIs(manager.active, source)

    def test_a_real_gap_ends_the_session(self) -> None:
        manager, source = self._manager()
        live = object()
        source.frames = [live, None, None]
        self.assertIs(manager.read(), live)
        manager._miss_since = 0.0
        self.assertIsNone(manager.read())
        self.assertIsNone(manager.active)
