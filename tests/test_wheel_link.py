"""Hooks on the shared wheelbase connection run with the live wheel."""

from __future__ import annotations

import unittest

from mozauni.paths import ensure_import_paths

ensure_import_paths()

from moza.link import WheelLink  # noqa: E402
from moza.wheel import WheelError  # noqa: E402


class WheelLinkTest(unittest.TestCase):
    def test_a_hook_sees_the_wheel_for_that_frame(self) -> None:
        link = WheelLink()
        seen = []
        link.add_hook(lambda wheel, now: seen.append((wheel, now)))
        link.fire("base", 1.5)
        self.assertEqual(seen, [("base", 1.5)])
        self.assertEqual(link.wheel, "base")

    def test_a_removed_hook_is_not_called(self) -> None:
        link = WheelLink()
        seen = []

        def hook(wheel, now):
            seen.append(wheel)

        link.add_hook(hook)
        link.remove_hook(hook)
        link.fire("base", 0)
        self.assertEqual(seen, [])

    def test_a_lost_port_is_not_swallowed(self) -> None:
        link = WheelLink()

        def hook(wheel, now):
            raise WheelError("dropped")

        link.add_hook(hook)
        with self.assertRaises(WheelError):
            link.fire("base", 0)
