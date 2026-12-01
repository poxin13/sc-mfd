# MFD panel editor (prototype)

Design your own panel for the **WINCTRL CarrierAce MFD 1.0 + USB 3.0 Instrument Display** in your browser, with a live
preview. This is an unofficial project, and isn't connected to Cloud Imperium Games or WINCTRL.

**This version only edits and previews panels.** It can't run on the MFD yet, and never sends keys to the game.

## Open it

Double-click `edit.bat`. It opens in your browser, works offline, and closes by itself about 10 minutes after you
close the page.

| Part | What you can do |
|---|---|
| **Edit buttons** | Click a button, or its words on the screen. Change its words, message, keys, type, status light, color and arrow style. Add a preset to an empty button, or make your own. |
| **Show it** | Plays what the selected button does. You can keep editing while it plays. |
| **Try buttons** | Press and hold the buttons. A made-up ship reacts, and you can see what the MFD would send. |
| **Style** | How + and -, button marks and groups look. Each picture is drawn by the app. |
| **Colors** | Hornet green, teal or your own colors, plus preview-only glow and brightness |
| **Groups** | Which buttons on the left and right sides belong together |
| **Below the preview** | 17 situations, such as gear and VTOL moving, HIT, missile, NAV mode and quantum travel |

Every change shows straight away. **Save** keeps it, **Undo** and **Redo** step through changes, and **Discard** goes
back to the last saved version. Unsaved changes come back next time, even after a crash. "Things to check" points out
problems such as duplicate keys, labels that overlap, or colors that are hard to read.

## Behavior can't be edited away

A panel file only holds settings, never code. What a button *does* is part of the app. Any button with the gear or
VTOL status light blinks amber while it moves (except in quantum travel), whatever its words, colors or style. Presets
set up the rest: for example, EJECT always needs two presses. **Presets and new panels never come with keys**,
because everyone's are different.

## Your files

Everything of yours is in `my-setup\`, which isn't part of the app and is never uploaded:

| File | What it is |
|---|---|
| `panels\ship.json` | Your saved panel |
| `original\ship.json` | The panel you started with, if it came from older settings. It's never changed. |
| `older\` | The last 20 saved versions, and any file that couldn't be read |
| `draft.json` | Changes you haven't saved yet |
| `config.json`, `state.json` | Copied from older settings, for the calibration, glow and brightness. The editor never changes them. |

To start with a panel from older settings: `python -m scmfd.editor --start-from FOLDER`

## Safety

- The preview replaces the key sender with one that only writes down what it's asked to send. It doesn't use the MFD's
  screen or lights, game controllers, Game.log, telemetry or the internet.
- The page is only available on your PC. Its address has a new random key each time the editor starts, and other
  websites' requests are refused.

## For developers

```
scmfd/
  editor.py     the editor: web server, drafts, undo and saving
  preview.py    the live preview: the app's drawing code with a made-up ship
  panel.py      the panel format: checking, presets, warnings and files
  presets.json  the presets
  styles.py     the style choices
  web/          the page
  (the rest)    the MFD app
tests/
  test_panel.py, test_preview.py, test_editor.py    run each with python
  check_my_panel.py    compares a panel that's been through the editor with an earlier record
```

Until this version has its own setup, `edit.bat` uses the Python in the folder above if it doesn't find one here. It needs
the packages in `requirements.txt`.

## Not here yet

- Running panels on the MFD, opening the editor from the tray icon, and **Show on MFD**
- More than one panel, the 1/2/3 switch, SYM and GAIN
- Moving or adding widgets in the middle of the screen
- Styles for location and status, temperature and alert borders
- Finding your keys from Star Citizen's keybinds (it will only ever read them)
- Setup for the MFD, Game.log, telemetry and starting with Windows
- Sharing panels
