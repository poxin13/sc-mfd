# SC MFD

A Star Citizen display for the **WINCTRL CarrierAce MFD 1.0 + USB 3.0 Instrument Display**. Its buttons press keys in
the game, and its screen shows what needs your attention: cautions, systems that are off, gear and VTOL, alerts, where
you are and the exec hangar. You design the panels in your browser, with a live preview. This is an unofficial project,
and isn't connected to Cloud Imperium Games, Roberts Space Industries or WINCTRL.

## What you need

- **The MFD**, with both of its USB cables plugged in: one is for its buttons, the other for its screen.
- **The driver for its screen.** The screen is a DisplayLink USB display, and Windows needs DisplayLink's driver to use
  it: **DisplayLink USB Graphics Software for Windows**, from
  [synaptics.com/products/displaylink-graphics/downloads/windows](https://www.synaptics.com/products/displaylink-graphics/downloads/windows)
  (Windows 10 and 11). Once it's installed, the screen shows up in Windows' display settings as a 768 x 1024 display.
- **Windows 10 or 11**, and **Star Citizen**.

That's all: **SC-MFD.exe** is one program, with nothing else to install.

## Getting started

1. **Download `SC-MFD.exe`** from the [latest release](../../releases/latest), and put it in a folder of its own that
   you can write to, such as `Documents\SC MFD`. Your settings and panels are kept in a `my-setup` folder next to it.
2. **Run it.** It starts in the tray (the icon by the clock). The program isn't signed, so the first time Windows may
   say "Windows protected your PC": choose **More info**, then **Run anyway**.
3. **Open the editor** from the tray icon's menu: **Open the editor (panels and settings)**.
4. In the editor's **Settings** tab, look at **Setup**:
   - **Telemetry:** the game only sends ship data (power, shields, gear, fuel and more) when it's switched on. Press
     **Switch it on**, then close the RSI Launcher and start it again. See
     [Star Citizen's telemetry](#star-citizens-telemetry) to do it yourself instead.
   - **Game.log:** usually found by itself. If it isn't, enter where Star Citizen is installed, such as
     `C:\Program Files\Roberts Space Industries\StarCitizen\LIVE`.
   - **The MFD:** its buttons and screen should both say they're connected.
5. Turn on **Start with Windows** in the same tab, so it's always there.
6. **Check the keys.** Switch position 1 has an example panel, with keys from one player's Star Citizen binds. In the
   editor, choose each button and make sure its keys match yours. Positions 2 and 3 start blank.

The MFD's buttons are already mapped and its screen calibrated, because every CarrierAce MFD is the same. If a button
does the wrong thing, map them again on the MFD with **MENU**, then **MAP**. If the labels don't line up with the
buttons, use **MENU**, then **CAL**.

## The editor

It works offline, and closes by itself about 10 minutes after you close the page. It can't send keys to the game.

| Part | What you can do |
|---|---|
| **Your panels** | Above the preview, on the MFD's 1/2/3 switch. Click one to edit it, **⇄** to swap it, or **+** to add another. See [Your panels and the switch](#your-panels-and-the-switch). |
| **Edit buttons** | Click a button, or its words on the screen. Change its words, message, keys, type, status light, color and arrow style. Add a preset to an empty button, or make your own. |
| **Show it** | Plays what the selected button does. You can keep editing while it plays. |
| **Try buttons** | Press and hold the buttons. A made-up ship reacts, and you can see what the MFD would send. |
| **Panels** | Name, copy or delete a panel, add a new one, or put back a deleted one |
| **Widgets** | What's in the middle of the screen. [Drag them on the preview](#widgets), or use the arrows. |
| **Style** | How + and -, button marks and groups look. Each picture is drawn by the app. |
| **Colors** | Built-in and [your own color sets](#your-own-color-sets), plus preview-only glow and brightness |
| **Groups** | Which buttons belong together, on any side |
| **Settings** | The MFD app's own settings, and Setup. See [Settings](#settings). |
| **Beside the preview** | 20 situations, such as gear and VTOL moving, EJECT, HIT, missile, NAV mode, quantum travel, and each [effect](#effects) |
| **Show on MFD** | Shows the preview on the MFD too. See [Show on MFD](#show-on-mfd). |

Every change shows straight away. **Save** keeps it, **Undo** and **Redo** step through changes, and **Discard** goes
back to the last saved version. Each panel has its own, and an amber dot means it has unsaved changes. **Save all**
saves every panel. Unsaved changes come back next time, even after a crash. "Things to check" points out problems such
as duplicate keys, labels that overlap or run into a widget, colors that are hard to read, or a panel without warnings.

### Your panels and the switch

You can save up to **30 panels**, and choose which ones are on each position of the MFD's 1/2/3 switch. An example
panel starts on **1**, with blank ones on **2** and **3**. New panels can be blank, a copy of another one, the panel you
started with, or the usual layout without keys.

**You can swap panels at any time**, and it's saved straight away. A panel that's taken off the switch stays in your
library. A position can have up to 10 panels, and a panel can be on more than one position. Each position always has
at least one.

| On the MFD | What it does |
|---|---|
| **1/2/3 switch** | Shows that position's panel. Each position remembers the last one you used. |
| **SYM** | The next or previous panel on this position. From another page, or a panel you opened, it goes back to this position's panel. |
| **MENU, then press a panel** | Opens it, until you move the switch or use SYM |
| **MENU, then hold a panel** (about a second) | Puts it on the position you're on, instead of the one that's there now. This works in game too. |
| **A button that opens a panel** | Opens that panel. It's lit while that panel is showing. |

- **Nothing carries over when the panel changes.** Keys being held are let go, and prompts and menus are cancelled, so
  EJECT always asks again. **For the first quarter of a second, the new panel's buttons do nothing**, in case you were
  still pressing one on the last panel. MENU and MISL CLR always work.
- **Panels only change by themselves if you've set a position to**, as below, or if you swap or delete the one that's
  showing, such as in the editor.
- **A button that opens a panel never sends anything**, so it works on foot and while the game isn't active.
- **Buttons that Star Citizen reads itself, such as Repair all, work on every panel**, even blank ones, because the
  game sees the MFD's buttons directly. "Things to check" tells you if you use one for something else.
- **Deleted panels can be put back** from **Recently deleted**, with any unsaved changes. A new panel never gets a
  deleted one's ID, so a button can't open the wrong panel.
- **Use on every panel** copies a panel's colors or style to all the others. You can undo it, and you still need to save.

### Panels that change by themselves

Each switch position can show a panel by itself for what you're doing in the game: say an on-foot panel when you get
up, your ship panel when you sit down, and a mining panel in a MOLE or a Prospector. In the editor's **Panels** tab,
under **Changes by itself**, each position has one dropdown for each situation:

| Situation | When |
|---|---|
| **On foot** | On foot or in EVA, inside a ship or out (the game doesn't say which) |
| **In a ship** | Seated in any ship, in any seat |
| **Pilot seat**, **Gunner seat** | That kind of seat, in any ship. The MOLE's mining turrets are gunner seats. Leave them as "Same as in a ship" if they don't need their own panel. |
| **In a particular ship** | One or more ships, by name or part of it, with commas between: `MOLE, PROSPECTOR, ROC` for your mining ships. Each word only has to start a word of the ship's name, as the game gives it, so `PROSP` is the MISC PROSPECTOR and `DRAKE` is any Drake ship. It can be for any seat, or just the pilot or gunner seat. Ships you've sat in are suggested. Up to 8 for each position, with up to 6 names each. |

- **Any ship works, even one that's new to the game:** it's only ever matched by the name the game gives it, so
  there's nothing to update. Add a new ship's name to a list when you start flying it.
- **Each situation has one panel**, and one panel can have several situations. Choosing a panel that isn't on that
  position yet puts it on it too. It's saved straight away.
- **The most particular situation that fits wins:** a ship and seat, then a ship, then a kind of seat, then any seat.
  If nothing fits, the panel that's showing stays. A position with nothing chosen works as before.
- **The 1/2/3 switch picks which set applies,** because the app can't move it. Moving it shows that position's panel
  for what you're doing straight away. So position 1 could change by itself and position 2 not.
- **You always win:** a panel you choose with SYM or MENU stays until what you're doing changes. It never changes while
  you're holding a button, PRESS AGAIN or the turret menu is up, in MENU, during Show on MFD, SIGNAL LOST or after you
  die: it waits until that's over. Sitting down, the new panel is what DATA LINK brings in.
- **It needs the game's [telemetry](#star-citizens-telemetry),** and only goes by what the game says clearly. You can
  switch it all off in **Settings**. `scmfd.log` has an `auto panel` line for each change, saying why.

### Widgets

Everything in the middle of the screen is a widget, in one of three areas: **top**, **middle** and **bottom**. Drag one
on the preview and the others move as you drag. A whole drag is one Undo, unless you stop partway for more than a
second and a half. Most widgets can be small, normal or large.

| Widget | What it shows | Settings |
|---|---|---|
| **Ship name** | The ship you're flying | |
| **Warnings** (middle only) | Cautions, systems that are off, low hydrogen, and flight assists that aren't how you usually have them. It uses any spare room. | Which assists are usually on |
| **Caution lights**, **Power**, **Flight modes** | All of them, not just problems | |
| **Flight data** | Speed, vertical speed and G | Which to show |
| **Heading** | Your heading on a moving scale | |
| **Hydrogen**, **Boost** | A bar that turns amber, then red, when low | |
| **Location** | Who's in charge here, and LANDED | |
| **Zone and air** | Armistice, monitored space, air and temperature | Which to show |
| **Health and oxygen** | Works on foot too | Which to show |
| **Exec hangar** | Whether it's open, and its countdown | Its five lights, and when the countdown turns amber |
| **Server** | Your server's region, and how long you've been on it | Which to show |
| **Stopwatch** | Started and stopped by a [stopwatch button](#stopwatch-button) | |
| **Note** (up to 3) | Your own words, on 1 or 2 lines | Words and color |

- **Widgets can't overlap.** Each one stays in its own space, whatever the game sends: long text shrinks or is cut off,
  and impossible numbers show as `--` or not at all. Anything that doesn't fit is refused, with the reason.
- **Prompts, menus and popups keep their own space**, and nothing wide can go where MISL CLR appears.
- **Warnings are never hidden without saying so.** If they don't all fit, the most important stay, and it says how many
  more there are, such as `+3 MORE`. HIT and missile borders appear on every panel, with or without this widget.
- **While Star Citizen isn't running**, Location, Zone and air and Server show nothing from your last session
  (the server line says `GAME NOT RUNNING`), so it never looks like you're somewhere you aren't.
- **In a gunner's seat**, such as a MOLE's mining turret, flying is the pilot's job, so the Warnings widget leaves
  out the flight assists, `DECOUPLED`, THR's warning light and `THR OFF`. The game says which kind of seat it is.
  Pilot, copilot and crew seats, and seats it doesn't give a role for, are unchanged. The Caution lights, Power and
  Flight modes widgets always show everything. `scmfd.log` has a `crew role` line each time you sit in a different
  kind of seat.
- **H-FUEL LOW** shows in the Warnings widget when your hydrogen is at 20% or less (amber), or 10% or less (red), from
  the game's own reading. It shows once it's been low for 2 seconds, and goes away above 23%, so it can't flicker. A
  ship that doesn't send a reading never shows it, and neither does a gunner's seat.
- **Ship widgets only show while you're in a ship.** The game doesn't send usable altitude or quantum fuel, so there are
  no widgets for those.
- **Shade the part my joystick hides** helps you decide what to put there. It only shows in the editor.

Panels saved before widgets existed get the usual ones, exactly where they were.

### Stopwatch button

Press it to start or stop the stopwatch, and keep it down for a second to reset it. It's lit while it runs. **It never
sends anything**, so it works on foot and while the game isn't active. Its time is lost if the MFD app closes.

### Your own color sets

These work on any panel. Change any colors, then choose **Save as a new set** and name it. **Match Softer and Dim to Main** works out those two
colors from your main one, so a new set can start from a single color.

- **You can update, rename or delete your own sets.** Updating and deleting can be undone from the message that appears.
- **Sets are saved straight away**, separately from your panel, so the Undo button doesn't affect them.
- **A panel has its own copy of its colors**, so changing or deleting a set never changes a panel.

### Show on MFD

The MFD shows exactly what the preview shows, including GEAR and VTOL moving. It turns on if it was off.

- **Press a button on the MFD** to choose it in the editor, or to try it in **Try buttons**.
- **The 1/2/3 switch and SYM choose the panel you're editing.** The MFD follows its switch too, for when you finish.
- **Nothing is sent to the game.** The MFD only gets pictures, so unsaved changes never reach the code that sends keys.
- **The knob, CONT and DAY/NGT still work.** Pushing the knob turns the MFD off, and Show on MFD too.
- **It can't be used while Star Citizen is running**, while you're mapping buttons, or when calibration isn't saved.
- **It goes back to normal** if Star Citizen starts, the page or editor closes, or either one stops responding. A browser that
  crashes can take up to 75 seconds to notice. It never turns itself back on.

When you **save**, the MFD uses your new version straight away, even in game. Changes to other panels never interrupt
the one that's showing. If a panel can't be read, the MFD keeps the version it has.

## Settings

The **Settings** tab has the MFD app's own settings: the screen backlight, button lights and flashing them on HIT and
missile, turning on and off with Star Citizen, Start with Windows, the startup animation, the [effects](#effects) and
button sounds. They aren't part of a panel, so they're used and saved straight away. They need the MFD app to be
running, because it checks and saves them itself. The tray menu only has what you'd do now: open the editor, turn the
screen and lights on or off, restart and exit.

**Setup**, in the same tab, says what's working: where Game.log is (you can choose it, or a folder with it in), whether
the game's telemetry is switched on in Windows and sending ship data, and whether the MFD's buttons and screen are
connected, mapped and calibrated.

### Star Citizen's telemetry

The game can send live ship data (power, shields, weapons, gear, VTOL, lights, fuel, flight assists, caution lights and
more) to programs on your own PC. It's off unless an environment variable switches it on, so without it the MFD can
only show what's in Game.log. The app only ever reads this data, at `127.0.0.1:2942` on your own PC.

**The easy way:** in the editor, **Settings**, then **Setup**, press **Switch it on**.

**Or do it yourself:**

1. In the Start menu, search for **Edit environment variables for your account**, and open it.
2. Under **User variables**, press **New...**.
3. For **Variable name**, enter `GRPC_CLIENT_SERVER_ENABLED`. For **Variable value**, enter `true`. Press **OK**, then
   **OK** again.
4. **Close the RSI Launcher completely**, including its tray icon, then start it and the game again. Programs only see
   a new environment variable when they start.

**To check it's working,** sit in a ship and look at **Setup** in the editor: Telemetry says **Ship data is arriving**.
In the game's menus it says there's no ship data yet, which is normal. To switch it off again, delete the variable the
same way, then restart the RSI Launcher.

### Sounds, alert lights and messages

- **Button sounds:** one of five short, military-style sounds (or off), and its volume. Each press of a button around
  the screen makes one sound. Two rising means it's waiting for a second press (EJECT, turning a system off, EXIT in
  MENU). Two quick, high ones mean the MFD accepted it: that second press, or the turret menu sending your choice. Two
  lower, falling ones mean nothing was sent (the game isn't the active window, or the button has no key that works).
  The buttons under the sound play each of the four. Nothing else ever makes a sound: not alerts, the knob, rockers or
  switches. If the sound device doesn't work, the buttons still do, and the Settings tab says so.
- **Flash the button lights on HIT and missile:** off, or 25, 50, 75 or 100%. HIT blinks with the screen's border, and
  a missile fades in and out with it until the warning ends or you press MISL CLR. Choosing a level shows you both.
  **Test HIT** and **Test missile** show a whole alert, border too, and turn the MFD on first. The lights don't flash
  while the MFD is off, and the screen's own brightness never changes.
- **Screen backlight:** the screen's own brightness steps. This MFD's screen has 9, from 1 (dimmest) to 9 (brightest).
- **EJECT:** the first press shows a big warning that nothing covers, until you press again or it times out.
- **REFUEL COMPLETE** pops up for 4 seconds when Landing Services has finished refuelling, from the game's own
  notification in Game.log. The game doesn't say which fuel, so one message covers both. Only the notification's title
  is read. There's no message for missiles or ammo, and no quantum fuel warning, because the game doesn't send those.

### Effects

Short effects that make the MFD feel like part of the ship. Each one can be switched off in **Settings**, and each is
one of the preview's situations, so you can watch it first.

- **Not in front:** while the game isn't the window in front, the buttons don't send anything (as always), and their
  labels, marks and lights dim. They come back as soon as the game is in front. The page itself stays as it is.
- **Sitting down:** the buttons go dark and come in from the top behind a scan line, the button lights come up, and
  **DATA LINK** with your seat (pilot, gunner or crew) types out the ship's name where messages go. **Getting up**,
  the buttons and lights flicker as the link drops.
- **Ship power:** turning the ship's power off collapses the picture like an old CRT, into a line, then a dot, then
  back to the page, powered down. Turning it on warms it up, like the startup animation.
- **Death:** static and **SIGNAL LOST**, then the page dims until you respawn, which warms it up again. It comes from
  the game's telemetry, or Game.log's line for your own death.
- **SIGNAL LOST after EJECT:** for 5 seconds, but only if the game's telemetry says you've left the ship within 3
  seconds of EJECT, because not every ship can eject.

Any button ends an effect, and still does its job. The HIT and missile borders still show over them, except once
you've ejected or died, when they aren't yours. The DATA LINK message never covers the exec hangar. Effects only follow
what the game reports, so they need its [telemetry](#star-citizens-telemetry), and `scmfd.log` says what each one saw:
the `eject` and `effect` lines, and a `game event` line for everything the game reports, such as sitting down and
dying.

## The MFD app

It runs in the tray, and its menu has **Open the editor (panels and settings)**.

- **Start with Windows** starts it in the tray when you sign in, with a Task Scheduler task. There's only ever one, so
  turning it on replaces one that starts another copy of the MFD app.
- **Only one MFD app can run at a time**, so one press can never be handled by both.
- **Restart the MFD app**, in the tray menu, starts a new copy that closes the old one first.
- **To update**, exit it from the tray menu, replace `SC-MFD.exe` with the new one, and run it. Your `my-setup` folder
  stays as it is.
- The first time it or the editor starts, it puts the example panel on switch position 1, with blank ones on 2 and 3.
  MENU's HSI and SYS pages are on the bottom buttons, to make room for your panels.

## Behavior can't be edited away

A panel file only holds settings, never code. What a button *does* is part of the app. Any button with the gear or
VTOL status light blinks amber while it moves (except in quantum travel), whatever its words, colors or style. Presets
set up the rest: for example, EJECT always needs two presses. **Presets never come with keys**, because everyone's are
different. The example panel does have them, so check each one against your binds.

## Your files

Everything of yours is in `my-setup\`, which isn't part of the app and is never uploaded. After the first start, each
file is only written by one program, so the editor and the MFD app can't overwrite each other's changes. The only
exception is `switch.json`, because you can swap panels in both. Each program checks for the newest version before
changing it. If the switch was just changed somewhere else, the editor shows you that first, and never overwrites it.

| File | What it is | Written by |
|---|---|---|
| `panels\` | Your saved panels, one file each. `ship.json` is the first. | editor |
| `switch.json` | Which panels are on each switch position | editor and MFD app |
| `auto.json` | The panel each position shows by itself, for each situation | editor |
| `colors.json` | Your own color sets | editor |
| `original\ship.json` | The panel you started with, if it came from older settings. It's never changed. | once |
| `older\` | The last 20 saved versions of each panel, deleted panels, and copies of any files that couldn't be read | either one |
| `drafts\` | Changes you haven't saved yet, one file for each panel | editor |
| `editor-settings.json` | The joystick shade | editor |
| `config.json` | Everything that isn't part of a panel, such as calibration and power settings | MFD app |
| `state.json` | Brightness, glow, button lights, and the last panel used on each switch position | MFD app |
| `scmfd.log`, `editor.log` | What each program did last time it ran. Opening the editor again doesn't erase its log. | each one |

If a panel can't be read when a program starts, its newest readable older version is used, and the unreadable file is kept.

To start with a panel from older settings: `python -m scmfd.editor --start-from FOLDER`. If `config.json` still has its
own buttons and you don't have a panel yet, the MFD app turns them into one. If it can't, it leaves the file alone.

## Safety

- **The editor can't send keys.** Its preview replaces the key sender with one that only writes down what it's asked to
  send. It doesn't use the MFD's screen or lights, game controllers, Game.log, telemetry or the internet.
- **The editor's page is only available on your PC.** Its address has a new random key each time the editor starts, and
  other websites' requests are refused. Show on MFD uses the same key.
- **The MFD app decides whether to show the preview**, and checks every picture. Anything unexpected is never shown.

## For developers

```
scmfd/
  editor.py     the editor: web server, drafts, undo, saving and Show on MFD's pictures
  book.py       your panels on the MFD: which are on each position, which is showing, and noticing changes
  preview.py    the live preview: the app's drawing code with a made-up ship
  mirror.py     the MFD app's side of Show on MFD
  layout.py     where widgets go: sizes, areas and rules, without any drawing
  widgets.py    draws the widgets
  panel.py      the panel format: checking, presets, warnings, color sets, and all the files above
  presets.json  the presets
  styles.py     the style choices
  sounds.py     the optional button sounds, made in code (there are no sound files)
  web/          the page
  (the rest)    the MFD app
  launch.py     SC-MFD.exe's front door: the MFD app, or with --editor the editor
  example_panel.json    the panel a new setup starts with
packaging/      how SC-MFD.exe is built (sc-mfd.spec), and its icon
.github/workflows/release.yml    builds SC-MFD.exe on GitHub for each version tag
tests/          run each with python
  test_panel.py, test_preview.py, test_editor.py    panels and the editor
  test_library.py   your library, the switch, broken files, and two programs changing things at once
  test_panels.py    changing panels on the MFD: nothing carries over, SYM, MENU, and buttons that open a panel
  test_editor_panels.py    the editor with several panels, and changes made on the MFD at the same time
  test_widgets.py   widgets never draw outside their own space, and the stopwatch never sends anything
  test_crew.py      no pilot warnings in a gunner's seat
  test_sounds.py, test_alert_lights.py, test_fuel.py    button sounds, flashing the button lights and the
                    screen backlight, and H-FUEL LOW and REFUEL COMPLETE
  test_restart.py   restarting: closing the MFD app that's running, and only ever an MFD app
  test_frozen.py    what's different in SC-MFD.exe: where your files go, and how it starts its parts
  test_mirror.py    Show on MFD, saved panels, the tray menu, and running one app at a time
  test_start.py     starts the whole app, and uses Show on MFD with the real editor
  test_startup_task.py    Start with Windows, with a stand-in for Task Scheduler
  test_settings.py  the MFD app's side of the Settings tab, and its setup checks
  test_groups.py    groups on any side, in every style
  test_eject.py     EJECT's big warning, and SIGNAL LOST after it
  test_effects.py   the effects: dimming, the data link, the ship's power and death
  test_auto_panels.py    panels that change by themselves, from the game's telemetry to the editor's tables
  test_update.py    a newer editor replacing an older one
  check_my_panel.py    for the author: compares a panel that's been through the editor with a private record of
                       an earlier version, then again with a library, after showing other panels
```

**After changing how the app starts, always run `test_start.py`.** The other tests set up one part at a time, so they
can't see problems with starting it.

### Running it from the source code

With [Python 3](https://www.python.org/downloads/):

```
py -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\pythonw -m scmfd
```

`python -m scmfd.editor` opens the editor on its own. Your files are in `my-setup` in this folder.

### Building SC-MFD.exe

```
.venv\Scripts\pip install -r packaging\requirements-build.txt
.venv\Scripts\python -m PyInstaller packaging\sc-mfd.spec
```

The program is in `dist\`. To publish a version, push a tag such as `v1.0.0`: GitHub builds `SC-MFD.exe`, checks that it
starts, and puts it on a new release. Running the workflow from the Actions tab builds it without a release.

## Ideas for later

- Signing SC-MFD.exe, so Windows doesn't warn about it
- A use for GAIN
- Styles for location and status, temperature and alert borders
- Choosing where widgets go from left to right (they're always centered)
- Finding your keys from Star Citizen's keybinds (it will only ever read them)
- Sharing panels
