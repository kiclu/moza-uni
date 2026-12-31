"""Settings window, drawn like a device app rather than a Windows form.

Dark shell, orange accent, sidebar, cards, switches and sliders. The values
behind it are the same: Home turns each half on or off, Lights is brightness
and the on-wheel buttons, LMU buttons are the bindings and recipes.
"""

from __future__ import annotations

import copy
import ctypes
import json
import os
import queue
import sys
import threading
import time
import tkinter as tk
from tkinter import messagebox

import customtkinter as ctk
from tkinter import ttk

from mozauni import hostconfig
from mozauni.paths import config_dir, ensure_import_paths, log_path
from mozauni.settings_model import (
    BINDING_GROUPS, CTRL_FIELDS, LIGHTS_ADVANCED, MEDIA_ADVANCED, Field,
    adopt_input, apply_fields, binding_info, channel_label, command_presets, describe_status, get_path,
    has_saved_input, lmu_catalog, same_binding,
    layer_label, macro_label, optional_int_text, overview_line, required_int_text,
    set_path, tap_label, validate_ctrl,
)

# Pit House-style palette. Orange is the MOZA accent; everything else stays near black.
BG = "#0E0E0E"
SIDE = "#141414"
CARD = "#1C1C1C"
RAISED = "#262626"
FIELD = "#121212"
LINE = "#2E2E2E"
TEXT = "#F4F4F4"
MUTED = "#8E8E8E"
ORANGE = "#FF5C1C"
ORANGE_HOVER = "#FF7A3C"
ORANGE_SOFT = "#2C1B14"
GREEN = "#3DDC84"
RED = "#FF5C5C"


def _install_theme() -> None:
    ctk.set_appearance_mode("dark")
    ctk.set_default_color_theme("dark-blue")
    from customtkinter.windows.widgets.theme import ThemeManager
    theme = ThemeManager.theme

    def paint(section: str, **colors) -> None:
        block = theme[section]
        for key, value in colors.items():
            block[key] = [value, value] if not isinstance(value, list) else value

    paint("CTk", fg_color=BG)
    paint("CTkToplevel", fg_color=BG)
    paint("CTkFrame", fg_color=CARD, top_fg_color=RAISED, border_color=LINE)
    paint("CTkButton", fg_color=ORANGE, hover_color=ORANGE_HOVER,
          border_color=LINE, text_color="#FFFFFF", text_color_disabled="#777777")
    paint("CTkLabel", text_color=TEXT, border_color=LINE)
    paint("CTkEntry", fg_color=FIELD, border_color=LINE, text_color=TEXT,
          placeholder_text_color=MUTED)
    paint("CTkCheckBox", fg_color=ORANGE, hover_color=ORANGE_HOVER, border_color="#5A5A5A",
          checkmark_color="#111111", text_color=TEXT, text_color_disabled=MUTED)
    paint("CTkSwitch", fg_color="#3A3A3A", progress_color=ORANGE, button_color="#FFFFFF",
          button_hover_color="#F2F2F2", text_color=TEXT, text_color_disabled=MUTED)
    paint("CTkSlider", fg_color="#3A3A3A", progress_color=ORANGE, button_color="#FFFFFF",
          button_hover_color="#FFFFFF")
    paint("CTkComboBox", fg_color=FIELD, border_color=LINE, button_color="#3A3A3A",
          button_hover_color=ORANGE, text_color=TEXT, text_color_disabled=MUTED)
    paint("DropdownMenu", fg_color=CARD, hover_color=RAISED, text_color=TEXT)
    paint("CTkScrollbar", button_color="#3A3A3A", button_hover_color=ORANGE)
    font = theme["CTkFont"]
    if "Windows" in font:
        font["Windows"]["family"] = "Segoe UI"
        font["Windows"]["size"] = 13
    else:
        font["family"] = "Segoe UI"
        font["size"] = 13
    style = ttk.Style()
    try:
        style.theme_use("clam")
    except tk.TclError:
        pass
    style.configure(
        "Uni.TCombobox", fieldbackground=FIELD, background="#3A3A3A", foreground=TEXT,
        arrowcolor=TEXT, bordercolor=LINE, lightcolor=LINE, darkcolor=LINE, padding=4,
    )
    style.map(
        "Uni.TCombobox",
        fieldbackground=[("readonly", FIELD)],
        foreground=[("readonly", TEXT)],
        arrowcolor=[("readonly", TEXT)],
    )
    style.configure(
        "Uni.TEntry", fieldbackground=FIELD, foreground=TEXT, bordercolor=LINE,
        lightcolor=LINE, darkcolor=LINE, insertcolor=TEXT, padding=4,
    )
    style.configure(
        "Uni.TButton", background=RAISED, foreground=TEXT, bordercolor=LINE,
        lightcolor=RAISED, darkcolor=RAISED, padding=(10, 4),
    )
    style.map("Uni.TButton", background=[("active", ORANGE)], foreground=[("active", "#FFFFFF")])
    root = tk._default_root
    if root is not None:
        root.option_add("*TCombobox*Listbox.background", CARD)
        root.option_add("*TCombobox*Listbox.foreground", TEXT)
        root.option_add("*TCombobox*Listbox.selectBackground", ORANGE)
        root.option_add("*TCombobox*Listbox.selectForeground", "#FFFFFF")


def _dark_chrome(widget) -> None:
    try:
        widget.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(widget.winfo_id()) or widget.winfo_id()
        value = ctypes.c_int(1)
        # Attr 19 enables immersive dark title bars. Attr 20 enables the host
        # backdrop brush and can make a Tk/CustomTkinter window appear translucent,
        # so deliberately leave it unset.
        ctypes.windll.dwmapi.DwmSetWindowAttribute(
            hwnd, 19, ctypes.byref(value), ctypes.sizeof(value))
    except Exception:
        pass


class FieldForm:
    """Advanced fields. Everyday settings have their own controls."""

    def __init__(self, parent, fields: tuple[Field, ...], data: dict, fonts) -> None:
        self.fields = fields
        self.data = data
        self._vars: dict[str, tk.Variable] = {}
        sections: dict[str, ctk.CTkFrame] = {}
        for spec in fields:
            box = sections.get(spec.section)
            if box is None:
                outer = ctk.CTkFrame(parent, fg_color=CARD, corner_radius=16, border_width=1, border_color=LINE)
                outer.pack(fill="x", pady=(0, 12))
                box = ctk.CTkFrame(outer, fg_color=CARD)
                box.pack(fill="x", padx=18, pady=16)
                ctk.CTkLabel(box, text=spec.section, font=fonts[0], text_color=TEXT, anchor="w").pack(anchor="w", pady=(0, 8))
                sections[spec.section] = box
            ctk.CTkLabel(box, text=spec.label, font=fonts[1], text_color=MUTED, anchor="w",
                         justify="left", wraplength=640).pack(anchor="w", pady=(8, 2))
            if spec.kind == "bool":
                var: tk.Variable = tk.BooleanVar()
                ctk.CTkSwitch(
                    box, text="", variable=var, width=46, height=26,
                    switch_width=46, switch_height=24, progress_color=ORANGE,
                    button_color="#FFFFFF", fg_color="#3A3A3A",
                ).pack(anchor="w")
            elif spec.kind == "choice":
                var = tk.StringVar()
                ctk.CTkComboBox(
                    box, variable=var, values=list(spec.options or ()), state="readonly",
                    width=280, height=36, corner_radius=8, fg_color=FIELD, border_color=LINE,
                    button_color="#3A3A3A", button_hover_color=ORANGE, dropdown_fg_color=CARD,
                    dropdown_hover_color=RAISED, dropdown_text_color=TEXT, text_color=TEXT, font=fonts[1],
                ).pack(anchor="w")
            else:
                var = tk.StringVar()
                ctk.CTkEntry(
                    box, textvariable=var, width=280, height=36, corner_radius=8,
                    fg_color=FIELD, border_color=LINE, text_color=TEXT, font=fonts[1],
                ).pack(anchor="w")
            self._vars[spec.key] = var
        self.load(data)

    def load(self, data: dict) -> None:
        from mozauni.settings_model import display_value
        self.data = data
        for spec in self.fields:
            value = display_value(spec, data)
            if spec.kind == "bool":
                self._vars[spec.key].set(bool(value))
            else:
                self._vars[spec.key].set("" if value is None else str(value))

    def values(self) -> dict:
        return {key: var.get() for key, var in self._vars.items()}

    def collect(self) -> dict:
        return apply_fields(self.data, self.fields, self.values())


class _Lights:
    """What the tests and the save button both call."""

    def __init__(self, app: "SettingsApp") -> None:
        self.app = app

    def load(self, data: dict) -> None:
        self.app._load_lights(data)

    def collect(self) -> dict:
        return self.app._collect_lights()


class SettingsApp:
    def __init__(self, root: tk.Tk, supervisor, *, tray_ok: bool) -> None:
        _install_theme()
        self.root = root
        self.supervisor = supervisor
        self.tray_ok = tray_ok
        self.tray = None
        self._busy = False
        self._closing = False
        self._loading = False
        self._profile_notifications: queue.SimpleQueue[str] = queue.SimpleQueue()
        self._profile_notice = ""
        self._profile_notice_until = 0.0
        self.supervisor.host.bus.subscribe(
            "profile-loaded", self._profile_notifications.put,
        )
        self._rows: list[_Row] = []
        self._macro_sets: list[tuple[str, int, tk.StringVar]] = []
        self._channel_vars: dict[str, tuple[tk.StringVar, tk.StringVar]] = {}
        self._enable_vars: dict[str, tk.BooleanVar] = {}
        self._status_bits: dict[str, tuple[ctk.CTkFrame, ctk.CTkLabel]] = {}

        self.font_title = ctk.CTkFont(family="Segoe UI", size=26, weight="bold")
        self.font_head = ctk.CTkFont(family="Segoe UI", size=16, weight="bold")
        self.font_body = ctk.CTkFont(family="Segoe UI", size=13)
        self.font_small = ctk.CTkFont(family="Segoe UI", size=12)
        self.font_nav = ctk.CTkFont(family="Segoe UI", size=14)
        self.font_button = ctk.CTkFont(family="Segoe UI", size=13, weight="bold")
        self.font_value = ctk.CTkFont(family="Segoe UI", size=34, weight="bold")
        self.font_logo = ctk.CTkFont(family="Segoe UI", size=18, weight="bold")

        root.title("MOZA Uni")
        root.geometry("1180x780")
        root.minsize(1040, 680)
        root.configure(bg=BG)
        root.protocol("WM_DELETE_WINDOW", self.hide)
        _dark_chrome(root)

        stripe = ctk.CTkFrame(root, height=3, fg_color=ORANGE, corner_radius=0)
        stripe.pack(fill="x")
        stripe.pack_propagate(False)

        shell = ctk.CTkFrame(root, fg_color=BG, corner_radius=0)
        shell.pack(fill="both", expand=True)

        self._sidebar(shell)
        self._stage = ctk.CTkFrame(shell, fg_color=BG, corner_radius=0)
        self._stage.pack(side="left", fill="both", expand=True)

        self.lights_form = _Lights(self)
        self.status_var = tk.StringVar()
        self._pages: dict[str, ctk.CTkFrame] = {}
        self._nav: dict[str, ctk.CTkButton] = {}
        self._nav_accent: dict[str, ctk.CTkFrame] = {}
        self._lights_data: dict | None = None
        self._media_data: dict | None = None
        self._ctrl_data: dict | None = None
        self._build_home()
        self._nav_button("hardware", "Wheelbase")
        self._nav_button("lights", "Wheel lights")
        self._nav_button("media", "Media")
        self._nav_button("lmu", "LMU buttons")
        self._nav_button("tinypedal", "Overlays")
        self._nav_button("crewchief", "Spotter")
        from mozauni.device_pages import DevicePages
        self.devices = DevicePages(self)
        self.devices.install()
        self._show_page("home")
        self.reload_from_disk()
        self._tick()

    def attach_tray(self, tray) -> None:
        self.tray = tray

    def show(self) -> None:
        if self.root.state() == "withdrawn":
            self.reload_from_disk()
        self.root.deiconify()
        self.root.lift()
        _dark_chrome(self.root)
        try:
            self.root.focus_force()
        except tk.TclError:
            pass

    def hide(self) -> None:
        if not self.tray_ok:
            self.request_quit()
            return
        self.root.withdraw()

    def request_quit(self) -> None:
        if self._closing:
            return
        self._closing = True
        self.status_var.set("Stopping…")

        def work() -> None:
            try:
                self.supervisor.shutdown()
            finally:
                self.root.after(0, self.root.quit)

        threading.Thread(target=work, name="moza-uni-quit", daemon=True).start()

    def reload_from_disk(self) -> None:
        self._loading = True
        try:
            self._load_checks()
            try:
                lights = hostconfig.load_json(hostconfig.lights_path())
            except (OSError, ValueError) as exc:
                lights = {}
                messagebox.showerror("MOZA Uni", f"Could not read the lights settings:\n{exc}", parent=self.root)
            self._lights_data = lights
            if "lights" in self._pages:
                self.lights_form.load(lights)
            try:
                media = hostconfig.load_json(hostconfig.media_path())
            except (OSError, ValueError) as exc:
                media = {}
                messagebox.showerror("MOZA Uni", f"Could not read the media settings:\n{exc}", parent=self.root)
            self._media_data = media
            if "media" in self._pages:
                self._load_media(media)
            try:
                ctrl = hostconfig.load_json(hostconfig.ctrl_path())
            except (OSError, ValueError) as exc:
                ctrl = {"controls": [], "macros": {}, "channels": {}}
                messagebox.showerror("MOZA Uni", f"Could not read the LMU settings:\n{exc}", parent=self.root)
            self._ctrl_data = ctrl
            if hasattr(self, "ctrl_form"):
                self.ctrl_form.load(ctrl)
                self._show_ctrl(ctrl)
            if getattr(self, "devices", None) is not None:
                self.devices.load()
        finally:
            self._loading = False
        self._refresh_bright_hint()

    # ------------------------------------------------------------------ shell
    def _sidebar(self, shell) -> None:
        side = ctk.CTkFrame(shell, width=248, fg_color=SIDE, corner_radius=0)
        side.pack(side="left", fill="y")
        side.pack_propagate(False)

        brand = ctk.CTkFrame(side, fg_color="transparent")
        brand.pack(fill="x", padx=18, pady=(22, 8))
        mark = ctk.CTkFrame(brand, width=42, height=42, corner_radius=10, fg_color=ORANGE)
        mark.pack(side="left")
        mark.pack_propagate(False)
        ctk.CTkLabel(mark, text="M", text_color="#1A1A1A", font=self.font_logo).place(relx=0.5, rely=0.5, anchor="center")
        words = ctk.CTkFrame(brand, fg_color="transparent")
        words.pack(side="left", padx=(12, 0))
        ctk.CTkLabel(words, text="MOZA", font=self.font_logo, text_color=TEXT, anchor="w").pack(anchor="w")
        ctk.CTkLabel(words, text="Uni", font=self.font_small, text_color=ORANGE, anchor="w").pack(anchor="w")

        ctk.CTkFrame(side, height=1, fg_color=LINE).pack(fill="x", padx=18, pady=(12, 14))
        self._nav_host = ctk.CTkScrollableFrame(
            side, fg_color=SIDE, corner_radius=0, border_width=0,
            scrollbar_fg_color="#1C1C1C", scrollbar_button_color="#8A8A8A",
            scrollbar_button_hover_color=ORANGE,
        )
        foot = ctk.CTkFrame(side, fg_color="transparent")
        foot.pack(side="bottom", fill="x", padx=14, pady=16)
        self._nav_host.pack(fill="both", expand=True)
        self._side_lines: dict[str, tuple[ctk.CTkFrame, ctk.CTkLabel]] = {}
        for key, title in (
            ("hardware", "Wheelbase"), ("lights", "Wheel lights"), ("media", "Media"),
            ("ctrl", "LMU buttons"), ("tinypedal", "Overlays"),
            ("crewchief", "Spotter"),
        ):
            line = ctk.CTkFrame(foot, fg_color="transparent")
            line.pack(fill="x", pady=2)
            dot = ctk.CTkFrame(line, width=8, height=8, corner_radius=4, fg_color=MUTED)
            dot.pack(side="left", padx=(2, 8))
            dot.pack_propagate(False)
            ctk.CTkLabel(line, text=title, font=self.font_small, text_color=TEXT, anchor="w").pack(side="left")
            state = ctk.CTkLabel(line, text="Off", font=self.font_small, text_color=MUTED, anchor="e")
            state.pack(side="right")
            self._side_lines[key] = (dot, state)
        ctk.CTkFrame(foot, height=1, fg_color=LINE).pack(fill="x", pady=(10, 8))
        self._text_button(foot, "Open the log", self._open_log).pack(anchor="w", pady=1)
        self._text_button(foot, "Open the settings folder", self._open_config).pack(anchor="w", pady=1)
        self._text_button(foot, "Quit Uni", self.request_quit, color=ORANGE).pack(anchor="w", pady=(8, 0))

    def _nav_button(self, name: str, text: str) -> None:
        row = ctk.CTkFrame(self._nav_host, fg_color="transparent")
        row.pack(fill="x", padx=14, pady=3)
        accent = ctk.CTkFrame(row, width=3, height=18, corner_radius=2, fg_color=SIDE)
        accent.pack(side="left", padx=(2, 8))
        accent.pack_propagate(False)
        button = ctk.CTkButton(
            row, text=text, anchor="w", width=168, height=40, corner_radius=10,
            font=self.font_nav, fg_color="transparent", hover_color="#222222",
            text_color="#D0D0D0", command=lambda n=name: self._show_page(n),
        )
        button.pack(side="left")
        self._nav[name] = button
        self._nav_accent[name] = accent

    def _show_page(self, name: str) -> None:
        self._ensure_page(name)
        for key, page in self._pages.items():
            if key == name:
                page.pack(fill="both", expand=True)
            else:
                page.pack_forget()
        for key, button in self._nav.items():
            on = key == name
            button.configure(fg_color=ORANGE_SOFT if on else "transparent",
                             text_color=ORANGE if on else "#D0D0D0")
            self._nav_accent[key].configure(fg_color=ORANGE if on else SIDE)
        if name != "lmu":
            self._stop_listen()

    def _ensure_page(self, name: str) -> None:
        if name in self._pages:
            return
        if name == "hardware":
            self._build_hardware()
        elif name == "lights":
            self._build_lights()
            if self._lights_data is not None:
                self.lights_form.load(self._lights_data)
        elif name == "media":
            self._build_media()
            if self._media_data is not None:
                self._load_media(self._media_data)
        elif name == "tinypedal":
            self._build_tinypedal()
        elif name == "crewchief":
            self._build_crewchief()
        elif name == "lmu":
            self._build_ctrl()
            if self._ctrl_data is not None:
                self.ctrl_form.load(self._ctrl_data)
                self._show_ctrl(self._ctrl_data)
        elif name in ("base", "wheel", "pedals"):
            self.devices.ensure(name)

    def _page(self, name: str) -> ctk.CTkFrame:
        page = ctk.CTkFrame(self._stage, fg_color=BG, corner_radius=0)
        self._pages[name] = page
        return page

    def _header(self, page, title: str, subtitle: str) -> None:
        head = ctk.CTkFrame(page, fg_color=BG)
        head.pack(fill="x", padx=32, pady=(24, 6))
        ctk.CTkLabel(head, text=title, font=self.font_title, text_color=TEXT, anchor="w").pack(anchor="w")
        ctk.CTkLabel(head, text=subtitle, font=self.font_body, text_color=MUTED, anchor="w",
                     justify="left", wraplength=760).pack(anchor="w", pady=(4, 0))

    def _scroll(self, page) -> ctk.CTkScrollableFrame:
        body = ctk.CTkScrollableFrame(
            page, fg_color=BG, corner_radius=0, border_width=0,
            scrollbar_fg_color="#2A2A2A", scrollbar_button_color="#8A8A8A",
            scrollbar_button_hover_color=ORANGE,
        )
        body.pack(fill="both", expand=True, padx=24, pady=(8, 0))
        return body

    def _footer(self, page, note: str) -> ctk.CTkFrame:
        ctk.CTkFrame(page, height=1, fg_color=LINE).pack(fill="x", padx=32, pady=(8, 0))
        bar = ctk.CTkFrame(page, fg_color=BG)
        bar.pack(fill="x", padx=32, pady=(10, 16))
        if note:
            ctk.CTkLabel(bar, text=note, font=self.font_small, text_color=MUTED, anchor="w").pack(anchor="w", pady=(0, 8))
        actions = ctk.CTkFrame(bar, fg_color=BG)
        actions.pack(fill="x")
        return actions

    def _card(self, parent) -> ctk.CTkFrame:
        outer = ctk.CTkFrame(parent, fg_color=CARD, corner_radius=16, border_width=1, border_color=LINE)
        outer.pack(fill="x", pady=(0, 12))
        inner = ctk.CTkFrame(outer, fg_color=CARD)
        inner.pack(fill="both", expand=True, padx=18, pady=16)
        return inner

    def _card_grid(self, parent) -> tuple[ctk.CTkFrame, ctk.CTkFrame]:
        outer = ctk.CTkFrame(parent, fg_color=CARD, corner_radius=16, border_width=1, border_color=LINE)
        inner = ctk.CTkFrame(outer, fg_color=CARD)
        inner.pack(fill="both", expand=True, padx=18, pady=16)
        return outer, inner

    def _primary(self, parent, text: str, command, width: int = 150) -> ctk.CTkButton:
        return ctk.CTkButton(
            parent, text=text, command=command, width=width, height=40, corner_radius=10,
            font=self.font_button, fg_color=ORANGE, hover_color=ORANGE_HOVER, text_color="#FFFFFF",
        )

    def _ghost(self, parent, text: str, command, width: int = 130) -> ctk.CTkButton:
        return ctk.CTkButton(
            parent, text=text, command=command, width=width, height=36, corner_radius=10,
            font=self.font_body, fg_color=RAISED, hover_color="#333333", text_color=TEXT,
        )

    def _outline(self, parent, text: str, command, width: int = 220) -> ctk.CTkButton:
        return ctk.CTkButton(
            parent, text=text, command=command, width=width, height=40, corner_radius=10,
            font=self.font_button, fg_color="transparent", hover_color=ORANGE_SOFT,
            border_width=1, border_color=ORANGE, text_color=ORANGE,
        )

    def _text_button(self, parent, text: str, command, color: str = MUTED) -> ctk.CTkButton:
        return ctk.CTkButton(
            parent, text=text, command=command, anchor="w", width=210, height=32, corner_radius=8,
            font=self.font_small, fg_color="transparent", hover_color="#222222", text_color=color,
        )

    def _switch(self, parent, variable, command=None) -> ctk.CTkSwitch:
        return ctk.CTkSwitch(
            parent, text="", variable=variable, command=command, width=46, height=26,
            switch_width=46, switch_height=24, progress_color=ORANGE,
            button_color="#FFFFFF", button_hover_color="#F2F2F2", fg_color="#3A3A3A",
        )

    def _entry(self, parent, variable, width: int = 88) -> ctk.CTkEntry:
        return ctk.CTkEntry(
            parent, textvariable=variable, width=width, height=36, corner_radius=8,
            fg_color=FIELD, border_color=LINE, text_color=TEXT, font=self.font_body,
        )

    def _stretch(self, widget, host, inset: int = 4) -> None:
        def on_resize(event, widget=widget) -> None:
            width = max(160, int(event.width) - inset)
            current = int(widget.cget("width"))
            if abs(current - width) > 6:
                widget.configure(width=width)
        host.bind("<Configure>", on_resize, add="+")

    def _glyph(self, parent, name: str) -> None:
        row = ctk.CTkFrame(parent, fg_color=CARD)
        row.pack(side="right")
        if name == "lights":
            colors = ("#3A3A3A", "#3A3A3A", "#6A3A22", ORANGE, ORANGE, "#FF8A4A", "#FFC2A0", "#FFE4D4")
            for color in colors:
                pip = ctk.CTkFrame(row, width=7, height=16, corner_radius=2, fg_color=color)
                pip.pack(side="left", padx=1)
                pip.pack_propagate(False)
            return
        if name == "tinypedal":
            for color in (ORANGE, "#3A3A3A", "#3A3A3A", ORANGE):
                pip = ctk.CTkFrame(row, width=10, height=14, corner_radius=2, fg_color=color)
                pip.pack(side="left", padx=1)
                pip.pack_propagate(False)
            return
        if name == "media":
            for height, color in ((6, "#5A5A5A"), (11, "#C4C4C4"), (16, ORANGE)):
                pip = ctk.CTkFrame(row, width=6, height=height, corner_radius=2, fg_color=color)
                pip.pack(side="left", padx=1, anchor="s")
                pip.pack_propagate(False)
            return
        for color in (ORANGE, "#3A3A3A", ORANGE, "#3A3A3A"):
            pip = ctk.CTkFrame(row, width=12, height=12, corner_radius=3, fg_color=color)
            pip.pack(side="left", padx=2)
            pip.pack_propagate(False)

    def _status_row(self, parent, name: str) -> None:
        row = ctk.CTkFrame(parent, fg_color=CARD)
        row.pack(anchor="w", pady=(6, 0))
        dot = ctk.CTkFrame(row, width=8, height=8, corner_radius=4, fg_color=MUTED)
        dot.pack(side="left", padx=(0, 8))
        dot.pack_propagate(False)
        label = ctk.CTkLabel(row, text="Off", font=self.font_small, text_color=MUTED, anchor="w",
                             justify="left", wraplength=250)
        label.pack(side="left")
        self._status_bits[name] = (dot, label)

    def _paint_status(self, name: str, text: str) -> None:
        if text == "Running":
            color = GREEN
        elif text in ("Off", "Not running", "Stopping…"):
            color = MUTED
        else:
            color = RED
        dot, label = self._status_bits[name]
        shown = getattr(self, "_status_shown", {})
        if shown.get(name) == (text, color):
            return
        shown[name] = (text, color)
        self._status_shown = shown
        dot.configure(fg_color=color)
        label.configure(text=text, text_color=color)

    # -------------------------------------------------------------------- home
    def _build_home(self) -> None:
        self._nav_button("home", "Home")
        page = self._page("home")
        self._header(page, "Home",
                     "Turn any job off and the others keep running. "
                     "Closing this window leaves Uni in the tray.")
        body = self._scroll(page)
        grid = ctk.CTkFrame(body, fg_color="transparent")
        grid.pack(fill="x")
        grid.columnconfigure(0, weight=1)
        grid.columnconfigure(1, weight=1)

        cards = (
            ("hardware", "Wheelbase",
             "Holds the serial port to the base. Lights, temperatures, and anything "
             "else that talks to the wheel use this. MOZA Pit House has to be closed.",
             0, 0, 2, (0, 0)),
            ("lights", "Wheel lights",
             "RPM and button lights from the sim. These use the wheelbase connection, "
             "so temperatures keep updating when the lights are off.",
             1, 0, 1, (0, 8)),
            ("ctrl", "LMU buttons",
             "Wheel buttons that change the car in Le Mans Ultimate, through vJoy. "
             "Force feedback stays with the game. Nothing else can be feeding that vJoy device.",
             1, 1, 1, (8, 0)),
            ("media", "Media",
             "Volume, the next track, and play/pause from the left stick. "
             "This does not use the wheel's light port, so it keeps working when the lights are off.",
             2, 0, 2, (0, 0)),
            ("tinypedal", "Overlays",
             "Lap timing, fuel, and the other overlays, drawn by Uni on top of the sim. "
             "Choose them on the Overlays page.",
             3, 0, 2, (0, 0)),
            ("crewchief", "Spotter",
             "CrewChief's calls, spoken with the voices already on this PC. "
             "Uni does the talking. CrewChief itself does not run.",
             4, 0, 2, (0, 0)),
        )
        for name, title, blurb, row_n, column, span, padx in cards:
            outer, inner = self._card_grid(grid)
            outer.grid(row=row_n, column=column, columnspan=span, sticky="nsew", padx=padx, pady=(0, 12))
            heading = ctk.CTkFrame(inner, fg_color=CARD)
            heading.pack(fill="x")
            ctk.CTkLabel(heading, text=title, font=self.font_head, text_color=TEXT, anchor="w").pack(side="left")
            self._glyph(heading, name)
            self._status_row(inner, name)
            ctk.CTkLabel(inner, text=blurb, font=self.font_small, text_color=MUTED, anchor="w",
                         justify="left", wraplength=720 if span == 2 else 340).pack(anchor="w", pady=(10, 14))
            bottom = ctk.CTkFrame(inner, fg_color=CARD)
            bottom.pack(fill="x")
            ctk.CTkLabel(bottom, text="Enabled", font=self.font_body, text_color=TEXT).pack(side="left")
            var = tk.BooleanVar()
            self._enable_vars[name] = var
            self._switch(bottom, var, command=lambda n=name: self._on_enable(n)).pack(side="left", padx=(12, 0))
            self._ghost(bottom, "Restart", lambda n=name: self._restart(n), width=100).pack(side="right")

        show = self._card(body)
        self._show_var = tk.BooleanVar(value=True)
        row = ctk.CTkFrame(show, fg_color=CARD)
        row.pack(fill="x")
        text = ctk.CTkFrame(row, fg_color=CARD)
        text.pack(side="left", fill="x", expand=True)
        ctk.CTkLabel(text, text="Open this window when Uni starts", font=self.font_body,
                     text_color=TEXT, anchor="w").pack(anchor="w")
        ctk.CTkLabel(text, text="Otherwise Uni starts in the tray.", font=self.font_small,
                     text_color=MUTED, anchor="w").pack(anchor="w")
        self._switch(row, self._show_var, command=self._on_show).pack(side="right", padx=(12, 0))

    def _load_checks(self) -> None:
        host = hostconfig.load_host()
        for name, var in self._enable_vars.items():
            var.set(bool(host["modules"][name]["enabled"]))
        self._show_var.set(bool(host.get("show_on_start", True)))

    def _on_enable(self, name: str) -> None:
        if self._loading:
            return
        self.supervisor.by_name(name).set_enabled(bool(self._enable_vars[name].get()))

    def _on_show(self) -> None:
        if self._loading:
            return
        hostconfig.set_show_on_start(bool(self._show_var.get()))

    def _build_hardware(self) -> None:
        page = self._page("hardware")
        self._header(
            page, "Wheelbase",
            "The serial connection to the base. Other jobs hook into this instead of "
            "opening the port themselves.",
        )
        body = self._scroll(page)
        card = self._card(body)
        self._switch_row(
            card, "Wheelbase",
            "On while you want temperatures, lights, or anything else that talks to the base. "
            "Pit House has to be closed.",
            self._enable_vars["hardware"],
            command=lambda: self._on_enable("hardware"),
        )

    def _build_tinypedal(self) -> None:
        from mozauni.tinypedal_bridge import APIS, module_label, module_names, read_view, widget_label, widget_names

        page = self._page("tinypedal")
        self._header(
            page, "Overlays",
            "What is drawn on the sim. Positions you already dragged stay where you left them.",
        )
        body = self._scroll(page)
        bar = self._footer(page, "Saving reloads the overlays when they are switched on.")
        self._ghost(bar, "Revert", self._load_tinypedal, width=110).pack(side="right", padx=(8, 0))
        self._primary(bar, "Save overlays", self._apply_tinypedal, width=160).pack(side="right")

        view = read_view()
        self._tp_view = view
        drive = self._card(body)
        ctk.CTkLabel(drive, text="On track", font=self.font_head, text_color=TEXT, anchor="w").pack(anchor="w")
        ctk.CTkLabel(
            drive, text="The game these overlays follow, and how they sit on the screen.",
            font=self.font_small, text_color=MUTED, anchor="w",
        ).pack(anchor="w", pady=(2, 12))
        game = ctk.CTkFrame(drive, fg_color=CARD)
        game.pack(fill="x", pady=(0, 8))
        ctk.CTkLabel(game, text="Game", font=self.font_body, text_color=TEXT).pack(side="left")
        self._tp_api = tk.StringVar(value=view.get("api") or APIS[0])
        ctk.CTkComboBox(
            game, values=list(APIS), variable=self._tp_api, state="readonly",
            width=280, height=36, corner_radius=8, fg_color=FIELD, border_color=LINE,
            button_color="#3A3A3A", button_hover_color=ORANGE, dropdown_fg_color=CARD,
            dropdown_hover_color=RAISED, dropdown_text_color=TEXT, text_color=TEXT, font=self.font_body,
        ).pack(side="right")
        self._tp_lock = tk.BooleanVar(value=bool(view.get("lock")))
        self._tp_hide = tk.BooleanVar(value=bool(view.get("auto_hide")))
        self._tp_grid = tk.BooleanVar(value=bool(view.get("grid")))
        self._tp_vr = tk.BooleanVar(value=bool(view.get("vr")))
        self._tp_combined = tk.BooleanVar(value=bool(view.get("combined")))
        for title, detail, variable in (
            ("Lock positions", "Overlays stay where you put them.", self._tp_lock),
            ("Hide off track", "Hide them in menus and the garage.", self._tp_hide),
            ("Snap to a grid", "Dragging lines them up.", self._tp_grid),
            ("VR", "Keep them visible in a headset.", self._tp_vr),
            ("One window", "Stack the overlays into a single window.", self._tp_combined),
        ):
            self._switch_row(drive, title, detail, variable)

        columns = ctk.CTkFrame(body, fg_color="transparent")
        columns.pack(fill="both", expand=True)
        columns.columnconfigure(0, weight=3)
        columns.columnconfigure(1, weight=2)
        overlays_outer, overlays = self._card_grid(columns)
        overlays_outer.grid(row=0, column=0, sticky="nsew", padx=(0, 8), pady=(0, 12))
        modules_outer, modules = self._card_grid(columns)
        modules_outer.grid(row=0, column=1, sticky="nsew", padx=(8, 0), pady=(0, 12))

        ctk.CTkLabel(overlays, text="Overlays", font=self.font_head, text_color=TEXT, anchor="w").pack(anchor="w")
        self._tp_filter = tk.StringVar()
        search = ctk.CTkEntry(
            overlays, textvariable=self._tp_filter, height=36, corner_radius=8,
            fg_color=FIELD, border_color=LINE, text_color=TEXT, font=self.font_body,
            placeholder_text="Find an overlay",
        )
        search.pack(fill="x", pady=(10, 8))
        search.bind("<KeyRelease>", lambda _event: self._filter_overlays())
        grid = ctk.CTkFrame(overlays, fg_color=CARD)
        grid.pack(fill="x")
        grid.columnconfigure(0, weight=1)
        grid.columnconfigure(1, weight=1)
        self._tp_grid_host = grid
        self._tp_widgets: dict[str, tk.BooleanVar] = {}
        self._tp_cells: list[tuple[str, ctk.CTkFrame]] = []
        enabled = view.get("widgets") or {}
        for name in widget_names():
            cell = ctk.CTkFrame(grid, fg_color=CARD)
            var = tk.BooleanVar(value=bool(enabled.get(name)))
            self._tp_widgets[name] = var
            ctk.CTkLabel(cell, text=widget_label(name), font=self.font_body, text_color=TEXT, anchor="w").pack(side="left")
            self._switch(cell, var).pack(side="right")
            self._tp_cells.append((name, cell))
        self._filter_overlays()

        ctk.CTkLabel(modules, text="Background", font=self.font_head, text_color=TEXT, anchor="w").pack(anchor="w")
        ctk.CTkLabel(
            modules, text="Timing, fuel, and the other work behind the overlays.",
            font=self.font_small, text_color=MUTED, anchor="w", justify="left", wraplength=280,
        ).pack(anchor="w", pady=(2, 10))
        self._tp_modules: dict[str, tk.BooleanVar] = {}
        module_on = view.get("modules") or {}
        for name in module_names():
            var = tk.BooleanVar(value=bool(module_on.get(name)))
            self._tp_modules[name] = var
            self._switch_row(modules, module_label(name), "", var)

    def _filter_overlays(self) -> None:
        needle = self._tp_filter.get().strip().lower()
        shown = []
        for name, cell in self._tp_cells:
            label = name.replace("_", " ")
            if not needle or needle in label or needle in name:
                shown.append(cell)
            else:
                cell.grid_remove()
        for index, cell in enumerate(shown):
            cell.grid(
                row=index // 2, column=index % 2, sticky="ew",
                padx=(0, 12) if index % 2 == 0 else (12, 0), pady=3,
            )

    def _load_tinypedal(self) -> None:
        from mozauni.tinypedal_bridge import read_view
        view = read_view()
        self._tp_view = view
        self._loading = True
        try:
            self._tp_api.set(view.get("api") or self._tp_api.get())
            self._tp_lock.set(bool(view.get("lock")))
            self._tp_hide.set(bool(view.get("auto_hide")))
            self._tp_grid.set(bool(view.get("grid")))
            self._tp_vr.set(bool(view.get("vr")))
            self._tp_combined.set(bool(view.get("combined")))
            widgets = view.get("widgets") or {}
            for name, var in self._tp_widgets.items():
                var.set(bool(widgets.get(name)))
            modules = view.get("modules") or {}
            for name, var in self._tp_modules.items():
                var.set(bool(modules.get(name)))
        finally:
            self._loading = False

    def _apply_tinypedal(self) -> None:
        from mozauni.paths import tinypedal_data_root
        from mozauni.tinypedal_bridge import save_view
        from mozauni.tinypedal_host import request_reload

        view = dict(self._tp_view)
        view.pop("show_window", None)
        view["api"] = self._tp_api.get()
        view["lock"] = bool(self._tp_lock.get())
        view["auto_hide"] = bool(self._tp_hide.get())
        view["grid"] = bool(self._tp_grid.get())
        view["vr"] = bool(self._tp_vr.get())
        view["combined"] = bool(self._tp_combined.get())
        view["widgets"] = {name: bool(var.get()) for name, var in self._tp_widgets.items()}
        view["modules"] = {name: bool(var.get()) for name, var in self._tp_modules.items()}
        try:
            save_view(tinypedal_data_root(), view)
        except OSError as exc:
            messagebox.showerror("MOZA Uni", f"Could not save the overlays:\n{exc}", parent=self.root)
            return
        self._tp_view = view
        if self.supervisor.tinypedal.is_alive():
            request_reload()

    def _build_crewchief(self) -> None:
        page = self._page("crewchief")
        self._header(
            page, "Spotter",
            "CrewChief's calls, spoken with the voices already on this PC. "
            "Turn it on here. Voice commands use the microphone CrewChief was set to. "
            "CrewChief itself stays closed.",
        )
        body = self._scroll(page)
        bar = self._footer(page, "The spotter picks this up while it is running. No restart.")
        self._primary(bar, "Save spotter", self._apply_crewchief, width=150).pack(side="right")

        running = self._card(body)
        self._switch_row(
            running, "Spotter",
            "On while you drive. It cannot hear you until this is on.",
            self._enable_vars["crewchief"],
            command=lambda: self._on_enable("crewchief"),
        )

        voice_mod = _crewchief_file("voice")
        module = _crewchief_file("module")
        root = voice_mod.sounds_root()
        card = self._card(body)
        ctk.CTkLabel(card, text="Spotter voice", font=self.font_head, text_color=TEXT, anchor="w").pack(anchor="w")
        if root is None:
            detail = "No CrewChief voices were found in %LOCALAPPDATA%\\CrewChiefV4\\Sounds\\voice."
        else:
            detail = str(root)
        ctk.CTkLabel(card, text=detail, font=self.font_small, text_color=MUTED, anchor="w",
                     justify="left", wraplength=720).pack(anchor="w", pady=(2, 10))
        options = module.load_options()
        names = voice_mod.voices(root)
        current = options["voice"] if options["voice"] in names else names[0]
        self._cc_voice = tk.StringVar(value=current)
        ctk.CTkComboBox(
            card, values=names, variable=self._cc_voice, state="readonly",
            width=280, height=36, corner_radius=8, fg_color=FIELD, border_color=LINE,
            button_color="#3A3A3A", button_hover_color=ORANGE, dropdown_fg_color=CARD,
            dropdown_hover_color=RAISED, dropdown_text_color=TEXT, text_color=TEXT, font=self.font_body,
        ).pack(anchor="w")

        setup = self._card(body)
        ctk.CTkLabel(setup, text="Alongside", font=self.font_head, text_color=TEXT, anchor="w").pack(anchor="w")
        ctk.CTkLabel(
            setup, text="The same numbers CrewChief uses for Le Mans Ultimate.",
            font=self.font_small, text_color=MUTED, anchor="w",
        ).pack(anchor="w", pady=(2, 10))
        self._cc_numbers: dict[str, tk.DoubleVar] = {}
        for key, title, low, high, steps in (
            ("car_length", "Car length, metres", 3, 6, 30),
            ("gap_for_clear", "Gap before a clear, metres", 0, 2, 20),
            ("min_speed", "Stay quiet below, metres per second", 0, 40, 40),
            ("max_closing", "Ignore a faster pass, metres per second", 1, 30, 29),
            ("clear_ms", "Pause before clear, milliseconds", 0, 1000, 20),
            ("hold_repeat", "Repeat still there, seconds", 1, 10, 9),
        ):
            var = tk.DoubleVar(value=float(options.get(key, low)))
            self._cc_numbers[key] = var
            self._slider_row(setup, title, var, low, high, steps)

        self._cc_features: dict[str, tk.BooleanVar] = {}
        for heading, rows in _CREWCHIEF_GROUPS:
            calls = self._card(body)
            ctk.CTkLabel(calls, text=heading, font=self.font_head, text_color=TEXT, anchor="w").pack(anchor="w", pady=(0, 8))
            for key, title, detail in rows:
                var = tk.BooleanVar(value=bool(options.get(key, True)))
                self._cc_features[key] = var
                self._switch_row(calls, title, detail, var)

    def _apply_crewchief(self) -> None:
        module = _crewchief_file("module")
        features = {key: bool(var.get()) for key, var in self._cc_features.items()}
        features.update({key: float(var.get()) for key, var in self._cc_numbers.items()})
        try:
            module.save_options(self._cc_voice.get(), features)
        except OSError as exc:
            messagebox.showerror("MOZA Uni", f"Could not save the spotter:\n{exc}", parent=self.root)

    def _slider_row(self, parent, title: str, variable, low: float, high: float, steps: int) -> None:
        row = ctk.CTkFrame(parent, fg_color=CARD)
        row.pack(fill="x", pady=(0, 8))
        ctk.CTkLabel(row, text=title, font=self.font_body, text_color=TEXT, anchor="w").pack(anchor="w")
        slider = ctk.CTkSlider(
            row, from_=low, to=high, number_of_steps=steps, variable=variable, height=16,
            progress_color=ORANGE, fg_color="#3A3A3A", button_color="#FFFFFF", button_hover_color="#FFFFFF",
        )
        slider.pack(fill="x", pady=(6, 0))
        quiet_slider(slider)

    def _switch_row(self, parent, title: str, detail: str, variable, command=None) -> None:
        row = ctk.CTkFrame(parent, fg_color=CARD)
        row.pack(fill="x", pady=(0, 10))
        text = ctk.CTkFrame(row, fg_color=CARD)
        text.pack(side="left", fill="x", expand=True)
        ctk.CTkLabel(text, text=title, font=self.font_body, text_color=TEXT, anchor="w").pack(anchor="w")
        if detail:
            ctk.CTkLabel(text, text=detail, font=self.font_small, text_color=MUTED, anchor="w").pack(anchor="w")
        self._switch(row, variable, command=command).pack(side="right", padx=(12, 0))

    def _restart(self, name: str) -> None:
        module = self.supervisor.by_name(name)
        if module.enabled():
            module.restart()

    # ------------------------------------------------------------------ lights
    def _build_lights(self) -> None:
        page = self._page("lights")
        self._header(page, "Wheel lights",
                     "Brightness, the bump when you change gear, and the buttons that adjust them while you drive.")
        body = self._scroll(page)
        bar = self._footer(page, "Saving restarts the lights. Media and LMU buttons keep running.")
        self._ghost(bar, "Revert", self.reload_from_disk, width=110).pack(side="right", padx=(8, 0))
        self._primary(bar, "Save lights", self._apply_lights, width=150).pack(side="right")

        bright = self._card(body)
        top = ctk.CTkFrame(bright, fg_color=CARD)
        top.pack(fill="x")
        words = ctk.CTkFrame(top, fg_color=CARD)
        words.pack(side="left", fill="x", expand=True)
        ctk.CTkLabel(words, text="Brightness", font=self.font_head, text_color=TEXT, anchor="w").pack(anchor="w")
        ctk.CTkLabel(words, text="How bright the shift lights and buttons are. 15 is full.",
                     font=self.font_small, text_color=MUTED, anchor="w").pack(anchor="w", pady=(2, 0))
        self._bright = tk.IntVar(value=15)
        self._bright_readout = ctk.CTkLabel(top, text="15", font=self.font_value, text_color=ORANGE, width=64)
        self._bright_readout.pack(side="right", padx=(12, 0))
        track = ctk.CTkFrame(bright, fg_color=CARD, height=28)
        track.pack(fill="x", pady=(14, 0))
        self._bright_scale = ctk.CTkSlider(
            track, from_=1, to=15, number_of_steps=14, command=self._on_bright, height=18,
            progress_color=ORANGE, fg_color="#3A3A3A", button_color="#FFFFFF", button_hover_color="#FFFFFF",
        )
        self._bright_scale.pack(fill="x")
        self._bright_scale.set(15)
        self._stretch(self._bright_scale, track)
        quiet_slider(self._bright_scale)

        split = ctk.CTkFrame(body, fg_color="transparent")
        split.pack(fill="x")
        split.columnconfigure(0, weight=1)
        split.columnconfigure(1, weight=1)

        kick_outer, kick = self._card_grid(split)
        kick_outer.grid(row=0, column=0, sticky="nsew", padx=(0, 8), pady=(0, 12))
        ctk.CTkLabel(kick, text="Gear-change rumble", font=self.font_head, text_color=TEXT, anchor="w").pack(anchor="w")
        ctk.CTkLabel(kick, text="A kick in the wheel when you shift. 2 is a light tap. 5 is harsh.",
                     font=self.font_small, text_color=MUTED, anchor="w", justify="left", wraplength=320).pack(anchor="w", pady=(2, 8))
        row = ctk.CTkFrame(kick, fg_color=CARD)
        row.pack(fill="x")
        ctk.CTkLabel(row, text="On", font=self.font_body, text_color=TEXT).pack(side="left")
        self._kick_on = tk.BooleanVar(value=True)
        self._switch(row, self._kick_on).pack(side="left", padx=(12, 0))
        self._kick = tk.IntVar(value=2)
        self._kick_readout = ctk.CTkLabel(row, text="2", font=self.font_head, text_color=ORANGE, width=28)
        self._kick_readout.pack(side="right")
        track = ctk.CTkFrame(kick, fg_color=CARD, height=28)
        track.pack(fill="x", pady=(12, 4))
        self._kick_scale = ctk.CTkSlider(
            track, from_=0, to=5, number_of_steps=5, command=self._on_kick, height=18,
            progress_color=ORANGE, fg_color="#3A3A3A", button_color="#FFFFFF", button_hover_color="#FFFFFF",
        )
        self._kick_scale.set(2)
        self._kick_scale.pack(fill="x")
        self._stretch(self._kick_scale, track)
        quiet_slider(self._kick_scale)
        neutral = ctk.CTkFrame(kick, fg_color=CARD)
        neutral.pack(fill="x", pady=(8, 0))
        ctk.CTkLabel(neutral, text="Also in neutral", font=self.font_body, text_color=TEXT).pack(side="left")
        self._kick_neutral = tk.BooleanVar(value=False)
        self._switch(neutral, self._kick_neutral).pack(side="right")

        games_outer, games = self._card_grid(split)
        games_outer.grid(row=0, column=1, sticky="nsew", padx=(8, 0), pady=(0, 12))
        ctk.CTkLabel(games, text="Games", font=self.font_head, text_color=TEXT, anchor="w").pack(anchor="w")
        ctk.CTkLabel(games, text="Uni follows whichever of these has a session loaded.",
                     font=self.font_small, text_color=MUTED, anchor="w", justify="left", wraplength=320).pack(anchor="w", pady=(2, 8))
        self._sim_lmu = tk.BooleanVar(value=True)
        self._sim_acc = tk.BooleanVar(value=True)
        self._toggle_line(games, "Le Mans Ultimate", self._sim_lmu)
        self._toggle_line(games, "Assetto Corsa Competizione", self._sim_acc)

        buttons = self._card(body)
        ctk.CTkLabel(buttons, text="Change brightness from the wheel", font=self.font_head,
                     text_color=TEXT, anchor="w").pack(anchor="w")
        self._bright_hint_label = ctk.CTkLabel(
            buttons, text="", font=self.font_small, text_color=MUTED, anchor="w",
            justify="left", wraplength=720,
        )
        self._bright_hint_label.pack(anchor="w", pady=(2, 8))
        self._bright_mod = self._button_row(buttons, "Hold this", "Brightness hold button")
        self._bright_up = self._button_row(buttons, "Then brighter", "Brighter button")
        self._bright_down = self._button_row(buttons, "Then dimmer", "Dimmer button")
        for var in (self._bright_mod, self._bright_up, self._bright_down):
            var.trace_add("write", lambda *_a: self._refresh_bright_hint())

        self._lights_more = tk.BooleanVar(value=False)
        more = ctk.CTkButton(
            body, text="More settings", anchor="w", height=48, corner_radius=12, border_spacing=16,
            font=self.font_body, fg_color=CARD, hover_color=RAISED, text_color=TEXT,
            command=lambda: self._more_clicked(self._lights_advanced_frame, self._lights_more, self._lights_more_button),
        )
        more.pack(fill="x", pady=(4, 12))
        self._lights_more_button = more
        self._stretch(more, body, inset=8)
        self._lights_advanced_frame = ctk.CTkFrame(body, fg_color="transparent")
        ctk.CTkLabel(self._lights_advanced_frame, font=self.font_small, text_color=MUTED, anchor="w",
                     justify="left", wraplength=720, text=(
                         "Leave these alone unless something is wrong. "
                         "“Read buttons in a way that never touches force feedback” needs Uni to be quit and started again."
                     )).pack(anchor="w", pady=(0, 8))
        self._lights_advanced = FieldForm(
            self._lights_advanced_frame, LIGHTS_ADVANCED, {}, (self.font_head, self.font_body))

    def _toggle_line(self, parent, text: str, variable) -> None:
        row = ctk.CTkFrame(parent, fg_color=CARD)
        row.pack(fill="x", pady=4)
        ctk.CTkLabel(row, text=text, font=self.font_body, text_color=TEXT, anchor="w").pack(side="left")
        self._switch(row, variable).pack(side="right")

    def _button_row(self, parent, label: str, capture_label: str, blank_note: str = "",
                    hint=None) -> tk.StringVar:
        row = ctk.CTkFrame(parent, fg_color=CARD)
        row.pack(fill="x", pady=4)
        ctk.CTkLabel(row, text=label, width=150, anchor="w", font=self.font_body, text_color=TEXT).pack(side="left")
        var = tk.StringVar()
        self._entry(row, var, 88).pack(side="left")
        which = hint or self._lights_hint
        self._ghost(
            row, "Set from wheel",
            lambda v=var, name=capture_label, look=which: self._capture(v, look(), label=name),
            width=140,
        ).pack(side="left", padx=(8, 0))
        if blank_note:
            ctk.CTkLabel(row, text=blank_note, font=self.font_small, text_color=MUTED).pack(side="left", padx=10)
        return var

    def _on_bright(self, value) -> None:
        level = int(round(float(value)))
        if not self._loading:
            self._bright.set(level)
        self._bright_readout.configure(text=str(level))

    def _on_kick(self, value) -> None:
        level = int(round(float(value)))
        if not self._loading:
            self._kick.set(level)
        self._kick_readout.configure(text=str(level))

    def _refresh_bright_hint(self) -> None:
        if not hasattr(self, "_bright_hint_label"):
            return
        hold = self._bright_mod.get().strip() or "?"
        up = self._bright_up.get().strip() or "?"
        down = self._bright_down.get().strip() or "?"
        self._bright_hint_label.configure(
            text=f"While driving, hold {hold}, then press {up} to brighten or {down} to dim.")

    def _lights_hint(self) -> str:
        try:
            return str(self._lights_advanced.values().get("input.device_name") or "wheel")
        except Exception:
            return "wheel"

    def _load_lights(self, data: dict) -> None:
        self._lights_advanced.load(data)
        bright = data.get("brightness") or {}
        level = int(bright.get("level", 15))
        self._bright.set(level)
        self._bright_scale.set(level)
        self._bright_readout.configure(text=str(level))
        kick = data.get("shift_kick") or {}
        self._kick_on.set(bool(kick.get("enabled", True)))
        strength = int(kick.get("intensity", 2))
        self._kick.set(strength)
        self._kick_scale.set(strength)
        self._kick_readout.configure(text=str(strength))
        self._kick_neutral.set(bool(kick.get("vibrate_on_neutral", False)))
        sims = [str(s) for s in (data.get("sims") or [])]
        self._sim_lmu.set("lmu" in sims)
        self._sim_acc.set("acc" in sims)
        controls = data.get("controls") or {}
        self._set_text(self._bright_mod, controls.get("brightness_modifier"))
        self._set_text(self._bright_up, controls.get("brightness_up"))
        self._set_text(self._bright_down, controls.get("brightness_down"))

    def _collect_lights(self) -> dict:
        data = self._lights_advanced.collect()
        set_path(data, "brightness.level", int(self._bright.get()))
        set_path(data, "shift_kick.enabled", bool(self._kick_on.get()))
        set_path(data, "shift_kick.intensity", int(self._kick.get()))
        set_path(data, "shift_kick.vibrate_on_neutral", bool(self._kick_neutral.get()))
        sims: list[str] = []
        if self._sim_lmu.get():
            sims.append("lmu")
        if self._sim_acc.get():
            sims.append("acc")
        for name in get_path(self._lights_advanced.data, "sims") or []:
            if name not in ("lmu", "acc") and name not in sims:
                sims.append(str(name))
        if not sims:
            raise ValueError("Pick at least one game.")
        set_path(data, "sims", sims)
        controls = data.setdefault("controls", {})
        controls["brightness_modifier"] = required_int_text(self._bright_mod.get(), "Brightness hold button")
        controls["brightness_up"] = required_int_text(self._bright_up.get(), "Brighter button")
        controls["brightness_down"] = required_int_text(self._bright_down.get(), "Dimmer button")
        return data

    # -------------------------------------------------------------------- media
    def _build_media(self) -> None:
        page = self._page("media")
        self._header(page, "Media",
                     "Hold the button and move the left stick. Up and down change volume. "
                     "Left and right change the track. This stays on when the wheel lights are off.")
        body = self._scroll(page)
        bar = self._footer(page, "Saving restarts media. The lights and LMU buttons keep running.")
        self._ghost(bar, "Revert", self.reload_from_disk, width=110).pack(side="right", padx=(8, 0))
        self._primary(bar, "Save media", self._apply_media, width=150).pack(side="right")

        music = self._card(body)
        ctk.CTkLabel(music, text="Left stick", font=self.font_head, text_color=TEXT, anchor="w").pack(anchor="w")
        ctk.CTkLabel(music, font=self.font_small, text_color=MUTED, anchor="w", justify="left", wraplength=720, text=(
            "The hold button keeps this from firing while you drive. "
            "Leave it blank and the stick always controls the music."
        )).pack(anchor="w", pady=(2, 8))
        self._media_mod = self._button_row(
            music, "Hold", "Music hold button", blank_note="Blank = always on", hint=self._media_hint)
        self._media_up = self._button_row(
            music, "Volume up", "Volume up", blank_note="Blank = off", hint=self._media_hint)
        self._media_down = self._button_row(
            music, "Volume down", "Volume down", blank_note="Blank = off", hint=self._media_hint)
        self._media_left = self._button_row(
            music, "Previous track", "Previous track", blank_note="Blank = off", hint=self._media_hint)
        self._media_right = self._button_row(
            music, "Next track", "Next track", blank_note="Blank = off", hint=self._media_hint)
        self._media_play = self._button_row(
            music, "Play / pause", "Play / pause", blank_note="Blank = off", hint=self._media_hint)
        app_row = ctk.CTkFrame(music, fg_color=CARD)
        app_row.pack(fill="x", pady=(8, 0))
        ctk.CTkLabel(app_row, text="Volume changes", width=150, anchor="w", font=self.font_body, text_color=TEXT).pack(side="left")
        self._media_app = tk.StringVar()
        self._entry(app_row, self._media_app, 180).pack(side="left")
        ctk.CTkLabel(app_row, text="Blank changes the whole PC. Spotify is the usual choice.",
                     font=self.font_small, text_color=MUTED).pack(side="left", padx=12)

        self._media_more = tk.BooleanVar(value=False)
        more = ctk.CTkButton(
            body, text="More settings", anchor="w", height=48, corner_radius=12, border_spacing=16,
            font=self.font_body, fg_color=CARD, hover_color=RAISED, text_color=TEXT,
            command=lambda: self._more_clicked(self._media_advanced_frame, self._media_more, self._media_more_button),
        )
        more.pack(fill="x", pady=(4, 12))
        self._media_more_button = more
        self._stretch(more, body, inset=8)
        self._media_advanced_frame = ctk.CTkFrame(body, fg_color="transparent")
        ctk.CTkLabel(self._media_advanced_frame, font=self.font_small, text_color=MUTED, anchor="w",
                     justify="left", wraplength=720, text=(
                         "Leave these alone unless the stick is the wrong control, "
                         "or the volume steps feel too big or too small."
                     )).pack(anchor="w", pady=(0, 8))
        self._media_advanced = FieldForm(
            self._media_advanced_frame, MEDIA_ADVANCED, {}, (self.font_head, self.font_body))

    def _media_hint(self) -> str:
        try:
            return str(self._media_advanced.values().get("input.device_name") or "wheel")
        except Exception:
            return "wheel"

    def _load_media(self, data: dict) -> None:
        self._media_advanced.load(data)
        controls = data.get("controls") or {}
        self._set_text(self._media_mod, controls.get("media_modifier"))
        self._set_text(self._media_up, controls.get("media_up"))
        self._set_text(self._media_down, controls.get("media_down"))
        self._set_text(self._media_left, controls.get("media_left"))
        self._set_text(self._media_right, controls.get("media_right"))
        self._set_text(self._media_play, controls.get("media_play_pause"))
        app = controls.get("media_volume_app", "spotify")
        self._media_app.set("" if app is None else str(app))

    def _collect_media(self) -> dict:
        data = self._media_advanced.collect()
        controls = data.setdefault("controls", {})
        controls["media_modifier"] = optional_int_text(self._media_mod.get(), "Music hold button")
        controls["media_up"] = optional_int_text(self._media_up.get(), "Volume up")
        controls["media_down"] = optional_int_text(self._media_down.get(), "Volume down")
        controls["media_left"] = optional_int_text(self._media_left.get(), "Previous track")
        controls["media_right"] = optional_int_text(self._media_right.get(), "Next track")
        controls["media_play_pause"] = optional_int_text(self._media_play.get(), "Play / pause")
        controls["media_volume_app"] = self._media_app.get().strip() or None
        return data

    def _apply_media(self) -> None:
        try:
            data = self._collect_media()
        except ValueError as exc:
            messagebox.showerror("MOZA Uni", str(exc), parent=self.root)
            return
        self._write_and_restart(hostconfig.media_path(), data, (self.supervisor.media,))

    # -------------------------------------------------------------------- lmu
    def _build_ctrl(self) -> None:
        page = self._page("lmu")
        self._header(page, "LMU buttons",
                     "Every car function is listed below. Bind the wheel to the ones you use. "
                     "Default is used when the car and its class have nothing of their own.")
        body = self._scroll(page)

        keys = self._card(body)
        ctk.CTkLabel(keys, text="Game keybinds", font=self.font_head, text_color=TEXT, anchor="w").pack(anchor="w")
        ctk.CTkLabel(
            keys,
            text="Writes each car function onto a vJoy button in Le Mans Ultimate. Do this once, with the game closed. "
                 "Profiles only change which wheel control fires each button. Uni copies this app's config and the game files to a backup first.",
            font=self.font_small, text_color=MUTED, anchor="w", justify="left", wraplength=720,
        ).pack(anchor="w", pady=(2, 8))
        key_row = ctk.CTkFrame(keys, fg_color=CARD)
        key_row.pack(fill="x")
        self._ghost(key_row, "Preview", lambda: self._lmu(False), width=110).pack(side="left")
        self._outline(key_row, "Write keybinds", lambda: self._lmu(True), width=160).pack(side="left", padx=(8, 0))

        bar = self._footer(page, "Saving restarts LMU buttons. The lights keep running.")
        self._ghost(bar, "Revert", self.reload_from_disk, width=110).pack(side="right", padx=(8, 0))
        self._primary(bar, "Save LMU buttons", self._apply_ctrl, width=170).pack(side="right")

        wheel = self._card(body)
        ctk.CTkLabel(wheel, text="Which wheel", font=self.font_head, text_color=TEXT, anchor="w").pack(anchor="w")
        ctk.CTkLabel(wheel, text="Uni uses the controller whose name contains this. R3 is the usual one.",
                     font=self.font_small, text_color=MUTED, anchor="w").pack(anchor="w", pady=(2, 8))
        row = ctk.CTkFrame(wheel, fg_color=CARD)
        row.pack(fill="x")
        self._wheel_name = tk.StringVar()
        self._entry(row, self._wheel_name, 220).pack(side="left")
        self._ghost(row, "See connected controllers", self._list_devices, width=210).pack(side="left", padx=(8, 0))

        self._input_host = ctk.CTkFrame(body, fg_color="transparent")
        self._input_host.pack(fill="x")
        self._shift_vars: list[dict] = []
        self._encoder_vars: list[dict] = []
        self._inputs_loading = False

        self._cmd_kind = ""
        self._cmd_key = ""
        self._profile_loading = False
        self._profile_by_label: dict[str, tuple[str, str]] = {"Default": ("", "")}
        self._listen_on = False
        self._listen_reader = None
        self._listen_held: set[int] = set()
        self._listen_ready = False
        ensure_import_paths()
        from sims.classes import CLASS_LABELS, class_key, class_label
        from sims.state import clean_name
        self._class_labels = [label for _key, label in CLASS_LABELS]
        self._class_key = class_key
        self._class_label = class_label
        self._car_key = clean_name

        profile = self._card(body)
        ctk.CTkLabel(profile, text="Profile", font=self.font_head, text_color=TEXT, anchor="w").pack(anchor="w")
        self._cmd_status = ctk.CTkLabel(
            profile, text="", font=self.font_small, text_color=MUTED, anchor="w",
            justify="left", wraplength=720,
        )
        self._cmd_status.pack(anchor="w", pady=(2, 8))
        choose = ctk.CTkFrame(profile, fg_color=CARD)
        choose.pack(fill="x")
        self._profile_var = tk.StringVar(value="Default")
        self._profile_menu = ctk.CTkComboBox(
            choose, values=["Default"], variable=self._profile_var, state="readonly",
            width=280, height=36, corner_radius=8, fg_color=FIELD, border_color=LINE,
            button_color="#3A3A3A", button_hover_color=ORANGE, dropdown_fg_color=CARD,
            dropdown_hover_color=RAISED, dropdown_text_color=TEXT, text_color=TEXT, font=self.font_body,
            command=self._on_profile_pick,
        )
        self._profile_menu.pack(side="left")
        self._ghost(choose, "Save profile", self._save_profile_dialog, width=130).pack(side="left", padx=(8, 0))
        self._ghost(choose, "Delete", self._remove_command_profile, width=90).pack(side="left", padx=(8, 0))

        add = self._card(body)
        ctk.CTkLabel(add, text="LMU inputs", font=self.font_head, text_color=TEXT, anchor="w").pack(anchor="w")
        ctk.CTkLabel(add, text="Open a group, or type to find one. A class or car profile only stores the rows you change.",
                     font=self.font_small, text_color=MUTED, anchor="w").pack(anchor="w", pady=(2, 8))
        find = ctk.CTkFrame(add, fg_color=CARD)
        find.pack(fill="x", pady=(0, 8))
        ctk.CTkLabel(find, text="Find", width=70, anchor="w", font=self.font_body, text_color=TEXT).pack(side="left")
        self._binding_query = tk.StringVar()
        self._entry(find, self._binding_query, 280).pack(side="left")
        self._binding_query.trace_add("write", lambda *_: self._schedule_binding_query())
        tools = ctk.CTkFrame(add, fg_color=CARD)
        tools.pack(fill="x")
        self._listen_button = self._ghost(tools, "Listen", self._toggle_listen, width=110)
        self._listen_button.pack(side="left")
        self._listen_var = tk.StringVar(value="Turn one encoder click, or press a button.")
        ctk.CTkLabel(add, textvariable=self._listen_var, font=self.font_small, text_color=MUTED,
                     anchor="w").pack(anchor="w", pady=(8, 0))

        self._binding_host = ctk.CTkFrame(body, fg_color="transparent")
        self._binding_host.pack(fill="x")
        self._macro_host = ctk.CTkFrame(body, fg_color="transparent")
        self._macro_host.pack(fill="x")
        self._channel_host = ctk.CTkFrame(body, fg_color="transparent")
        self._channel_host.pack(fill="x")

        self._ctrl_more = tk.BooleanVar(value=False)
        more = ctk.CTkButton(
            body, text="More settings", anchor="w", height=48, corner_radius=12, border_spacing=16,
            font=self.font_body, fg_color=CARD, hover_color=RAISED, text_color=TEXT,
            command=lambda: self._more_clicked(self._ctrl_advanced_frame, self._ctrl_more, self._ctrl_more_button),
        )
        more.pack(fill="x", pady=(4, 12))
        self._ctrl_more_button = more
        self._stretch(more, body, inset=8)
        self._ctrl_advanced_frame = ctk.CTkFrame(body, fg_color="transparent")
        ctk.CTkLabel(self._ctrl_advanced_frame, font=self.font_small, text_color=MUTED, anchor="w",
                     justify="left", wraplength=720, text=(
                         "Click length and the game file. Leave them unless a click counts twice or the game is not found."
                     )).pack(anchor="w", pady=(0, 8))
        advanced = tuple(spec for spec in CTRL_FIELDS if spec.key != "wheel.name")
        self.ctrl_form = FieldForm(self._ctrl_advanced_frame, advanced, {"controls": [], "macros": {}, "channels": {}},
                                   (self.font_head, self.font_body))

    def _more_clicked(self, frame, var, button) -> None:
        var.set(not var.get())
        self._toggle_more(frame, var)
        button.configure(text="Hide extra settings" if var.get() else "More settings")

    def _show_ctrl(self, data: dict) -> None:
        wheel = data.get("wheel") or {}
        self._wheel_name.set(str(wheel.get("name") or ""))
        self._cmd_kind = ""
        self._cmd_key = ""
        self._rebuild_inputs(data)
        self._rebuild_bindings(data)
        self._rebuild_macros(data)
        self._rebuild_channels(data)
        self._rebuild_cmd_list(data)
        self._paint_cmd_status()

    def _profile_inputs(self, data: dict) -> dict:
        default = data.get("inputs") if isinstance(data.get("inputs"), dict) else {}
        if self._cmd_kind == "class":
            bucket = data.get("class_inputs") if isinstance(data.get("class_inputs"), dict) else {}
            own = bucket.get(self._cmd_key)
            return copy.deepcopy(own if isinstance(own, dict) else default)
        if self._cmd_kind == "car":
            bucket = data.get("car_inputs") if isinstance(data.get("car_inputs"), dict) else {}
            own = bucket.get(self._cmd_key)
            return copy.deepcopy(own if isinstance(own, dict) else default)
        return copy.deepcopy(default)

    def _input_target(self, data: dict) -> dict:
        if self._cmd_kind == "class":
            bucket = data.setdefault("class_inputs", {})
            if not isinstance(bucket.get(self._cmd_key), dict):
                bucket[self._cmd_key] = self._profile_inputs(data)
            return bucket[self._cmd_key]
        if self._cmd_kind == "car":
            bucket = data.setdefault("car_inputs", {})
            if not isinstance(bucket.get(self._cmd_key), dict):
                bucket[self._cmd_key] = self._profile_inputs(data)
            return bucket[self._cmd_key]
        inputs = data.get("inputs")
        if not isinstance(inputs, dict):
            inputs = {"shifts": [], "encoders": []}
            data["inputs"] = inputs
        return inputs

    def _rebuild_inputs(self, data: dict) -> None:
        for child in self._input_host.winfo_children():
            child.destroy()
        self._shift_vars = []
        self._encoder_vars = []
        inputs = self._profile_inputs(data)
        shifts = [item for item in (inputs.get("shifts") or []) if isinstance(item, dict)]
        encoders = [item for item in (inputs.get("encoders") or []) if isinstance(item, dict)]
        while len(encoders) < 3:
            number = len(encoders) + 1
            encoders.append({
                "id": f"encoder_{number}", "name": f"Rotary {number}",
                "dec": None, "inc": None, "mode": "increment", "positions": 8,
            })
        card = self._card(self._input_host)
        ctk.CTkLabel(card, text="Wheel inputs", font=self.font_head, text_color=TEXT, anchor="w").pack(anchor="w")
        ctk.CTkLabel(
            card, text="Saved with this profile. A shift button is held with another button. "
                       "An absolute rotary uses the button that stays down at each stop, so the position does not drift. "
                       "An increment rotary steps once per click. The wheel's knob mode follows that choice.",
            font=self.font_small, text_color=MUTED, anchor="w", justify="left", wraplength=720,
        ).pack(anchor="w", pady=(2, 8))
        ctk.CTkLabel(card, text="Shift buttons", font=self.font_body, text_color=ORANGE, anchor="w").pack(anchor="w", pady=(4, 4))
        self._inputs_loading = True
        try:
            for index, shift in enumerate(shifts, start=1):
                self._shift_row(card, shift, index)
            self._ghost(card, "Add shift button", self._add_shift, width=160).pack(anchor="w", pady=(4, 10))
            ctk.CTkLabel(card, text="Rotaries", font=self.font_body, text_color=ORANGE, anchor="w").pack(anchor="w", pady=(8, 4))
            for encoder in encoders:
                self._encoder_row(card, encoder)
        finally:
            self._inputs_loading = False

    def _shift_row(self, card, shift: dict, index: int) -> None:
        row = ctk.CTkFrame(card, fg_color=CARD)
        row.pack(fill="x", pady=3)
        ctk.CTkLabel(row, text=f"Shift {index}", width=110, anchor="w", font=self.font_body, text_color=TEXT).pack(side="left")
        var = tk.StringVar(value="" if shift.get("button") is None else str(shift.get("button")))
        self._entry(row, var, 88).pack(side="left")
        sid = str(shift.get("id") or f"shift_{index}")
        self._ghost(row, "Set from wheel", lambda v=var, name=f"Shift {index}": self._capture(v, self._wheel_name.get(), label=name), width=150).pack(side="left", padx=(8, 0))
        self._ghost(row, "Remove", lambda key=sid: self._remove_shift(key), width=90).pack(side="left", padx=(8, 0))
        self._shift_vars.append({"id": sid, "button": var})

    def _encoder_row(self, card, encoder: dict) -> None:
        box = ctk.CTkFrame(card, fg_color=CARD)
        box.pack(fill="x", pady=(0, 8))
        eid = str(encoder.get("id") or "encoder")
        name = str(encoder.get("name") or "Encoder")
        ctk.CTkLabel(box, text=name, font=self.font_body, text_color=TEXT, anchor="w").pack(anchor="w")
        mode_name = "Increment" if str(encoder.get("mode") or "") == "increment" else "Absolute"
        mode = tk.StringVar(value=mode_name)
        dec = tk.StringVar(value="" if encoder.get("dec") is None else str(encoder.get("dec")))
        inc = tk.StringVar(value="" if encoder.get("inc") is None else str(encoder.get("inc")))
        saved_buttons = [button for button in (encoder.get("buttons") or []) if isinstance(button, int)]
        origin = tk.StringVar(value="" if not saved_buttons else str(saved_buttons[0]))
        positions = tk.StringVar(value=str(encoder.get("positions") or (len(saved_buttons) or 12)))
        top = ctk.CTkFrame(box, fg_color=CARD)
        top.pack(fill="x", pady=3)
        ctk.CTkLabel(top, text="Use it as", width=110, anchor="w", font=self.font_body, text_color=MUTED).pack(side="left")
        ctk.CTkComboBox(
            top, values=["Absolute", "Increment"], variable=mode, state="readonly",
            width=160, height=36, corner_radius=8, fg_color=FIELD, border_color=LINE,
            button_color="#3A3A3A", button_hover_color=ORANGE, dropdown_fg_color=CARD,
            dropdown_hover_color=RAISED, dropdown_text_color=TEXT, text_color=TEXT, font=self.font_body,
            command=lambda _value, key=eid: self._on_encoder_mode(key),
        ).pack(side="left")
        low = ctk.CTkFrame(box, fg_color=CARD)
        ctk.CTkLabel(low, text="Lower", width=110, anchor="w", font=self.font_body, text_color=TEXT).pack(side="left")
        self._entry(low, dec, 88).pack(side="left")
        self._ghost(low, "Set from wheel", lambda v=dec, title=name: self._capture(v, self._wheel_name.get(), label=f"{title} lower"), width=150).pack(side="left", padx=(8, 0))
        high = ctk.CTkFrame(box, fg_color=CARD)
        ctk.CTkLabel(high, text="Higher", width=110, anchor="w", font=self.font_body, text_color=TEXT).pack(side="left")
        self._entry(high, inc, 88).pack(side="left")
        self._ghost(high, "Set from wheel", lambda v=inc, title=name: self._capture(v, self._wheel_name.get(), label=f"{title} higher"), width=150).pack(side="left", padx=(8, 0))
        origin_row = ctk.CTkFrame(box, fg_color=CARD)
        ctk.CTkLabel(origin_row, text="First stop", width=110, anchor="w", font=self.font_body, text_color=TEXT).pack(side="left")
        self._entry(origin_row, origin, 88).pack(side="left")
        self._ghost(origin_row, "Set from wheel", lambda v=origin, title=name: self._capture(v, self._wheel_name.get(), label=f"{title} at its first stop"), width=150).pack(side="left", padx=(8, 0))
        pos_row = ctk.CTkFrame(box, fg_color=CARD)
        ctk.CTkLabel(pos_row, text="Stops", width=110, anchor="w", font=self.font_body, text_color=TEXT).pack(side="left")
        self._entry(pos_row, positions, 88).pack(side="left")
        held = {
            "id": eid, "name": name, "mode": mode, "dec": dec, "inc": inc,
            "origin": origin, "positions": positions,
            "low": low, "high": high, "origin_row": origin_row, "positions_row": pos_row,
        }
        self._encoder_vars.append(held)
        self._show_encoder_rows(held)

    def _show_encoder_rows(self, row: dict) -> None:
        absolute = row["mode"].get() == "Absolute"
        if absolute:
            row["low"].pack_forget()
            row["high"].pack_forget()
            row["origin_row"].pack(fill="x", pady=3)
            row["positions_row"].pack(fill="x", pady=3)
        else:
            row["origin_row"].pack_forget()
            row["positions_row"].pack_forget()
            row["low"].pack(fill="x", pady=3)
            row["high"].pack(fill="x", pady=3)

    def _on_encoder_mode(self, encoder_id: str, _value: str = "") -> None:
        if self._inputs_loading:
            return
        for row in self._encoder_vars:
            self._show_encoder_rows(row)
        self._refresh_command_maps()

    def _add_shift(self) -> None:
        if not self._store_inputs():
            return
        shifts = self._input_target(self.ctrl_form.data).setdefault("shifts", [])
        used = {str(item.get("id") or "") for item in shifts}
        number = 1
        while f"shift_{number}" in used:
            number += 1
        shifts.append({"id": f"shift_{number}", "button": None})
        self._rebuild_inputs(self.ctrl_form.data)
        self._rebuild_bindings(self.ctrl_form.data)

    def _remove_shift(self, key: str) -> None:
        if not self._store_inputs():
            return
        target = self._input_target(self.ctrl_form.data)
        shifts = target.get("shifts") if isinstance(target.get("shifts"), list) else []
        target["shifts"] = [item for item in shifts if str(item.get("id") or "") != key]
        self._rebuild_inputs(self.ctrl_form.data)
        self._rebuild_bindings(self.ctrl_form.data)

    def _store_inputs(self) -> bool:
        try:
            self._flush_inputs(self.ctrl_form.data)
            self._flush_rows(self.ctrl_form.data)
        except ValueError as exc:
            messagebox.showerror("MOZA Uni", str(exc), parent=self.root)
            return False
        return True

    def _refresh_command_maps(self) -> None:
        if not hasattr(self, "ctrl_form"):
            return
        try:
            self._flush_inputs(self.ctrl_form.data)
            self._flush_rows(self.ctrl_form.data)
        except ValueError:
            return
        self._rebuild_bindings(self.ctrl_form.data)

    def _flush_inputs(self, data: dict) -> None:
        if not hasattr(self, "_shift_vars"):
            return
        modes = {"Absolute": "position", "Increment": "increment", "Position": "position", "Shift": "position"}
        shifts = []
        for index, row in enumerate(self._shift_vars, start=1):
            shifts.append({
                "id": row["id"],
                "button": optional_int_text(row["button"].get(), f"Shift {index}"),
            })
        encoders = []
        for row in self._encoder_vars:
            mode = modes.get(row["mode"].get(), "position")
            count = optional_int_text(row["positions"].get(), f"{row['name']} positions")
            if count is None:
                count = 8
            if count < 1:
                raise ValueError(f"{row['name']} needs at least one position.")
            origin = optional_int_text(row["origin"].get(), f"{row['name']} first stop")
            buttons = list(range(origin, origin + count)) if mode == "position" and origin is not None else []
            encoders.append({
                "id": row["id"],
                "name": row["name"],
                "dec": optional_int_text(row["dec"].get(), f"{row['name']} lower"),
                "inc": optional_int_text(row["inc"].get(), f"{row['name']} higher"),
                "mode": mode,
                "positions": count,
                "buttons": buttons,
            })
        payload = {"shifts": shifts, "encoders": encoders}
        if self._cmd_kind in ("class", "car"):
            bucket_name = "class_inputs" if self._cmd_kind == "class" else "car_inputs"
            bucket = data.setdefault(bucket_name, {})
            default = data.get("inputs") if isinstance(data.get("inputs"), dict) else {}
            if _same_inputs(payload, default):
                bucket.pop(self._cmd_key, None)
            else:
                bucket[self._cmd_key] = payload
            return
        data["inputs"] = payload

    def shift_choices(self) -> list[tuple[str, str]]:
        found = []
        for index, row in enumerate(self._shift_vars, start=1):
            button = row["button"].get().strip()
            label = f"Shift {index}" + (f" · button {button}" if button else "")
            found.append((label, row["id"]))
        return found

    def encoder_choices(self, modes: set[str]) -> list[tuple[str, str]]:
        current = {"Increment": "increment", "Absolute": "position", "Position": "position", "Shift": "position"}
        found = []
        for row in self._encoder_vars:
            mode = current.get(row["mode"].get(), "position")
            if mode not in modes:
                continue
            label = "absolute" if mode == "position" else "increment"
            found.append((f"{row['name']} · {label}", row["id"]))
        return found

    def _rebuild_bindings(self, data: dict) -> None:
        own = self._active_controls(data) if self._cmd_kind in ("class", "car") else []
        fallback = data.get("controls") if isinstance(data.get("controls"), list) else []
        items: list[dict] = []
        lmu = data.get("lmu") if isinstance(data.get("lmu"), dict) else {}
        for group, templates in lmu_catalog(str(lmu.get("include_pit_menu") or "auto")):
            for template in templates:
                if self._cmd_kind in ("class", "car") and not has_saved_input(template, own):
                    control = adopt_input(template, fallback)
                    inherited = copy.deepcopy(control)
                elif self._cmd_kind in ("class", "car"):
                    control = adopt_input(template, own)
                    inherited = adopt_input(template, fallback)
                else:
                    control = adopt_input(template, fallback)
                    inherited = None
                title, sentence, _group = binding_info(control)
                items.append({
                    "group": group,
                    "control": control,
                    "template": copy.deepcopy(template),
                    "inherited": inherited,
                    "title": title,
                    "sentence": sentence,
                })
        self._binding_items = items
        names = {item["group"] for item in items}
        if getattr(self, "_group_open", None) not in names:
            self._group_open = None
        self._render_binding_groups()

    def _schedule_binding_query(self) -> None:
        if getattr(self, "_rendering_bindings", False):
            return
        pending = getattr(self, "_query_after", None)
        if pending is not None:
            self.root.after_cancel(pending)
        self._query_after = self.root.after(120, self._apply_binding_query)

    def _apply_binding_query(self) -> None:
        self._query_after = None
        if not getattr(self, "_binding_items", None):
            return
        try:
            self._commit_open_group()
        except ValueError as exc:
            messagebox.showerror("MOZA Uni", str(exc), parent=self.root)
            return
        self._render_binding_groups()

    def _toggle_binding_group(self, group: str) -> None:
        try:
            self._commit_open_group()
        except ValueError as exc:
            messagebox.showerror("MOZA Uni", str(exc), parent=self.root)
            return
        self._group_open = None if self._group_open == group else group
        self._render_binding_groups()

    def _commit_open_group(self) -> None:
        for row in self._rows:
            item = getattr(row, "_item", None)
            if item is None:
                continue
            item["control"] = row.produce()

    def _render_binding_groups(self) -> None:
        self._rendering_bindings = True
        try:
            for child in self._binding_host.winfo_children():
                child.destroy()
            self._rows = []
            query = self._binding_query.get().strip().lower() if hasattr(self, "_binding_query") else ""
            grouped: dict[str, list[dict]] = {}
            order: list[str] = []
            for item in self._binding_items:
                group = item["group"]
                if group not in grouped:
                    grouped[group] = []
                    order.append(group)
                grouped[group].append(item)
            visible_groups: list[tuple[str, list[dict]]] = []
            for group in order:
                rows = grouped[group]
                if query:
                    rows = [
                        item for item in rows
                        if query in item["title"].lower() or query in item["sentence"].lower()
                        or query in str(item["control"].get("id") or "").lower()
                    ]
                if rows:
                    visible_groups.append((group, rows))
            match_count = sum(len(rows) for _group, rows in visible_groups)
            show_matches = bool(query) and match_count <= 24
            hint = self._wheel_name.get() if hasattr(self, "_wheel_name") else ""
            index = 0
            if query and not visible_groups:
                tk.Label(
                    self._binding_host, text="Nothing matches that.", bg=BG, fg=MUTED,
                    font=("Segoe UI", 11), anchor="w",
                ).pack(anchor="w", pady=(8, 0))
                return
            for group, rows in visible_groups:
                open_group = show_matches or self._group_open == group
                mark = "▾" if open_group else "▸"
                tk.Button(
                    self._binding_host, text=f"  {mark}  {group}    {len(rows)}",
                    command=lambda name=group: self._toggle_binding_group(name),
                    bg=RAISED, fg=TEXT, activebackground=ORANGE, activeforeground="#FFFFFF",
                    relief="flat", anchor="w", padx=8, pady=6, font=("Segoe UI", 12),
                    highlightthickness=0, bd=0, cursor="hand2",
                ).pack(fill="x", pady=(8, 2))
                if not open_group:
                    continue
                for item in rows:
                    row = _Row(
                        self, self._binding_host, index, item["control"], item["title"],
                        item["sentence"], [], hint, removable=False,
                    )
                    row.template = copy.deepcopy(item["template"])
                    row.inherited = item["inherited"]
                    row._item = item
                    self._rows.append(row)
                    index += 1
        finally:
            self._rendering_bindings = False

    def _rebuild_macros(self, data: dict) -> None:
        for child in self._macro_host.winfo_children():
            child.destroy()
        self._macro_sets = []

    def _rebuild_channels(self, data: dict) -> None:
        for child in self._channel_host.winfo_children():
            child.destroy()
        self._channel_vars = {}
        stored = data.get("channels") or {}
        if not isinstance(stored, dict) or not stored:
            return
        box = self._card(self._channel_host)
        ctk.CTkLabel(box, text="How far a dial can travel", font=self.font_head, text_color=TEXT, anchor="w").pack(anchor="w")
        ctk.CTkLabel(box, font=self.font_small, text_color=MUTED, anchor="w", justify="left", wraplength=720, text=(
            "The first time a dial moves, Uni clicks down to the bottom, then up to the number you want. "
            "Highest is how many clicks that takes. Too high only wastes clicks. Too low and the first move overshoots."
        )).pack(anchor="w", pady=(2, 8))
        for key, spec in stored.items():
            if not isinstance(spec, dict):
                continue
            row = ctk.CTkFrame(box, fg_color=CARD)
            row.pack(fill="x", pady=3)
            ctk.CTkLabel(row, text=channel_label(str(key)), width=200, anchor="w",
                         font=self.font_body, text_color=TEXT).pack(side="left")
            ctk.CTkLabel(row, text="Lowest", font=self.font_small, text_color=MUTED).pack(side="left", padx=(8, 6))
            min_var = tk.StringVar(value=str(spec.get("min", 0)))
            self._entry(row, min_var, 64).pack(side="left")
            ctk.CTkLabel(row, text="Highest", font=self.font_small, text_color=MUTED).pack(side="left", padx=(14, 6))
            max_var = tk.StringVar(value=str(spec.get("max", spec.get("max", 12))))
            self._entry(row, max_var, 64).pack(side="left")
            self._channel_vars[str(key)] = (min_var, max_var)

    def _flush_rows(self, data: dict) -> None:
        items = getattr(self, "_binding_items", None)
        if not items:
            return
        self._commit_open_group()
        produced = []
        for item in items:
            control = copy.deepcopy(item["control"])
            control.pop("layers", None)
            produced.append((item, control))
        if self._cmd_kind in ("class", "car"):
            kept = []
            for item, control in produced:
                inherited = item["inherited"]
                if inherited is not None and same_binding(control, inherited):
                    continue
                kept.append(control)
            controls = self._active_controls(data)
            controls.clear()
            controls.extend(kept)
            return
        data["controls"] = [control for _item, control in produced]

    def _active_controls(self, data: dict) -> list:
        if self._cmd_kind not in ("class", "car"):
            controls = data.get("controls")
            if not isinstance(controls, list):
                controls = []
                data["controls"] = controls
            return controls
        bucket = "class_maps" if self._cmd_kind == "class" else "car_maps"
        maps = data.get(bucket)
        if not isinstance(maps, dict):
            maps = {}
            data[bucket] = maps
        controls = maps.get(self._cmd_key)
        if not isinstance(controls, list):
            controls = []
            maps[self._cmd_key] = controls
        return controls

    def _paint_cmd_status(self) -> None:
        if self._cmd_kind == "class":
            text = (
                f"Extra commands for every {self._class_label(self._cmd_key)}. "
                "Anything missing here stays on Default."
            )
        elif self._cmd_kind == "car":
            text = (
                f"Extra commands while you are driving {self._cmd_key}. "
                "Anything missing here stays on the class profile, then Default."
            )
        else:
            text = "Default. This loads when the current class and car have no commands of their own."
        self._cmd_status.configure(text=text)

    def _profile_rows(self, data: dict) -> list[tuple[str, str, str]]:
        classes = data.get("class_maps") if isinstance(data.get("class_maps"), dict) else {}
        cars = data.get("car_maps") if isinstance(data.get("car_maps"), dict) else {}
        rows = [("", "", "Default")]
        for key in sorted(classes):
            rows.append(("class", key, "Class · " + self._class_label(key)))
        for key in sorted(cars):
            rows.append(("car", key, "Car · " + key))
        return rows

    def _rebuild_cmd_list(self, data: dict) -> None:
        rows = self._profile_rows(data)
        self._profile_by_label = {label: (kind, key) for kind, key, label in rows}
        current = "Default"
        for kind, key, label in rows:
            if kind == self._cmd_kind and key == self._cmd_key:
                current = label
                break
        self._profile_loading = True
        self._profile_menu.configure(values=[label for _kind, _key, label in rows])
        self._profile_var.set(current)
        self._profile_loading = False

    def _on_profile_pick(self, label: str) -> None:
        if self._profile_loading:
            return
        kind, key = self._profile_by_label.get(label, ("", ""))
        if kind == self._cmd_kind and key == self._cmd_key:
            return
        self._switch_cmd(kind, key)

    def _save_profile_dialog(self) -> None:
        dialog = ctk.CTkToplevel(self.root)
        dialog.title("Save profile")
        dialog.configure(fg_color=BG)
        dialog.geometry("480x300")
        dialog.resizable(False, False)
        dialog.transient(self.root)
        _dark_chrome(dialog)
        ctk.CTkLabel(dialog, text="Save profile", font=self.font_head, text_color=TEXT, anchor="w").pack(
            anchor="w", padx=24, pady=(22, 4))
        ctk.CTkLabel(
            dialog, text="Store the commands on screen. Save LMU buttons writes them and starts using them.",
            font=self.font_small, text_color=MUTED, anchor="w", justify="left", wraplength=430,
        ).pack(anchor="w", padx=24, pady=(0, 12))
        mode = tk.StringVar(value="Class" if self._cmd_kind != "car" else "Car")
        fields = ctk.CTkFrame(dialog, fg_color=BG)
        class_var = tk.StringVar(value=self._class_label(self._cmd_key) if self._cmd_kind == "class" and self._cmd_key else "GT3")
        class_box = ctk.CTkComboBox(
            fields, values=self._class_labels, variable=class_var, state="readonly",
            width=220, height=36, corner_radius=8, fg_color=FIELD, border_color=LINE,
            button_color="#3A3A3A", button_hover_color=ORANGE, dropdown_fg_color=CARD,
            dropdown_hover_color=RAISED, dropdown_text_color=TEXT, text_color=TEXT, font=self.font_body,
        )
        car_var = tk.StringVar(value=self._cmd_key if self._cmd_kind == "car" else "")
        car_box = self._entry(fields, car_var, 280)

        def _show_save_fields(_value: str = "") -> None:
            class_box.pack_forget()
            car_box.pack_forget()
            if mode.get() == "Class":
                class_box.pack(anchor="w")
            elif mode.get() == "Car":
                car_box.pack(anchor="w")

        ctk.CTkSegmentedButton(
            dialog, values=["Default", "Class", "Car"], variable=mode, height=32,
            font=self.font_body, fg_color=FIELD, selected_color=ORANGE, selected_hover_color=ORANGE_HOVER,
            unselected_color=FIELD, unselected_hover_color=RAISED, text_color="#FFFFFF",
            command=_show_save_fields,
        ).pack(anchor="w", padx=24)
        fields.pack(fill="x", padx=24, pady=(12, 0))

        def _commit() -> None:
            chosen = mode.get()
            if chosen == "Class":
                key = self._class_key(class_var.get())
                if not key:
                    return
                self._store_profile("class", key)
            elif chosen == "Car":
                key = self._car_key(car_var.get())
                if not key:
                    return
                self._store_profile("car", key)
            else:
                self._store_profile("", "")
            dialog.destroy()

        _show_save_fields()
        buttons = ctk.CTkFrame(dialog, fg_color=BG)
        buttons.pack(fill="x", padx=24, pady=18)
        self._ghost(buttons, "Cancel", dialog.destroy, width=110).pack(side="right")
        self._primary(buttons, "Save", _commit, width=110).pack(side="right", padx=(0, 8))
        dialog.lift()
        dialog.grab_set()

    def _switch_cmd(self, kind: str, key: str = "") -> None:
        data = self.ctrl_form.data
        self._flush_inputs(data)
        self._flush_rows(data)
        self._cmd_kind = kind
        self._cmd_key = key
        self._rebuild_inputs(data)
        self._rebuild_bindings(data)
        self._rebuild_cmd_list(data)
        self._paint_cmd_status()

    def _store_profile(self, kind: str, key: str) -> None:
        data = self.ctrl_form.data
        self._flush_inputs(data)
        self._flush_rows(data)
        snapshot = copy.deepcopy(self._active_controls(data))
        inputs_now = copy.deepcopy(self._profile_inputs(data))
        if kind == "class":
            key = self._class_key(key)
        elif kind == "car":
            key = self._car_key(key)
        if kind in ("class", "car"):
            if not key:
                return
            bucket = "class_maps" if kind == "class" else "car_maps"
            maps = data.setdefault(bucket, {})
            if not isinstance(maps, dict):
                maps = {}
                data[bucket] = maps
            maps[key] = snapshot
            inputs_bucket = "class_inputs" if kind == "class" else "car_inputs"
            stored_inputs = data.setdefault(inputs_bucket, {})
            if _same_inputs(inputs_now, data.get("inputs") or {}):
                stored_inputs.pop(key, None)
            else:
                stored_inputs[key] = inputs_now
            self._switch_cmd(kind, key)
            return
        data["controls"] = snapshot
        data["inputs"] = inputs_now
        self._cmd_kind = ""
        self._cmd_key = ""
        self._rebuild_inputs(data)
        self._rebuild_bindings(data)
        self._rebuild_cmd_list(data)
        self._paint_cmd_status()

    def _ensure_profile(self, kind: str, key: str) -> None:
        if kind not in ("class", "car") or not key:
            return
        data = self.ctrl_form.data
        self._flush_rows(data)
        bucket = "class_maps" if kind == "class" else "car_maps"
        maps = data.setdefault(bucket, {})
        if not isinstance(maps, dict):
            maps = {}
            data[bucket] = maps
        if key not in maps:
            maps[key] = []
        self._switch_cmd(kind, key)

    def _remove_command_profile(self) -> None:
        if self._cmd_kind not in ("class", "car"):
            self._cmd_status.configure(text="Default stays. Remove a class or a car profile instead.")
            return
        data = self.ctrl_form.data
        bucket = "class_maps" if self._cmd_kind == "class" else "car_maps"
        maps = data.get(bucket)
        if isinstance(maps, dict):
            maps.pop(self._cmd_key, None)
        self._cmd_kind = ""
        self._cmd_key = ""
        self._rebuild_bindings(data)
        self._rebuild_cmd_list(data)
        self._paint_cmd_status()

    def _add_command(self) -> None:
        label = self._cmd_choice.get()
        preset = next((copy.deepcopy(body) for name, body in command_presets() if name == label), None)
        if preset is None:
            return
        data = self.ctrl_form.data
        self._flush_rows(data)
        controls = self._active_controls(data)
        preset["id"] = _unique_control_id(controls, str(preset.get("id") or "command"))
        controls.append(preset)
        self._rebuild_bindings(data)

    def _remove_command(self, index: int) -> None:
        data = self.ctrl_form.data
        self._flush_rows(data)
        controls = self._active_controls(data)
        if 0 <= index < len(controls):
            controls.pop(index)
        self._rebuild_bindings(data)

    def _toggle_listen(self) -> None:
        if self._listen_on:
            self._stop_listen()
            return
        reader = _open_reader(self._wheel_name.get())
        if reader is None:
            self._listen_var.set("No wheel found.")
            return
        self._listen_reader = reader
        self._listen_held = set()
        self._listen_ready = False
        self._listen_on = True
        self._listen_button.configure(text="Stop")
        self._listen_var.set("Press a button, or turn an encoder one click.")
        self._poll_listen()

    def _stop_listen(self) -> None:
        if not hasattr(self, "_listen_on"):
            return
        self._listen_on = False
        reader = self._listen_reader
        self._listen_reader = None
        if reader is not None:
            try:
                reader.close()
            except Exception:
                pass
        button = getattr(self, "_listen_button", None)
        if button is not None:
            try:
                button.configure(text="Listen")
            except Exception:
                pass

    def _poll_listen(self) -> None:
        if not self._listen_on or self._listen_reader is None or not self.root.winfo_exists():
            return
        try:
            buttons, _axes, _hats = self._listen_reader.read()
        except Exception:
            self._listen_var.set("The wheel stopped responding.")
            self._stop_listen()
            return
        pressed = set(buttons)
        if not self._listen_ready:
            self._listen_held = pressed
            self._listen_ready = True
        else:
            fresh = sorted(pressed - self._listen_held)
            if fresh:
                self._listen_var.set("Button " + ", ".join(str(number) for number in fresh))
            self._listen_held = pressed
        self.root.after(40, self._poll_listen)

    def _flush_macros(self, data: dict) -> None:
        macros = data.get("macros") or {}
        for name, index, var in self._macro_sets:
            macro = macros.get(name)
            steps = macro.get("steps") if isinstance(macro, dict) else macro
            if not isinstance(steps, list) or index >= len(steps):
                continue
            step = steps[index].get("set")
            if not isinstance(step, dict):
                continue
            text = var.get().strip()
            if not text:
                raise ValueError(f"{macro_label(name)}: {channel_label(str(step.get('channel') or ''))} needs a number.")
            try:
                step["to"] = int(text, 10)
            except ValueError as exc:
                raise ValueError(f"{macro_label(name)}: {channel_label(str(step.get('channel') or ''))} needs a whole number.") from exc

    def _collect_ctrl(self) -> dict:
        data = self.ctrl_form.collect()
        name = self._wheel_name.get().strip()
        if not name:
            raise ValueError("Type part of the wheel's name. R3 is the usual one.")
        set_path(data, "wheel.name", name)
        self._flush_inputs(data)
        self._flush_rows(data)
        self._flush_macros(data)
        if self._channel_vars:
            channels = {}
            for key, (min_var, max_var) in self._channel_vars.items():
                try:
                    channels[key] = {"min": int(min_var.get(), 10), "max": int(max_var.get(), 10)}
                except ValueError as exc:
                    raise ValueError(f"{channel_label(key)}: lowest and highest must be whole numbers.") from exc
            data["channels"] = channels
        return data

    def _toggle_more(self, frame, var) -> None:
        if var.get():
            frame.pack(fill="x", pady=(0, 8))
        else:
            frame.pack_forget()

    def _apply_lights(self) -> None:
        try:
            data = self._collect_lights()
        except ValueError as exc:
            messagebox.showerror("MOZA Uni", str(exc), parent=self.root)
            return
        try:
            previous = hostconfig.load_json(hostconfig.lights_path())
        except (OSError, ValueError):
            previous = {}
        safe_changed = bool((previous.get("input") or {}).get("safe_ffb")) != bool(
            (data.get("input") or {}).get("safe_ffb"))
        self._write_and_restart(
            hostconfig.lights_path(), data,
            self.supervisor.modules() if safe_changed else (self.supervisor.lights,),
        )

    def _apply_ctrl(self) -> None:
        try:
            data = self._collect_ctrl()
        except ValueError as exc:
            messagebox.showerror("MOZA Uni", str(exc), parent=self.root)
            return
        errors = validate_ctrl(data)
        if errors:
            messagebox.showerror("MOZA Uni", _plain_errors(errors), parent=self.root)
            return
        self._write_and_restart(hostconfig.ctrl_path(), data, (self.supervisor.ctrl,))

    def _write_and_restart(self, path, data: dict, modules) -> None:
        if self._busy:
            return
        self._busy = True

        def work() -> None:
            error = ""
            try:
                for module in modules:
                    module.stop()
                if self._closing:
                    return
                hostconfig.save_json(path, data)
                if self._closing:
                    return
                for module in modules:
                    module.start()
            except Exception as exc:
                error = str(exc)

            def done() -> None:
                self._busy = False
                if error:
                    messagebox.showerror("MOZA Uni", error, parent=self.root)
                    return
                if path == hostconfig.ctrl_path() and hasattr(self, "devices"):
                    self.devices.sync_rotary_choices()
            self.root.after(0, done)

        threading.Thread(target=work, name="moza-uni-apply", daemon=True).start()

    def _lmu(self, apply: bool) -> None:
        try:
            data = self._collect_ctrl()
        except ValueError as exc:
            messagebox.showerror("MOZA Uni", str(exc), parent=self.root)
            return
        errors = validate_ctrl(data)
        if errors:
            messagebox.showerror("MOZA Uni", _plain_errors(errors), parent=self.root)
            return
        if apply and not messagebox.askyesno(
            "Write keybinds",
            "Le Mans Ultimate has to be closed.\n\n"
            "Uni will point the car functions at vJoy buttons. "
            "Your current app config and the game files are copied to a backup first.",
            parent=self.root,
        ):
            return
        folder = hostconfig.backup_configs() if apply else None
        hostconfig.save_json(hostconfig.ctrl_path(), data)
        ensure_import_paths()
        from mozactrl.config import ConfigError, load_config
        from mozactrl.__main__ import _bind, _check
        from mozactrl.lmu_config import find_player_dir
        try:
            cfg = load_config(str(hostconfig.ctrl_path()))
        except ConfigError as exc:
            messagebox.showerror("MOZA Uni", str(exc), parent=self.root)
            return
        if folder is not None:
            player = cfg.player_dir if cfg.player_dir and os.path.isdir(cfg.player_dir) else find_player_dir()
            if player:
                hostconfig.copy_named(
                    player, folder / "lmu",
                    ("direct input.json", "current controls.json", "keyboard.json", "Settings.JSON"),
                )
        import io
        from contextlib import redirect_stdout
        buffer = io.StringIO()
        code = 0
        try:
            with redirect_stdout(buffer):
                code = _bind(cfg, apply) if apply else _check(cfg, str(hostconfig.ctrl_path()))
        except Exception as exc:
            buffer.write(f"\n{exc}")
            code = 1
        text = buffer.getvalue().strip() or "Done."
        if folder is not None:
            text = f"Backup: {folder}\n\n" + text
        if not apply:
            text = "Nothing was written. This is what would change:\n\n" + text
        title = "Keybinds written" if apply and code == 0 else "Le Mans Ultimate"
        if code != 0:
            messagebox.showerror(title, text, parent=self.root)
        else:
            messagebox.showinfo(title, text, parent=self.root)

    def _capture(self, var: tk.StringVar, hint: str, label: str = "Button", append: bool = False) -> None:
        reader = _open_reader(hint)
        if reader is None:
            messagebox.showinfo(
                "MOZA Uni",
                "No wheel found. Plug it in, or check the name under More settings.",
                parent=self.root,
            )
            return
        dialog = self._dialog(label, f"Press the wheel button for “{label}”.\nIt is filled in as soon as you press it.")
        state = {"ready": False, "held": set()}

        def finish() -> None:
            try:
                reader.close()
            except Exception:
                pass

        def poll() -> None:
            if not dialog.winfo_exists():
                finish()
                return
            try:
                buttons, _axes, _hats = reader.read()
            except Exception:
                finish()
                if dialog.winfo_exists():
                    dialog.destroy()
                return
            pressed = set(buttons)
            if not state["ready"]:
                state["held"] = pressed
                state["ready"] = True
            else:
                fresh = pressed - state["held"]
                if fresh:
                    number = str(sorted(fresh)[0])
                    if append:
                        parts = [part.strip() for part in var.get().split(",") if part.strip()]
                        parts.append(number)
                        var.set(", ".join(parts))
                    else:
                        var.set(number)
                    finish()
                    dialog.destroy()
                    return
            dialog.after(40, poll)

        dialog.protocol("WM_DELETE_WINDOW", dialog.destroy)
        dialog.after(40, poll)
        dialog.grab_set()

    def _capture_key(self, var: tk.StringVar, label: str) -> None:
        dialog = self._dialog(label, f"Press the keyboard key for “{label}”.")

        def on_key(event) -> None:
            if event.keysym in ("Escape", "Cancel"):
                dialog.destroy()
                return
            var.set(str(event.keycode))
            dialog.destroy()

        dialog.bind("<KeyPress>", on_key)
        dialog.grab_set()
        dialog.focus_set()

    def _dialog(self, title: str, message: str):
        dialog = ctk.CTkToplevel(self.root)
        dialog.title(title)
        dialog.configure(fg_color=BG)
        dialog.geometry("460x180")
        dialog.resizable(False, False)
        dialog.transient(self.root)
        _dark_chrome(dialog)
        ctk.CTkLabel(dialog, text=title, font=self.font_head, text_color=TEXT, anchor="w").pack(
            anchor="w", padx=24, pady=(22, 4))
        ctk.CTkLabel(
            dialog, text=message, font=self.font_body, text_color=MUTED, anchor="w",
                     justify="left", wraplength=400).pack(anchor="w", padx=24)
        self._ghost(dialog, "Cancel", dialog.destroy, width=110).pack(anchor="e", padx=24, pady=18)
        dialog.lift()
        return dialog

    def _list_devices(self) -> None:
        ensure_import_paths()
        try:
            from mozactrl.wheel import WheelReader
            reader = WheelReader("")
            found = reader.list_devices()
            reader.close()
        except Exception as exc:
            messagebox.showerror("MOZA Uni", f"Could not look for controllers:\n{exc}", parent=self.root)
            return
        if not found:
            messagebox.showinfo("Connected controllers", "Nothing found. Plug the wheel in and try again.", parent=self.root)
            return
        lines = [f"{name}   ({buttons} buttons)" for _i, name, buttons in found]
        want = self._wheel_name.get().strip()
        if want:
            lines.append("")
            lines.append(f"LMU buttons look for a name containing “{want}”.")
        messagebox.showinfo("Connected controllers", "\n".join(lines), parent=self.root)

    def _open_log(self) -> None:
        _open_path(str(log_path()))

    def _open_config(self) -> None:
        _open_path(str(config_dir()))

    def _tick(self) -> None:
        self._show_profile_notifications()
        host = self._host_snapshot()
        for name, var in self._enable_vars.items():
            enabled = bool(host["modules"][name]["enabled"])
            if var.get() != enabled:
                var.set(enabled)
            module = self.supervisor.by_name(name)
            self._paint_status(name, describe_status(module.status(), enabled))
        summary = overview_line(
            self.supervisor.lights.status(), self.supervisor.lights.enabled(),
            self.supervisor.ctrl.status(), self.supervisor.ctrl.enabled(),
            self.supervisor.media.status(), self.supervisor.media.enabled(),
            self.supervisor.tinypedal.status(), self.supervisor.tinypedal.enabled(),
            self.supervisor.crewchief.status(), self.supervisor.crewchief.enabled(),
        )
        status = self._profile_notice if time.monotonic() < self._profile_notice_until else summary
        if self.status_var.get() != status:
            self.status_var.set(status)
        side_shown = getattr(self, "_side_shown", {})
        for name, (dot, label) in self._side_lines.items():
            module = self.supervisor.by_name(name)
            enabled = bool(host["modules"][name]["enabled"])
            text = describe_status(module.status(), enabled)
            if text not in ("Running", "Off", "Not running", "Stopping…"):
                text = "Problem"
            color = GREEN if text == "Running" else MUTED if text != "Problem" else RED
            if side_shown.get(name) == (text, color):
                continue
            side_shown[name] = (text, color)
            dot.configure(fg_color=color)
            label.configure(text=text, text_color=color)
        self._side_shown = side_shown
        if self.tray is not None and getattr(self, "_tray_summary", None) != summary:
            self._tray_summary = summary
            self.tray.set_title("MOZA Uni — " + summary)
        self.root.after(500, self._tick)

    def _show_profile_notifications(self) -> None:
        while True:
            try:
                label = self._profile_notifications.get_nowait()
            except queue.Empty:
                return
            if self.tray is not None:
                self.tray.notify(
                    "Wheelbase profile loaded",
                    f"Loaded wheelbase, wheel, and pedal settings for {label}.",
                )
            else:
                self._profile_notice = f"Wheelbase profile loaded: {label}"
                self._profile_notice_until = time.monotonic() + 8.0

    def _host_snapshot(self) -> dict:
        path = hostconfig.host_path()
        try:
            stamp = path.stat().st_mtime_ns
        except OSError:
            stamp = None
        if stamp is not None and stamp == getattr(self, "_host_stamp", None) and getattr(self, "_host_cache", None):
            return self._host_cache
        host = hostconfig.load_host()
        self._host_stamp = stamp
        self._host_cache = host
        return host

    @staticmethod
    def _set_text(var: tk.StringVar, value) -> None:
        var.set("" if value is None else str(value))


class _Row:
    """One LMU binding, with only the inputs that binding actually uses."""

    def __init__(self, app: SettingsApp, parent, index: int, control: dict,
                 title: str, sentence: str, layer_names: list[str], hint: str, removable: bool = True) -> None:
        self.template = copy.deepcopy(control)
        self.inherited = None
        self.app = app
        self.index = index
        self.control_id = str(control.get("id") or "")
        self.title = title
        source = control.get("source") or {}
        mapping = control.get("map") if isinstance(control.get("map"), dict) else {}
        self.kind = str(source.get("type") or "button")
        self.control_type = str(control.get("type") or "button")
        self._source = source
        self._mapping = mapping
        frame = tk.Frame(parent, bg=CARD, highlightbackground=LINE, highlightthickness=1)
        frame.pack(fill="x", pady=(0, 8), ipadx=12, ipady=8)
        tk.Label(frame, text=title, bg=CARD, fg=TEXT, anchor="w", font=("Segoe UI", 13, "bold")).pack(anchor="w", padx=12, pady=(8, 0))
        tk.Label(frame, text=sentence, bg=CARD, fg=MUTED, anchor="w", justify="left", wraplength=700,
                 font=("Segoe UI", 10)).pack(anchor="w", padx=12, pady=(2, 6))
        self.button = tk.StringVar(value="" if mapping.get("button", source.get("button")) is None else str(mapping.get("button", source.get("button"))))
        dec_value = source.get("dec") if source.get("dec") is not None else mapping.get("dec")
        inc_value = source.get("inc") if source.get("inc") is not None else mapping.get("inc")
        self.dec = tk.StringVar(value="" if dec_value is None else str(dec_value))
        self.inc = tk.StringVar(value="" if inc_value is None else str(inc_value))
        self.positions = tk.StringVar()
        self.axis = tk.StringVar()
        self.zones = tk.StringVar()
        self.vk = tk.StringVar()
        self.position = tk.StringVar(value=str(mapping.get("position", 0)))
        direction = str(mapping.get("direction") or "both")
        self.direction = tk.StringVar(value="Lower" if direction == "dec" else "Higher")
        self._layer_vars: dict[str, tk.BooleanVar] = {}
        self._shift_ids: dict[str, str] = {}
        self._encoder_ids: dict[str, str] = {}
        self._click_ids: dict[str, str] = {}
        self.shift_pick = tk.StringVar()
        self.encoder_pick = tk.StringVar()
        self.click_pick = tk.StringVar()
        self.layer_pick = tk.StringVar()
        self._value_ids: dict[str, str] = {}
        self._layer_ids: dict[str, str] = {}
        saved_layer = str(mapping.get("layer") or "base")
        self.layer = tk.StringVar(value={"shift": "Shift", "encoder": "Rotary"}.get(saved_layer, "Base"))
        self.mapped = self.kind in ("button", "button_pair") or bool(mapping)
        if self.kind in ("positions", "axis", "key") and not mapping:
            self.mapped = False

        if not self.mapped:
            if self.kind == "positions":
                buttons = source.get("buttons") or []
                self.positions.set(", ".join(str(b) for b in buttons))
                self._line(frame, "Buttons, in order", self.positions, 24, "Add from wheel",
                           lambda: app._capture(self.positions, hint, label=title, append=True))
            elif self.kind == "axis":
                self._entry(frame, "Axis number", self.axis, source.get("axis"), title, listen=False)
                self.zones.set("" if source.get("zones") in (None, 0) else str(source.get("zones")))
                self._line(frame, "Steps", self.zones, 8, "", None)
            elif self.kind == "key":
                self.vk.set("" if source.get("vk") is None else str(source.get("vk")))
                self._line(frame, "Key", self.vk, 8, "Press the key", lambda: app._capture_key(self.vk, title))
            else:
                tk.Label(frame, text="This one is kept as saved.", bg=CARD, fg=MUTED, font=("Segoe UI", 10)).pack(anchor="w", padx=12)
        else:
            self.pair = self.control_type == "relative" or self.kind == "button_pair"
            if self.pair:
                how_names = ["Lower and higher", "Increment rotary", "Absolute rotary"]
                if str(mapping.get("type") or "") == "increment":
                    current = "Increment rotary"
                elif str(mapping.get("type") or "") == "absolute" or (
                    str(mapping.get("type") or "") == "encoder" and mapping.get("button") is None
                ):
                    current = "Absolute rotary"
                else:
                    current = "Lower and higher"
                how_label = "From the wheel"
            else:
                how_names = ["Base", "Shift", "Rotary"]
                current = {"direct": "Base", "shift": "Shift", "encoder": "Rotary"}.get(
                    str(mapping.get("type") or ""), "Base")
                how_label = "Layer"
            self.how = tk.StringVar(value=current if current in how_names else how_names[0])
            self._how_names = how_names
            how_row = tk.Frame(frame, bg=CARD)
            how_row.pack(fill="x", padx=12, pady=2)
            tk.Label(how_row, text=how_label, width=18, anchor="w", bg=CARD, fg=TEXT, font=("Segoe UI", 11)).pack(side="left")
            how_box = ttk.Combobox(how_row, values=how_names, textvariable=self.how, state="readonly",
                                   style="Uni.TCombobox", width=28)
            how_box.pack(side="left")
            how_box.bind("<<ComboboxSelected>>", lambda _event: self._show_how())
            self._how_slot = tk.Frame(frame, bg=CARD)
            self._how_slot.pack(fill="x", padx=12)
            self._show_how()

        if layer_names:
            chosen = control.get("layers")
            ticks = ctk.CTkFrame(frame, fg_color=CARD)
            ticks.pack(fill="x", pady=(8, 0))
            ctk.CTkLabel(ticks, text="Use it during", width=130, anchor="w", font=app.font_body, text_color=MUTED).pack(side="left")
            for name in layer_names:
                var = tk.BooleanVar(value=chosen is None or name in chosen)
                self._layer_vars[name] = var
                ctk.CTkCheckBox(
                    ticks, text=layer_label(name), variable=var, font=app.font_small,
                    fg_color=ORANGE, hover_color=ORANGE_HOVER, border_color="#5A5A5A",
                    checkmark_color="#111111", text_color=TEXT,
                ).pack(side="left", padx=(0, 14))
        if removable:
            self.app._ghost(frame, "Remove", lambda: self.app._remove_command(self.index), width=110).pack(anchor="w", pady=(8, 0))

    def _entry(self, parent, label: str, var: tk.StringVar, value, title: str, listen: bool = True) -> None:
        if var.get() == "" and value is not None:
            var.set(str(value))
        command = (lambda v=var, name=f"{title} — {label}": self.app._capture(v, self.app._wheel_name.get(), label=name)) if listen else None
        self._line(parent, label, var, 10, "Set from wheel" if listen else "", command)

    def _line(self, parent, label: str, var: tk.StringVar, width: int, button: str, command) -> None:
        row = tk.Frame(parent, bg=CARD)
        row.pack(fill="x", pady=2)
        tk.Label(row, text=label, width=18, anchor="w", bg=CARD, fg=TEXT, font=("Segoe UI", 11)).pack(side="left")
        ttk.Entry(row, textvariable=var, width=width, style="Uni.TEntry").pack(side="left")
        if button and command is not None:
            ttk.Button(row, text=button, command=command, style="Uni.TButton").pack(side="left", padx=(8, 0))

    def _show_how(self, _value: str = "") -> None:
        slot = self._how_slot
        for child in slot.winfo_children():
            child.destroy()
        how = self.how.get()
        mapping = self._mapping
        source = self._source
        if getattr(self, "pair", False):
            if how == "Increment rotary":
                self._choice(
                    slot, "Rotary", self.click_pick,
                    self.app.encoder_choices({"increment"}), mapping.get("encoder"), self._value_ids,
                )
            elif how == "Absolute rotary":
                self._choice(
                    slot, "Rotary", self.encoder_pick,
                    self.app.encoder_choices({"position"}), mapping.get("encoder"), self._value_ids,
                )
            else:
                lower, higher = ("Previous setup", "Next setup") if self.control_id == "layer_knob" else ("Lower", "Higher")
                self._entry(slot, lower, self.dec, None, self.title)
                self._entry(slot, higher, self.inc, None, self.title)
            self._layer_row(slot, mapping)
            return
        if how == "Shift":
            self._choice(slot, "Shift button", this.shift_pick, self.app.shift_choices(), mapping.get("shift"), self._shift_ids)
            self._entry(slot, "Button", self.button, None, self.title)
        elif how == "Rotary":
            self._choice(
                slot, "Rotary", self.layer_pick,
                self.app.encoder_choices({"position"}), mapping.get("encoder"), self._layer_ids,
            )
            self._line(slot, "Position", self.position, 8, "", None)
            self._entry(slot, "Button", self.button, None, self.title)
        else:
            self._entry(slot, "Button", self.button, None, self.title)

    def _layer_row(self, slot, mapping: dict) -> None:
        row = tk.Frame(slot, bg=CARD)
        row.pack(fill="x", pady=2)
        tk.Label(row, text="Layer", width=18, anchor="w", bg=CARD, fg=TEXT, font=("Segoe UI", 11)).pack(side="left")
        layer_box = ttk.Combobox(
            row, values=["Base", "Shift", "Rotary"], textvariable=self.layer, state="readonly",
            style="Uni.TCombobox", width=28,
        )
        layer_box.pack(side="left")
        layer_box.bind("<<ComboboxSelected>>", lambda _event: self._show_how())
        if self.layer.get() == "Shift":
            self._choice(slot, "Shift button", self.shift_pick, self.app.shift_choices(), mapping.get("shift"), self._shift_ids)
        elif self.layer.get() == "Rotary":
            self._choice(
                slot, "Rotary", self.layer_pick,
                self.app.encoder_choices({"position"}), mapping.get("layer_encoder"), self._layer_ids,
            )
            self._line(slot, "Position", self.position, 8, "", None)

    def _choice(self, parent, label: str, var: tk.StringVar, pairs: list[tuple[str, str]],
                current, store: dict[str, str]) -> None:
        store.clear()
        store.update({text: key for text, key in pairs})
        labels = [text for text, _key in pairs] or ["None yet"]
        if var.get() not in labels:
            picked = labels[0]
            for text, key in pairs:
                if current in (text, key):
                    picked = text
                    break
            var.set(picked)
        row = tk.Frame(parent, bg=CARD)
        row.pack(fill="x", pady=2)
        tk.Label(row, text=label, width=18, anchor="w", bg=CARD, fg=TEXT, font=("Segoe UI", 11)).pack(side="left")
        ttk.Combobox(row, values=labels, textvariable=var, state="readonly", style="Uni.TCombobox", width=28).pack(side="left")

    def _with_layer(self, payload: dict) -> dict:
        chosen = self.layer.get()
        if chosen == "Shift":
            shift = self._shift_ids.get(self.shift_pick.get())
            if not shift:
                raise ValueError(f"{self.title} needs a shift button. Add one under Wheel inputs.")
            payload["layer"] = "shift"
            payload["shift"] = shift
        elif chosen == "Rotary":
            encoder = self._layer_ids.get(self.layer_pick.get())
            if not encoder:
                raise ValueError(f"{self.title} needs an absolute rotary for the layer.")
            position = optional_int_text(self.position.get(), f"{self.title} position")
            payload["layer"] = "encoder"
            payload["layer_encoder"] = encoder
            payload["position"] = 0 if position is None else position
        else:
            payload["layer"] = "base"
        return payload

    def produce(self) -> dict:
        out = copy.deepcopy(self.template)
        self.write(out)
        out.pop("layers", None)
        return out

    def write(self, control: dict) -> None:
        source = control.setdefault("source", {})
        if self.mapped:
            how = self.how.get()
            if how == "Lower and higher" and self.layer.get() == "Base":
                control.pop("map", None)
                source.clear()
                source["type"] = "button_pair"
                source["dec"] = optional_int_text(self.dec.get(), f"{self.title} lower")
                source["inc"] = optional_int_text(self.inc.get(), f"{self.title} higher")
            elif how == "Lower and higher":
                control["map"] = self._with_layer({
                    "type": "pair",
                    "dec": optional_int_text(self.dec.get(), f"{self.title} lower"),
                    "inc": optional_int_text(self.inc.get(), f"{self.title} higher"),
                })
                source.clear()
                source["type"] = "button"
                source["button"] = None
            elif how == "Increment rotary":
                encoder = self._value_ids.get(self.click_pick.get())
                if not encoder:
                    raise ValueError(f"{self.title} needs a rotary set to Increment.")
                control["map"] = self._with_layer({
                    "type": "increment", "encoder": encoder, "direction": "both",
                })
                source.clear()
                source["type"] = "button"
                source["button"] = None
            elif how == "Absolute rotary":
                encoder = self._value_ids.get(self.encoder_pick.get())
                if not encoder:
                    raise ValueError(f"{self.title} needs a rotary set to Absolute.")
                control["map"] = self._with_layer({"type": "absolute", "encoder": encoder})
                source.clear()
                source["type"] = "button"
                source["button"] = None
            elif how == "Shift":
                shift = self._shift_ids.get(self.shift_pick.get())
                if not shift:
                    raise ValueError(f"{self.title} needs a shift button. Add one under Wheel inputs.")
                control["map"] = {
                    "type": "shift", "shift": shift,
                    "button": optional_int_text(self.button.get(), self.title),
                }
                source.clear()
                source["type"] = "button"
                source["button"] = None
            elif how == "Rotary":
                encoder = self._layer_ids.get(self.layer_pick.get())
                if not encoder:
                    raise ValueError(f"{self.title} needs a rotary set to Absolute.")
                position = optional_int_text(self.position.get(), f"{self.title} position")
                control["map"] = {
                    "type": "encoder", "encoder": encoder,
                    "position": 0 if position is None else position,
                    "button": optional_int_text(self.button.get(), self.title),
                }
                source.clear()
                source["type"] = "button"
                source["button"] = None
            else:
                button = optional_int_text(self.button.get(), self.title)
                control["map"] = {"type": "direct", "button": button}
                source.clear()
                source["type"] = "button"
                source["button"] = button
        elif self.kind == "positions":
            text = self.positions.get().strip()
            if not text:
                source["buttons"] = []
            else:
                try:
                    source["buttons"] = [int(part.strip(), 10) for part in text.split(",") if part.strip()]
                except ValueError as exc:
                    raise ValueError(f"{self.title}: button numbers, separated by commas.") from exc
        elif self.kind == "axis":
            source["axis"] = optional_int_text(self.axis.get(), self.title)
            zones = self.zones.get().strip()
            try:
                source["zones"] = int(zones, 10) if zones else 0
            except ValueError as exc:
                raise ValueError(f"{self.title}: steps must be a whole number.") from exc
        elif self.kind == "key":
            source["vk"] = optional_int_text(self.vk.get(), self.title)
        selected = [name for name, var in self._layer_vars.items() if var.get()]
        if not self._layer_vars:
            return
        if not selected:
            raise ValueError(f"{self.title} is ticked off for every setup, so it can never fire. Tick at least one.")
        if len(selected) == len(self._layer_vars):
            control.pop("layers", None)
        else:
            control["layers"] = selected


def _same_inputs(left: dict, right: dict) -> bool:
    def norm(raw: dict) -> str:
        shifts = []
        for item in raw.get("shifts") or []:
            if isinstance(item, dict):
                shifts.append((str(item.get("id") or ""), item.get("button")))
        encoders = []
        for item in raw.get("encoders") or []:
            if isinstance(item, dict):
                mode = str(item.get("mode") or "increment")
                if mode == "shift":
                    mode = "position"
                encoders.append((
                    str(item.get("id") or ""), item.get("dec"), item.get("inc"), mode,
                    item.get("positions"), list(item.get("buttons") or []),
                ))
        return json.dumps({"shifts": shifts, "encoders": encoders}, sort_keys=True)
    return norm(left) == norm(right)


def quiet_slider(slider) -> None:
    """The mouse wheel scrolls the page. It does not change the slider."""
    try:
        slider.configure(scroll_step=0)
    except Exception:
        return
    slider.bind("<MouseWheel>", _scroll_ancestor)
    slider.bind("<Button-4>", _scroll_ancestor)
    slider.bind("<Button-5>", _scroll_ancestor)


def _scroll_ancestor(event):
    widget = event.widget
    while widget is not None:
        master = getattr(widget, "master", None)
        if isinstance(master, tk.Canvas):
            try:
                command = str(master.cget("yscrollcommand") or "")
            except tk.TclError:
                command = ""
            if command:
                delta = getattr(event, "delta", 0) or 0
                if delta:
                    master.yview_scroll(-1 if delta > 0 else 1, "units")
                elif getattr(event, "num", None) == 4:
                    master.yview_scroll(-1, "units")
                elif getattr(event, "num", None) == 5:
                    master.yview_scroll(1, "units")
                return "break"
        widget = master
    return "break"


_CREWCHIEF_GROUPS = (
    ("Cars", (
        ("cars", "Cars alongside", "Left, right, still there, and clear."),
        ("three_wide", "Three wide", "Call it when there is a car on both sides."),
        ("names", "Driver names", "Say the name of the car ahead when it changes."),
    )),
    ("Voice commands", (
        ("commands", "Listen",
         "CrewChief's own phrases. Can you hear me. How's my fuel. What's my position. "
         "Damage report. How are my tire temps. What's my last lap time. How long's left. "
         "Spot. Don't spot. Keep quiet. Keep me informed."),
    )),
    ("Messages", (
        ("flags", "Flags", "Blue, local yellow, and full-course yellow."),
        ("fuel", "Fuel", "Laps of fuel left, the litres, and virtual energy."),
        ("damage", "Damage", "Impacts, punctures, and a missing wheel."),
        ("engine", "Engine", "Hot oil, hot water, and a stall."),
        ("tyres", "Tyres", "Cold tyres and a tyre that is cooking."),
        ("brakes", "Brakes", "Brakes that are cooking, and brakes that have gone cold."),
        ("wear", "Tyre wear", "A tyre that is worn down."),
        ("laps", "Laps", "Green, two to go, last lap, and a personal best."),
        ("position", "Position", "Leading, a pass, and being passed."),
        ("pits", "Pit stop", "Box when a stop is requested."),
        ("penalties", "Penalties", "A new penalty, a deleted lap, and cutting the track."),
        ("conditions", "Conditions", "Rain and the track temperature."),
        ("race_time", "Race time", "Twenty, ten, five, two, and one minute left."),
        ("battery", "Battery", "Charge falling through the warnings."),
        ("aids", "Overtaking aids", "DRS and push-to-pass becoming available."),
        ("gaps", "Gaps", "The gap ahead and the gap behind, in seconds."),
        ("multiclass", "Multiclass", "A faster class closing from behind."),
        ("push", "Push", "A win or a podium that is close."),
        ("pearls", "Pearls of wisdom", "An occasional comment between the calls."),
    )),
)


def _crewchief_file(name: str):
    import importlib.util
    from pathlib import Path

    path = Path(__file__).resolve().parents[1] / "modules" / "crewchief" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(f"moza_crewchief_{name}", path)
    if spec is None or spec.loader is None:
        raise ImportError(name)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _unique_control_id(controls: list, base: str) -> str:
    used = {str(item.get("id") or "") for item in controls if isinstance(item, dict)}
    if base not in used:
        return base
    number = 2
    while f"{base}_{number}" in used:
        number += 1
    return f"{base}_{number}"


def _plain_errors(errors: list[str]) -> str:
    return "These settings don't hang together:\n\n" + "\n".join(errors)


def _open_reader(hint: str):
    ensure_import_paths()
    try:
        from mozactrl.wheel import WheelReader
    except Exception:
        return None
    reader = WheelReader(hint or "")
    if hint and reader.open():
        return reader
    try:
        found = reader.list_devices()
    except Exception:
        reader.close()
        return None
    pick = None
    low_hint = (hint or "").lower()
    for index, name, _buttons in found:
        low = name.lower()
        if (low_hint and low_hint in low) or any(key in low for key in ("moza", "r3", "wheel")):
            pick = index
            break
    if pick is None and found:
        pick = found[0][0]
    if pick is None:
        reader.close()
        return None
    chosen = WheelReader("", index=pick)
    if chosen.open():
        reader.close()
        return chosen
    reader.close()
    return None


def _open_path(path: str) -> None:
    try:
        if not os.path.exists(path):
            if path.lower().endswith(".log"):
                open(path, "a", encoding="utf-8").close()
            else:
                os.makedirs(path, exist_ok=True)
        os.startfile(path)  # type: ignore[attr-defined]
    except Exception:
        pass
