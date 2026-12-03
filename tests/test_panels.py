"""Several panels on the MFD: the 1/2/3 switch, SYM, buttons that open a panel, MENU, and changes from the editor.
It uses the real app code, with a temporary folder and stand-ins for the MFD, its screen and the key sender."""
import copy
import logging
import os
import pathlib
import sys
import tempfile
import time
import types

os.environ["SDL_VIDEODRIVER"] = "dummy"
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import pygame  # noqa: E402

import scmfd.app as A  # noqa: E402
from scmfd import config, keys, pages, panel as P  # noqa: E402
from scmfd.preview import NORMAL_LIGHTS  # noqa: E402


def never(*args, **kwargs):
    raise SystemExit("FAILED: tried to send a real key")


keys._key_event = keys.KeySender.__init__ = never


def no_hardware(*args, **kwargs):
    raise SystemExit("FAILED: tried to use the real MFD's screen, lights, tray or game watcher")


A.Screen = A.Lights = A.Tray = A.GameWatch = A.find_screen = no_hardware
A.App._start_program = staticmethod(no_hardware)      # (MENU's EDITOR button would start the editor)
logging.getLogger("scmfd").setLevel(logging.ERROR + 1)
states = []
A.save_config = pages.save_config = lambda cfg: None
A.save_state = states.append
A.load_state = lambda: copy.deepcopy(states[-1]) if states else {}
active = ["starcitizen.exe"]
pages.keys.foreground_exe = lambda: active[0]
A.time = types.SimpleNamespace(strftime=lambda f: "3:00 PM", monotonic=lambda: 50.0, time=lambda: 1e9)
tmp = tempfile.TemporaryDirectory()
store = P.Store(pathlib.Path(tmp.name) / "my setup")


class Keys:
    def __init__(self):
        self.calls = []

    def send(self, k):
        self.calls.append("send")

    def hold(self, k, ok=None):
        self.calls.append("hold")

    def release(self):
        self.calls.append("release")

    def close(self, timeout=0):
        pass


def make(name, buttons, **other):
    return P.clean({"format": 1, "name": name, "buttons": buttons, **other})


ship = P.starter()
for n, b in enumerate(ship["buttons"].values()):
    if "choices" in b:
        b["choices"] = ["f1", "f2", "f3"]
    elif not b.get("in_game"):
        b["keys"] = f"ralt+{'abcdefghijklmnopqrstuvwxyz'[n]}"
ship["buttons"]["8"] = {"label": "MINING", "open": "panel-4"}
ship["buttons"]["i5"] = {"label": "WATCH", "action": "stopwatch"}
ship["name"] = "SHIP"
P._write(store.original_path, P.clean(ship))
store.set_up()
mining = store.add(make("MINING", {"11": {"label": "LASER", "keys": "m", "color": [90, 160, 255]}, "8": {"label": "HOME", "open": "ship"},
                                   "9": {"label": "MINING", "open": "panel-4"}, "7": {"label": "GONE", "open": "panel-99"},
                                   "6": {"label": "NONE", "open": ""}, "i5": {"label": "WATCH", "action": "stopwatch"},
                                   "i9": {"label": "X", "keys": "x"}, "1": {"label": "+", "keys": "f5", "hold": "MAX"},
                                   "10": {"label": "EJECT", "keys": "f9", "confirm": True}, "15": {"label": "Q", "keys": "q"}},
                        colors=P.THEMES["Teal"], style={"marks": list(P.styles.CHOICES["marks"])[-1]}))
combat = store.add(make("COMBAT MODE", {"11": {"label": "FIRE", "keys": "z"}}))
assert (mining, combat) == ("panel-4", "panel-5")

BUTTONS = {**{str(n): f"osb{n}" for n in range(1, 21)}, **{str(20 + n): f"inner{n}" for n in range(1, 17)},
           **{str(40 + n): a for n, a in enumerate(("brt_up", "brt_down", "brt_push", "cont_up", "cont_down", "mode_day", "mode_ngt",
                                                     "profile_1", "profile_2", "profile_3", "sym_up", "sym_down", "gain_up"))}}


def start(**options):
    cfg = config._merge(config.DEFAULTS, {"gamelog": {"enabled": False}, "telemetry": {"enabled": False}, "hangar": {"enabled": False},
                                          "controls": {"mapped": True, "buttons": BUTTONS}})
    a = A.App(types.SimpleNamespace(snapshot=None, window=True, map=False, list=False, verbose=False, editor=True), cfg=cfg,
              keys=Keys(), store=store, **options)
    a.start()
    assert not a.hardware and a.mfd_screen is None and a.mfd_lights is None and a.tray is None, "never the real MFD"
    a.book.EVERY_S = 0.0           # it always looks for changes here
    a.check_monitor, a.stopwatch = lambda: None, A.Stopwatch(clock=lambda: a.t)
    a.tel.update = lambda dt: None
    a.hw.poll = lambda: []
    step(a)
    step(a, 2.0)
    return a


def step(a=None, secs=0.05):
    a = a or app
    for _ in range(max(1, round(secs / 0.05))):
        a.update(0.05)


def button(act, down=True):
    app.on_input(("button", app.hw.buttons_for(act)[0], down))


def press(act, secs=0.05):
    button(act)
    step(secs=secs)
    button(act, False)
    step()


def settle():
    """Wait for popups, messages and button flashes to finish."""
    step(secs=4.0)


def shown():
    app.render()
    x, y, size = app.viewport()
    return pygame.image.tobytes(app.panel.subsurface(pygame.Rect(x, y, size, size)), "RGB")


drawn = []
real_paint = A.Painter.text


def note_text(self, surface, text, *args, **kwargs):
    drawn.append(str(text))
    return real_paint(self, surface, text, *args, **kwargs)


def words():
    drawn.clear()
    A.Painter.text = note_text
    app.render()
    A.Painter.text = real_paint
    return list(drawn)


def panel_now():
    """The panel that's showing, after making sure everything agrees."""
    assert app.page.name == "SHIP" and app.panel_id == app.book.at(str(app.profile))
    assert app.panel_used == app.book.panels[app.panel_id] == store.load(app.panel_id)[0]
    assert set(app.page.binds) == {pages.ShipPage.button_id(k) for k in app.panel_used["buttons"]}
    assert app.paint.colors["fg"] == tuple(app.panel_used["colors"]["fg"]) and app.style == app.panel_used["style"]
    assert app.cfg["ship_page"]["name"] == app.panel_used["name"]
    return app.panel_id


# ================================================================ the 1/2/3 switch
app = start()
assert app.profile == 1 and panel_now() == "ship", "your panel is on 1"
usual = shown()
press("profile_2")
assert app.popup[1] == "2 · PANEL 2" and panel_now() == "panel-2"
settle()
text = words()
assert "PANEL 2" in text and "EMPTY PANEL" in text and not any("PAUSED" in t for t in text)
active[0] = "notepad.exe"
step(secs=1.0)
assert not any("PAUSED" in t for t in words()), "there's nothing to pause on an empty panel"
active[0] = "starcitizen.exe"
empty = shown()
for act in [f"osb{n}" for n in range(1, 21) if n != 18] + [f"inner{n}" for n in range(1, 17)]:
    press(act, 1.2)
assert app.keys.calls == [] and panel_now() == "panel-2", "an empty panel's buttons do nothing"
press("profile_3")
assert app.popup[1] == "3 · PANEL 3" and panel_now() == "panel-3"
settle()
assert "PANEL 3" in words() and shown() != empty
press("profile_1")
assert panel_now() == "ship" and app.popup[1] == "1 · SHIP"
settle()
assert shown() == usual, "back on 1, it's exactly the same"
app.hit_until = app.t + 1.0
press("profile_2")
assert app.alerting and shown() != empty, "alerts show on every panel, even empty ones"
press("profile_1")
settle()
print("the switch: your panel on 1, and empty ones on 2 and 3 that do nothing")

# ================================================================ nothing carries over
tel = app.tel
tel.live, tel.source, tel.annun, tel.power = True, "TLM", dict(NORMAL_LIGHTS), {"WPN": True, "PWR": True, "THR": True, "SHLD": True}
by_label = {b["label"]: k for k, b in ship["buttons"].items()}
act_of = {k: f"inner{k[1:]}" if k.startswith("i") else f"osb{k}" for k in ship["buttons"]}
eject = next(k for k, b in ship["buttons"].items() if b.get("confirm") is True)
off = next(k for k, b in ship["buttons"].items() if b.get("confirm") == "off")
menu = next(k for k, b in ship["buttons"].items() if "choices" in b)
hold = next(k for k, b in ship["buttons"].items() if b.get("hold"))
ways = {"the switch": (lambda: button("profile_2"), lambda: button("profile_1")),
        "SYM": (lambda: button("sym_up"), lambda: button("sym_down")),
        "a button": (lambda: press("osb8"), lambda: press("osb8")),
        "the editor": (lambda: swap("1", [mining]), lambda: swap("1", ["ship"]))}


def swap(position, ids):
    switch = store.switch(store.ids())
    switch[position] = ids
    store.save_switch(switch, store.ids())
    step()


for way, (go, back) in ways.items():
    swap("1", ["ship", mining] if way == "SYM" else ["ship"])
    assert panel_now() == "ship"
    settle()
    app.keys.calls.clear()
    # a held key is let go straight away
    button(act_of[hold])
    step(secs=0.8)
    assert app.keys.calls == ["send", "hold"], way
    go()
    if way != "the editor":
        assert app.keys.calls == ["send", "hold", "release"], way
    step(secs=1.5)
    assert panel_now() != "ship" and app.keys.calls == ["send", "hold", "release"] and app.page.hold is None, way
    button(act_of[hold], False)
    settle()
    back()
    step()
    assert panel_now() == "ship", way
    settle()
    # so is a prompt, even when the next panel has the same button
    for key in (eject, off):
        app.keys.calls.clear()
        press(act_of[key])
        assert app.page.armed[0] is not None and app.page.prompting, (way, key)
        go()
        step()
        assert app.page.armed[0] is None and not app.page.prompting and app.page.note[0] == "" and panel_now() != "ship", (way, key)
        step(secs=0.4)
        press(act_of[key])
        back()
        step()
        step(secs=0.4)
        assert panel_now() == "ship" and not app.page.prompting, (way, key)
        assert app.keys.calls in ([], ["send"]), way          # ("send" = the other panel's own button)
        app.keys.calls.clear()
        press(act_of[key])
        assert app.keys.calls == [] and app.page.prompting, (way, "it asks again")
        settle()
    # a menu never sends anything once you've left its panel
    press(act_of[menu])
    assert app.page.choosing is not None
    go()
    step(secs=3.0)
    assert app.page.choosing is None and app.keys.calls == [], way
    back()
    step()
    settle()
    # the stopwatch keeps going, but leaving can't reset it
    app.stopwatch.reset()
    press("inner5")
    assert app.stopwatch.running
    button("inner5")
    assert not app.stopwatch.running and app.stopwatch.seconds > 0
    go()
    step(secs=2.0)
    assert app.page.action_down is None and not app.stopwatch.running and app.stopwatch.seconds > 0, way
    button("inner5", False)
    back()
    step()
    settle()
    # nor does what was just switched on, or a flash
    app.page.switched_on[off] = app.t
    button(act_of["11"])
    button(act_of["11"], False)
    assert app.osb_flash[0] == 11
    go()
    assert way == "the editor" or app.osb_flash[0] in (0, 8)
    step()
    assert app.page.switched_on == {} and app.osb_flash[0] == 0, way
    step(secs=0.5)
    back()
    step()
    settle()
swap("1", ["ship"])
settle()
tel.live, tel.source = False, "SIM"
tel.annun, tel.power = {}, {}
app.stopwatch.reset()
app.keys.calls.clear()
settle()
print(f"nothing carries over: held keys are let go, and prompts and menus are cancelled ({len(ways)} ways to change panels)")

# ================================================================ a press meant for the last panel
swap("2", [mining])
for wait_s, sent in ((0.0, 0), (0.1, 0), (0.2, 0), (0.3, 1), (1.0, 1)):
    for act in ("osb15", "inner9"):
        button("profile_1")
        step(secs=1.0)
        app.keys.calls.clear()
        button("profile_2")
        if wait_s:
            step(secs=wait_s)
        flash = app.osb_flash, app.inner_flash
        button(act)
        assert len(app.keys.calls) == sent, (wait_s, act, app.keys.calls)
        assert (flash == (app.osb_flash, app.inner_flash)) == (not sent), "if it does nothing, it doesn't flash either"
        step(secs=1.0)
        button(act, False)
        assert len(app.keys.calls) == sent, "keeping it down doesn't change that"
button("profile_1")
button("profile_2")
button("osb18")
assert app.page.name == "MENU", "MENU always works"
button("osb18", False)
button("profile_1")
app.misl_preview_until = app.t + 5
step()
button("profile_2")
button("osb18")
assert app.misl_ignored and app.page is app.pages["SHIP"], "and so does MISL CLR, which is on MENU's button during a warning"
button("osb18", False)
app.misl_preview_until = -1.0
settle()
app.keys.calls.clear()
print("a press in the first 0.25 seconds does nothing, so it can't set off the new panel's button")

# ================================================================ SYM
button("profile_1")
swap("1", ["ship", mining, combat])
settle()
seen = []
for _ in range(4):
    press("sym_down")
    seen.append((panel_now(), app.popup[1]))
assert seen == [(mining, "1 · MINING\n2 OF 3"), (combat, "1 · COMBAT MODE\n3 OF 3"), ("ship", "1 · SHIP\n1 OF 3"),
                (mining, "1 · MINING\n2 OF 3")]
press("sym_up")
assert panel_now() == "ship"
press("sym_up")
assert panel_now() == combat
press("profile_3")
press("profile_1")
assert panel_now() == combat and app.popup[1] == "1 · COMBAT MODE\n3 OF 3", "each position remembers its panel"
press("osb18")
assert app.page.name == "MENU"
press("sym_down")
assert panel_now() == combat, "from another page, it just goes back"
press("profile_2")
press("profile_3")
press("sym_down")
assert panel_now() == "panel-3" and app.popup[1] == "3 · PANEL 3", "with one panel, it stays on it"
press("gain_up")
assert app.popup[1] == "GAIN UP" and panel_now() == "panel-3"
settle()
app.goto("TEST")
press("sym_down")
assert app.page.name == "TEST" and app.popup[1] == "SYM DOWN", "TEST shows what SYM does, without leaving"
app.save_state()
assert states[-1]["panels"] == {"1": combat, "2": mining, "3": "panel-3"} and states[-1]["profile"] == 3
second = start()
assert second.book.current == app.book.current and second.profile == 3 and second.panel_id == "panel-3", "remembered after a restart"
assert second.page.name == "SHIP" and second.page.app.cfg["ship_page"]["name"] == "PANEL 3"
states[-1]["profile"] = 1
second = start()
assert second.panel_id == combat and 11 in second.page.binds and second.page.binds[11][0] == "FIRE"
for junk in ({"profile": 9, "panels": {"1": "gone"}}, {"panels": "x"}, {"profile": "2", "panels": {"2": None}}, {}):
    states.append(junk)
    second = start()
    assert second.panel_id == second.book.at(str(second.profile)), junk
print("SYM: the next or previous panel, all the way around, and each position remembers its panel")

# ================================================================ buttons that open a panel
button("profile_1")
swap("1", ["ship"])
swap("2", ["panel-2"])
settle()
app.keys.calls.clear()
assert panel_now() == "ship" and not app.page.labels()[8][1]
for where, live, loco in (("starcitizen.exe", True, "SEATED"), ("starcitizen.exe", True, "ON_FOOT"), ("notepad.exe", True, "EVA"),
                          ("notepad.exe", False, "SEATED")):
    active[0], tel.live, tel.locomotion = where, live, loco
    assert app.page.labels()[8][2] == "fg", "never dimmed, because it works on foot too"
    press("osb8")
    assert panel_now() == mining and app.popup[1] == "MINING", (where, live, loco)
    assert app.page.labels()[9][1] and not app.page.labels()[8][1], "the one for the panel that's showing is lit"
    step(secs=0.5)
    press("osb8")
    assert panel_now() == "ship" and app.popup[1] == "1 · SHIP"
    step(secs=0.5)
active[0], tel.live, tel.locomotion = "starcitizen.exe", False, "SEATED"
press("osb8")
settle()
for act, message in (("osb7", "PANEL NOT FOUND"), ("osb6", "NO PANEL CHOSEN")):
    press(act)
    assert panel_now() == mining and app.popup[1] == message
    assert not app.page.labels()[int(act[3:])][1]
press("osb18")
press("osb18")
assert panel_now() == mining, "it's still there after a look at MENU"
press("sym_down")
assert panel_now() == "ship", "SYM goes back"
settle()
press("osb8")
press("profile_3")
press("profile_1")
assert panel_now() == "ship", "so does the switch"
settle()
press("osb8", 2.0)
assert panel_now() == mining, "keeping it down only opens it once, even though HOME is the same button there"
settle()
press("sym_down")
assert app.keys.calls == [] and store.switch(store.ids())["1"] == ["ship"], "nothing is sent, and the switch hasn't changed"
settle()
print("buttons that open a panel: nothing is sent, and they work anywhere")

# ================================================================ MENU
press("osb18")
labels = app.page.labels()
assert {n: labels[n] for n in range(1, 6)} == {1: ("SHIP", True), 2: ("PANEL 2", False), 3: ("PANEL 3", False), 4: ("MINING", False),
                                               5: ("COMBAT\nMODE", False)}
assert [n for n in labels if n > 5] == [11, 12, 13, 14, 15, 18] and 10 not in labels and 16 not in labels
text = words()
assert "PRESS TO OPEN\nHOLD TO PUT ON 1" in text and [t for t in text if t in "123"] == ["1", "2", "3"] and "PROFILE" not in text
button("osb4")
step(secs=0.5)
assert app.page.name == "MENU" and app.page.labels()[4][1], "it waits to see if you'll hold it"
assert app.osb_flash[0] == 0 and app.page.labels()[1][1], "and stays lit until you let go"
button("osb4", False)
step()
assert panel_now() == mining and app.popup[1] == "MINING" and store.switch(store.ids())["1"] == ["ship"], "a press just opens it"
press("osb18")
assert app.page.labels()[4][1] and not app.page.labels()[1][1], "the panel that's showing is lit"
was = {pid: store.file(pid).read_bytes() for pid in store.ids()}
button("osb5")
step(secs=0.75)
assert app.page.name == "MENU"
step(secs=0.1)
assert panel_now() == combat and app.popup[1] == "COMBAT MODE\nIS NOW ON 1", "holding it puts it on this position"
assert store.switch(store.ids()) == {"1": [combat], "2": ["panel-2"], "3": ["panel-3"]}
step(secs=2.0)
button("osb5", False)
step()
assert panel_now() == combat and app.keys.calls == [] and {pid: store.file(pid).read_bytes() for pid in store.ids()} == was
press("profile_2")
press("osb18")
assert "PRESS TO OPEN\nHOLD TO PUT ON 2" in words()
button("osb2")
assert not app.page.labels()[2][1], "the one that's showing goes dark while it's down"
app.page.pressed = None
button("osb2", False)
press("osb1", 1.0)
assert panel_now() == "ship" and store.switch(store.ids()) == {"1": [combat], "2": ["ship"], "3": ["panel-3"]}, "on any position"
press("profile_1")
assert panel_now() == combat
press("osb18")
press("osb1", 1.0)
assert panel_now() == "ship" and store.switch(store.ids()) == {"1": ["ship"], "2": ["ship"], "3": ["panel-3"]}, "or on two"
settle()
assert shown() == usual, "swapped out and back, your panel is exactly the same"

press("osb18")                                        # changing your mind
button("osb4")
step(secs=0.3)
button("osb5")
step(secs=0.3)
assert app.page.name == "MENU"
button("osb4", False)
step(secs=0.3)
assert app.page.name == "MENU", "only the last one you pressed counts"
button("osb5", False)
step()
assert panel_now() == combat
press("osb18")
button("osb4")
step(secs=0.3)
button("osb18")
button("osb18", False)
assert app.page.name == "SHIP"
step(secs=2.0)
assert panel_now() == combat and store.switch(store.ids())["1"] == ["ship"], "leaving MENU cancels it"
button("osb4", False)
press("osb18")
button("osb4")
step(secs=0.3)
button("profile_3")
step(secs=2.0)
assert panel_now() == "panel-3" and store.switch(store.ids())["3"] == ["panel-3"], "so does the switch"
button("osb4", False)
button("profile_1")
settle()
for act, page in (("osb11", "TEST"), ("osb12", "CAL")):
    app.goto("MENU")
    press(act)
    assert app.page.name == page, act
app.goto("MENU")
for n in (6, 7, 8, 9, 10, 16, 17, 19, 20):       # (14 is EDITOR: see test_menu.py)
    press(f"osb{n}", 1.0)
    assert app.page.name == "MENU", n
app.press_osb(4)                                      # a mouse click in the test window never counts as held
step()
assert panel_now() == mining
press("sym_down")

# it can't be saved, or it's just been deleted
real_write = P._write


def full(path, data):
    raise OSError("the disk is full")


press("osb18")
P._write = full
press("osb4", 1.0)
P._write = real_write
assert app.page.name == "MENU" and app.popup[1] == "COULDN'T SAVE THAT"
assert store.switch(store.ids())["1"] == ["ship"] and app.book.at("1") == "ship"
press("osb4")
assert panel_now() == mining
press("osb18")
button("osb4")
step(secs=0.5)
app.book.EVERY_S = 999                               # so it finds out while it's putting it there
app.book.poll(1e9)
gone = store.delete(mining)
step(secs=1.0)
assert app.popup[1] == "COULDN'T SAVE THAT" and app.page.name == "MENU" and app.panel_id == "ship"
button("osb4", False)
press("osb18")
assert panel_now() == "ship" and words()
app.book.EVERY_S = app.book._next = 0.0
store.restore(gone)
step()
assert mining in app.book.panels
settle()
print("MENU: press a panel to open it, or hold it to put it on this position. Changing your mind cancels it")

# more panels than buttons
extra = [store.add(make(f"EXTRA {k}", {})) for k in range(5)]
step()
app.goto("MENU")
assert set(app.page.slots()[0]) == set(range(1, 11)) and app.page.slots()[1] == 1 and app.page.labels()[10][0] == "EXTRA 4"
extra += [store.add(make(f"EXTRA {k}", {})) for k in range(5, 25)]
step()
assert len(store.ids()) == P.MAX_PANELS
found, pages_seen = [], []
for _ in range(4):
    slots, count = app.page.slots()
    assert count == 4 and 10 not in slots and len(slots) == (9 if len(pages_seen) < 3 else 3)
    pages_seen.append(app.page.labels()[10])
    found += list(slots.values())
    assert words()
    press("osb10", 1.0)
assert found == store.ids() and pages_seen == ["MORE\n1/4", "MORE\n2/4", "MORE\n3/4", "MORE\n4/4"] and app.page.screen == 0
press("osb10")
press("osb10")
want = app.page.slots()[0][3]
button("osb3")
step(secs=0.4)
for pid in extra[:12]:
    store.delete(pid)
step(secs=0.2)
button("osb3", False)
step()
assert app.panel_id in (want, "ship") and (want in app.book.panels) == (app.panel_id == want), "never a different one from the one pressed"
app.goto("MENU")
for pid in extra[12:]:
    store.delete(pid)
step()
assert app.page.slots()[1] == 1 and words()
press("sym_down")
settle()
for name, want in (("SHIP", "SHIP"), ("COMBAT MODE", "COMBAT\nMODE"), ("ABCDEFGHIJKL", "ABCDEFGH\nIJKL"), ("A B C D E F", "A B C D\nE F"),
                   ("12345678", "12345678"), ("AB CDEFGHIJK", "AB\nCDEFGHIJ"), ("12345678 ABC", "12345678\nABC")):
    assert pages.wrap_name(name) == want, (name, pages.wrap_name(name))
print("MENU has room for all 30, with MORE for the next ones")

# ================================================================ every panel looks the same however you get to it
# each one in an app that has never shown another panel, compared with this one, which has shown them all many times
before = store.switch(store.ids())
alone = {}
for pid in ("ship", mining, combat, "panel-3"):
    swap("1", [pid])
    states.append({"profile": 1, "panels": {"1": pid}})
    fresh_app, app = app, start()
    step(secs=4.0)
    assert panel_now() == pid
    alone[pid] = shown()
    app = fresh_app
assert len(set(alone.values())) == 4
for pid in (combat, mining, "ship", "panel-3", mining, "ship", combat, "panel-3", "ship"):
    swap("1", [pid])
    settle()
    assert panel_now() == pid and shown() == alone[pid], pid
swap("1", before["1"])
states.clear()
settle()
print("every panel looks exactly the same, whatever was showing before it")

# ================================================================ changes from the editor
assert panel_now() == "ship"
app.keys.calls.clear()


def save(pid, change):
    p = copy.deepcopy(store.load(pid)[0])
    change(p)
    time.sleep(0.02)
    store.save(P.clean(p), pid)
    step()


press(act_of[eject])
button(act_of[hold])                                  # (this cancels the prompt)
step(secs=0.8)
assert app.keys.calls == ["send", "hold"]
save(combat, lambda p: p.update(name="FIGHTING"))
swap("3", ["panel-3", combat])
step(secs=1.0)
assert app.keys.calls == ["send", "hold"] and app.page.hold[2] and app.popup[1] == app.page.holds[app.page.hold[0]],     "another panel's changes don't interrupt this one (the popup is the held button's own message)"
button(act_of[hold], False)
step()
press(act_of[eject])
save("ship", lambda p: p["buttons"]["11"].update(label="WHEELS"))
assert app.page.binds[11][0] == "WHEELS" and app.popup[1] == "PANEL UPDATED" and app.page.armed[0] is not None
save("ship", lambda p: p["buttons"]["11"].update(label=ship["buttons"]["11"]["label"]))
settle()
assert shown() == usual and panel_now() == "ship"
app.goto("MENU")
app.popup = None
save("ship", lambda p: p["buttons"]["11"].update(label="WHEELS"))
assert app.page.name == "MENU" and app.popup is None
swap("1", [combat])
assert app.page.name == "MENU" and app.popup is None and app.panel_id == combat, "on another page, you stay there"
assert app.page.labels()[5] == ("FIGHTING", True)
press("osb18")
assert panel_now() == combat
swap("1", ["ship"])
assert panel_now() == "ship" and app.popup[1] == "1 · SHIP" and app.t < app.panel_guard
save("ship", lambda p: p["buttons"]["11"].update(label=ship["buttons"]["11"]["label"]))
for junk in ("{", "[]", '{"format": 1, "buttons": {"18": {}}}'):
    time.sleep(0.02)
    good = store.path.read_bytes()
    store.path.write_text(junk, encoding="utf-8")
    step()
    assert app.panel_id == "ship" and app.page.binds[11][0] == ship["buttons"]["11"]["label"]
    store.path.write_bytes(good)
    step()
press("osb8")
assert panel_now() == mining
kept = store.delete(mining)
step()
assert panel_now() == "ship", "if the one you opened is deleted, it goes back"
store.restore(kept)
step()
settle()
assert shown() == usual and app.keys.calls in (["send", "hold", "release"],)
print("changes from the editor show straight away, and never interrupt a panel that hasn't changed")

# ================================================================ mapping buttons and other pages
swap("2", [combat])
app.goto("MAP")
app.set_profile(2)
assert app.page.name == "MAP" and app.profile == 2 and app.book.at("1") != combat
app.cancel_mapping()
assert app.page.name == "MENU" and app.panel_id == app.book.at("2"), "ready with the right panel"
press("osb18")
panel_now()
app.set_profile(1)
app.goto("MAP")
app.finish_mapping()
assert panel_now() == "ship"
app.goto("CAL")
press("sym_down")
assert panel_now() == "ship"
app.goto("HSI")
app.save_state()
second = start()
assert second.page.name == "SHIP", "it always starts on this position's panel"


# ================================================================ Show on MFD
class FakeMirror:
    showing, blocked = False, ""

    connected, found = False, 0          # (the Settings tab: no editor here)

    def commands(self):
        return []

    def settings(self, state):
        pass

    def __init__(self):
        self.calls = []

    def picture(self):
        return None

    def button(self, *a):
        self.calls.append(("button",) + a)

    def view(self, *a):
        pass

    def position(self, n):
        self.calls.append(("position", n))

    def step(self, by):
        self.calls.append(("step", by))


step()
press("sym_down")
swap("1", ["ship", combat])
settle()
app.keys.calls.clear()
app.goto("MENU")
button("osb5")                                        # the preview comes on just as you press a panel in MENU
app.mirror = FakeMirror()
app.game_watch, app.mon = types.SimpleNamespace(running=False, session=0, started_at=None, seen_at=None), object()
app.mirror.showing = True
app._update_mirror()
assert app.mirroring
switch_before = store.switch(store.ids())
step(secs=2.0)
button("osb5", False)
step()
assert app.page.name == "MENU" and store.switch(store.ids()) == switch_before, "that does nothing"
app.mirror.showing = False
app._update_mirror()
press("osb18")
panel_now()
app.mirror.showing = True
app._update_mirror()
app.mirror.calls.clear()
press("sym_down")
press("sym_up")
assert app.mirror.calls == [("step", 1), ("step", -1)] and app.book.current["1"] == "ship", "SYM goes to the editor"
app.mirror.calls.clear()
press("profile_3")
press("profile_3")
press("profile_2")
assert app.mirror.calls == [("position", 3), ("position", 2)] and app.profile == 2, "so does the switch, and the MFD follows it too"
app.mirror.calls.clear()
save(combat, lambda p: p.update(name="AGAIN"))
assert app.panel_id != mining
swap("2", [mining])
assert app.popup is None and app.panel_id == mining and app.mirroring, "no popups over the preview"
press("osb11", 1.0)
assert app.mirror.calls == [("button", "11", True), ("button", "11", False)]
app.mirror.showing = False
app._update_mirror()
assert not app.mirroring and panel_now() == mining and app.keys.calls == [], "and then it shows this position's panel"
print("Show on MFD: SYM and the switch also choose the panel in the editor")

# ================================================================ without a library, everything is as it was
plain = A.App(types.SimpleNamespace(snapshot="x", window=False, map=False, list=False, verbose=False, editor=True),
              cfg=config._merge(config.DEFAULTS, {"gamelog": {"enabled": False}, "telemetry": {"enabled": False},
                                                  "hangar": {"enabled": False}}), keys=Keys())
plain.start()
assert plain.book is None and plain.panel_guard < 0
plain.goto("MENU")
assert {n: pages.norm_label(v)[0] for n, v in plain.page.labels().items() if n not in (15, 18)} == pages.MenuPage.ITEMS \
    == {3: "SHIP", 11: "TEST", 12: "CAL", 13: "MAP", 14: "EDITOR"}
plain.do_action("sym_up", True)
assert plain.popup[1] == "SYM UP"
print("ALL OK")
