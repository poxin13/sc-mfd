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
6. **Check the keys.** Switch position 1 has an example panel, with keys from one player's Star Citizen binds. The
   editor's **Keys** tab lists every button's keys: make sure each one matches yours, then say so there. Positions 2
   and 3 start blank.

A **Setup** button at the top of the editor says how many of these are still to do, and takes you to the list. It goes
away when there are none.

The MFD's buttons are already mapped and its screen calibrated, because every CarrierAce MFD is the same. If a button
does the wrong thing, map them again on the MFD with **MENU**, then **MAP**. If the labels don't line up with the
buttons, use **MENU**, then **CAL**.

**MAP asks before it starts**, and you can always leave it: **BACK** before it starts, and after that, hold any button
around the screen for 3 seconds (the screen says so at every step, and counts down while you hold). The mapping you
had is kept until the last step is done.

## The editor

It works offline, and closes by itself about 10 minutes after you close the page. It can't send keys to the game.

| Part | What you can do |
|---|---|
| **Your panels** | Above the preview, on the MFD's 1/2/3 switch. Click one to edit it, **Swap** to put another in its place, or **Add** to add one. See [Your panels and the switch](#your-panels-and-the-switch). |
| **Edit buttons** | Click a button, or its words on the screen. Change its words, message, keys, type, status light, color and arrow style. Add a preset to an empty button, or make your own. |
| **Keys** | Every button's keys in one list, to check against your keybinds or change. Click a button's number to open its settings. |
| **Show it** | Plays what the selected button does. You can keep editing while it plays. |
| **Try buttons** | Press and hold the buttons. A made-up ship reacts, and you can see what the MFD would send. |
| **Panels** | Name, copy or delete a panel, add a new one, or put back a deleted one. [Back up and restore](#backing-up-and-updating) your whole setup. |
| **Widgets** | What's in the middle of the screen. [Drag them on the preview](#widgets), or use the arrows. |
| **Style** | How + and -, button marks and groups look. Each picture is drawn by the app. |
| **Colors** | Built-in and [your own color sets](#your-own-color-sets), plus preview-only glow and brightness |
| **Groups** | Which buttons belong together, on any side |
| **Other controls** | DAY/NGT, SYM, CONT and GAIN, on the MFD's picture where they are on yours. Click one to change what it does. See [Other controls](#other-controls). |
| **Settings** | The MFD app's own settings, and Setup. See [Settings](#settings). |
| **Beside the preview** | 20 situations (a dropdown above it in a narrow window), such as gear and VTOL moving, EJECT, HIT, missile, NAV mode, quantum travel, and each [effect](#effects) |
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

- **MENU is about the MFD itself.** Around the screen: your panels, **TEST** (every button and the alerts), **CAL**,
  **MAP**, **EDITOR** (opens the editor in your browser on the PC, as the tray menu does) and **EXIT**. Only two labels
  are ever lit there: the panel that's showing, and MENU. Pressing MENU again always goes back to your panel. In the
  middle:

  | Row | What it says |
  |---|---|
  | **1, 2, 3** | The panel on each switch position, with the one you're on brighter |
  | **GAME** | `NOT RUNNING`, `WAITING FOR DATA` (normal in the game's menus), `NO SHIP DATA` (the Setup list says why), `ON FOOT`, or the ship you're in |
  | **MFD** | Whether its buttons are connected |
  | **DISPLAY**, **LIGHTS** | The screen's and the button lights' brightness |
  | **SHIP LIST** | The date of the [ship list](#the-ship-list) in use, with `UPDATES OFF` or `UPDATE CHECK FAILED` under it. Not shown if you've switched the list off. |
  | **SETUP** | How many things are left on the Settings tab's Setup list, and the first one. Only while there are some. |
  | **UPDATE** | A [newer version](#app-updates) of the app is available. Only then. |
- **The MENU label is dim on your panels**, because it's always there and isn't one of the ship's buttons. It's lit
  while you're in MENU.
- **Nothing carries over when the panel changes.** Keys being held are let go, and prompts and menus are cancelled, so
  EJECT always asks again. **For the first quarter of a second, the new panel's buttons do nothing**, in case you were
  still pressing one on the last panel. MENU always works, and so does MISL CLR, which takes MENU's place during a
  missile warning.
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
| **Warnings** (middle only) | Cautions, systems that are off, low hydrogen, doors that are open or unlocked, and flight assists that aren't how you usually have them. It uses any spare room. | Which assists are usually on, and whether to warn about doors |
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
- **Prompts, menus and popups keep their own space.**
- **Warnings are never hidden without saying so.** If they don't all fit, the most important stay, and it says how many
  more there are, such as `+3 MORE`. HIT and missile borders appear on every panel, with or without this widget.
- **While Star Citizen isn't running**, Location, Zone and air and Server show nothing from your last session
  (the server line says `GAME NOT RUNNING`), so it never looks like you're somewhere you aren't.
- **In a gunner's seat**, such as a MOLE's mining turret, flying is the pilot's job, so the Warnings widget leaves
  out the flight assists, `DECOUPLED`, THR's warning light and `THR OFF`. The game says which kind of seat it is.
  Pilot, copilot and crew seats, and seats it doesn't give a role for, are unchanged. The Caution lights, Power and
  Flight modes widgets always show everything. `scmfd.log` has a `crew role` line each time you sit in a different
  kind of seat.
- **DOORS OPEN** (amber) shows in the Warnings widget while the game says a door is open, and **DOORS UNLOCKED**
  (softer) while the doors are unlocked. A ship that doesn't say shows neither, and nor does a gunner's seat. A panel's
  Warnings widget can leave them out. Buttons show it too: one with the **Doors open** status light is lit amber while a
  door is open, and one with **Doors locked** is lit when they're locked and has amber words while they aren't. The
  Doors and Port lock presets come with those. The game doesn't say anything about docking ports.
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

### Other controls

DAY/NGT, SYM, CONT and GAIN each have a usual job: the button lights, the previous or next panel, the glow, and nothing
(GAIN is spare). Click one on the MFD's picture in the editor, and you can give each direction of it another job instead:

- **Send keys**, with a message of its own. The same rules as a button: only while Star Citizen is the active window.
- **Show the next or previous panel**, **open a panel**, **start and stop the stopwatch**, or **do nothing**.

They're the same on every panel, and saved straight away. A job of your own only applies while one of your panels is
showing: on MENU and the other pages, and during Show on MFD, each control does its usual job. The knob and the 1/2/3
switch can't be changed, so you can always turn the MFD on and off and choose a panel.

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

The **Settings** tab has the MFD app's own settings: the screen backlight, button lights, how the
[HIT and missile alerts](#hit-and-missile-alerts) look, turning on and off with Star Citizen, Start with Windows, the startup animation, the [effects](#effects) and
button sounds. They aren't part of a panel, so they're used and saved straight away. They need the MFD app to be
running, because it checks and saves them itself. The tray menu only has what you'd do now: open the editor, turn the
screen and lights on or off, check for updates, restart and exit.

**Setup**, at the top of the same tab, is a list of what's working and what's still to do: the MFD app running, the
MFD's buttons and screen connected, mapped and calibrated, the game's telemetry switched on in Windows and sending ship
data, where Game.log is (you can choose it, or a folder with it in), and your keys checked.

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

### The ship list

The game names a ship by its class, such as `RSI_Zeus_CL`. The app comes with a list of every ship's usual name and how
many ejection seats it has, from the community-run [Star Citizen Wiki](https://star-citizen.wiki). It's used for three
things, and all of them are hints: the list can be out of date or wrong, so nothing is ever stopped because of it.

- **The ship's name:** `RSI ZEUS MK II CL` instead of `RSI ZEUS CL`, on the MFD and in the editor.
- **EJECT is dimmed** in a ship the list says has no ejection seat, and its warning says `NO SEAT LISTED`. Two presses
  still send it.
- **Ships to choose from** in the editor, for the [panels that change by themselves](#panels-that-change-by-themselves).
  A rule you wrote with the game's own name for a ship still fits.

A ship that isn't in the list works exactly as before. In **Settings**, **Ship list** switches it off altogether, or
just stops the app checking for a newer list. With checking on, the MFD app fetches one small file when it starts and
once a day, from this project's own files on GitHub, where it's updated every week from the wiki. It's the same file
for everyone, so nothing about you or your ship is sent anywhere. The editor never fetches anything. **MENU** on the
MFD shows the date of the list it's using, as `SHIP LIST`, unless you've switched the list off.

### App updates

The MFD app checks for a newer version of itself when it starts and once a day. When there is one, it says so in three
places, and that's all it does: **nothing is downloaded or installed.**

- **The tray menu** (right-click the icon by the clock) has a line for it. `Update available: version 1.0.1 (open the
  download page)` opens this project's releases page in your browser. Otherwise the line says which version you have,
  and choosing it checks now.
- **MENU** on the MFD shows an `UPDATE` row.
- **Settings**, **App updates**, says the same, with a link to the page and a **Check now** button. The switch there
  stops it checking by itself. The tray menu and **Check now** still work when you ask.

Checking is one small request to GitHub for this project's latest release, the same for everyone, so nothing about you
or your setup is sent. Only the MFD app does it, never the editor. To update, see
[Backing up and updating](#backing-up-and-updating).

### HIT and missile alerts

Both are only ever the border of the screen, on every panel, made to be told apart out of the corner of your eye: HIT
is red and sudden, and a missile warning is orange and keeps going. You choose a style for each in **Settings**, under
**HIT and missile alerts**:

| HIT border | What it does |
|---|---|
| **Strike** (what a new setup has) | One hard flash that dies away when the game's HIT light comes on, and another every 0.9 seconds for as long as it stays on |
| **Blink** | The whole border blinks four times a second, and for a second and a half after the light goes out |
| **Double tap** | Two sharp flashes, then quiet until the next one |
| **Corners** | Only the corners flash twice, then glow |

| Missile border | What it does |
|---|---|
| **Spin** (what a new setup has) | Two bright segments circle a dim, steady border |
| **Fade** | The whole border breathes in and out, about once a second |
| **Crawl** | Dashes move slowly around the border |
| **Closing in** | Bars close in on the middle of each side, over a dim border |

- **A missile warning always wins.** While one is up, hits don't show, on the border or the button lights. They show
  again as soon as it ends or you press MISL CLR (MENU's button says MISL CLR for as long as a missile warning is up,
  and is MENU again once it's cleared).
- **Button lights during an alert:** they follow the alert at 25, 50, 75 or 100%, or stay as they are. They flash as
  HIT's border does, and fade in and out during a missile warning, whichever style its border has: they're one
  backlight, so nothing can move around them. Choosing a level shows you both. They don't flash while the MFD is off,
  and the screen's own brightness never changes.
- **Trying them:** choosing a style shows it straight away, in the editor's preview and on the MFD (which turns on
  first). **Demo HIT** and **Demo missile** show the ones you have now. The preview's **HIT** and **Missile**
  situations use your styles too, and so do TEST's buttons on the MFD.

### Sounds and messages

- **Button sounds:** one of five short, military-style sounds (or off), and its volume. Each press of a button around
  the screen makes one sound. Two rising means it's waiting for a second press (EJECT, turning a system off, EXIT in
  MENU). Two quick, high ones mean the MFD accepted it: that second press, or the turret menu sending your choice. Two
  lower, falling ones mean nothing was sent (the game isn't the active window, or the button has no key that works).
  The buttons under the sound play each of the four. Nothing else ever makes a sound: not alerts, the knob, rockers or
  switches. If the sound device doesn't work, the buttons still do, and the Settings tab says so.
- **Screen backlight:** the screen's own brightness steps. This MFD's screen has 9, from 1 (dimmest) to 9 (brightest).
- **Clock:** the time in the corner of the MFD is this PC's own clock, in 12 hours (`9:55 PM`, the usual one) or 24
  (`21:55`). The editor's preview follows it.
- **EJECT:** the first press shows a big warning that nothing covers, until you press again or it times out.
- **REFUEL COMPLETE** pops up for 8 seconds when Landing Services has finished refuelling, from the game's own
  notification in Game.log. The game doesn't say which fuel, so one message covers both. Only the notification's title
  is read. There's no message for missiles or ammo, and no quantum fuel warning, because the game doesn't send those
  (its quantum fuel reading stays at zero).
- **While the game flies the ship itself**, it changes the flight assists, so they don't warn: before and during a
  quantum jump, and while it docks the ship for you. The two are told apart by the quantum drive's light, which is lit
  for a jump (NAV mode) and off for docking. Only a jump hides a thruster warning and stops the gear's label blinking.

### Effects

Short effects that make the MFD feel like part of the ship. Each one can be switched off in **Settings**, and each is
one of the preview's situations, so you can watch it first.

- **Not in front:** while the game isn't the window in front, the buttons don't send anything (as always), and their
  labels, marks and lights dim. They come back as soon as the game is in front. The page itself stays as it is.
- **Sitting down:** **DATA LINK** with your seat (pilot, gunner or crew), the ship's name, and the buttons coming in
  as the button lights come up. You choose how it looks, in **Settings** under **Effects**:

  | Style | What it does |
  |---|---|
  | **Name plate** (what a new setup has) | The ship's name opens large between two brackets, the buttons bloom outward from it, then the name moves up into the Ship name widget's place |
  | **Scan line** | The buttons appear behind a line running down the screen, and the name types out in a small box |
  | **Handshake** | Three lines report in (`CARRIER`, `SYNC`, `DATA LINK`), each bringing in a side of the buttons, then the name types in. The lines are about the link, never the ship's systems |
  | **Tune in** | The whole picture rolls, tears and hisses like an old set finding its signal, then locks |
  | **Decode** | Every label starts scrambled and settles into its words, one after another around the screen |

  Choosing one plays it in the editor's preview and on the MFD, and **Demo sitting down** plays it again. None lasts
  longer than three and a half seconds. **Getting up**, the buttons and lights flicker as the link drops.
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
- **The tray menu's version line** says when a [newer version](#app-updates) is available, and opens its download page.
- **To update**, exit it from the tray menu, replace `SC-MFD.exe` with the new one, and run it. Your `my-setup` folder
  stays as it is. See [Backing up and updating](#backing-up-and-updating).
- The first time it or the editor starts, it puts the example panel on switch position 1, with blank ones on 2 and 3.

## Backing up and updating

**A new version never changes your panels or settings.** Everything of yours is in `my-setup`, which the program only
adds to. The example panel is only put on switch position 1 the very first time, when there's no setup yet. If a new
version comes with a newer example panel, you can add it as a panel of its own: **Panels**, **Add a panel**, **The
example panel**.

**A backup** is one file with all your saved panels, what's on the switch, the panels that change by themselves, the
other controls, your color sets, and the Settings tab's settings. In the editor's **Panels** tab:

- **Save a backup file** saves it through your browser, usually to Downloads. Changes you haven't saved yet aren't in it.
- **Restore from a backup file** shows what's in the file first, then replaces your setup with it when you say so.
  - All of the file is checked before anything changes. A file that isn't right is refused.
  - What you had is kept first, as a backup of its own in `my-setup\older`. Restoring that file puts it back.
  - A panel the backup doesn't have goes to **Recently deleted**.
  - The settings are given to the MFD app, which checks each one. If it isn't running, they're left as they are.

Nothing about one PC is in a backup: not where Game.log is, the screen's backlight, Start with Windows, the button
mapping or the calibration. So a backup from one PC works on another. Copying the whole `my-setup` folder works too.

## Tapping and holding

A button's **Type** can be **Tap or hold**, in two ways:

- **The usual way:** a tap is sent as you press, and keeping it down then holds the keys too. For keys like power,
  where a tap is one pip and holding is all of them.
- **Holding is a different command in the game** (a tick box under the type): nothing is sent until you let go, which
  is a tap, or have kept it down for half a second, when the keys are held with no tap first. **GEAR** on the example
  panel works this way: a tap is the landing gear, and holding it is the game's auto land (with the usual keybinds,
  where both are `N`).

While the keys are held, the button's message stays up where popups go and its label is lit, until you let go.

## Behavior can't be edited away

A panel file only holds settings, never code. What a button *does* is part of the app. Any button with the gear, VTOL
or ship transform status light blinks amber while it moves (except in quantum travel), whatever its words, colors or style. Presets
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
| `controls.json` | What DAY/NGT, SYM, CONT and GAIN do, for any that don't do their usual job | editor |
| `colors.json` | Your own color sets | editor |
| `original\ship.json` | The panel you started with, if it came from older settings. It's never changed. | once |
| `older\` | The last 20 saved versions of each panel, deleted panels, and copies of any files that couldn't be read | either one |
| `drafts\` | Changes you haven't saved yet, one file for each panel | editor |
| `editor-settings.json` | The joystick shade, and whether you've checked your keys | editor |
| `config.json` | Everything that isn't part of a panel, such as calibration and power settings | MFD app |
| `state.json` | Brightness, glow, button lights, and the last panel used on each switch position | MFD app |
| `ships_cache.json` | A newer [ship list](#the-ship-list) than the one the app came with, once it has fetched one | MFD app |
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
  ships.py, ships.json    the ship list: each ship's usual name and ejection seats, as hints
  release.py    is there a newer version of the app? It only ever says so
  alerts.py     the styles of the HIT and missile alerts: what each one draws, and when
  styles.py     the style choices
  sounds.py     the optional button sounds, made in code (there are no sound files)
  web/          the page
  (the rest)    the MFD app
  launch.py     SC-MFD.exe's front door: the MFD app, or with --editor the editor
  example_panel.json    the panel a new setup starts with
packaging/      how SC-MFD.exe is built (sc-mfd.spec), and its icon. update_example.py makes the example panel the
                same as the one in your own my-setup, and update_ships.py makes the ship list from the wiki
.github/workflows/ships.yml      runs update_ships.py every week, and saves the list if it changed
.github/workflows/release.yml    runs every test, then builds SC-MFD.exe on GitHub for each version tag
.github/workflows/tests.yml      runs every test on each push
tests/          python tests/run_all.py runs them all (about 4 minutes), or run one with python
  test_panel.py, test_preview.py, test_editor.py    panels and the editor
  test_config.py    config.json and state.json that are damaged, busy or have the wrong things in them
  test_telemetry.py    fuel as 0 to 1 or a percentage, and a game whose message format can't be read
  test_library.py   your library, the switch, broken files, and two programs changing things at once
  test_panels.py    changing panels on the MFD: nothing carries over, SYM, MENU, and buttons that open a panel
  test_menu.py      MENU: what it lists and shows, which labels are lit, EDITOR, and getting in and out of MAP
  test_release.py   checking for updates: what counts as newer, the tray menu and the Settings tab
  test_editor_panels.py    the editor with several panels, and changes made on the MFD at the same time
  test_widgets.py   widgets never draw outside their own space, and the stopwatch never sends anything
  test_crew.py      no pilot warnings in a gunner's seat
  test_devices.py   which controller and which screen are the MFD's, with other MFDs and monitors connected
  test_alerts.py    the HIT and missile alert styles, the lights following them, and a missile always winning
  test_link_styles.py    the five ways sitting down can look, and that each ends on your panel as it always is
  test_hold.py      buttons you tap or hold, and GEAR's auto land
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
  test_controls.py  DAY/NGT, SYM, CONT and GAIN: their usual jobs, and the ones you give them
  test_doors.py     doors open or unlocked: the warnings, and the buttons that show it
  test_ships.py     the ship list: names, the EJECT hint, keeping it up to date, and the Ship transform button
  test_backup.py    saving a backup, restoring it on another setup, and files that aren't right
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

The program is in `dist\`. To publish a version, push a tag such as `v1.0.0`: GitHub runs every test, builds
`SC-MFD.exe`, checks that it starts, and puts it on a new release. Running the workflow from the Actions tab builds it
without a release. GitHub always builds with the versions in `packaging\tested-versions.txt`, which are the ones the
tests were last run with.

## Ideas for later

- Signing SC-MFD.exe, so Windows doesn't warn about it
- A ship data widget (speeds, cargo, shields), from the ship list. It needs care: some ships are modular, so what the
  list says isn't always what your ship has.
- A flicker like the one for sitting down, when you engage the quantum drive and the jump starts (or at least while
  you're in quantum travel itself, never just for switching to NAV mode). It waits for the game's telemetry to report
  that: today's only shows NAV mode, and the MFD doesn't guess.
- The HSI (compass) and SYS (every system at once) pages. They're still in the app (`HSIPage` and `SysPage` in
  `pages.py`), but MENU doesn't list them: the HSI has no waypoints to show until the game sends them, and the widgets
  already show what SYS did.
- Styles for location and status, temperature and alert borders
- Choosing where widgets go from left to right (they're always centered)
- Finding your keys from Star Citizen's keybinds (it will only ever read them)
- Sharing panels
