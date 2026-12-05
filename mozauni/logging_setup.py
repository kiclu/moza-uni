"""One log file for both modules. ``print`` from either of them lands here."""

from __future__ import annotations

import logging
import logging.handlers
import sys
import traceback
from typing import Optional, TextIO

from mozauni.paths import log_path

_configured = False
_log = logging.getLogger("mozauni")


class _StreamToLogger:
    def __init__(self, logger: logging.Logger, level: int,
                 passthrough: Optional[TextIO] = None) -> None:
        self._logger = logger
        self._level = level
        self._passthrough = passthrough
        self._buf = ""

    def write(self, msg: str) -> int:
        if self._passthrough is not None:
            try:
                self._passthrough.write(msg)
                self._passthrough.flush()
            except Exception:
                pass
        if not msg:
            return 0
        self._buf += msg
        while "\n" in self._buf:
            line, self._buf = self._buf.split("\n", 1)
            line = line.rstrip("\r")
            if line:
                self._logger.log(self._level, line)
        return len(msg)

    def flush(self) -> None:
        if self._passthrough is not None:
            try:
                self._passthrough.flush()
            except Exception:
                pass
        if self._buf.strip():
            self._logger.log(self._level, self._buf.rstrip())
            self._buf = ""

    def isatty(self) -> bool:
        return bool(self._passthrough and getattr(self._passthrough, "isatty",
                                                   lambda: False)())


def setup(level: str = "INFO") -> str:
    """Configure logging once. Returns the log file path."""
    global _configured
    path = str(log_path())
    if _configured:
        return path

    lvl = getattr(logging, str(level).upper(), logging.INFO)
    root = logging.getLogger()
    root.setLevel(lvl)
    for handler in list(root.handlers):
        root.removeHandler(handler)

    fmt = logging.Formatter(
        "%(asctime)s.%(msecs)03d %(levelname)-5s [%(name)s] %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    file_handler = logging.handlers.RotatingFileHandler(
        path, maxBytes=1_000_000, backupCount=3, encoding="utf-8",
    )
    file_handler.setFormatter(fmt)
    file_handler.setLevel(lvl)
    root.addHandler(file_handler)

    real_out = getattr(sys, "__stdout__", None) or sys.stdout
    real_err = getattr(sys, "__stderr__", None) or sys.stderr
    have_console = False
    try:
        have_console = bool(real_out and real_out.isatty())
    except Exception:
        have_console = False
    if have_console:
        stream = logging.StreamHandler(real_out)
        stream.setFormatter(fmt)
        stream.setLevel(lvl)
        root.addHandler(stream)

    sys.stdout = _StreamToLogger(_log, logging.INFO,
                                 passthrough=real_out if have_console else None)
    sys.stderr = _StreamToLogger(_log, logging.ERROR,
                                 passthrough=real_err if have_console else None)

    def _excepthook(exc_type, exc, tb) -> None:
        _log.error("Unhandled exception:\n%s",
                   "".join(traceback.format_exception(exc_type, exc, tb)))

    sys.excepthook = _excepthook
    _configured = True
    _log.info("logging to %s", path)
    return path
