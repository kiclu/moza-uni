"""Microphone commands, using the phrases CrewChief already answers.

Windows Speech is used in-process. The microphone is the one CrewChief was
set to, because the shared recogniser on this PC has no default input.
"""

from __future__ import annotations

import logging
import os
import queue
import tempfile
import threading
import time
import xml.etree.ElementTree as ET
from pathlib import Path

log = logging.getLogger("mozauni.crewchief")

# Same bar CrewChief uses for the Windows recogniser.
CONFIDENCE = 0.75


def clear_enough(confidence: float) -> bool:
    try:
        return float(confidence) >= CONFIDENCE
    except (TypeError, ValueError):
        return False

# Fragments CrewChief only uses to build longer sentences. They are not commands.
_FRAGMENTS = {
    "language", "defaultLocale", "ON", "POSSESSIVE", "WHERE_IS", "WHERES",
    "POSITION_LONG", "POSITION_SHORT", "WHOS_IN", "WHATS", "BEST_LAP", "BEST_LAP_TIME",
    "LAST_LAP", "LAST_LAP_TIME", "THE_LEADER", "THE_CAR_AHEAD", "THE_CAR_IN_FRONT",
    "THE_GUY_AHEAD", "THE_GUY_IN_FRONT", "THE_CAR_BEHIND", "THE_GUY_BEHIND",
    "WHAT_TYRES_IS", "WHAT_TYRE_IS", "LICENSE_CLASS", "IRATING", "LAP", "LAPS",
    "MINUTE", "MINUTES", "HOUR", "HOURS", "LITERS", "GALLONS", "AM", "PM",
}


def _xml(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def phrase_book(path: Path | None = None) -> dict[str, str]:
    """CrewChief's own phrase list: spoken text -> command name."""
    source = path or Path(__file__).resolve().parent / "speech_recognition_config.txt"
    book: dict[str, str] = {}
    try:
        lines = source.read_text(encoding="utf-8").splitlines()
    except OSError:
        return book
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        if not key or key[0].isdigit() or key in _FRAGMENTS:
            continue
        for phrase in value.split(":"):
            spoken = " ".join(phrase.strip().lower().split())
            if spoken:
                book[spoken] = key
                book[spoken.replace("'", "")] = key
    return book


def phrases() -> list[str]:
    return sorted({phrase for phrase in phrase_book() if phrase})


def choose_mic(devices: list[tuple[str, str]], guid: str) -> int | None:
    """Pick CrewChief's recording device, otherwise the first real microphone."""
    wanted = guid.lower()
    fallback = None
    for index, (description, ident) in enumerate(devices):
        if wanted and wanted in ident.lower():
            return index
        if fallback is None and "steam streaming" not in description.lower():
            fallback = index
    return fallback


def reply(phrase: str, frame, pack: str, memory: dict | None = None) -> tuple[list[str], dict]:
    """Clips to play, and runtime switches the phrase changes."""
    memory = memory if memory is not None else {}
    key = phrase_book().get(" ".join(phrase.lower().replace("'", "").split()))
    if key is None:
        key = phrase_book().get(" ".join(phrase.lower().split()))
    if key is None:
        return ["acknowledge/didnt_understand"], {}
    return _answer(key, frame, pack, memory)


def clock_clips(seconds: float) -> list[str]:
    """Minutes and seconds, from CrewChief's number clips."""
    seconds = max(0.0, min(5999.0, float(seconds)))
    minutes = int(seconds // 60)
    rest = seconds - minutes * 60
    whole = int(rest)
    tenth = int(round((rest - whole) * 10))
    if tenth == 10:
        whole += 1
        tenth = 0
    if whole == 60:
        minutes += 1
        whole = 0
        tenth = 0
    clips: list[str] = []
    if minutes:
        clips.append(f"numbers/{min(minutes, 99)}")
        clips.append("numbers/minute" if minutes == 1 else "numbers/minutes")
    clips.append(f"numbers/{min(whole, 99)}")
    if tenth:
        clips.extend(["numbers/point", f"numbers/{tenth}"])
    clips.append("numbers/second" if whole == 1 and tenth == 0 else "numbers/seconds")
    return clips


def _answer(key: str, frame, pack: str, memory: dict) -> tuple[list[str], dict]:
    person = pack.split("_", 1)[1] if pack.startswith("spotter_") else ""
    enabled = f"acknowledge/spotterEnabled_{person}" if person else "acknowledge/spotterEnabled"
    disabled = f"acknowledge/spotterDisabled_{person}" if person else "acknowledge/spotterDisabled"
    if key == "RADIO_CHECK":
        return ["acknowledge/radio_check"], {}
    if key == "KEEP_QUIET":
        return ["acknowledge/keepQuietEnabled"], {"quiet": True}
    if key == "KEEP_ME_INFORMED":
        return ["acknowledge/keepQuietDisabled"], {"quiet": False}
    if key == "SPOT":
        return [enabled], {"cars": True}
    if key == "DONT_SPOT":
        return [disabled], {"cars": False}
    if key == "ENABLE_YELLOW_FLAG_MESSAGES":
        return ["acknowledge/yellowEnabled"], {"flags": True}
    if key == "DISABLE_YELLOW_FLAG_MESSAGES":
        return ["acknowledge/yellowDisabled"], {"flags": False}
    if key == "TELL_ME_THE_GAPS":
        return ["acknowledge/deltasEnabled"], {"gaps": True}
    if key == "DONT_TELL_ME_THE_GAPS":
        return ["acknowledge/deltasDisabled"], {"gaps": False}
    if key == "TALK_TO_ME_ANYWHERE":
        return ["acknowledge/keep_quiet_in_corners_disabled"], {"corners": False}
    if key == "DONT_TALK_IN_THE_CORNERS":
        return ["acknowledge/keep_quiet_in_corners_enabled"], {"corners": True}
    if key == "REPEAT_LAST_MESSAGE":
        last = memory.get("last")
        return (list(last), {}) if last else (["acknowledge/no_more_data"], {})
    if key == "I_AM_OK":
        return ["damage_reporting/acknowledge_driver_is_ok"], {}
    if key.startswith("PIT_STOP"):
        return ["acknowledge/yes"], {}
    if frame is None:
        return ["acknowledge/not_on_track"], {}
    if key in ("HOWS_MY_FUEL", "WHATS_MY_FUEL_LEVEL"):
        return [*integer_clips(frame.fuel), "fuel/litres_remaining"], {}
    if key == "WHATS_MY_FUEL_USAGE":
        use = float(memory.get("use") or 0)
        if use <= 0.05:
            return ["acknowledge/no_data"], {}
        return [*integer_clips(use), "fuel/litres_per_lap"], {}
    if key in ("HOW_MUCH_FUEL_TO_END_OF_RACE", "CALCULATE_FUEL_FOR"):
        use = float(memory.get("use") or 0)
        if use <= 0.05 or frame.remaining <= 0 or frame.remaining > 100000:
            return ["acknowledge/no_data"], {}
        needed = use * (frame.remaining / 60.0)
        return [*integer_clips(needed), "fuel/litres_to_get_to_the_end"], {}
    if key == "HOWS_MY_BATTERY":
        if frame.motor_state == 0 and not 0 < frame.soc < 0.99:
            return ["acknowledge/no_data"], {}
        return [*integer_clips(frame.soc * 100), "battery/percent_remaining"], {}
    if key in ("HOW_ARE_MY_TYRE_TEMPS", "WHAT_ARE_MY_TYRE_TEMPS", "HOWS_MY_TYRE_WEAR", "HOW_LONG_WILL_THESE_TYRES_LAST"):
        return _tyres(frame), {}
    if key in ("HOW_ARE_MY_BRAKE_TEMPS", "WHAT_ARE_MY_BRAKE_TEMPS", "HOWS_MY_BRAKES"):
        return _brakes(frame), {}
    if key in ("HOW_ARE_MY_ENGINE_TEMPS", "HOWS_MY_ENGINE"):
        if frame.water > 105 and frame.oil > 140:
            return ["engine_monitor/hot_oil_and_water"], {}
        if frame.water > 105:
            return ["engine_monitor/hot_water"], {}
        if frame.oil > 140:
            return ["engine_monitor/hot_oil"], {}
        return ["engine_monitor/all_clear"], {}
    if key in ("HOWS_MY_AERO", "HOWS_MY_SUSPENSION", "HOWS_MY_TRANSMISSION", "DAMAGE_REPORT", "CAR_STATUS"):
        return _damage(frame), {}
    if key == "WHATS_MY_GAP_IN_FRONT":
        if frame.gap_ahead <= 0:
            return ["acknowledge/no_data"], {}
        return ["timings/gap_in_front_is_now", *seconds_or_clock(frame.gap_ahead)], {}
    if key == "WHATS_MY_GAP_BEHIND":
        if frame.gap_behind <= 0:
            return ["acknowledge/no_data"], {}
        return ["timings/gap_behind_is_now", *seconds_or_clock(frame.gap_behind)], {}
    if key == "WHAT_WAS_MY_LAST_LAP_TIME":
        return (clock_clips(frame.last_lap), {}) if frame.last_lap > 0 else (["acknowledge/no_data"], {})
    if key == "WHATS_MY_BEST_LAP_TIME":
        return (clock_clips(frame.best), {}) if frame.best > 0 else (["acknowledge/no_data"], {})
    if key == "WHATS_MY_POSITION":
        if 1 <= frame.place <= 25:
            return [f"position/p{frame.place}"], {}
        return ["acknowledge/no_data"], {}
    if key in ("HOW_LONGS_LEFT",):
        if frame.remaining <= 0 or frame.remaining > 100000:
            return ["acknowledge/no_data"], {}
        return clock_clips(frame.remaining), {}
    if key == "WHATS_THE_TIME":
        import datetime
        now = datetime.datetime.now()
        return [*integer_clips(now.hour), *integer_clips(now.minute)], {}
    if key == "WHATS_THE_AIR_TEMP":
        return integer_clips(frame.air), {}
    if key == "WHATS_THE_TRACK_TEMP":
        return ["conditions/track_temp_is", *integer_clips(frame.track)], {}
    if key in ("WHOS_IN_FRONT_IN_THE_RACE", "WHOS_IN_FRONT_ON_TRACK", "WHOS_LEADING"):
        return _named(frame.ahead_name, "opponents/the_car_ahead_is_now_on"), {}
    if key in ("WHOS_BEHIND_IN_THE_RACE", "WHOS_BEHIND_ON_TRACK"):
        return _named(frame.behind_name, "opponents/the_car_behind_is_now_on"), {}
    if key == "IS_CAR_AHEAD_MY_CLASS":
        return _same_class(frame.class_name, frame.ahead_class), {}
    if key == "IS_CAR_BEHIND_MY_CLASS":
        return _same_class(frame.class_name, frame.behind_class), {}
    if key == "WHAT_CLASS_IS_CAR_AHEAD":
        return _class_clips(frame.ahead_class), {}
    if key == "WHAT_CLASS_IS_CAR_BEHIND":
        return _class_clips(frame.behind_class), {}
    if key in ("WHAT_ARE_MY_SECTOR_TIMES", "WHATS_MY_LAST_SECTOR_TIME"):
        if frame.sector1 <= 0:
            return ["acknowledge/no_data"], {}
        clips = clock_clips(frame.sector1)
        if key == "WHAT_ARE_MY_SECTOR_TIMES" and frame.sector2 > 0:
            clips += clock_clips(frame.sector2)
        return clips, {}
    if key in ("DO_I_HAVE_A_PENALTY", "DO_I_STILL_HAVE_A_PENALTY", "HAVE_I_SERVED_MY_PENALTY"):
        if frame.penalties > 0:
            return ["penalties/new_penalty_slowdown"], {}
        return ["acknowledge/no"], {}
    if key in ("SESSION_STATUS", "STATUS", "MORE_INFO"):
        clips = []
        if 1 <= frame.place <= 25:
            clips.append(f"position/p{frame.place}")
        clips.extend(integer_clips(frame.fuel))
        clips.append("fuel/litres_remaining")
        return clips, {}
    if key in ("HOWS_MY_PACE", "HOWS_MY_SELF_PACE", "WHATS_THE_FASTEST_LAP_TIME",
               "WHERE_AM_I_FASTER", "WHERE_AM_I_SLOWER", "WHAT_TYRES_AM_I_ON",
               "WHAT_ARE_THE_RELATIVE_TYRE_PERFORMANCES", "PLAY_CORNER_NAMES",
               "START_PACE_NOTES_PLAYBACK", "STOP_PACE_NOTES_PLAYBACK",
               "IS_MY_PIT_BOX_OCCUPIED", "PLAY_POST_PIT_POSITION_ESTIMATE", "PRACTICE_PIT_STOP",
               "SET_ALARM_CLOCK", "CLEAR_ALARM_CLOCK", "WHATS_MY_IRATING", "WHATS_MY_LICENSE_CLASS",
               "HOW_MANY_INCIDENT_POINTS", "WHATS_THE_INCIDENT_LIMIT", "WHATS_THE_SOF",
               "ENABLE_MANUAL_FORMATION_LAP", "DISABLE_MANUAL_FORMATION_LAP",
               "DO_I_HAVE_A_MANDATORY_PIT_STOP"):
        return ["acknowledge/no_data"], {}
    return ["acknowledge/didnt_understand"], {}


def integer_clips(value: float) -> list[str]:
    number = max(0, min(999, int(round(value))))
    if number < 100:
        return [f"numbers/{number}"]
    hundreds, rest = divmod(number, 100)
    clips = [f"numbers/{hundreds}", "numbers/hundred"]
    if rest:
        clips.append(f"numbers/{rest}")
    return clips


def seconds_or_clock(value: float) -> list[str]:
    if value < 10:
        whole = int(value)
        tenth = int(round((value - whole) * 10))
        if tenth == 10:
            whole += 1
            tenth = 0
        if tenth == 0:
            return [f"numbers/{whole}", "numbers/seconds"]
        return [f"numbers/{whole}point{tenth}seconds"]
    return clock_clips(value)


def _named(name: str, outro: str) -> list[str]:
    parts = name.replace("_", " ").split()
    if not parts:
        return ["acknowledge/no_data"]
    return ["opponents/next_car_is", f"driver/{parts[-1].lower()}", outro]


def _same_class(mine: str, theirs: str) -> list[str]:
    if not mine or not theirs:
        return ["acknowledge/no_data"]
    return ["acknowledge/yes"] if mine.lower() == theirs.lower() else ["acknowledge/no"]


def _class_clips(name: str) -> list[str]:
    return ["acknowledge/no_data"] if not name else ["opponents/next_car_is"]


def _damage(frame) -> list[str]:
    if frame.impact > 80:
        return ["damage_reporting/severe_aero_damage"]
    if frame.impact > 5:
        return ["damage_reporting/minor_aero_damage"]
    return ["damage_reporting/no_damage"]


def _brakes(frame) -> list[str]:
    temps = frame.brake_temp
    if not temps or max(temps) <= 0:
        return ["acknowledge/no_data"]
    if min(temps) > 650:
        return ["tyre_monitor/cooking_brakes_all_round"]
    if (temps[0] + temps[1]) / 2 > 700:
        return ["tyre_monitor/cooking_front_brakes"]
    if (temps[2] + temps[3]) / 2 > 700:
        return ["tyre_monitor/cooking_rear_brakes"]
    return integer_clips(max(temps))


def _tyres(frame) -> list[str]:
    temps = frame.tyre_temp
    if not temps:
        return ["acknowledge/no_data"]
    wheels = ("left_front", "right_front", "left_rear", "right_rear")
    hottest = max(range(len(temps)), key=lambda index: temps[index])
    temp = temps[hottest]
    if temp > 105 and hottest < len(wheels):
        return [f"tyre_monitor/cooking_{wheels[hottest]}_tyre"]
    if all(value < 45 for value in temps):
        return ["tyre_monitor/cold_tyres_all_round"]
    spoken = max(0, min(99, int(round(temp))))
    return [f"numbers/{spoken}"]


def recording_guid() -> str:
    """The microphone CrewChief saved, if that settings file is still here."""
    local = os.environ.get("LOCALAPPDATA")
    if not local:
        return ""
    files = sorted(
        Path(local).glob("Britton_IT_Ltd/CrewChiefV4.exe_*/**/user.config"),
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    )
    if not files:
        return ""
    try:
        root = ET.parse(files[0]).getroot()
    except (OSError, ET.ParseError):
        return ""
    for setting in root.iter("setting"):
        if setting.attrib.get("name") != "NAUDIO_RECORDING_DEVICE_GUID":
            continue
        value = setting.find("value")
        return (value.text or "").strip() if value is not None else ""
    return ""


class Listener:
    def __init__(self) -> None:
        self.heard: queue.Queue[str] = queue.Queue()
        self.status = "off"
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._failed = False
        self._advice = None
        self._reco = None
        self._context = None
        self._grammar = None

    def start(self) -> None:
        if self._failed:
            return
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="moza-spotter-mic", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        thread = self._thread
        if thread is not None and thread.is_alive():
            thread.join(timeout=2)
        self.status = "off"

    def _run(self) -> None:
        try:
            import comtypes.client
            import comtypes.gen.SpeechLib as speech
            import ctypes
            from ctypes import wintypes

            ctypes.windll.ole32.CoInitializeEx(None, 2)
            recognizer = comtypes.client.CreateObject("SAPI.SpInprocRecognizer")
            token, description = _open_mic(recognizer)
            recognizer.AudioInput = token
            context = recognizer.CreateRecoContext()
            context.EventInterests = int(speech.SRERecognition)
            grammar = context.CreateGrammar(1)
            spoken = phrases()
            if not spoken:
                raise RuntimeError("CrewChief's phrase list was not packaged")
            choices = "".join(f"<P>{_xml(phrase)}</P>" for phrase in spoken)
            xml = (
                "<GRAMMAR>"
                f'<RULE NAME="commands" TOPLEVEL="ACTIVE"><L>{choices}</L></RULE>'
                "</GRAMMAR>"
            )
            handle = tempfile.NamedTemporaryFile("w", suffix=".xml", delete=False, encoding="utf-8")
            handle.write(xml)
            handle.close()
            try:
                grammar.CmdLoadFromFile(handle.name, 0)
            finally:
                os.unlink(handle.name)
            grammar.CmdSetRuleState("commands", int(speech.SGDSActive))
            recognizer.State = int(speech.SRSActive)

            ready = time.monotonic() + 2.0

            class _Events:
                def Recognition(self, _stream, _position, _kind, result) -> None:
                    if time.monotonic() < ready:
                        return
                    try:
                        info = result.PhraseInfo
                        text = str(info.GetText())
                        confidence = float(info.Rule.Confidence)
                    except Exception:
                        log.info("a voice command was heard but could not be read", exc_info=True)
                        return
                    if not clear_enough(confidence):
                        return
                    log.info("voice command: %s", text)
                    self_outer.heard.put(text)

            self_outer = self
            self._reco = recognizer
            self._context = context
            self._grammar = grammar
            self._advice = comtypes.client.GetEvents(context, _Events(), speech._ISpeechRecoContextEvents)
            self.status = f"listening on {description}"
            log.info("voice commands %s", self.status)
            user32 = ctypes.windll.user32
            message = wintypes.MSG()
            while not self._stop.is_set():
                while user32.PeekMessageW(ctypes.byref(message), 0, 0, 0, 1):
                    user32.TranslateMessage(ctypes.byref(message))
                    user32.DispatchMessageW(ctypes.byref(message))
                self._stop.wait(0.05)
        except Exception:
            self._failed = True
            self.status = "microphone unavailable"
            log.info("voice commands are not available", exc_info=True)
        finally:
            self._advice = None
            self._grammar = None
            self._context = None
            self._reco = None


def _open_mic(recognizer):
    inputs = recognizer.GetAudioInputs()
    count = int(inputs.Count)
    devices = []
    tokens = []
    for index in range(count):
        token = inputs.Item(index)
        description = str(token.GetDescription())
        try:
            ident = str(token.Id)
        except Exception:
            ident = ""
        devices.append((description, ident))
        tokens.append(token)
    chosen = choose_mic(devices, recording_guid())
    if chosen is None:
        raise RuntimeError("no microphone")
    return tokens[chosen], devices[chosen][0]
