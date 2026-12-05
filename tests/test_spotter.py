"""CrewChief's spotter geometry, with no sound and no game connection."""

from __future__ import annotations

import ctypes
import importlib.util
import unittest
from pathlib import Path

from mozauni.paths import ensure_import_paths

ensure_import_paths()
from sims.lmu import SharedMemoryObjectOut  # noqa: E402


def _spotter():
    path = Path("modules/crewchief/spotter.py")
    spec = importlib.util.spec_from_file_location("crewchief_spotter", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _block(player, other) -> bytes:
    lay = SharedMemoryObjectOut()
    lay.scoring.scoringInfo.mInRealtime = True
    lay.scoring.scoringInfo.mNumVehicles = 2
    car = lay.scoring.vehScoringInfo[0]
    car.mIsPlayer = True
    car.mLapDist = 10
    car.mPos.x, car.mPos.z = player
    car.mOri[2].z = 1
    car.mLocalVel.z = 20
    them = lay.scoring.vehScoringInfo[1]
    them.mLapDist = 10
    them.mPos.x, them.mPos.z = other
    return ctypes.string_at(ctypes.addressof(lay), ctypes.sizeof(lay))


def _events():
    path = Path("modules/crewchief/events.py")
    spec = importlib.util.spec_from_file_location("crewchief_events", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class SpotterTest(unittest.TestCase):
    def test_a_car_ahead_on_the_left_is_announced(self) -> None:
        spotter = _spotter().SessionSpotter()
        # Positive aligned X is left in CrewChief's frame. Negative aligned Z is ahead.
        frames = [
            _block((10, 0), (13, -1)),
            _block((10, 6), (13, 5)),
            _block((10, 12), (13, 11)),
        ]
        calls = [spotter.update(frame, now) for now, frame in zip((0.0, 0.3, 0.6), frames)]
        self.assertEqual(calls, [None, None, "spotter/car_left"])

    def test_full_course_yellow_and_low_fuel_use_crewchief_names(self) -> None:
        events = _events()
        chief = events.Chief()
        chief.seen = True
        chief.phase = 5
        yellow = events.Frame()
        yellow.ok = True
        yellow.phase = 6
        self.assertEqual(chief._flags(yellow), "flags/fc_yellow_start")
        chief.last_lap = 2
        chief.last_fuel = 4
        chief.use = 5
        fuel = events.Frame()
        fuel.fuel = 4
        fuel.lap = 2
        fuel.virtual_energy = 0
        self.assertEqual(chief._fuel(fuel), ["fuel/one_lap_fuel", "numbers/4", "fuel/litres_remaining"])

    def test_a_gap_and_a_voice_command_include_a_spoken_number(self) -> None:
        events = _events()
        self.assertEqual(events.tenths(1.4), ["numbers/1point4"])
        self.assertEqual(events.driver_key("Max Verstappen"), "verstappen")
        spec = importlib.util.spec_from_file_location(
            "crewchief_commands", Path("modules/crewchief/commands.py"),
        )
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        frame = events.Frame()
        frame.fuel = 12.2
        frame.place = 3
        clips, changes = module.reply("how's my fuel", frame, "spotter")
        self.assertEqual(clips, ["numbers/12", "fuel/litres_remaining"])
        self.assertEqual(changes, {})
        clips, changes = module.reply("don't spot", frame, "spotter_Billy")
        self.assertEqual(clips, ["acknowledge/spotterDisabled_Billy"])
        self.assertFalse(changes["cars"])
        clips, changes = module.reply("can you hear me", frame, "spotter")
        self.assertEqual(clips, ["acknowledge/radio_check"])
        voice = importlib.util.spec_from_file_location("crewchief_voice", Path("modules/crewchief/voice.py"))
        spoken = importlib.util.module_from_spec(voice)
        voice.loader.exec_module(spoken)
        self.assertEqual(
            spoken.radio_clips(["acknowledge/radio_check"], "chief")[0],
            "fx/start_bleep",
        )
        devices = [
            ("IN 2 (Behringer)", r"MMAudioIn\{0.0.1.00000000}.{be183606-44ec-4b4e-a3ba-ab3054b74188}"),
            ("Microphone (Steam Streaming Microphone)", "{fe5ca97f}"),
        ]
        self.assertEqual(module.choose_mic(devices, "{be183606-44ec-4b4e-a3ba-ab3054b74188}"), 0)
        self.assertEqual(module.clock_clips(83.4)[:2], ["numbers/1", "numbers/minute"])
        self.assertFalse(module.clear_enough(0.4))
        self.assertTrue(module.clear_enough(0.8))

    def test_drs_and_attack_mode_come_from_the_scoring_car(self) -> None:
        events = _events()
        lay = SharedMemoryObjectOut()
        lay.scoring.scoringInfo.mInRealtime = True
        lay.scoring.scoringInfo.mNumVehicles = 1
        lay.telemetry.playerHasVehicle = True
        lay.telemetry.playerVehicleIdx = 0
        player = lay.scoring.vehScoringInfo[0]
        player.mIsPlayer = True
        player.mDRSState = True
        player.mAttackMode = 2
        block = ctypes.string_at(ctypes.addressof(lay), ctypes.sizeof(lay))
        frame = events.read_frame(block)
        self.assertIsNotNone(frame)
        self.assertTrue(frame.drs)
        self.assertEqual(frame.attack, 2)
