"""Run the spotter by itself."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from mozauni.loader import run_standalone

if __name__ == "__main__":
    run_standalone(Path(__file__).resolve().parent / "module.py")
