#  TinyPedal is an open-source overlay application for racing simulation.
#  Copyright (C) 2022-2026 TinyPedal developers, see contributors.md file
#
#  This file is part of TinyPedal.
#
#  This program is free software: you can redistribute it and/or modify
#  it under the terms of the GNU General Public License as published by
#  the Free Software Foundation, either version 3 of the License, or
#  (at your option) any later version.
#
#  This program is distributed in the hope that it will be useful,
#  but WITHOUT ANY WARRANTY; without even the implied warranty of
#  MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
#  GNU General Public License for more details.
#
#  You should have received a copy of the GNU General Public License
#  along with this program.  If not, see <https://www.gnu.org/licenses/>.

"""
Wheelbase temperature Widget
"""

from time import monotonic

from .. import units
from ._base import Overlay

_SENSORS = (
    ("show_mcu_temperature", "prefix_mcu_temperature", "mcu", "display_order_mcu_temperature"),
    ("show_mos_temperature", "prefix_mos_temperature", "mos", "display_order_mos_temperature"),
    ("show_motor_temperature", "prefix_motor_temperature", "motor", "display_order_motor_temperature"),
)


class Realtime(Overlay):
    """Draw widget"""

    def __init__(self, config, widget_name):
        super().__init__(config, widget_name)
        layout = self.set_grid_layout(gap=self.wcfg["bar_gap"])
        self.set_primary_layout(layout=layout)

        font = self.config_font(
            self.wcfg["font_name"],
            self.wcfg["font_size"],
            self.wcfg["font_weight"],
        )
        self.setFont(font)
        font_m = self.get_font_metrics(font)
        bar_padx = self.set_padding(self.wcfg["font_size"], self.wcfg["bar_padding"])
        self.decimals = max(self.wcfg["decimal_places"], 0)
        self.just = self.decimals + 4
        self.unit_temp = units.set_unit_temperature(self.cfg.units["temperature_unit"])
        self.bar_style = (
            (
                self.wcfg["font_color_temperature"],
                self.wcfg["background_color_temperature"],
            ),
            (
                self.wcfg["font_color_temperature_warning"],
                self.wcfg["background_color_temperature_warning"],
            ),
            (
                self.wcfg["font_color_temperature_hot"],
                self.wcfg["background_color_temperature_hot"],
            ),
        )
        self.bars = {}
        for show_key, prefix_key, name, order_key in _SENSORS:
            if not self.wcfg[show_key]:
                continue
            prefix = self.wcfg[prefix_key]
            text = f"{prefix}{'-':>{self.just}}"
            bar = self.set_rawtext(
                text=text,
                padding=bar_padx,
                width=font_m.width * len(text),
                fixed_height=font_m.height,
                offset_y=font_m.voffset,
                fg_color=self.bar_style[0][0],
                bg_color=self.bar_style[0][1],
            )
            self.set_primary_orient(target=bar, column=self.wcfg[order_key])
            self.bars[name] = (bar, prefix)

    def timerEvent(self, event):
        """Update from the wheelbase link the lights module keeps open."""
        reading = _reading()
        age = self.wcfg["stale_seconds"]
        fresh = reading is not None and reading.updated > 0 and monotonic() - reading.updated <= age
        for name, (bar, prefix) in self.bars.items():
            celsius = getattr(reading, name) if fresh else None
            self.update_sensor(bar, prefix, celsius)

    def update_sensor(self, target, prefix, celsius):
        """One sensor."""
        from moza.wheelbase import heat

        level = heat(
            celsius,
            self.wcfg["warning_temperature"],
            self.wcfg["hot_temperature"],
        )
        shown = None if celsius is None else self.unit_temp(celsius)
        state = (shown, level)
        if target.last == state:
            return
        target.last = state
        if shown is None:
            body = "-"
            color = 0
        else:
            body = f"{shown:.{self.decimals}f}"
            color = max(level, 0)
        target.text = f"{prefix}{body:>{self.just}}"
        target.fg, target.bg = self.bar_style[color]
        target.update()


def _reading():
    try:
        from moza.wheelbase import snapshot
    except ImportError:
        return None
    return snapshot()
