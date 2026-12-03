"""MENU on the MFD: what it lists and shows, which labels are lit, the EDITOR button, and getting in and out of button
mapping (MAP). It uses the real app code, with a temporary folder and stand-ins for the MFD, its screen and the key
sender. No program is started and the internet is never used."""
import copy
import logging
import os
import pathlib
import sys
import tempfile
import types

os.environ["SDL_VIDEODRIVER"] = "dummy"
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import pygame  # noqa: E402,F401

import scmfd.app as A  # noqa: E402
from scmfd import checks, config, keys, pages, panel as P, ships, wizard  # noqa: E402


def never(*args, **kwargs):
    raise SystemExit("FAILED: tried to send a real key")


def no_hardware(*args, **kwargs):
    raise SystemExit("FAILED: tried to use the real MFD's screen, lights, tray or game watcher")


def no_saving(cfg):
    raise SystemExit("FAILED: tried to save the button mapping")


keys._key_event = keys.KeySender.__init__ = never
A.Screen = A.Lights = A.Tray = A.GameWatch = A.find_screen = no_hardware
logging.getLogger("scmfd").setLevel(logging.ERROR + 1)
states = []
A.save_config = pages.save_config = lambda cfg: None
wizard.save_config = no_saving
A.save_state = states.append
started = []
A.App._start_program = staticmethod(started.append)          # (the editor is another program)
A.checks.telemetry_enabled = lambda: None
A.load_state = lambda: copy.deepcopy(states[-1]) if states else {}
pages.keys.foreground_exe = lambda: "starcitizen.exe"
tmp = tempfile.TemporaryDirectory()
store = P.Store(pathlib.Path(tmp.name) / "my setup")
ship = P.starter()
for n, b in enumerate(ship["buttons"].values()):
    if "choices" in b:
        b["choices"] = ["f1", "f2", "f3"]
    elif not b.get("in_game"):
        b["keys"] = f"ralt+{'abcdefghijklmnopqrstuvwxyz'[n]}"
P._write(store.original_path, P.clean(ship))
store.set_up()
BUTTONS = {**{str(n): f"osb{n}" for n in range(1, 21)}, **{str(20 + n): f"inner{n}" for n in range(1, 17)},
           **{str(40 + n): a for n, a in enumerate(("brt_up", "brt_down", "brt_push", "cont_up", "cont_down", "mode_day", "mode_ngt",
                                                     "profile_1", "profile_2", "profile_3", "sym_up", "sym_down", "gain_up", "gain_down"))}}


class Keys:
    def send(self, k):
        raise SystemExit("FAILED: MENU sent a key")

    hold = send

    def release(self):
        pass

    def close(self, timeout=0):
        pass


class Joystick:
    """The MFD as Windows sees it: 64 buttons, and which are down."""

    def __init__(self):
        self.down = set()

    def get_numbuttons(self):
        return 64

    def get_button(self, b):
        return b in self.down

    def get_numaxes(self):
        return 0

    def get_axis(self, a):
        return 0.0

    def get_name(self):
        return "MFD (stand-in)"

    def get_guid(self):
        return "0" * 32


def start(mapped=True):
    cfg = config._merge(config.DEFAULTS, {"gamelog": {"enabled": False}, "telemetry": {"enabled": False}, "hangar": {"enabled": False},
                                          "controls": {"mapped": mapped, "buttons": BUTTONS if mapped else {}}})
    a = A.App(types.SimpleNamespace(snapshot=None, window=True, map=False, list=False, verbose=False, editor=True), cfg=cfg,
              keys=Keys(), store=store)
    a.start()
    assert not a.hardware and a.mfd_screen is None, "never the real MFD"
    a.book.EVERY_S = 0.0
    a.check_monitor, a.stopwatch = lambda: None, A.Stopwatch(clock=lambda: a.t)
    a.tel.update = lambda dt: None
    a.hw.poll = lambda: []
    a.hw.mfd = Joystick()
    a.ship_list.ships = ships.Ships({"made": "2026-11-05", "game": "4.10", "ships": []})
    return a


app = start()


def step(secs=0.05):
    for _ in range(max(1, round(secs / 0.05))):
        app.update(0.05)


def raw(number, down=True):
    """One of the MFD's buttons, by the number Windows gives it (from 0)."""
    (app.hw.mfd.down.add if down else app.hw.mfd.down.discard)(number)
    app.on_input(("button", number, down))


def tap(number):
    raw(number)
    step()
    raw(number, False)
    step()


def press(act):
    tap(app.hw.buttons_for(act)[0])


drawn = []
real_text = A.Painter.text


def note_text(self, surface, text, pos, size=24, color="fg", anchor="center", box=False, inverse=False, **more):
    drawn.append((str(text), color, inverse))
    return real_text(self, surface, text, pos, size=size, color=color, anchor=anchor, box=box, inverse=inverse, **more)


def texts():
    """Everything written on the screen now: (words, color, lit)."""
    drawn.clear()
    A.Painter.text = note_text
    app.render()
    A.Painter.text = real_text
    return list(drawn)


def words():
    return [text for text, _, _ in texts()]


def lit():
    """The button labels that are lit now."""
    return {n for n, lab in app.page.labels().items() if pages.norm_label(lab)[1]}


step(3.0)
panel_page, menu = app.pages["SHIP"], app.pages["MENU"]
assert app.page is panel_page and app.panel_id == "ship"

# ---- MENU's own label: dim, unless you're using it
assert ("MENU", "dim", False) in texts(), "on a panel, MENU is dim: it's always there, and it isn't one of the ship's buttons"
app.misl_preview_until = app.t + 8.0
step(0.1)
assert ("MISL\nCLR", "missile", True) in texts() and "MENU" not in words(), "a missile warning still takes its place, lit"
press("osb18")
step(0.5)
assert ("MENU", "dim", False) in texts()
press("osb18")
step(0.3)                # (a press flips a label for a moment)
assert app.page is menu and ("MENU", "fg", True) in texts(), "in MENU, it's lit"
for name in ("TEST", "CAL"):
    app.goto(name)
    step(0.5)
    assert ("MENU", "dim", False) in texts(), name
    app.goto("MENU")
print("the MENU label: dim on your panels and the other pages, lit while you're in MENU")

# ---- what MENU lists
app.goto("SHIP")
press("osb18")
labels = {n: pages.norm_label(lab)[0] for n, lab in menu.labels().items()}
assert labels == {1: "SHIP", 2: "PANEL 2", 3: "PANEL 3", 11: "TEST", 12: "CAL", 13: "MAP", 14: "EDITOR", 15: "EXIT", 18: "MENU"}, labels
for act in ("osb19", "osb20", "osb16", "osb17"):
    press(act)
    assert app.page is menu, act
assert {"HSI", "SYS"} <= set(app.pages), "those two pages are still in the app, for later. MENU just doesn't list them"
app.hangar = types.SimpleNamespace(error=None, state=lambda: {"online": True, "remaining_s": 600, "lights": ["green"] * 5})
said = words()
assert not any("HANGAR" in text or text in ("ONLINE", "OFFLINE") for text in said), "MENU is about the MFD, not the exec hangar"
app.hangar = None
print("MENU lists your panels, TEST, CAL, MAP, EDITOR and EXIT. No HSI, SYS or exec hangar")

# ---- EDITOR opens the editor on the PC, as the tray menu does
assert not started
press("osb14")
assert app.page is menu and len(started) == 1 and started[0][-2:] == ["-m", "scmfd.editor"], started
assert app.popup[1] == "OPENING THE EDITOR\nON YOUR PC"
assert lit() == {1, 18}, "and it doesn't stay lit"
step(4.0)
print("EDITOR: opens the editor in your browser, and MENU stays up")

# ---- which labels are lit
first = lit()
assert first == {1, 18}, "the panel that's showing, and MENU itself"
for act, name in (("osb11", "TEST"), ("osb12", "CAL")):
    press(act)
    assert app.page.name == name
    press("osb18")
    assert app.page is menu and lit() == first, f"nothing stays lit after {name}"
    press(act)
    press("osb18")
    press("osb18")
    assert app.page is panel_page, f"and MENU's own button goes back to your panel, not to {name}"
    press("osb18")
press("osb2")
assert app.page is panel_page and app.panel_id == "panel-2"
press("osb18")
assert lit() == {2, 18}, "the lit one is always the panel that's showing"
press("osb1")
press("osb18")
assert lit() == first
print("lit labels in MENU: only the panel that's showing and MENU, whatever you opened before")

# ---- what MENU shows about the MFD
said = words()
at = said.index("SHIP LIST")
assert said[at + 1] == "5 NOV 2026", "when the ship list in use was made"
for row in ("GAME", "MFD", "DISPLAY", "LIGHTS"):
    assert row in said, row
assert "DATA" not in said and "UPDATES OFF" not in said and not any("NEWER" in text for text in said)
app.ship_list.choose(update=False)
said = texts()
assert ("UPDATES OFF", "dim", False) in said and ("5 NOV 2026", "fg", False) in said, "the list is used, but not kept up to date"
app.ship_list.choose(update=True)
app.ship_list.error = "no internet"
said = texts()
assert ("UPDATE CHECK FAILED", "warn", False) in said and ("5 NOV 2026", "fg", False) in said
app.ship_list.error = None
app.ship_list.choose(use=False)
assert "SHIP LIST" not in words(), "not if you've switched the ship list off"
app.ship_list.choose(use=True)
app.ship_list.ships = ships.Ships()
said = words()
assert said[said.index("SHIP LIST") + 1] == "NOT FOUND", "or it says there isn't one"
app.ship_list.ships = ships.Ships({"made": "2026-12-25", "game": "", "ships": []})
said = words()
assert said[said.index("SHIP LIST") + 1] == "25 DEC 2026"
print("MENU shows the ship list's date, if you use the list, and says if it isn't being kept up to date")

# ---- GAME: is it running, and what are you in
tel = types.SimpleNamespace(live=False, ship=None, on_foot=False)
assert pages.game_text(False, tel, "WAITING FOR GAME") == ("NOT RUNNING", "dim")
assert pages.game_text(None, tel, "WAITING FOR GAME") == ("NOT RUNNING", "dim"), "Windows can't say, but nothing is answering"
assert pages.game_text(False, tel, "OFF") == ("NOT RUNNING", "dim")
for status in ("NO DATA - RECONNECTING", "STREAM ENDED", "WAITING FOR GAME"):
    assert pages.game_text(True, tel, status) == ("WAITING FOR DATA", "fg"), "running, with nothing to show yet: normal in its menus"
for status in ("TELEMETRY OFF IN GAME", "CAN'T READ GAME FILES", "OFF", "ERROR UNAVAILABLE"):
    assert pages.game_text(True, tel, status) == ("NO SHIP DATA", "warn"), status
tel.live = True
assert pages.game_text(True, tel, "LIVE") == ("RUNNING", "fg")
tel.on_foot = True
assert pages.game_text(True, tel, "LIVE") == ("ON FOOT", "fg")
tel.ship, tel.on_foot = "RSI ZEUS MK II CL", False
assert pages.game_text(True, tel, "LIVE") == ("RSI ZEUS MK II CL", "fg")
tel.ship = "CRUSADER INDUSTRIES MERCURY STAR RUNNER"
assert pages.game_text(None, tel, "LIVE") == ("CRUSADER INDUSTRIES ME", "fg"), "a long name is cut to fit the row"
said = texts()
assert said[[t[0] for t in said].index("GAME") + 1] == ("NO SHIP DATA", "warn", False), "(here, telemetry is switched off in config.json)"
print("MENU's GAME row: not running, waiting for data, no ship data, on foot, or the ship you're in")

# ---- SETUP: only while the editor's Setup list has something left
ready = {"mfd": {"controls": True, "screen": True, "mapped": True, "calibrated": True}, "telemetry": {"windows": True},
         "gamelog": {"reading": "C:/Game.log"}}
assert checks.setup_left(ready, True) == []
assert checks.setup_left(ready, False) == ["Check the keys"]
assert checks.setup_left(dict(ready, telemetry={"windows": None}), True) == [], "Windows can't say: that isn't something to do"
everything = {"mfd": {"controls": False, "screen": False, "mapped": False, "calibrated": False}, "telemetry": {"windows": False},
              "gamelog": {"reading": ""}}
assert checks.setup_left(everything, False) == [
    "Connect the MFD's buttons", "Connect the MFD's screen", "Map the MFD's buttons", "Calibrate the MFD's screen",
    "Switch on the game's telemetry", "Find Game.log", "Check the keys"], "the same list, in the same order, as the editor's Settings tab"
assert app.setup_left() is None and "SETUP" not in words(), "a preview window has no MFD to set up"
app.hardware = True                 # (only for this: what the list says with a real MFD)
before = (app.mon, app.cfg["display"].get("viewport"))
app.mon, app.cfg["display"]["viewport"] = object(), [0, 0, 100]
left = app.setup_left()
assert left == ["Find Game.log", "Check the keys"], left
(store.folder / "editor-settings.json").write_text('{"joystick": null, "keys_checked": true}', encoding="utf-8")
assert app.setup_left() == ["Find Game.log"], "the editor's own tick for the keys counts"
(store.folder / "editor-settings.json").write_text("{", encoding="utf-8")
assert app.setup_left() == ["Find Game.log", "Check the keys"], "a file that can't be read is just not ticked"
app.hardware = False
app.mon, app.cfg["display"]["viewport"] = before
app.setup_left = lambda: ["Find Game.log", "Check the keys"]
app.goto("SHIP")
press("osb18")
said = texts()
at = [t[0] for t in said].index("SETUP")
assert said[at + 1] == ("2 TO DO", "warn", False) and said[at + 2][0] == "FIND GAME.LOG  +1 MORE", said[at:at + 3]
app.setup_left = lambda: ["Check the keys"]
step(4.0)
said = texts()
at = [t[0] for t in said].index("SETUP")
assert said[at + 1] == ("1 TO DO", "warn", False) and said[at + 2][0] == "CHECK THE KEYS", "it keeps up while MENU is showing"
app.setup_left = lambda: []
step(4.0)
assert "SETUP" not in words(), "all done: nothing about it"
del app.setup_left
print("MENU's SETUP row: how many things are left on the editor's Setup list, and the first one. Gone when there are none")

# ---- UPDATE: a newer version of the app is out
assert "UPDATE" not in words()
app.releases.newer = "1.4.0"
said = texts()
at = [t[0] for t in said].index("UPDATE")
assert said[at + 1] == ("V1.4.0 AVAILABLE", "warn", False), said[at:at + 2]
app.releases.newer = None
assert "UPDATE" not in words()
print("MENU's UPDATE row: only when a newer version is out")

# ---- MAP: it asks first, and says how to leave
mapping = app.pages["MAP"]
was = copy.deepcopy(app.cfg["controls"])
press("osb13")
assert app.page is mapping and mapping.intro, "MAP doesn't start straight away"
labels = {n: pages.norm_label(lab)[0] for n, lab in mapping.labels().items()}
assert labels == {13: "START", 18: "BACK"}, labels
said = " ".join(words())
assert "BACK" in said and "START" in said and "KEEP" in said, said
for act in ("osb1", "osb20", "inner4", "sym_up", "cont_down"):
    press(act)
    assert app.page is mapping and mapping.intro and not mapping.buttons, act
step(5.0)
assert app.page is mapping and mapping.intro, "it waits for as long as you like"
press("osb18")
assert app.page is menu and app.cfg["controls"] == was and app.popup is None or app.popup[0] != "text" or "CANCEL" not in app.popup[1], \
    "BACK just goes back: nothing was started, so nothing was cancelled"
assert app.page is menu and app.cfg["controls"] == was
press("osb13")
press("osb13")
assert app.page is mapping and not mapping.intro and mapping.i == 0 and not mapping.buttons, "START starts it"
said = " ".join(words())
assert "HOLD ANY BUTTON" in said and "3 SECONDS" in said, "how to leave is on the screen from the first step"

# a short press maps a button, as before
tap(30)
assert mapping.i == 1 and mapping.buttons == {30: "osb6"}
assert not any("KEEP HOLDING" in text for text in words())

# holding one leaves, and the screen says so while you hold
raw(31)
step(1.0)
assert app.page is mapping
counting = [text for text in words() if "KEEP HOLDING" in text]
assert counting and counting[0].rstrip().endswith("2"), counting
step(1.0)
counting = [text for text in words() if "KEEP HOLDING" in text]
assert counting and counting[0].rstrip().endswith("1"), counting
step(1.2)
raw(31, False)
step()
assert app.page is menu and app.popup[1] == "MAPPING CANCELLED\nOLD MAPPING KEPT"
assert app.cfg["controls"] == was, "nothing changed"
press("osb18")
assert app.page is panel_page, "and the buttons work as they did before"

# letting go early carries on
press("osb18")
press("osb13")
press("osb13")
raw(31)
step(2.0)
raw(31, False)
step(2.0)
assert app.page is mapping and mapping.i == 1 and not any("KEEP HOLDING" in text for text in words())

# starting over doesn't ask again
for number in range(32, 51):
    tap(number)
assert mapping.i == 20 and mapping.step.kind == "inner"
said = " ".join(words())
assert "HOLD ANY BUTTON" in said, "still there after the green buttons"
restart = mapping._osb_btn(16)
tap(restart)
tap(restart)
assert app.page is mapping and mapping.i == 0 and not mapping.intro and not mapping.buttons
raw(5)
step(3.2)
raw(5, False)
step()
assert app.page is menu and app.cfg["controls"] == was
print("MAP: asks before it starts, BACK leaves, and holding any button for 3 seconds leaves at any step")

# ---- an MFD that has never been mapped: nothing to go back to, so it starts straight away
app = start(mapped=False)
step(1.0)
app.goto("MAP")
mapping = app.pages["MAP"]
assert app.page is mapping and not mapping.intro and mapping.i == 0
assert "HOLD ANY BUTTON" in " ".join(words())
print("MAP on an MFD that isn't mapped yet: starts at the first step")
