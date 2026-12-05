"""Starts the modules the host file has switched on."""

from __future__ import annotations

from mozauni.modules import CtrlModule, LightsModule, MediaModule, prepare_input


class Supervisor:
    def __init__(self) -> None:
        self.lights = LightsModule()
        self.media = MediaModule()
        self.ctrl = CtrlModule()

    def modules(self):
        return (self.lights, self.media, self.ctrl)

    def by_name(self, name: str):
        for module in self.modules():
            if module.name == name:
                return module
        raise KeyError(name)

    def start_enabled(self) -> None:
        prepare_input()
        for module in self.modules():
            module.start()

    def shutdown(self) -> None:
        for module in self.modules():
            module.stop()

    def summary(self) -> str:
        parts = [f"{module.label}: {module.status()}" for module in self.modules()]
        return "   ·   ".join(parts)
