"""Session profiles load from the host sim / car / class without needing lights."""

from __future__ import annotations

import json
import unittest
from types import SimpleNamespace
from unittest import mock

from mozauni.loader import Bus, Host
from mozauni.paths import ensure_import_paths
from mozauni.session_profile import HostSimBridge, SessionProfiles
from mozauni.telemetry import Common, Telemetry

ensure_import_paths()


class _Wheel:
    def __init__(self) -> None:
        self.frames = []

    def send_frame(self, group, device, payload) -> None:
        self.frames.append((group, device, payload))

    def _read_available(self) -> None:
        return None


class SessionProfilesTest(unittest.TestCase):
    def test_applies_the_sim_profile_when_a_session_appears(self) -> None:
        telemetry = Telemetry()
        bus = Bus()
        seen = []
        loaded = []
        bus.subscribe("session", seen.append)
        bus.subscribe("profile-loaded", loaded.append)
        state = SimpleNamespace(sim="lmu", car_model="oreca 07", car_class="lmp2")
        telemetry._store(state, b"", Common(
            connected=True, sim="lmu", car="oreca 07", car_class="lmp2",
        ))
        follower = SessionProfiles(
            {"session": {"enabled": True, "apply_profile": True}, "sims": ["lmu", "acc"]},
            telemetry=telemetry,
            bus=bus,
        )
        wheel = _Wheel()
        with mock.patch("moza.profiles.load_library", return_value={
            "sims": {"lmu": {"profile": {"base": {"steering_angle_deg": 900}}, "classes": {}, "cars": {}}},
        }), mock.patch("moza.profiles.select_profile", return_value={"base": {"steering_angle_deg": 900}}) as select, \
             mock.patch("moza.profiles.active_key", return_value=("lmu", "class", "lmp2")), \
             mock.patch("moza.profiles.entry_label", return_value="Class · LMP2"), \
             mock.patch("moza.session.apply_profile") as apply, \
             mock.patch("moza.session.send_rotary_modes"):
            follower.tick(wheel)
            follower.tick(wheel)
        select.assert_called_once_with(mock.ANY, "lmu", "oreca 07", "lmp2")
        apply.assert_called_once()
        self.assertEqual(seen[-1], ("lmu", "oreca 07", "lmp2"))
        self.assertEqual(loaded, ["lmu / Class · LMP2"])
        self.assertEqual(follower.live, ("lmu", "oreca 07", "lmp2"))

    def test_disabled_apply_profile_is_a_no_op(self) -> None:
        telemetry = Telemetry()
        telemetry._store(
            SimpleNamespace(sim="lmu", car_model="x", car_class="gt3"),
            b"",
            Common(connected=True, sim="lmu", car="x", car_class="gt3"),
        )
        follower = SessionProfiles(
            {"session": {"enabled": True, "apply_profile": False}},
            telemetry=telemetry,
        )
        wheel = _Wheel()
        wheel.enable_ffb = mock.Mock()
        with mock.patch("moza.session.apply_profile") as apply:
            follower.tick(wheel)
        apply.assert_not_called()
        wheel.enable_ffb.assert_called_once_with()

    def test_disabled_session_profile_still_rearms_ffb(self) -> None:
        telemetry = Telemetry()
        telemetry._store(
            SimpleNamespace(sim="acc", car_model="car", car_class="gt3"),
            b"",
            Common(connected=True, sim="acc", car="car", car_class="gt3"),
        )
        follower = SessionProfiles(
            {"session": {"enabled": False}, "enable_ffb": True},
            telemetry=telemetry,
        )
        wheel = _Wheel()
        wheel.enable_ffb = mock.Mock()
        follower.tick(wheel)
        wheel.enable_ffb.assert_called_once_with()

    def test_falls_back_to_common_when_state_is_missing(self) -> None:
        telemetry = Telemetry()
        telemetry._store(None, b"", Common(
            connected=True, sim="lmu", car="ferrari 499p", car_class="hypercar",
        ))
        # Force a connected Common without a state object (defensive path).
        telemetry._state = None
        follower = SessionProfiles(
            {"session": {"enabled": True, "apply_profile": True}},
            telemetry=telemetry,
        )
        with mock.patch("moza.profiles.load_library", return_value={
            "sims": {"lmu": {"profile": {}, "classes": {}, "cars": {}}},
        }), mock.patch("moza.profiles.select_profile", return_value={"base": {}}) as select, \
             mock.patch("moza.profiles.active_key", return_value=("lmu", "car", "ferrari 499p")), \
             mock.patch("moza.profiles.entry_label", return_value="Car · ferrari 499p"), \
             mock.patch("moza.session.apply_profile") as apply, \
             mock.patch("moza.session.send_rotary_modes"):
            follower.tick(_Wheel())
        select.assert_called_once_with(mock.ANY, "lmu", "ferrari 499p", "hypercar")
        apply.assert_called_once()


class HostSimBridgeTest(unittest.TestCase):
    def test_reads_host_telemetry_before_acc(self) -> None:
        telemetry = Telemetry()
        state = SimpleNamespace(sim="lmu", car_model="oreca 07", car_class="lmp2", max_rpm=8000)
        telemetry._store(state, b"x", Common(
            connected=True, sim="lmu", car="oreca 07", car_class="lmp2",
        ))
        bridge = HostSimBridge(telemetry, {"sims": ["lmu", "acc"]})
        self.assertIs(bridge.read(), state)
        self.assertTrue(bridge.available)
        self.assertEqual(bridge.sources[0].label, "Le Mans Ultimate")


class HostSessionBusTest(unittest.TestCase):
    def test_host_publishes_session_identity(self) -> None:
        host = Host()
        seen = []
        host.bus.subscribe("session", seen.append)
        host.telemetry._store(
            SimpleNamespace(sim="lmu", car_model="oreca 07", car_class="LMP2"),
            b"",
            Common(connected=True, sim="lmu", car="oreca 07", car_class="LMP2"),
        )
        self.assertEqual(seen[-1], ("lmu", "oreca 07", "LMP2"))
        host.telemetry._store(None, b"", Common())
        self.assertEqual(seen[-1], ("", "", ""))


class CtrlSessionBusTest(unittest.TestCase):
    def test_ctrl_prefers_the_bus_session(self) -> None:
        from mozauni.paths import modules_dir
        from mozauni.loader import load_entry

        host = Host()
        buttons = load_entry(modules_dir() / "lmu-buttons" / "module.py", host)
        host.bus.publish("session", ("acc", "ferrari_296_gt3", "gt3"))
        self.assertEqual(buttons._session(), ("ferrari_296_gt3", "gt3"))
        host.bus.publish("session", ("", "", ""))
        self.assertIsNone(buttons._session())

    def test_ctrl_on_session_loads_immediately(self) -> None:
        from mozauni.paths import modules_dir
        from mozauni.loader import load_entry

        host = Host()
        buttons = load_entry(modules_dir() / "lmu-buttons" / "module.py", host)
        buttons.on_session("lmu", "oreca 07", "lmp2")
        self.assertEqual(buttons._session(), ("oreca 07", "lmp2"))
        buttons.on_session("", "", "")
        self.assertIsNone(buttons._session())


class SessionBrokerTest(unittest.TestCase):
    def test_broker_notifies_enabled_modules_only(self) -> None:
        from mozauni.loader import Module
        from mozauni.session_profile import SessionBroker

        host = Host()
        seen: list[tuple[str, str, str]] = []

        class Tracking(Module):
            name = "track"
            label = "Track"

            def enabled(self) -> bool:
                return True

            def on_session(self, sim: str, car: str, car_class: str) -> None:
                seen.append((sim, car, car_class))

            def _run(self) -> None:
                return None

            def _signal_stop(self) -> None:
                return None

        class Disabled(Module):
            name = "off"
            label = "Off"

            def enabled(self) -> bool:
                return False

            def on_session(self, sim: str, car: str, car_class: str) -> None:
                raise AssertionError("disabled module must not receive on_session")

            def _run(self) -> None:
                return None

            def _signal_stop(self) -> None:
                return None

        host.add(Tracking(host))
        host.add(Disabled(host))
        broker = SessionBroker(host, {"sims": ["lmu"]})
        host.telemetry._store(
            SimpleNamespace(sim="lmu", car_model="oreca 07", car_class="lmp2"),
            b"",
            Common(connected=True, sim="lmu", car="oreca 07", car_class="lmp2"),
        )
        broker._tick()
        self.assertEqual(seen, [("lmu", "oreca 07", "lmp2")])
        broker._tick()
        self.assertEqual(seen, [("lmu", "oreca 07", "lmp2")])
        broker._bridge.close()


class ButtonLedMapTest(unittest.TestCase):
    def test_ks_button_leds_swap_4_5_and_6_7(self) -> None:
        from pathlib import Path

        from moza.led_map import LedMap

        data = json.loads(Path("config/lights.json").read_text(encoding="utf-8"))
        led_map = LedMap.from_config(data)
        self.assertEqual(led_map.buttons, [0, 1, 2, 4, 3, 6, 5, 7, 8, 9])
        colors = [(i, 0, 0) for i in range(10)]
        scattered = led_map.scatter_colors(colors, "buttons")
        # Logical button 4 (index 3) must light hardware slot 4, and 5 → 3.
        self.assertEqual(scattered[4], (3, 0, 0))
        self.assertEqual(scattered[3], (4, 0, 0))
        # Logical 6/7 (indexes 5/6) ↔ hardware 6/5.
        self.assertEqual(scattered[6], (5, 0, 0))
        self.assertEqual(scattered[5], (6, 0, 0))


if __name__ == "__main__":
    unittest.main()
