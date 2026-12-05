"""Run TinyPedal's overlays by themselves, with no tray icon."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from mozauni.loader import run_standalone

if __name__ == "__main__":
    run_standalone(Path(__file__).resolve().parent / "module.py")
