"""MOZA Uni entry point.

    python -m mozauni            # tray + the modules that are switched on
    python -m mozauni --show     # also open the settings window
"""

from __future__ import annotations

import argparse
import os
import signal
import sys
import tkinter as tk

from mozauni import hostconfig
from mozauni.deps import preload
from mozauni.gui import SettingsApp
from mozauni.logging_setup import setup as setup_logging
from mozauni.supervisor import Supervisor
from mozauni.tray import TrayIcon, available as tray_available


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="moza-uni", description=__doc__)
    parser.add_argument("--show", action="store_true",
                        help="open the settings window on startup")
    args = parser.parse_args(argv)

    preload()
    first_run = hostconfig.ensure_config()
    setup_logging()
    supervisor = Supervisor()

    root = tk.Tk()
    # Withdrawing before the window is built avoids a flash when we start hidden.
    root.withdraw()
    from mozauni.tinypedal_host import attach
    attach(root)
    supervisor.start_enabled()
    app = SettingsApp(root, supervisor, tray_ok=tray_available())

    def request_quit() -> None:
        app.request_quit()

    tray = TrayIcon(
        supervisor,
        on_settings=lambda: root.after(0, app.show),
        on_quit=request_quit,
        log_file=setup_logging(),
    )
    started = tray.start()
    app.tray_ok = started
    app.attach_tray(tray)

    def _signal(_signum, _frame) -> None:
        root.after(0, request_quit)

    try:
        signal.signal(signal.SIGINT, _signal)
        signal.signal(signal.SIGTERM, _signal)
    except (ValueError, AttributeError):
        pass

    if args.show or first_run or hostconfig.show_on_start():
        app.show()
    page = os.environ.get("MOZA_UNI_PAGE")
    if page:
        root.after(200, lambda name=page: app._show_page(name))

    def _poll_signals() -> None:
        # Tk's main loop does not return to Python often enough for Ctrl+C
        # unless something is scheduled on the main thread.
        root.after(200, _poll_signals)

    root.after(200, _poll_signals)
    root.mainloop()
    tray.stop()
    # mainloop can return before the worker finishes shutting modules down
    # when the tray already called shutdown. A second shutdown is safe.
    if any(module.is_alive() for module in supervisor.modules()):
        supervisor.shutdown()
    return 0


if __name__ == "__main__":
    sys.exit(main())
