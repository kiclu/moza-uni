"""Wheelbase temperature frames decode to degrees, and a poll stores them."""

from __future__ import annotations

import unittest

from mozauni.paths import ensure_import_paths

ensure_import_paths()

from moza.wheelbase import celsius_from_reply, heat, poll, reset, snapshot  # noqa: E402


class _Wheel:
    connected = True

    def exchange(self, group, device, payload, match=None, timeout=0.06):
        del group, device, match, timeout
        raw = {4: 4500, 5: 6125, 6: 3800}[payload[0]]
        return bytes([payload[0]]) + int(raw).to_bytes(2, "big", signed=True)


class WheelbaseTest(unittest.TestCase):
    def setUp(self) -> None:
        reset()

    def test_a_reply_is_hundredths_of_a_degree(self) -> None:
        self.assertEqual(celsius_from_reply(bytes([0x04, 0x11, 0x94])), 45.0)
        self.assertIsNone(celsius_from_reply(bytes([0x04])))
        self.assertIsNone(celsius_from_reply(b""))

    def test_heat_steps_up_at_the_thresholds(self) -> None:
        self.assertEqual(heat(None, 70, 85), -1)
        self.assertEqual(heat(69.9, 70, 85), 0)
        self.assertEqual(heat(70, 70, 85), 1)
        self.assertEqual(heat(85, 70, 85), 2)

    def test_a_poll_keeps_each_sensor(self) -> None:
        poll(_Wheel())
        reading = snapshot()
        self.assertEqual(reading.mcu, 45.0)
        self.assertEqual(reading.mos, 61.25)
        self.assertEqual(reading.motor, 38.0)
        self.assertGreater(reading.updated, 0)
