"""Track-limits box: last gain, and yellow then red as the score fills."""

from __future__ import annotations

import unittest
from pathlib import Path


def _helpers():
    path = (
        Path(__file__).resolve().parents[1]
        / "vendor" / "TinyPedal" / "tinypedal" / "widget" / "laps_and_position.py"
    )
    source = path.read_text(encoding="utf-8")
    start = source.index("def points_level")
    namespace = {}
    exec(source[start:], namespace)
    return namespace["points_level"], namespace["format_points"]


class TrackLimitsBoxTest(unittest.TestCase):
    def test_colors_follow_the_share_of_allowed_points(self) -> None:
        level, _format = _helpers()
        self.assertEqual(level(1.6, 5, 33, 66), 0)
        self.assertEqual(level(1.65, 5, 33, 66), 0)
        self.assertEqual(level(1.7, 5, 33, 66), 1)
        self.assertEqual(level(3.3, 5, 33, 66), 1)
        self.assertEqual(level(3.4, 5, 33, 66), 2)
        self.assertEqual(level(2, 0, 33, 66), 0)

    def test_the_last_gain_is_written_after_the_score(self) -> None:
        _level, format_points = _helpers()
        self.assertEqual(format_points(1.2, 5, 0), "1.200/5")
        self.assertEqual(format_points(1.6, 5, 0.4), "1.600/5 +0.400")
