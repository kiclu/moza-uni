"""Starts the modules the host file has switched on."""

from __future__ import annotations

from mozauni import hostconfig
from mozauni.loader import Host, load_modules, prepare_input
from mozauni.session_profile import SessionBroker

_ORDER = ("hardware", "lights", "media", "ctrl", "tinypedal", "crewchief")


class Supervisor:
    def __init__(self) -> None:
        self.host = Host()
        loaded = load_modules(self.host)
        self._by_name = {module.name: module for module in loaded}
        self.hardware = self.by_name("hardware")
        self.lights = self.by_name("lights")
        self.media = self.by_name("media")
        self.ctrl = self.by_name("ctrl")
        self.tinypedal = self.by_name("tinypedal")
        self.crewchief = self.by_name("crewchief")
        self.broker: SessionBroker | None = None

    def modules(self):
        ordered = [self._by_name[name] for name in _ORDER if name in self._by_name]
        ordered += [module for module in self._by_name.values() if module.name not in _ORDER]
        return tuple(ordered)

    def by_name(self, name: str):
        module = self._by_name.get(name)
        if module is None:
            raise KeyError(name)
        return module

    def start_enabled(self) -> None:
        prepare_input()
        self.host.telemetry.start()
        self.broker = SessionBroker(self.host, _session_cfg())
        self.broker.start()
        for module in self.modules():
            module.start()

    def shutdown(self) -> None:
        for module in self.modules():
            module.stop()
        broker = self.broker
        self.broker = None
        if broker is not None:
            broker.stop()
        self.host.telemetry.stop()

    def summary(self) -> str:
        parts = [f"{module.label}: {module.status()}" for module in self.modules()]
        return "   ·   ".join(parts)


def _session_cfg() -> dict:
    try:
        return hostconfig.load_json(hostconfig.lights_path())
    except (OSError, ValueError):
        return {"sims": ["lmu", "acc"]}
