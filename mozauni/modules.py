"""Old import names for the modules that now live under ``modules/``.

The host loads those folders. This file only keeps names that existing
code already imports.
"""

from mozauni.loader import Host, Module, load_modules, prepare_input
from mozauni.rotary import encoder_index as _encoder_index

_host = Host()
_by_name = {module.name: type(module) for module in load_modules(_host)}

LightsModule = _by_name["lights"]
MediaModule = _by_name["media"]
CtrlModule = _by_name["ctrl"]
TinyPedalModule = _by_name["tinypedal"]

__all__ = [
    "CtrlModule",
    "Host",
    "LightsModule",
    "MediaModule",
    "Module",
    "TinyPedalModule",
    "_encoder_index",
    "load_modules",
    "prepare_input",
]
