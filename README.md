# SC MFD

Turns the **WINCTRL CarrierAce MFD** (the one with the USB instrument display) into a working Star Citizen panel. The
buttons around the screen press your keybinds, and the screen shows what's worth a glance in flight: warnings, systems
that are off, gear and VTOL, hits and missile locks, where you are. You lay the panels out yourself in a browser
editor with a live preview.

<p align="center">
  <img src="docs/demo.gif" width="420" alt="The MFD's screen linking to a ship as you sit down, the landing gear moving, a second press to switch weapons off, the remote turret menu, a hit, a missile warning, the warnings list, and the ship powering down">
</p>

This is an unofficial project. It isn't connected to Cloud Imperium Games, Roberts Space Industries or WINCTRL.

> [!NOTE]
> **Star Citizen 5.0:** SC MFD works in the live PU. On the current 5.0 PTU the game doesn't send its telemetry, so
> there's no ship data to show there. If telemetry is in the 5.0 release, SC MFD will likely need an update when it
> launches.

## What you need

- The MFD, with **both** USB cables plugged in. One is for the buttons, the other for the screen.
- [DisplayLink's Windows driver](https://www.synaptics.com/products/displaylink-graphics/downloads/windows) for the
  screen. Once it's installed, the screen shows up in Windows as a 768 x 1024 display.
- Windows 10 or 11, and Star Citizen.

For now it's made for one CarrierAce MFD. Other MFDs, and two or more at once, aren't supported yet.

`SC-MFD.exe` is a single file. There's nothing to install.

## Getting started

1. Download `SC-MFD.exe` from the [latest release](../../releases/latest) and give it a folder of its own, such as
   `Documents\SC MFD`. It keeps your panels and settings in a `my-setup` folder beside it.
2. Run it. It lives in the tray, by the clock. It isn't signed, so the first time Windows may say "Windows protected
   your PC": choose **More info**, then **Run anyway**. If it can't find the MFD's screen, a notification says so and
   it waits in the tray until the screen appears. If DisplayLink's driver ever stops the screen, it tells you that
   too: unplugging the screen's cable and plugging it back in usually brings it back.
3. Right-click the tray icon and choose **Open the editor**.
4. In the editor, open **Settings** and work down the **Setup** list. The one that matters most is telemetry: press
   **Switch it on**, then close the RSI Launcher completely and start it again. Without it, the game sends no ship data.
5. Check the keys. Switch position 1 comes with an example panel that uses my keybinds, and yours will be different.
   The **Keys** tab lists every button's keys in one place.
6. Turn on **Start with Windows** if you want it there every time.

The buttons are already mapped and the screen calibrated, since every CarrierAce is built the same. If a button does
the wrong thing, press **MENU**, then **MAP** on the MFD. If the labels don't line up with the buttons, use **MENU**,
then **CAL**.

## On the MFD

| Control | What it does |
|---|---|
| **1/2/3 switch** | Shows that position's panel |
| **SYM** | The next or previous panel on this position |
| **MENU** | Your panels, plus TEST, CAL, MAP, EDITOR and EXIT. Press a panel to open it, or hold it for a second to put it on the position you're on. |
| **BRT knob** | Brightness. Push it to turn the MFD off and on. |
| **DAY/NGT** | The button lights, brighter or dimmer |
| **CONT** | The screen's glow |

MENU also shows how things stand: whether the game is running and which ship you're in, whether the MFD is connected,
brightness, what's left on the Setup list, and whether a newer version is out.

A few things worth knowing:

- Buttons only send keys while Star Citizen is the window in front.
- EJECT needs two presses. So does switching a system off.
- During a missile warning, MENU's button becomes **MISL CLR**.
- Gear, VTOL and wing-fold buttons blink amber while they're moving.
- When the panel changes, anything held is let go, and the new buttons ignore presses for a quarter of a second, so a
  late press can't land on the wrong button.

## The editor

It runs on your own PC, in your browser. It works offline, it can't send keys to the game, and it closes itself about
ten minutes after you close the page. Click any button on the picture of the MFD to edit it.

<p align="center">
  <img src="docs/editor.png" alt="The editor: the picture of the MFD with its live preview, the list of situations beside it, and the Button tab editing GEAR, where a tap is the landing gear and holding it is auto land">
</p>

| Tab | What it's for |
|---|---|
| **Button** | A button's words, keys, type, status light and color. Add a preset, or build your own. |
| **Keys** | Every button's keys in one list |
| **Panels** | Add, copy, delete or restore panels, set up [panels that change by themselves](#panels-that-change-by-themselves), and [back up](#updating-and-backups) your setup |
| **Widgets** | What's in the middle of the screen. Drag them on the preview to arrange them. |
| **Style**, **Colors**, **Groups** | How it all looks, including your own color sets |
| **Other controls** | Give DAY/NGT, SYM, CONT or GAIN a different job |
| **Settings** | The app's own settings, and the Setup list |

Beside the preview is a list of situations (gear moving, a hit, a missile, quantum travel and so on) so you can see how
a panel behaves without flying. **Try buttons** lets you press them and see what would be sent. **Show on MFD** puts
the preview on the real screen while you edit; it only works while Star Citizen isn't running, and nothing is sent to
the game.

Changes show straight away. **Save** keeps them, and unsaved changes survive a crash. "Things to check" points out
problems such as duplicate keys or labels that overlap.

### Button types

| Type | What it does |
|---|---|
| **Press** | Sends its keys once |
| **Tap or hold** | A tap sends the keys, and holding keeps them down. Good for power, where a tap is one pip and holding is all of them. |
| **Press twice** | Asks for a second press, always or only when turning something off |
| **Menu** | Each press moves to the next choice, and the one you stop on is sent. Remote turrets 1 to 3, for example. |
| **Opens a panel** | Jumps to another of your panels. Nothing is sent. |
| **Stopwatch** | Starts and stops the stopwatch widget. Hold it to reset. |

Tap or hold has one extra tick box, for keys where holding is a *different* command in the game. With it on, nothing
is sent until you let go (a tap) or have held for half a second (a hold, with no tap first). GEAR on the example panel
works this way: a tap is the landing gear, and holding it is auto land, since both are `N` with the usual keybinds.

### Panels and the switch

You can keep up to 30 panels, and put up to 10 on each switch position. Swap them whenever you like, in the editor or
from MENU on the MFD. A panel you take off the switch stays in your library, and deleted panels can be put back from
**Recently deleted**.

### Panels that change by themselves

Each switch position can pick a panel for what you're doing: on foot, in any ship, in the pilot or gunner seat, or in
particular ships. Ships are matched by name or part of it, so `MOLE, PROSPECTOR, ROC` covers your mining ships and
`DRAKE` covers anything Drake makes.

The most specific match wins. If you choose a panel yourself with SYM or MENU, it stays until what you're doing
changes. This needs the game's telemetry, and you can switch it all off in Settings.

### Widgets

Everything in the middle of the screen is a widget. There are three areas (top, middle, bottom), and most widgets come
in three sizes.

| Widget | What it shows |
|---|---|
| **Ship name** | The ship you're in |
| **Warnings** | Only what needs attention: cautions, systems that are off, low hydrogen, flight assists that aren't how you usually fly, and open or unlocked doors if the game reports them |
| **Caution lights**, **Power**, **Flight modes** | Everything, not just the problems |
| **Flight data**, **Heading** | Speed, vertical speed, G, and a heading tape |
| **Hydrogen**, **Boost** | A bar that turns amber, then red |
| **Location**, **Zone and air** | Who's in charge here, armistice, monitored space, air and temperature |
| **Health and oxygen** | Works on foot too |
| **Exec hangar** | Whether it's open, the countdown, and when it next opens and closes on your PC's clock |
| **Server** | Your region, and how long you've been on |
| **Stopwatch**, **Note** | A timer, and up to three notes of your own |

Widgets can't overlap, and one that doesn't fit is refused with the reason. If the warnings don't all fit, the most
important stay and it tells you how many more there are.

## Alerts

HIT and missile warnings are only ever the border of the screen. They're meant to be read out of the corner of your
eye: a hit is red and sudden, a missile is orange and keeps going. A missile warning always wins, so hits don't show
until it ends or you clear it.

You can pick how each one looks in Settings, and try them there:

- **HIT:** Strike (the default), Blink, Double tap or Corners
- **Missile:** Spin (the default), Fade, Crawl or Closing in

The button lights can follow along. They're a single backlight, so they flash and fade but can't move around.

## Effects

Small touches that make the MFD feel like part of the ship. Each can be switched off, and any button press ends one.

- **Sitting down** brings the panel in with DATA LINK and the ship's name. There are five styles: Name plate (the
  default), Scan line, Handshake, Tune in and Decode.
- **Not in front:** the labels and lights dim while the game isn't the active window.
- **Ship power:** the picture collapses like an old CRT when you power down, and warms back up.
- **Death:** static, then a dim screen until you respawn.
- **EJECT:** SIGNAL LOST for a few seconds, but only once the game says you've actually left the ship.

## Other settings

Also in the Settings tab: the screen's backlight and the button lights, a 12 or 24-hour clock, button sounds (five
styles, or off), the startup animation, Start with Windows, and whether the MFD turns itself on and off with the game.
When the game closes, the picture collapses like an old CRT and the MFD powers down. You can have it wait a few minutes
instead.

## Telemetry

Most of what's on screen comes from the game's own telemetry, which it only sends to programs on your PC, and only
when an environment variable switches it on. The **Switch it on** button in Setup does this for you. To do it by hand:

1. In the Start menu, search for **Edit environment variables for your account**.
2. Under **User variables**, add `GRPC_CLIENT_SERVER_ENABLED` with the value `true`.
3. Close the RSI Launcher completely, tray icon included, then start it and the game again.

Sit in a ship and the Setup list should say **Ship data is arriving**. In the game's menus there's no ship data yet,
which is normal.

The game doesn't report everything. There's nothing usable for altitude, quantum fuel, docking, or missile and ammo
counts, so the MFD doesn't show them. It only shows what the game actually says.

## What goes online

Three small things, all from the MFD app and never the editor. You can switch each one off in Settings.

- **The ship list.** The game names ships by class (`RSI_Zeus_CL`), so the app carries a list of proper names and
  ejection seats from the [Star Citizen Wiki](https://star-citizen.wiki). It checks this project's GitHub for a newer
  copy once a day. The list is only a hint: a ship that isn't on it works the same as ever.
- **Update checks.** Once a day it asks GitHub whether there's a newer release, and tells you in the tray menu, on
  MENU and in Settings. Nothing is downloaded or installed.
- **Exec hangar timings.** The exec hangar widget works out the hangar's cycle the same way as Xyxyll's
  [exec.xyxyll.com](https://exec.xyxyll.com), and downloads the site's timings every six hours, because they shift
  when a patch comes out. Switched off, it keeps using the last timings it has.

All three are the same request for everyone, so nothing about you or your ship is sent.

## Updating and backups

To update, exit the app from the tray menu, replace `SC-MFD.exe` with the new one, and run it. A new version doesn't
touch your panels or settings.

For a backup, the **Panels** tab can save your whole setup to one file and restore it later. It leaves out anything
specific to one PC, so it works on another machine. Restoring keeps what you had first, in `my-setup\older`. Copying
the whole `my-setup` folder works too.

## Your files

Everything of yours is in `my-setup\`, next to the program.

| File | What it is |
|---|---|
| `panels\` | Your panels, one file each |
| `switch.json`, `auto.json` | Which panels are on each switch position, and which ones change by themselves |
| `controls.json`, `colors.json` | The other controls, and your color sets |
| `older\` | The last 20 saved versions of each panel, plus deleted panels |
| `drafts\` | Changes you haven't saved yet |
| `config.json`, `state.json` | The app's settings, and what it was showing last |
| `scmfd.log`, `editor.log` | What each program did last time it ran. Start here if something looks wrong. |

## Safety

- The editor can't send keys. Its preview swaps the key sender for one that only writes down what it would send.
- The editor's page only answers on your own PC, at an address with a new random key each time it starts.
- A panel file holds settings, never code. What a button does is part of the app, so a panel can't change it.

## For developers

```
py -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\pythonw -m scmfd
```

Without the MFD, add `--window` to see it in a window. `python -m scmfd.editor` opens the editor on its own. Your files go in `my-setup` in this folder.

```
python tests/run_all.py
```

That runs every test, in about five minutes. Each file in `tests/` also runs on its own. They use temporary folders
and stand-ins for the MFD. Run `test_start.py` after changing how the app starts, because it's the only one that starts
the whole thing.

```
.venv\Scripts\pip install -r packaging\requirements-build.txt
.venv\Scripts\python -m PyInstaller packaging\sc-mfd.spec
```

The program lands in `dist\`. Pushing a tag such as `v1.0.0` makes GitHub run the tests, build `SC-MFD.exe`, check
that it starts and put it on a release.

Where things are:

| Path | What's there |
|---|---|
| `scmfd/app.py`, `pages.py` | The MFD app, and what each page draws |
| `scmfd/editor.py`, `web/` | The editor's server, and its page |
| `scmfd/panel.py`, `presets.json` | The panel format, presets and your files |
| `scmfd/telemetry.py`, `situation.py` | Reading the game, and working out what you're doing |
| `scmfd/widgets.py`, `layout.py` | Widgets, and where they go |
| `scmfd/alerts.py`, `effects.py` | Alert styles and effects |
| `packaging/` | How the exe is built, and the scripts that refresh the example panel and the ship list |
