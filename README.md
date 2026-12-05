# MOZA Uni

One tray program for the two MOZA tools:

- **Lights** is `moza-lights`. It owns the wheel's COM port, drives the KS LEDs, and keeps the base session awake. MOZA Pit House has to be closed.
- **Controls** is `moza-ctrl`. It reads the wheel buttons and feeds a vJoy device for Le Mans Ultimate. It never opens the COM port.

Either module can be switched off from the tray or from the settings window. The other one keeps running. Closing the window leaves the program in the tray; **Quit** stops both modules and exits.

While you run this from source it imports the live `moza-lights` and `moza-ctrl` folders next to it, so `led_logic.py` is still the file you edit. Restart the Lights module from the window to pick up that file. The single exe is a snapshot of both projects at the moment you build it.

## Run

```powershell
pip install -r requirements.txt
python -m mozauni
```

Or double-click `moza-uni.bat` for a windowless launch. Settings open on the first run. After that, the "Show this window when MOZA Uni starts" checkbox decides.

Config lives in `config\`:

- `host.json` — which modules are on
- `lights.json` — the old moza-lights `config.json`
- `ctrl.json` — the moza-ctrl config

The first launch copies these next to `moza-uni.exe` when you run the frozen build. Brightness and shift-kick changes made on the wheel still write `lights.json`.

`config\ctrl.json` starts from the moza-ctrl example, so its wheel buttons are blank until you set them on the Controls tab. **Check LMU bindings** prints what a write would change. **Write LMU bindings** updates `direct input.json` while the game is closed.

## Single exe

```powershell
pip install pyinstaller
.\build.ps1
```

`dist\moza-uni.exe` is the whole app: tray, settings, both modules. vJoy still has to be installed on the machine. The vJoy device has to be enabled, and nothing else (SimHub's control mapper, a second copy of moza-ctrl) can be feeding it.

Safe FFB is read before either module opens the joystick. Change that checkbox, apply, and both modules restart. Quit and start MOZA Uni again if a module was already holding the joystick when you change it.
