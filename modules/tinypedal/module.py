"""TinyPedal overlays, inside Uni.

Standalone entry: ``py -3 modules/tinypedal``. That starts the overlays in
this process. It does not open TinyPedal's window or tray. Uni's own page
edits which overlays are on.
"""

from __future__ import annotations

from mozauni.loader import Module


def create(host) -> "TinyPedal":
    return TinyPedal(host)


class TinyPedal(Module):
    name = "tinypedal"
    label = "TinyPedal"

    def mount_settings(self, parent) -> str:
        from mozauni.tinypedal_host import embed_settings
        return embed_settings(parent)

    def start(self) -> None:
        with self._lock:
            if not self.enabled() or self.is_alive():
                return
            self._stop = False
            self._error = ""
        from mozauni.tinypedal_host import request_start
        request_start()

    def stop(self, timeout: float = 20.0) -> None:
        del timeout
        with self._lock:
            self._stop = True
        from mozauni.tinypedal_host import request_stop
        request_stop()

    def is_alive(self) -> bool:
        from mozauni.tinypedal_host import running
        return running()

    def status(self) -> str:
        if self.is_alive():
            return "stopping" if self._stop else "running"
        if not self.enabled():
            return "disabled"
        from mozauni.tinypedal_host import last_error
        detail = last_error()
        if detail:
            return f"error: {detail}"
        return "stopped"

    def _signal_stop(self) -> None:
        return None

    def _run(self) -> None:
        return None
