"""CrewChief's other spoken events, driven by the host's LMU copy.

Each call name is a folder under CrewChief's voice pack. The spotter cars
are handled separately by their cartesian spotter.
"""

from __future__ import annotations

import ctypes
import math
import random
import time

FEATURES = (
    "flags",
    "fuel",
    "damage",
    "engine",
    "tyres",
    "brakes",
    "wear",
    "laps",
    "position",
    "pits",
    "penalties",
    "conditions",
    "race_time",
    "battery",
    "aids",
    "gaps",
    "multiclass",
    "push",
    "names",
    "commands",
    "pearls",
)

_WHEELS = ("left_front", "right_front", "left_rear", "right_rear")


class Frame:
    def __init__(self) -> None:
        self.ok = False
        self.phase = 0
        self.session = 0
        self.remaining = math.inf
        self.raining = 0.0
        self.air = 0.0
        self.track = 0.0
        self.fuel = 0.0
        self.capacity = 0.0
        self.virtual_energy = 0.0
        self.lap = 0
        self.max_laps = 0
        self.total_laps = 0
        self.rpm = 0.0
        self.speed = 0.0
        self.water = 0.0
        self.oil = 0.0
        self.ignition = 0
        self.soc = 0.0
        self.motor_state = 0
        self.drs = False
        self.attack = 0
        self.place = 0
        self.cars = 0
        self.pit_state = 0
        self.in_pits = False
        self.penalties = 0
        self.invalid = False
        self.track_limits = 0
        self.blue = False
        self.yellow = False
        self.impact_time = 0.0
        self.impact = 0.0
        self.gap_ahead = 0.0
        self.gap_behind = 0.0
        self.gap_leader = 0.0
        self.best = 0.0
        self.last_lap = 0.0
        self.tyre_temp = (0.0, 0.0, 0.0, 0.0)
        self.tyre_flat = (False, False, False, False)
        self.tyre_off = (False, False, False, False)
        self.brake_temp = (0.0, 0.0, 0.0, 0.0)
        self.tyre_wear = (0.0, 0.0, 0.0, 0.0)
        self.class_name = ""
        self.other_class_close = False
        self.ahead_name = ""
        self.ahead_class = ""
        self.behind_name = ""
        self.behind_class = ""
        self.sector1 = 0.0
        self.sector2 = 0.0


def read_frame(block: bytes) -> Frame | None:
    if not block:
        return None
    from sims.lmu import MAX_VEHICLES, SharedMemoryObjectOut

    size = ctypes.sizeof(SharedMemoryObjectOut)
    if len(block) < size:
        return None
    lay = SharedMemoryObjectOut.from_buffer_copy(block[:size])
    info = lay.scoring.scoringInfo
    if not info.mInRealtime:
        return None
    tele = lay.telemetry
    if not tele.playerHasVehicle:
        return None
    index = int(tele.playerVehicleIdx)
    if index < 0 or index >= MAX_VEHICLES:
        return None
    car = tele.telemInfo[index]
    count = max(0, min(int(info.mNumVehicles), MAX_VEHICLES))
    vehicles = lay.scoring.vehScoringInfo
    player = next((vehicles[i] for i in range(count) if vehicles[i].mIsPlayer), None)
    frame = Frame()
    frame.ok = True
    frame.phase = int(info.mGamePhase)
    frame.session = int(info.mSession)
    frame.remaining = float(info.mSessionTimeRemaining)
    frame.raining = float(info.mRaining)
    frame.air = float(info.mAmbientTemp)
    frame.track = float(info.mTrackTemp)
    frame.fuel = float(car.mFuel)
    frame.capacity = float(car.mFuelCapacity)
    frame.virtual_energy = float(car.mVirtualEnergy)
    frame.lap = int(car.mLapNumber)
    frame.max_laps = int(info.mMaxLaps)
    frame.total_laps = int(player.mTotalLaps) if player is not None else 0
    frame.rpm = float(car.mEngineRPM)
    frame.speed = math.sqrt(car.mLocalVel.x ** 2 + car.mLocalVel.y ** 2 + car.mLocalVel.z ** 2)
    frame.water = float(car.mEngineWaterTemp)
    frame.oil = float(car.mEngineOilTemp)
    frame.ignition = int(car.mIgnitionStarter)
    frame.soc = float(car.mBatteryChargeFraction)
    frame.motor_state = int(car.mElectricBoostMotorState)
    frame.drs = bool(car.mRearFlapActivated) or bool(player is not None and player.mDRSState)
    frame.attack = int(player.mAttackMode) if player is not None else 0
    frame.place = int(player.mPlace) if player is not None else 0
    frame.cars = count
    frame.pit_state = int(player.mPitState) if player is not None else 0
    frame.in_pits = bool(player.mInPits) if player is not None else False
    frame.penalties = int(player.mNumPenalties) if player is not None else 0
    frame.invalid = bool(car.mLapInvalidated)
    frame.track_limits = int(car.mTrackLimitsSteps)
    frame.blue = bool(player is not None and int(player.mFlag) == 6)
    frame.yellow = bool(player is not None and player.mUnderYellow) or frame.phase == 6
    frame.impact_time = float(car.mLastImpactET)
    frame.impact = float(car.mLastImpactMagnitude)
    frame.gap_ahead = float(car.mTimeGapCarAhead)
    frame.gap_behind = float(car.mTimeGapCarBehind)
    frame.gap_leader = float(player.mTimeBehindLeader) if player is not None else 0.0
    frame.best = float(player.mBestLapTime) if player is not None else 0.0
    frame.last_lap = float(player.mLastLapTime) if player is not None else 0.0
    frame.sector1 = float(player.mLastSector1) if player is not None else 0.0
    frame.sector2 = float(player.mLastSector2) if player is not None else 0.0
    track = float(info.mLapDist) or 1.0
    frame.ahead_name, frame.ahead_class = _neighbour(player, vehicles, count, track, True)
    frame.behind_name, frame.behind_class = _neighbour(player, vehicles, count, track, False)
    temps = []
    flats = []
    off = []
    brakes = []
    wear = []
    for wheel in car.mWheel:
        temps.append(sum(float(part) for part in wheel.mTemperature) / 3.0)
        flats.append(bool(wheel.mFlat))
        off.append(bool(wheel.mDetached))
        brakes.append(float(wheel.mBrakeTemp))
        wear.append(float(wheel.mWear))
    frame.tyre_temp = tuple(temps)
    frame.tyre_flat = tuple(flats)
    frame.tyre_off = tuple(off)
    frame.brake_temp = tuple(brakes)
    frame.tyre_wear = tuple(wear)
    frame.class_name = _text(player.mVehicleClass) if player is not None else ""
    if player is not None:
        track = float(info.mLapDist) or 1.0
        for other in vehicles[:count]:
            if other.mIsPlayer or other.mInPits:
                continue
            if _text(other.mVehicleClass) == frame.class_name:
                continue
            gap = _wrap(float(player.mLapDist) - float(other.mLapDist), track)
            if 0 < gap < 30:
                frame.other_class_close = True
                break
    return frame


class Chief:
    """One spoken line at a time, in the order CrewChief would interrupt for."""

    def __init__(self) -> None:
        self.seen = False
        self.phase = 0
        self.blue = False
        self.local_yellow = False
        self.fuel_band = ""
        self.use = 0.0
        self.last_fuel = 0.0
        self.last_lap = 0
        self.impact_time = 0.0
        self.flat = (False, False, False, False)
        self.off = (False, False, False, False)
        self.water_hot = False
        self.oil_hot = False
        self.cooking = (False, False, False, False)
        self.brake_band = ""
        self.worn = (False, False, False, False)
        self.pearl_at = time.monotonic()
        self.cold_said = False
        self.place = 0
        self.pit_state = 0
        self.penalties = 0
        self.invalid = False
        self.limits = 0
        self.rain = 0.0
        self.temp_said = False
        self.minutes_said: set[int] = set()
        self.soc_band = ""
        self.drs = False
        self.attack = 0
        self.held = False
        self.pressed = False
        self.multi = False
        self.ahead_name = ""
        self.push_win = False
        self.push_second = False
        self.best = 0.0
        self.rpm_was_running = False
        self.greened = False
        self.two_to_go = False
        self.last_lap_said = False
        self.ended = False

    def update(self, block: bytes, options: dict) -> str | None:
        frame = read_frame(block)
        if frame is None or not frame.ok:
            return None
        if not self.seen:
            self._remember(frame)
            self.seen = True
            return None
        call = self._choose(frame, options)
        self._remember(frame)
        return call

    def _choose(self, frame: Frame, options: dict) -> str | None:
        if options.get("flags", True):
            call = self._flags(frame)
            if call:
                return call
        if options.get("damage", True):
            call = self._damage(frame)
            if call:
                return call
        if options.get("penalties", True):
            call = self._penalties(frame)
            if call:
                return call
        if options.get("engine", True):
            call = self._engine(frame)
            if call:
                return call
        if options.get("fuel", True):
            call = self._fuel(frame)
            if call:
                return call
        if options.get("battery", True):
            call = self._battery(frame)
            if call:
                return call
        if options.get("tyres", True):
            call = self._tyres(frame)
            if call:
                return call
        if options.get("brakes", True):
            call = self._brakes(frame)
            if call:
                return call
        if options.get("wear", True):
            call = self._wear(frame)
            if call:
                return call
        if options.get("laps", True):
            call = self._laps(frame)
            if call:
                return call
        if options.get("position", True):
            call = self._position(frame)
            if call:
                return call
        if options.get("pits", True):
            call = self._pits(frame)
            if call:
                return call
        if options.get("aids", True):
            call = self._aids(frame)
            if call:
                return call
        if options.get("gaps", True):
            call = self._gaps(frame)
            if call:
                return call
        if options.get("conditions", True):
            call = self._conditions(frame)
            if call:
                return call
        if options.get("race_time", True):
            call = self._race_time(frame)
            if call:
                return call
        if options.get("names", True) and frame.ahead_name and frame.ahead_name != self.ahead_name:
            key = driver_key(frame.ahead_name)
            if key:
                return ["opponents/next_car_is", f"driver/{key}"]
        if options.get("multiclass", True) and frame.other_class_close and not self.multi:
            self.multi = True
            return "multiclass/faster_car_behind"
        if options.get("push", True):
            call = self._push(frame)
            if call:
                return call
        if options.get("pearls", True):
            call = self._pearls()
            if call:
                return call
        return None

    def _flags(self, frame: Frame) -> str | None:
        if frame.phase == 6 and self.phase != 6:
            return "flags/fc_yellow_start"
        if frame.phase == 5 and self.phase == 6:
            return "flags/fc_yellow_green_flag"
        if frame.blue and not self.blue:
            return "flags/blue_flag"
        local = frame.yellow and frame.phase != 6
        if local and not self.local_yellow:
            return "flags/local_yellow_flag"
        if self.local_yellow and not local:
            return "flags/local_yellow_clear"
        return None

    def _damage(self, frame: Frame) -> str | None:
        for index, name in enumerate(_WHEELS):
            if frame.tyre_off[index] and not self.off[index]:
                return "damage_reporting/missing_wheel"
            if frame.tyre_flat[index] and not self.flat[index]:
                return f"damage_reporting/{name}_puncture"
        if frame.impact_time > self.impact_time + 0.05 and frame.impact > 5:
            if frame.impact > 80:
                return "damage_reporting/severe_aero_damage"
            return "damage_reporting/minor_aero_damage"
        return None

    def _penalties(self, frame: Frame) -> str | None:
        race = frame.session >= 10
        if frame.penalties > self.penalties:
            return "penalties/new_penalty_slowdown"
        if frame.invalid and not self.invalid:
            return "penalties/lap_deleted"
        if frame.track_limits > self.limits:
            return "penalties/cut_track_in_race" if race else "penalties/cut_track_in_prac_or_qual"
        return None

    def _engine(self, frame: Frame) -> str | None:
        hot_water = frame.water > 105
        hot_oil = frame.oil > 140
        if hot_water and hot_oil and not (self.water_hot and self.oil_hot):
            return "engine_monitor/hot_oil_and_water"
        if hot_water and not self.water_hot:
            return "engine_monitor/hot_water"
        if hot_oil and not self.oil_hot:
            return "engine_monitor/hot_oil"
        if (self.water_hot or self.oil_hot) and not hot_water and not hot_oil:
            return "engine_monitor/all_clear"
        if self.rpm_was_running and frame.ignition > 0 and frame.rpm < 300 and frame.speed < 2:
            self.rpm_was_running = False
            return "engine_monitor/stalled"
        return None

    def _fuel(self, frame: Frame) -> str | None:
        if frame.lap > self.last_lap and self.last_fuel > frame.fuel:
            self.use = self.last_fuel - frame.fuel
        if self.use <= 0.2:
            return None
        left = frame.fuel / self.use
        band = ""
        call = ""
        if left < 0.4:
            band, call = "out", "fuel/about_to_run_out"
        elif left < 1.2:
            band, call = "1", "fuel/one_lap_fuel"
        elif left < 2.2:
            band, call = "2", "fuel/two_laps_fuel"
        elif left < 4.2:
            band, call = "4", "fuel/four_laps_fuel"
        if band and band != self.fuel_band:
            self.fuel_band = band
            litres = max(0, min(99, int(round(frame.fuel))))
            return [call, f"numbers/{litres}", "fuel/litres_remaining"]
        if 0 < frame.virtual_energy < 10 and self.fuel_band != "energy":
            self.fuel_band = "energy"
            return "fuel/virtual_energy"
        return None

    def _battery(self, frame: Frame) -> str | None:
        if frame.motor_state == 0 and not 0 < frame.soc < 0.99:
            return None
        band = ""
        call = ""
        if frame.soc < 0.05:
            band, call = "out", "battery/about_to_run_out"
        elif frame.soc < 0.1:
            band, call = "crit", "battery/critical_battery"
        elif frame.soc < 0.2:
            band, call = "low", "battery/low_battery"
        elif frame.soc < 0.5:
            band, call = "half", "battery/half_charge_warning"
        if band and band != self.soc_band:
            self.soc_band = band
            return call
        return None

    def _tyres(self, frame: Frame) -> str | None:
        cooking = tuple(temp > 105 for temp in frame.tyre_temp)
        for index, name in enumerate(_WHEELS):
            if cooking[index] and not self.cooking[index]:
                return f"tyre_monitor/cooking_{name}_tyre"
        if frame.speed > 15 and not self.cold_said and all(temp < 45 for temp in frame.tyre_temp):
            self.cold_said = True
            return "tyre_monitor/cold_tyres_all_round"
        return None

    def _brakes(self, frame: Frame) -> str | None:
        temps = frame.brake_temp
        if len(temps) < 4:
            return None
        front = (temps[0] + temps[1]) / 2.0
        rear = (temps[2] + temps[3]) / 2.0
        band = ""
        call = ""
        if min(temps) > 650:
            band, call = "all", "tyre_monitor/cooking_brakes_all_round"
        elif front > 700:
            band, call = "front", "tyre_monitor/cooking_front_brakes"
        elif rear > 700:
            band, call = "rear", "tyre_monitor/cooking_rear_brakes"
        elif self.brake_band and max(temps) < 150:
            band, call = "", "tyre_monitor/cold_brakes_all_round"
        if call and band != self.brake_band:
            self.brake_band = band
            return call
        return None

    def _wear(self, frame: Frame) -> str | None:
        for index, name in enumerate(_WHEELS):
            if index < len(frame.tyre_wear) and frame.tyre_wear[index] > 0.75 and not self.worn[index]:
                return f"tyre_monitor/damage_to_{name}_tyre"
        return None

    def _pearls(self) -> str | None:
        now = time.monotonic()
        if now - self.pearl_at < 300:
            return None
        self.pearl_at = now
        return random.choice((
            "pearls_of_wisdom/keep_it_up",
            "pearls_of_wisdom/must_do_better",
            "pearls_of_wisdom/neutral",
        ))

    def _laps(self, frame: Frame) -> str | None:
        if frame.phase == 5 and not self.greened and self.phase < 5:
            self.greened = True
            return "lap_counter/green_green_green"
        if frame.max_laps > 1 and frame.total_laps == frame.max_laps - 2 and not self.two_to_go:
            self.two_to_go = True
            return "lap_counter/two_to_go"
        if frame.max_laps > 0 and frame.total_laps >= frame.max_laps - 1 and not self.last_lap_said:
            self.last_lap_said = True
            return "lap_counter/last_lap"
        if frame.phase == 8 and not self.ended:
            self.ended = True
            if frame.session >= 10:
                return "lap_counter/finished_race"
            return "lap_counter/end_of_session"
        if frame.last_lap > 0 and frame.best > 0 and frame.last_lap <= frame.best and frame.best != self.best:
            return "lap_times/personal_best"
        return None

    def _position(self, frame: Frame) -> str | None:
        if self.place and frame.place and frame.place != self.place:
            if frame.place == 1:
                return "position/leading"
            if frame.place > self.place:
                return "position/being_overtaken"
            return "position/overtaking"
        if frame.place and frame.cars > 1 and frame.place == frame.cars and self.place != frame.place:
            return "position/last"
        return None

    def _pits(self, frame: Frame) -> str | None:
        if frame.pit_state == 1 and self.pit_state != 1:
            return "mandatory_pit_stops/box_now"
        return None

    def _aids(self, frame: Frame) -> str | None:
        if frame.drs and not self.drs:
            return "overtaking_aids/drs_enabled"
        if frame.attack and not self.attack:
            return "overtaking_aids/push_to_pass_now_available"
        return None

    def _gaps(self, frame: Frame) -> str | None:
        if 0 < frame.gap_ahead < 1.0 and not self.held:
            self.held = True
            return ["timings/gap_in_front_is_now", *seconds(frame.gap_ahead)]
        if frame.gap_ahead > 2:
            self.held = False
        if 0 < frame.gap_behind < 0.8 and not self.pressed:
            self.pressed = True
            return ["timings/gap_behind_is_now", *seconds(frame.gap_behind)]
        if frame.gap_behind > 2:
            self.pressed = False
        return None

    def _conditions(self, frame: Frame) -> str | None:
        if not self.temp_said and frame.track > 0:
            self.temp_said = True
            return "conditions/track_temp_is"
        if self.rain < 0.1 and frame.raining > 0.2:
            return "conditions/seeing_some_rain"
        if self.rain < 0.5 and frame.raining > 0.6:
            return "conditions/heavy_rain_increasing"
        if self.rain > 0.1 and frame.raining < 0.05:
            return "conditions/stopped_raining"
        return None

    def _race_time(self, frame: Frame) -> str | None:
        if frame.remaining <= 0 or frame.remaining > 100000:
            return None
        minutes = int(frame.remaining // 60)
        marks = ((20, "race_time/twenty_minutes_left"), (10, "race_time/ten_minutes_left"),
                 (5, "race_time/five_minutes_left"), (2, "race_time/two_minutes_left"),
                 (1, "race_time/one_minute_remaining"))
        due = [(mark, call) for mark, call in marks if minutes <= mark and mark not in self.minutes_said]
        if not due:
            return None
        mark, call = due[-1]
        for value, _name in marks:
            if value >= mark:
                self.minutes_said.add(value)
        return call

    def _push(self, frame: Frame) -> str | None:
        if frame.place == 2 and 0 < frame.gap_leader < 1.5 and not self.push_win:
            self.push_win = True
            return "push_now/push_to_get_win"
        if frame.place == 3 and not self.push_second:
            self.push_second = True
            return "push_now/push_to_get_second"
        return None

    def _baseline(self, frame: Frame) -> None:
        """The session is already underway. Do not announce the state we joined."""
        self.temp_said = True
        self.cold_said = True
        self.greened = frame.phase >= 5
        self.two_to_go = frame.max_laps > 1 and frame.total_laps >= frame.max_laps - 2
        self.last_lap_said = frame.max_laps > 0 and frame.total_laps >= frame.max_laps - 1
        self.ended = frame.phase == 8
        self.held = 0 < frame.gap_ahead < 1.0
        self.pressed = 0 < frame.gap_behind < 0.8
        self.multi = frame.other_class_close
        self.push_win = frame.place == 2
        self.push_second = frame.place == 3
        if 0 < frame.virtual_energy < 10:
            self.fuel_band = "energy"
        if frame.soc < 0.05:
            self.soc_band = "out"
        elif frame.soc < 0.1:
            self.soc_band = "crit"
        elif frame.soc < 0.2:
            self.soc_band = "low"
        elif frame.soc < 0.5:
            self.soc_band = "half"
        temps = frame.brake_temp
        if len(temps) >= 4:
            if min(temps) > 650:
                self.brake_band = "all"
            elif (temps[0] + temps[1]) / 2.0 > 700:
                self.brake_band = "front"
            elif (temps[2] + temps[3]) / 2.0 > 700:
                self.brake_band = "rear"

    def _remember(self, frame: Frame) -> None:
        self.phase = frame.phase
        self.blue = frame.blue
        self.local_yellow = frame.yellow and frame.phase != 6
        self.last_fuel = frame.fuel
        self.last_lap = frame.lap
        self.impact_time = frame.impact_time
        self.flat = frame.tyre_flat
        self.off = frame.tyre_off
        self.water_hot = frame.water > 105
        self.oil_hot = frame.oil > 140
        self.cooking = tuple(temp > 105 for temp in frame.tyre_temp)
        self.worn = tuple(value > 0.75 for value in frame.tyre_wear)
        self.rpm_was_running = frame.rpm > 2000
        self.place = frame.place
        self.pit_state = frame.pit_state
        self.penalties = frame.penalties
        self.invalid = frame.invalid
        self.limits = frame.track_limits
        self.rain = frame.raining
        self.drs = frame.drs
        self.attack = frame.attack
        self.ahead_name = frame.ahead_name
        if frame.best > 0:
            self.best = frame.best
        if not self.seen:
            self._baseline(frame)
            if 0 < frame.remaining < 100000:
                minutes = int(frame.remaining // 60)
                for mark in (20, 10, 5, 2, 1):
                    if minutes < mark:
                        self.minutes_said.add(mark)


def tenths(value: float) -> list[str]:
    """A CrewChief number clip, to one decimal place, from 0.0 to 9.9."""
    whole, tenth = _split_tenth(value)
    if tenth == 0:
        return [f"numbers/{whole}"]
    return [f"numbers/{whole}point{tenth}"]


def seconds(value: float) -> list[str]:
    """The same number, spoken as a gap in seconds."""
    whole, tenth = _split_tenth(value)
    if tenth == 0:
        return [f"numbers/{whole}", "numbers/seconds"]
    return [f"numbers/{whole}point{tenth}seconds"]


def _split_tenth(value: float) -> tuple[int, int]:
    value = max(0.0, min(9.9, float(value)))
    whole = int(value)
    tenth = int(round((value - whole) * 10))
    if tenth == 10:
        whole += 1
        tenth = 0
    return whole, tenth


def driver_key(name: str) -> str:
    parts = name.replace("_", " ").split()
    return parts[-1].lower() if parts else ""


def _neighbour(player, vehicles, count: int, track: float, ahead: bool) -> tuple[str, str]:
    if player is None:
        return "", ""
    best = None
    best_gap = None
    for other in vehicles[:count]:
        if other.mIsPlayer or other.mInPits:
            continue
        gap = _wrap(float(other.mLapDist) - float(player.mLapDist), track)
        if ahead and gap <= 0:
            continue
        if not ahead and gap >= 0:
            continue
        gap = abs(gap)
        if best_gap is None or gap < best_gap:
            best_gap = gap
            best = other
    if best is None or best_gap is None or best_gap > 400:
        return "", ""
    return _text(best.mDriverName), _text(best.mVehicleClass)


def _text(raw) -> str:
    if isinstance(raw, bytes):
        raw = raw.split(b"\x00", 1)[0].decode("utf-8", "replace")
    return str(raw).split("\x00", 1)[0].strip()


def _wrap(delta: float, track: float) -> float:
    half = track / 2.0
    while delta > half:
        delta -= track
    while delta < -half:
        delta += track
    return delta
