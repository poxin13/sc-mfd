"""The live preview: what it must never do, and that editing a panel never changes how its buttons behave."""
import base64
import copy
import io
import os
import pathlib
import random
import sys
import time
import types

os.environ["SDL_VIDEODRIVER"] = "dummy"
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import pygame  # noqa: E402

from scmfd import app as A, config, gamelog, hangar, keys, pages, panel as P, styles, wizard  # noqa: E402


# ---- anything the preview must never do makes this test fail
def never(what):
    def fail(*args, **kwargs):
        raise SystemExit(f"FAILED: the preview {what}")
    return fail


keys._key_event = never("tried to send a key")
keys.KeySender.__init__ = never("made a real key sender")
A.Screen = never("used the MFD's screen")
A.Lights = never("used the MFD's lights")
A.Tray = never("made a tray icon")
A.GameWatch = never("watched for the game")
A.GameLog = never("made a Game.log reader")
A.GameTelemetry = never("connected to telemetry")
A.startup.turn_on = A.startup.turn_off = never("changed what starts with Windows")
gamelog._find_installed_log = gamelog.running_sc_exe = never("looked for the game")
hangar._fetch = never("used the internet")
keys.foreground_exe = never("looked at which window is active")
A.subprocess.Popen = never("started a program")
pygame.joystick.init = pygame.joystick.Joystick = never("used game controllers")
config._write_json = never("saved settings")

from scmfd import preview as preview_module  # noqa: E402
from scmfd.preview import MOVE_S, SITUATIONS, Preview  # noqa: E402

panel = P.starter()
for n, b in enumerate(panel["buttons"].values()):
    if "choices" in b:
        b["choices"] = ["period", "rctrl+period", "ralt+period"]
    elif not b.get("in_game"):
        b["keys"] = f"ralt+{'abcdefghijklmnopqrstuvwxyz'[n]}"
panel = P.clean(panel)
pv = Preview(panel)
app = pv.app
# stop the clock and the server timer, so a picture only changes if the panel does
A.time = types.SimpleNamespace(strftime=lambda f: "3:00 PM", monotonic=time.monotonic, time=time.time)
app.gamelog.now.joined_at = None
assert not P.check(panel) and not pv.labels()[1], (P.check(panel), pv.labels()[1])


def play(secs, dt=1 / 30, draw_every=0.25):
    """Let time pass. Only some frames are drawn, and always the last one, because drawing is the slow part."""
    waited = 0.0
    while secs > 1e-9:
        part = min(dt, secs)
        secs -= part
        waited += part
        if secs <= 1e-9 or waited >= draw_every:
            waited = 0.0
            pv.__dict__.pop("draw", None)
        else:
            pv.draw = lambda: False
        pv.tick(part)


def looks(key):
    """How a button looks over about a second: (lit, color)."""
    out = set()
    bid = pages.ShipPage.button_id(key)
    for _ in range(24):
        play(1 / 24, draw_every=9)
        out.add(tuple(pv.page._looks()[bid][1:]))
    return out


def changed(**edit):
    new = copy.deepcopy(pv.panel)
    for key, b in edit.pop("buttons", {}).items():
        new["buttons"][key].update(b)
    for k, v in edit.items():
        new[k].update(v)
    pv.set_panel(P.clean(new))


# ---- every situation, in every style
for name in SITUATIONS:
    assert pv.show(name) and pv.status()["situation"] == name
    play(12)
for kind, choices in styles.CHOICES.items():
    frames = {}
    for choice in choices:
        pv.set_panel(panel)
        changed(style={kind: choice})
        pv.show("flying")
        play(1)
        frames[choice] = pv.frame
        play(1.5)
        assert pv.frame == frames[choice], "nothing else on the page changes"
        assert not pv.labels()[1], (kind, choice, pv.labels()[1])
        for name in ("gear", "turrets", "missile", "on_foot"):
            pv.show(name)
            play(1.6)
    assert len(set(frames.values())) == len(choices), f"every {kind} choice must look different"
    if kind == "plus_minus":      # the same for one button's own style
        for choice in choices:
            pv.set_panel(panel)
            changed(buttons={"1": {"symbol": choice}, "i2": {"symbol": choice}})
            pv.show("flying")
            play(0.5)
            assert (pv.frame == frames["hollow_arrows"]) == (choice == "hollow_arrows"), choice
pv.set_panel(panel)
print(f"{len(SITUATIONS)} situations and {sum(map(len, styles.CHOICES.values()))} styles: all work, and all look different")

# ---- GEAR and VTOL, whatever you change about them
edits = [{}, {"buttons": {"11": {"label": "WHEELS", "name": "DOWN", "keys": "f9"}, "i9": {"label": "HOVER"}}},
         {"buttons": {"11": {"color": [90, 160, 255]}, "i9": {"color": [200, 120, 255]}}},
         {"style": {"marks": "dots", "groups": "rocker", "plus_minus": "chevrons"}},
         {"colors": P.THEMES["Teal"]}, {"buttons": {"11": {"on_foot": True}, "i9": {"on_foot": True}}}]
for number, edit in enumerate(edits):
    for key, part in (("11", "gear"), ("i9", "vtol")):
        pv.set_panel(panel)
        changed(**edit)
        own = "button 11" if key == "11" else "button i9"
        normal = own if "color" in edit.get("buttons", {}).get(key, {}) else "fg"
        pv.show(part)
        play(0.2)
        assert looks(key) == {(False, normal)}, (number, part, "up")
        play(0.5)                                                   # now it's moving
        assert looks(key) == {(True, "warn"), (False, "warn")}, (number, part, "blinks amber while it moves")
        play(MOVE_S - 1.2)
        assert looks(key) == {(True, normal)}, (number, part, "lit when down")
        play(1.1)
        assert looks(key) == {(True, "warn"), (False, "warn")}, (number, part, "blinks on the way up")
        setattr(pv.ship, part, "RETRACTING")
        pv.ship.quantum = True
        assert (True, "warn") not in looks(key), (number, part, "never blinks in quantum travel")
pv.set_panel(panel)
pv.show("gear")
play(1.6)
assert pv.ship.gear == "DEPLOYING"
changed(buttons={"11": {"label": "LIVE"}})
assert pv.ship.gear == "DEPLOYING" and pv.text.endswith("blinks") and looks("11") == {(True, "warn"), (False, "warn")}
print("GEAR and VTOL: always blink while moving, whatever you change, even in the middle of it")

# ---- trying the buttons: the right keys are listed, and the ship reacts
pv.set_panel(panel)
pv.show("flying")
pv.sent.clear()


def tap(key):
    pv.press(key, True, yours=True)
    pv.press(key, False, yours=True)
    play(0.3)


def listed():
    out = [(s["what"], s["keys"]) for s in reversed(pv.sent)]
    pv.sent.clear()
    return out


for key, b in panel["buttons"].items():
    pv.show("flying")
    play(0.2)
    before = pv.ship.__dict__.get(b.get("state"))        # (the made-up ship starts with its doors closed and locked)
    tap(key)
    want = [] if b.get("in_game") or b.get("confirm") or "choices" in b else [("sends", P.pretty(b["keys"]))]
    assert listed() == want, (key, b["label"])
    if b.get("confirm"):
        tap(key)
        assert listed() == [("sends", P.pretty(b["keys"]))], (key, "the second press")
    if b.get("state") in pv.ship.__dict__ and b["state"] not in ("gear", "vtol", "transform"):
        assert getattr(pv.ship, b["state"]) is (not before), (key, "the ship reacts")
pv.show("flying")
tap("i1")
tap("i1")
assert pv.ship.power["WPN"] is False and len(listed()) == 1
play(3)
tap("i1")
assert pv.ship.power["WPN"] is True and len(listed()) == 1, "one press turns it back on"
pv.press("1", True, yours=True)
play(1.0)
assert listed() == [("sends", P.pretty(panel["buttons"]["1"]["keys"])), ("holds", P.pretty(panel["buttons"]["1"]["keys"]))]
pv.press("1", False, yours=True)
assert listed() == [("lets go of", P.pretty(panel["buttons"]["1"]["keys"]))]
for presses in (1, 2, 3, 4):
    pv.show("flying")
    for _ in range(presses):
        tap("20")
    play(1.5)
    assert listed() == [("sends", P.pretty(panel["buttons"]["20"]["choices"][(presses - 1) % 3]))], presses
pv.press("1", True, yours=True)
play(11)
assert not pv.down and listed()[-1][0] == "lets go of", "a button the browser forgot is let go"
for name in SITUATIONS:
    pv.show(name)
    play(6)
for key in panel["buttons"]:
    assert pv.show_button(key) and pv.status()["demo"] == key
    play(9)
assert not pv.sent, "only your own presses are listed"
pv.show("inactive")
for key in panel["buttons"]:
    tap(key)
    tap(key)
assert not pv.sent, "nothing is sent while the game isn't active"
for key in ("18", "0", "21", "i17", "x", ""):
    tap(key)
    assert app.page is pv.page, "pressing MENU never leaves the panel"
assert not pv.show("nonsense") and not pv.show_button("8")
pv.show("missile")
play(0.5)
assert app.misl_alert
tap("18")
assert not app.misl_alert and app.page is pv.page, "MISL CLR works: it's on MENU's button, and doesn't leave the panel"
print("trying buttons: lists exactly what would be sent, only for your own presses")

# ---- EJECT: SIGNAL LOST every time round, for as long as on the MFD, and never carried into another situation
pv.set_panel(panel)
assert pv.show("eject")
loop, starts, shown, was = sum(s[0] for s in pv.steps), 0, 0.0, False
for _ in range(round(2 * loop / 0.25)):
    play(0.25)
    now = app.t < app.signal_lost_until
    starts, shown, was = starts + (now and not was), shown + 0.25 * now, now
assert starts == 2 and abs(shown - 2 * A.SIGNAL_LOST_S) <= 0.6, ("SIGNAL LOST every time round", starts, shown)
for until, what in ((sum(s[0] for s in pv.steps[:4]) + 0.3, "sent, the game hasn't said yet"),
                    (sum(s[0] for s in pv.steps[:5]) + 0.5, "SIGNAL LOST")):
    for other in ("flying", "on_foot"):
        pv.show("eject")
        play(until)
        assert app._eject_watch is not None if what.startswith("sent") else app.t < app.signal_lost_until, what
        pv.show(other)
        play(0.1)
        assert app.signal_lost_until < app.t and app._eject_watch is None, ("another situation ends it", what, other)
        play(A.EJECT_WATCH_S)
        assert app.signal_lost_until < app.t, ("and being on foot there isn't an eject", what, other)
print("EJECT shows SIGNAL LOST every time round, as long as the MFD does, and never in another situation")

# ---- buttons that aren't finished yet
pv.set_panel(P.starter())
assert not pv.can_show("second_press") and not pv.can_show("turrets") and not pv.can_show("eject") and pv.can_show("gear")
pv.show("flying")
for key in P.starter()["buttons"]:
    tap(key)
    tap(key)
    assert pv.show_button(key)
    play(3)
    pv.show("flying")
assert not pv.sent and pv.page._looks()[11][1:] == (False, "dim")
print("buttons without keys: dim, and send nothing")

# ---- changes in the middle of everything
pv.set_panel(panel)
for start in (lambda: pv.press("20", True, yours=True), lambda: tap("i1"), lambda: pv.press("1", True, yours=True), lambda: tap("17")):
    for edit in ({"20": None}, {"i1": None}, {"1": None}, {"17": None}, {"20": {"label": "A", "keys": "x"}},
                 {"20": {"label": "T", "choices": ["f1", "f2"]}}, {"i1": {"label": "B", "keys": "", "in_game": True}}):
        pv.set_panel(panel)
        pv.show("flying")
        play(0.1)
        start()
        tap("20")
        tap("20")
        new = copy.deepcopy(panel)
        for key, b in edit.items():
            if b is None:
                del new["buttons"][key]
            else:
                new["buttons"][key] = b
        pv.set_panel(P.clean(new))
        play(2.5)
        pv.let_go()
print("removing or changing a button while it's in use: always safe")

rng = random.Random(4)
WORDS = ("", "+", "-", "GEAR", "PORT\nLOCK", "A\nB\nC", "WWWWWWWWWWWW", "É°→漢")
for trial in range(60):
    new = {"format": 1, "buttons": {}, "style": {k: rng.choice(list(v)) for k, v in styles.CHOICES.items()},
           "colors": {k: [rng.randrange(256) for _ in range(3)] for k in P.COLORS},
           "groups": rng.choice([[], [["1", "2"]], [["i1", "3"], ["11", "15"]], [["1", "5"], ["i9", "i12"]]])}
    for key in [str(n) for n in range(1, 21) if n != 18] + [f"i{n}" for n in range(1, 16)]:
        if rng.random() < 0.6:
            b = {"label": rng.choice(WORDS), "name": rng.choice(WORDS).split("\n")[0]}
            kind = rng.randrange(6)
            combo = rng.choice(["", "n", "ralt+f5"])
            b.update([{"keys": combo}, {"keys": combo, "hold": "MAX"}, {"keys": combo, "confirm": True},
                      {"keys": combo, "confirm": "off"}, {"choices": [combo, "x", "y"][:rng.choice((2, 3))]}, {"in_game": True}][kind])
            if rng.random() < 0.5:
                b["state"] = rng.choice(list(P.STATES))
            if rng.random() < 0.3:
                b["color"] = [rng.randrange(256) for _ in range(3)]
            if rng.random() < 0.3:
                b["symbol"] = rng.choice(list(styles.CHOICES["plus_minus"]))
            new["buttons"][key] = b
    new = P.clean(new)
    pv.set_panel(new)
    P.check(new)
    pv.labels()
    for name in rng.sample(list(SITUATIONS), 3):
        if pv.can_show(name):
            pv.show(name)
            play(1.2, 0.1)
    for key in rng.sample(list(new["buttons"]), min(4, len(new["buttons"]))):
        pv.show_button(key)
        play(2.0, 0.1)
        tap(key)
print("60 random panels: no problems")

# ---- labels that run into widgets
def runs_into(label, key="8", **widgets_):
    changed = copy.deepcopy(P.starter())
    changed["buttons"][key] = {"label": label, "keys": "f1"}
    changed["widgets"].update(widgets_)
    pv.set_panel(P.clean(changed))
    return [n["where"] for n in pv.labels()[1] if "runs into" in n["text"]]


assert runs_into("MINING") == [] and runs_into("COMBAT\nMODE") == ["button 8"] and runs_into("A\nB\nC")[0] == "button 8"
assert runs_into("COMBAT\nMODE", top=[]) == [], "nothing's there"
assert runs_into("ONE\nTWO", "6") == [], "it's beside the ship's name"
pv.set_panel(P.starter())
assert pv.labels()[1] == [], "the usual layout has no problems"
pv.set_panel(panel)
print("labels: you're told when one runs into a widget")

# ---- pictures of the styles don't affect the panel
changed_panel = copy.deepcopy(panel)
changed_panel["buttons"]["11"]["color"] = [90, 160, 255]
pv.set_panel(P.clean(changed_panel))
pv.show("landed")
play(1)
before = pv.frame, copy.deepcopy(app.cfg), app.style, dict(app.paint.colors), dict(pv.page.binds)
for kind, choices in styles.CHOICES.items():
    pictures = pv.pictures(kind)
    assert list(pictures) == list(choices) and len(set(pictures.values())) == len(choices), kind
    for png in pictures.values():
        assert pygame.image.load(io.BytesIO(base64.b64decode(png)), "x.png").get_width() > 60
pv.draw()
assert before == (pv.frame, app.cfg, app.style, app.paint.colors, pv.page.binds), "nothing about the panel changed"
pv.view(glow=float("nan"), brightness="lots")
pv.view(glow=99, brightness=-5)
assert app.glow == A.GLOW_MAX and app.brt == 0.05
print("style pictures: one for each choice, and the panel isn't affected")

# ---- it can't save settings, even if you press SAVE on the calibration page
for module in (A, pages, wizard, config):
    assert module.save_config is preview_module._never, module.__name__
assert A.save_state is config.save_state is preview_module._never
app.goto("CAL", remember=False)
app.press_osb(12)                       # move the picture...
assert app.page.dirty
app.press_osb(13)                       # ...and SAVE
assert not app.page.dirty, "SAVE was pressed"
app.on_tray("animation")
app._save_power()
app.save_state()
pv.show("flying")
assert app.page is pv.page
places = pv.places()
assert len(places) == 36 and places["11"][2] == "R" and places["i5"][2] == "T"
pv.close()
print("never sent a key, saved settings, or used the MFD, controllers, the game or the internet")
print("ALL OK")
