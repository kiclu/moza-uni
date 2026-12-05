"""CrewChief's cartesian spotter, in Python.

The overlap checks and the call names are CrewChief's
``NoisyCartesianCoordinateSpotter`` (GPL-3.0). The numbers are the defaults
from ``CrewChiefV4.exe.config``. The positions come from Uni's telemetry copy.
"""

from __future__ import annotations

import ctypes
import math

# CrewChief defaults for Le Mans Ultimate.
CAR_LENGTH = 4.5
CAR_WIDTH = 1.8
GAP_FOR_CLEAR = 0.5
MIN_SPEED = 10.0
MAX_CLOSING_SPEED = 12.0
TRACK_ZONE = 20.0
BEHIND_EXTRA = 0.4
CLEAR_DELAY = 0.15
HOLD_REPEAT = 3.0
BOUNCING_WAIT = 1.5
THREE_WIDE_DELAY = 0.5
USE_THREE_WIDE = True

NONE = "none"
CLEAR_LEFT = "clearLeft"
CLEAR_RIGHT = "clearRight"
CLEAR_ALL = "clearAllRound"
CAR_LEFT = "carLeft"
CAR_RIGHT = "carRight"
THREE_WIDE = "threeWide"
STILL_THERE = "stillThere"
THREE_WIDE_LEFT = "threeWideYoureOnTheLeft"
THREE_WIDE_RIGHT = "threeWideYoureOnTheRight"

FOLDERS = {
    CAR_LEFT: "spotter/car_left",
    CAR_RIGHT: "spotter/car_right",
    THREE_WIDE: "spotter/in_the_middle",
    THREE_WIDE_LEFT: "spotter/three_wide_on_left",
    THREE_WIDE_RIGHT: "spotter/three_wide_on_right",
    CLEAR_LEFT: "spotter/clear_left",
    CLEAR_RIGHT: "spotter/clear_right",
    CLEAR_ALL: "spotter/clear_all_round",
    STILL_THERE: "spotter/still_there",
}


class CartesianSpotter:
    """The road-course path of CrewChief's spotter. Oval calls stay off."""

    def __init__(self) -> None:
        self.car_length = CAR_LENGTH
        self.long_car_length = CAR_LENGTH + GAP_FOR_CLEAR
        self.car_width = CAR_WIDTH
        self.min_speed = MIN_SPEED
        self.max_closing = MAX_CLOSING_SPEED
        self.clear_delay = CLEAR_DELAY
        self.hold_repeat = HOLD_REPEAT
        self.three_wide = USE_THREE_WIDE
        self.cars_left_prev = 0
        self.cars_right_prev = 0
        self.next_message = NONE
        self.next_due = 0.0
        self.reported_single_left = False
        self.reported_single_right = False
        self.reported_double_left = False
        self.reported_double_right = False
        self.was_in_middle = False
        self.previous: dict[int, tuple[float, float, float]] = {}

    def configure(self, options: dict | None) -> None:
        if not options:
            return
        length = _number(options, "car_length", CAR_LENGTH)
        gap = _number(options, "gap_for_clear", GAP_FOR_CLEAR)
        self.car_length = length
        self.long_car_length = length + gap
        self.min_speed = _number(options, "min_speed", MIN_SPEED)
        self.max_closing = _number(options, "max_closing", MAX_CLOSING_SPEED)
        self.clear_delay = _number(options, "clear_ms", CLEAR_DELAY * 1000.0) / 1000.0
        self.hold_repeat = _number(options, "hold_repeat", HOLD_REPEAT)
        self.three_wide = bool(options.get("three_wide", USE_THREE_WIDE))

    def trigger(
        self,
        now: float,
        player_rotation: float,
        player_position: tuple[float, float],
        player_velocity: tuple[float, float, float],
        opponents: list[tuple[float, float]],
    ) -> str | None:
        if player_velocity[0] <= self.min_speed:
            return None
        if player_position[0] in (0.0, -1.0) or player_position[1] in (0.0, -1.0):
            return None
        cars_left = 0
        cars_right = 0
        min_left = max_left = -1.0
        min_right = max_right = -1.0
        active: set[int] = set()
        max_per_side = 3 if self.three_wide else 1
        for index, opponent in enumerate(opponents):
            if opponent[0] in (0.0, -1.0) or opponent[1] in (0.0, -1.0):
                continue
            active.add(index)
            if not _in_range(opponent, player_position):
                self.previous.pop(index, None)
                continue
            in_speed = False
            cached = self.previous.get(index)
            if cached is not None:
                x_pos, z_pos, when = cached
                elapsed = now - when
                x_speed = z_speed = 0.0
                if elapsed >= 0.2:
                    x_speed = (opponent[0] - x_pos) / elapsed
                    z_speed = (opponent[1] - z_pos) / elapsed
                    self.previous[index] = (opponent[0], opponent[1], now)
                else:
                    x_speed = 0.0
                    z_speed = 0.0
                if cars_left < max_per_side or cars_right < max_per_side:
                    in_speed = (
                        abs(player_velocity[1] - x_speed) < self.max_closing
                        and abs(player_velocity[2] - z_speed) < self.max_closing
                    )
            else:
                self.previous[index] = (opponent[0], opponent[1], now)
            if cars_left >= max_per_side and cars_right >= max_per_side:
                continue
            side, separation = _side(
                player_rotation, player_position, opponent, in_speed,
                self.car_length, self.long_car_length, self.car_width,
                self.cars_left_prev, self.cars_right_prev,
            )
            if side == "right":
                cars_right += 1
                if cars_left == 0:
                    min_right = separation if min_right < 0 else min(min_right, separation)
                    max_right = separation if max_right < 0 else max(max_right, separation)
            elif side == "left":
                cars_left += 1
                if cars_right == 0:
                    min_left = separation if min_left < 0 else min(min_left, separation)
                    max_left = separation if max_left < 0 else max(max_left, separation)
        for key in [key for key in self.previous if key not in active]:
            self.previous.pop(key, None)
        if cars_left > 1 and cars_right == 0 and (max_left - min_left) < self.car_width:
            cars_left = 1
        if cars_right > 1 and cars_left == 0 and (max_right - min_right) < self.car_width:
            cars_right = 1
        self._choose(cars_left, cars_right, now)
        call = self._play(cars_left, cars_right, now)
        self.cars_left_prev = cars_left
        self.cars_right_prev = cars_right
        return call

    def _choose(self, left: int, right: int, now: float) -> None:
        prev_left, prev_right = self.cars_left_prev, self.cars_right_prev
        if left == 0 and right == 0 and prev_left > 0 and prev_right > 0:
            self.next_message = CLEAR_ALL
            self.next_due = now + self.clear_delay
        elif left == 0 and prev_left > 0 and ((right == 0 and prev_right == 0) or (right > 0 and prev_right > 0)):
            self.next_message = CLEAR_LEFT
            self.next_due = now + self.clear_delay
        elif right == 0 and prev_right > 0 and ((left == 0 and prev_left == 0) or (left > 0 and prev_left > 0)):
            self.next_message = CLEAR_RIGHT
            self.next_due = now + self.clear_delay
        elif left > 0 and right > 0 and (prev_left == 0 or prev_right == 0):
            bouncing = (self.reported_single_left or self.reported_double_left) and (
                self.reported_single_right or self.reported_double_right
            )
            self.next_due = now + (BOUNCING_WAIT if bouncing else 0.0)
            self.next_message = THREE_WIDE
        elif left > 0 and right == 0 and prev_left == 0 and prev_right == 0:
            bouncing = self.reported_single_left or self.reported_double_left
            self.next_due = now + (BOUNCING_WAIT if bouncing else 0.0)
            self.next_message = THREE_WIDE_RIGHT if self.three_wide and left > 1 else CAR_LEFT
        elif left == 0 and right > 0 and prev_left == 0 and prev_right == 0:
            bouncing = self.reported_single_right or self.reported_double_right
            self.next_due = now + (BOUNCING_WAIT if bouncing else 0.0)
            self.next_message = THREE_WIDE_LEFT if self.three_wide and right > 1 else CAR_RIGHT
        elif self.three_wide and left > 1 and right == 0 and prev_left == 1 and prev_right == 0:
            if self.reported_single_left:
                self.next_due = now + THREE_WIDE_DELAY
            elif not self.reported_double_left:
                self.next_due = now
            self.next_message = THREE_WIDE_RIGHT
        elif self.three_wide and left == 0 and right > 1 and prev_left == 0 and prev_right == 1:
            if self.reported_single_right:
                self.next_due = now + THREE_WIDE_DELAY
            elif not self.reported_double_right:
                self.next_due = now
            self.next_message = THREE_WIDE_LEFT
        elif self.three_wide and left == 1 and right == 0 and prev_left > 1 and prev_right == 0:
            self.next_message = CAR_LEFT
        elif self.three_wide and left == 0 and right == 1 and prev_left == 0 and prev_right > 1:
            self.next_message = CAR_RIGHT

    def _play(self, left: int, right: int, now: float) -> str | None:
        kind = self.next_message
        if kind == NONE or now < self.next_due or not _valid(kind, left, right):
            return None
        folder = FOLDERS[kind]
        if kind == THREE_WIDE:
            self.next_message = STILL_THERE
            self.next_due = now + self.hold_repeat
            self.reported_single_left = True
            self.reported_single_right = True
            self.reported_double_left = False
            self.reported_double_right = False
            self.was_in_middle = True
        elif kind == THREE_WIDE_LEFT:
            self.next_message = STILL_THERE
            self.next_due = now + self.hold_repeat
            self.reported_double_right = True
            self.reported_single_right = False
        elif kind == THREE_WIDE_RIGHT:
            self.next_message = STILL_THERE
            self.next_due = now + self.hold_repeat
            self.reported_double_left = True
            self.reported_single_left = False
        elif kind == CAR_LEFT:
            self.next_message = STILL_THERE
            self.next_due = now + self.hold_repeat
            self.reported_single_left = True
            self.reported_double_left = False
        elif kind == CAR_RIGHT:
            self.next_message = STILL_THERE
            self.next_due = now + self.hold_repeat
            self.reported_single_right = True
            self.reported_double_right = False
        elif kind == CLEAR_ALL:
            if not (self.reported_single_left or self.reported_single_right or self.reported_double_left or self.reported_double_right):
                folder = ""
            self.next_message = NONE
            self.reported_single_left = self.reported_single_right = False
            self.reported_double_left = self.reported_double_right = False
            self.was_in_middle = False
        elif kind == CLEAR_LEFT:
            if not (self.reported_single_left or self.reported_double_left):
                folder = ""
            elif right == 0 and self.was_in_middle:
                folder = FOLDERS[CLEAR_ALL]
                self.next_message = NONE
                self.reported_single_right = self.reported_double_right = False
                self.was_in_middle = False
            elif self.was_in_middle:
                self.next_message = CAR_RIGHT
                self.next_due = now + self.hold_repeat
            else:
                self.next_message = NONE
                self.reported_single_right = self.reported_double_right = False
            self.reported_single_left = self.reported_double_left = False
        elif kind == CLEAR_RIGHT:
            if not (self.reported_single_right or self.reported_double_right):
                folder = ""
            elif left == 0 and self.was_in_middle:
                folder = FOLDERS[CLEAR_ALL]
                self.next_message = NONE
                self.reported_single_left = self.reported_double_left = False
                self.was_in_middle = False
            elif self.was_in_middle:
                self.next_message = CAR_LEFT
                self.next_due = now + self.hold_repeat
            else:
                self.next_message = NONE
                self.reported_single_left = self.reported_double_left = False
            self.reported_single_right = self.reported_double_right = False
        elif kind == STILL_THERE:
            if not (self.reported_single_left or self.reported_single_right or self.reported_double_left or self.reported_double_right):
                folder = ""
            else:
                self.next_message = STILL_THERE
                self.next_due = now + self.hold_repeat
        return folder or None


class SessionSpotter:
    """Feed Le Mans Ultimate vehicles from the host copy into CrewChief's spotter."""

    def __init__(self) -> None:
        self.engine = CartesianSpotter()
        self._previous: tuple[float, float] | None = None
        self._when = 0.0

    def update(self, block: bytes, now: float, options: dict | None = None) -> str | None:
        self.engine.configure(options)
        frame = _frame(block)
        if frame is None:
            return None
        if self._previous is None:
            self._previous = frame[1]
            self._when = now
            return None
        elapsed = now - self._when
        if elapsed <= 0:
            return None
        position = frame[1]
        velocity = (
            frame[2],
            (position[0] - self._previous[0]) / elapsed,
            (position[1] - self._previous[1]) / elapsed,
        )
        self._previous = position
        self._when = now
        if frame[3]:
            return None
        return self.engine.trigger(now, frame[0], position, velocity, frame[4])


def _number(options: dict, name: str, default: float) -> float:
    try:
        return float(options.get(name, default))
    except (TypeError, ValueError):
        return default


def _in_range(opponent: tuple[float, float], player: tuple[float, float]) -> bool:
    return abs(opponent[0] - player[0]) <= TRACK_ZONE and abs(opponent[1] - player[1]) <= TRACK_ZONE


def _aligned(rotation: float, player: tuple[float, float], opponent: tuple[float, float]) -> tuple[float, float]:
    raw_x = opponent[0] - player[0]
    raw_z = opponent[1] - player[1]
    aligned_x = math.cos(rotation) * raw_x + math.sin(rotation) * raw_z
    aligned_z = math.cos(rotation) * raw_z - math.sin(rotation) * raw_x
    return aligned_x, aligned_z


def _side(rotation, player, opponent, in_speed, car_length, long_length, car_width, prev_left, prev_right):
    aligned_x, aligned_z = _aligned(rotation, player, opponent)
    if abs(aligned_x) >= TRACK_ZONE:
        return "none", -1.0
    ahead = aligned_z < 0 and -aligned_z < car_length
    behind = aligned_z > 0 and aligned_z < car_length + BEHIND_EXTRA
    if aligned_x < 0:
        if prev_right > 0 and abs(aligned_z) < long_length:
            return "right", -aligned_x
        if (ahead or behind) and abs(aligned_x) > car_width and in_speed:
            return "right", -aligned_x
    elif prev_left > 0 and abs(aligned_z) < long_length:
        return "left", aligned_x
    elif (ahead or behind) and abs(aligned_x) > car_width and in_speed:
        return "left", aligned_x
    return "none", -1.0


def _valid(kind: str, left: int, right: int) -> bool:
    if kind == CAR_LEFT and left == 0:
        return False
    if kind == CAR_RIGHT and right == 0:
        return False
    if kind == THREE_WIDE and (left == 0 or right == 0):
        return False
    if kind == STILL_THERE and left == 0 and right == 0:
        return False
    if kind == THREE_WIDE_LEFT and right < 2:
        return False
    if kind == THREE_WIDE_RIGHT and left < 2:
        return False
    return True


def _frame(block: bytes):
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
    count = max(0, min(int(info.mNumVehicles), MAX_VEHICLES))
    vehicles = lay.scoring.vehScoringInfo
    player = next((vehicles[index] for index in range(count) if vehicles[index].mIsPlayer), None)
    if player is None:
        return None
    rotation = math.atan2(player.mOri[2].x, player.mOri[2].z)
    if rotation < 0:
        rotation += 2.0 * math.pi
    position = (float(player.mPos.x), float(player.mPos.z))
    speed = math.sqrt(player.mLocalVel.x ** 2 + player.mLocalVel.y ** 2 + player.mLocalVel.z ** 2)
    opponents = []
    for index in range(count):
        other = vehicles[index]
        if other.mIsPlayer or other.mInPits or other.mLapDist < 0:
            continue
        opponents.append((float(other.mPos.x), float(other.mPos.z)))
    return rotation, position, float(speed), bool(player.mInPits), opponents
