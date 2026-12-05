"""Play CrewChief voice clips, including number and driver-name sequences."""

from __future__ import annotations

import os
import queue
import random
import threading
import time
import winsound
from pathlib import Path


def sounds_root() -> Path | None:
    """The voice folder CrewChief already downloaded, if it is on this PC."""
    override = os.environ.get("CREWCHIEF_SOUNDS")
    candidates = []
    if override:
        candidates.append(Path(override))
    local = os.environ.get("LOCALAPPDATA")
    if local:
        candidates.append(Path(local) / "CrewChiefV4" / "Sounds" / "voice")
    candidates.append(Path.home() / "Documents" / "CrewChiefV4" / "Sounds" / "voice")
    for path in candidates:
        if (path / "spotter" / "car_left").is_dir():
            return path
    return None


def radio_clips(calls: list[str], kind: str) -> list[str]:
    """One open bleep and one close bleep. Spotter calls use the short open."""
    if kind == "off":
        return list(calls)
    opener = "fx/short_start_bleep" if kind == "spotter" else "fx/start_bleep"
    return [opener, *calls, "fx/end_bleep"]


def voices(root: Path | None = None) -> list[str]:
    folder = root or sounds_root()
    if folder is None or not folder.is_dir():
        return ["spotter"]
    names = sorted(
        path.name for path in folder.iterdir()
        if path.is_dir() and (path.name == "spotter" or path.name.startswith("spotter_"))
    )
    return names or ["spotter"]


class Voice:
    def __init__(self, root: Path, pack: str = "spotter") -> None:
        self.root = root
        self.pack = pack if (root / pack).is_dir() else "spotter"
        self._drivers: dict[str, str] | None = None
        self._busy = False
        self._quiet_until = 0.0
        self._lock = threading.Lock()
        self._queue: queue.Queue[list[str] | None] = queue.Queue()
        self._thread = threading.Thread(target=self._speak, name="moza-spotter-voice", daemon=True)
        self._thread.start()

    def play(self, call: str) -> None:
        self.play_many([call])

    def play_many(self, calls: list[str], *, answer: bool = False, radio: str = "chief") -> None:
        clips = [path for path in (self._resolve(call) for call in radio_clips(calls, radio)) if path]
        if not clips:
            return
        with self._lock:
            if not answer and (self._busy or not self._queue.empty()):
                return
            self._busy = True
        self._queue.put(clips)

    def hearing(self) -> bool:
        """True while a clip is playing, and for a moment after, so the mic ignores it."""
        with self._lock:
            return self._busy or time.monotonic() < self._quiet_until

    def close(self) -> None:
        self._queue.put(None)
        self._thread.join(timeout=2)

    def _speak(self) -> None:
        while True:
            clips = self._queue.get()
            if clips is None:
                return
            try:
                for path in clips:
                    winsound.PlaySound(
                        path, winsound.SND_FILENAME | winsound.SND_NODEFAULT,
                    )
            finally:
                with self._lock:
                    self._busy = False
                    self._quiet_until = time.monotonic() + 1.0

    def _resolve(self, call: str) -> str | None:
        if call.startswith("driver/"):
            return self._driver(call.split("/", 1)[1])
        if call.startswith("fx/"):
            path = self.root.parent / "fx" / f"{call.split('/', 1)[1]}.wav"
            return str(path) if path.is_file() else None
        group, _, name = call.partition("/")
        folder_name = self.pack if group == "spotter" else group
        folder = self.root / folder_name / name
        clips = list(folder.glob("*.wav")) if folder.is_dir() else []
        if not clips:
            return None
        return str(random.choice(clips))

    def _driver(self, key: str) -> str | None:
        if self._drivers is None:
            folder = self.root.parent / "driver_names" / "AI-generated"
            self._drivers = {
                path.stem.lower(): str(path)
                for path in folder.glob("*.wav")
            } if folder.is_dir() else {}
        return self._drivers.get(key.lower())
