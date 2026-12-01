# MFD panel editor (prototype)

Design your own panel for the **WINCTRL CarrierAce MFD 1.0 + USB 3.0 Instrument Display** in your browser, with a live
preview, and use it on the MFD. This is an unofficial project, and isn't connected to Cloud Imperium Games or WINCTRL.

| File | What it does |
|---|---|
| `edit.bat` | Opens the editor in your browser. If an older version of it is running, it's replaced, and your unsaved changes are kept. |
| `try-on-mfd.bat` | Puts this version on your MFD. See [Try it on your MFD](#try-it-on-your-mfd). |
| `back-to-my-mfd.bat` | Goes back to your original MFD app |
| `run.bat` / `stop.bat` | Start (or restart) and stop this version |

## The editor

It works offline, and closes by itself about 10 minutes after you close the page. It can't send keys to the game.

| Part | What you can do |
|---|---|
| **Edit buttons** | Click a button, or its words on the screen. Change its words, message, keys, type, status light, color and arrow style. Add a preset to an empty button, or make your own. |
| **Show it** | Plays what the selected button does. You can keep editing while it plays. |
| **Try buttons** | Press and hold the buttons. A made-up ship reacts, and you can see what the MFD would send. |
| **Widgets** | What's in the middle of the screen. [Drag them on the preview](#widgets), or use the arrows. |
| **Style** | How + and -, button marks and groups look. Each picture is drawn by the app. |
| **Colors** | Built-in and [your own color sets](#your-own-color-sets), plus preview-only glow and brightness |
| **Groups** | Which buttons on the left and right sides belong together |
| **Below the preview** | 17 situations, such as gear and VTOL moving, HIT, missile, NAV mode and quantum travel |
| **Show on MFD** | Shows the preview on the MFD too. See [Show on MFD](#show-on-mfd). |

Every change shows straight away. **Save** keeps it, **Undo** and **Redo** step through changes, and **Discard** goes
back to the last saved version. Unsaved changes come back next time, even after a crash. "Things to check" points out
problems such as duplicate keys, labels that overlap, colors that are hard to read, or a panel without warnings.

### Widgets

Everything in the middle of the screen is a widget, in one of three areas: **top**, **middle** and **bottom**. Drag one
on the preview and the others move as you drag. A whole drag is one Undo, unless you stop partway for more than a
second and a half. Most widgets can be small, normal or large.

| Widget | What it shows | Settings |
|---|---|---|
| **Ship name** | The ship you're flying | |
| **Warnings** (middle only) | Cautions, systems that are off, and flight assists that aren't how you usually have them. It uses any spare room. | Which assists are usually on |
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
- **Ship widgets only show while you're in a ship.** The game doesn't send usable altitude or quantum fuel, so there are
  no widgets for those.
- **Shade the part my joystick hides** helps you decide what to put there. It only shows in the editor.

Panels saved before widgets existed get the usual ones, exactly where they were.

### Stopwatch button

Press it to start or stop the stopwatch, and keep it down for a second to reset it. It's lit while it runs. **It never
sends anything**, so it works on foot and while the game isn't active. Its time is lost if the MFD app closes.

### Your own color sets

Change any colors, then choose **Save as a new set** and name it. **Match Softer and Dim to Main** works out those two
colors from your main one, so a new set can start from a single color.

- **You can update, rename or delete your own sets.** Updating and deleting can be undone from the message that appears.
- **Sets are saved straight away**, separately from your panel, so the Undo button doesn't affect them.
- **A panel has its own copy of its colors**, so changing or deleting a set never changes a panel.

### Show on MFD

The MFD shows exactly what the preview shows, including GEAR and VTOL moving. It turns on if it was off.

- **Press a button on the MFD** to choose it in the editor, or to try it in **Try buttons**.
- **Nothing is sent to the game.** The MFD only gets pictures, so unsaved changes never reach the code that sends keys.
- **The knob, CONT, DAY/NGT and the 1/2/3 switch still work.** Pushing the knob turns the MFD off, and Show on MFD too.
- **It can't be used while Star Citizen is running**, while you're mapping buttons, or when calibration isn't saved.
- **It goes back to normal** if Star Citizen starts, the page or editor closes, or either one stops responding. A browser that
  crashes can take up to 75 seconds to notice. It never turns itself back on.

When you **save**, the MFD uses your new panel straight away, even in game. A panel that can't be read is never used.

## Try it on your MFD

`try-on-mfd.bat` asks first, then closes your original MFD app and starts this one. **It never changes your original app,
its settings or its sign-in task.**

- **To go back:** use **Go back to your original MFD app** in the tray menu, or `back-to-my-mfd.bat`.
- **Restarting the PC also brings back your original app**, because Windows still starts that one. Until this version
  replaces it, **Start with Windows** is switched off in this version's tray menu.
- **Only one MFD app can run at a time**, so one press can never be handled by both.
- **If this version doesn't start properly**, your original app is started again, if it was running before.
- It won't switch while Star Citizen is running, but you can go back at any time.

Otherwise it works like your original app, with the panel you've saved in the editor (or the one you started with, if
you haven't saved yet). The tray menu also has **Open the panel editor**.

## Behavior can't be edited away

A panel file only holds settings, never code. What a button *does* is part of the app. Any button with the gear or
VTOL status light blinks amber while it moves (except in quantum travel), whatever its words, colors or style. Presets
set up the rest: for example, EJECT always needs two presses. **Presets and new panels never come with keys**,
because everyone's are different.

## Your files

Everything of yours is in `my-setup\`, which isn't part of the app and is never uploaded. Each file is only ever
written by one program, so the editor and the MFD app can't overwrite each other's changes.

| File | What it is | Written by |
|---|---|---|
| `panels\ship.json` | Your saved panel | editor |
| `colors.json` | Your own color sets | editor |
| `original\ship.json` | The panel you started with, if it came from older settings. It's never changed. | once |
| `older\` | The last 20 saved versions, and any file that couldn't be read | editor |
| `draft.json` | Changes you haven't saved yet | editor |
| `editor-settings.json` | The joystick shade | editor |
| `config.json` | Everything that isn't part of a panel, such as calibration and power settings | MFD app |
| `state.json` | Brightness, glow, button lights, and the page for each switch position | MFD app |
| `scmfd.log`, `editor.log` | What each program did last time it ran. Opening the editor again doesn't erase its log. | each one |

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
  preview.py    the live preview: the app's drawing code with a made-up ship
  mirror.py     the MFD app's side of Show on MFD, and noticing saved panels
  layout.py     where widgets go: sizes, areas and rules, without any drawing
  widgets.py    draws the widgets
  panel.py      the panel format: checking, presets, warnings, color sets and files
  presets.json  the presets
  styles.py     the style choices
  trial.py      finds the original app while you're trying this version
  web/          the page
  (the rest)    the MFD app
switch.ps1      switches between this version and the original
tests/          run each with python
  test_panel.py, test_preview.py, test_editor.py    the editor
  test_widgets.py   widgets never draw outside their own space, and the stopwatch never sends anything
  test_mirror.py    Show on MFD, saved panels, the tray menu, and running one app at a time
  test_start.py     starts the whole app, and uses Show on MFD with the real editor
  test_switch.py    switching, with stand-ins for both apps (takes about 2 minutes)
  test_update.py    a newer editor replacing an older one
  check_my_panel.py    compares a panel that's been through the editor with an earlier record
```

**After changing how the app starts, always run `test_start.py`.** The other tests set up one part at a time, so they
can't see problems with starting it.

Until this version has its own setup, it uses the Python in the folder above if it doesn't find one here. It needs the
packages in `requirements.txt`.

## Not here yet

- More than one panel, the 1/2/3 switch, SYM and GAIN
- Styles for location and status, temperature and alert borders
- Choosing where widgets go from left to right (they're always centered)
- Finding your keys from Star Citizen's keybinds (it will only ever read them)
- Setup for the MFD, Game.log, telemetry and starting with Windows
- Sharing panels
