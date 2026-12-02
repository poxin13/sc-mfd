"""EJECT: the first press shows a big warning, and once it's sent and the game says you've left the ship, SIGNAL LOST
for a moment (a setting). Not every ship can eject, so nothing more happens if you're still in it. With stand-ins
for the game and the key sender: no keys are really sent."""
import logging
import os
import pathlib
from collections import deque
import sys
import time
import types

os.environ["SDL_VIDEODRIVER"] = "dummy"
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import pygame  # noqa: E402

import scmfd.app as A  # noqa: E402
from scmfd import config, keys as K, pages, panel as P, render  # noqa: E402


def never(*args, **kwargs):
    raise SystemExit("FAILED: tried to send a real key")


K._key_event = K.KeySender.__init__ = never
saved = []
A.save_config = lambda cfg: saved.append(dict(cfg["eject"]))
A.save_state = pages.save_config = lambda *a: None
A.checks.telemetry_enabled = lambda: None
active = ["starcitizen.exe"]
pages.keys.foreground_exe = lambda: active[0]
panel = P.starter()
for n, b in enumerate(panel["buttons"].values()):
    if "choices" in b:
        b["choices"] = ["f1", "f2", "f3"]
    elif not b.get("in_game"):
        b["keys"] = f"ralt+{'abcdefghijklmnopqrstuvwxyz'[n]}"
panel["buttons"]["9"] = dict(panel["buttons"]["9"], label="DESTRUCT", name="SELF DESTRUCT SEQUENCE", confirm=True)
panel.pop("preset", None)
panel["buttons"]["9"].pop("preset", None)
cfg = config._merge(config.DEFAULTS, {"gamelog": {"enabled": False}, "telemetry": {"enabled": False}, "hangar": {"enabled": False}})
P.apply(P.clean(panel), cfg)
sent = []
app = A.App(types.SimpleNamespace(snapshot="x", window=False, map=False, list=False, verbose=False), cfg=cfg,
            keys=types.SimpleNamespace(send=sent.append, hold=lambda *a, **k: None, release=lambda: None, close=lambda **k: None))
app.start()
tel = app.tel
tel.update = lambda dt: None
S = app.viewport()[2]
drawn = []
real_text = render.Painter.text


def note(self, surface, text, pos, size=24, *a, **k):
    drawn.append((str(text), pos, size))
    return real_text(self, surface, text, pos, size, *a, **k)


render.Painter.text = note


def step(secs):
    for _ in range(max(1, round(secs / 0.05))):
        app.update(0.05)


def words():
    drawn.clear()
    app.render()
    return [t for t, _, _ in drawn]


def fresh():
    active[0] = "starcitizen.exe"
    tel.live, tel.source, tel.locomotion, tel.ship, tel.on_foot = True, "TLM", "SEATED", "RSI ZEUS CL", False
    tel.power = {k: True for k in ("PWR", "THR", "WPN", "SHLD", "COOL", "RADR", "LIFE", "GRAV", "EMIT")}
    tel.annun, tel.ifcs = {}, {"CPLD": True, "ESP": True}
    app.hit_until, app.misl_preview_until, app.misl_ignored, app.signal_lost_until = -1.0, -1.0, False, -1.0
    app._eject_watch, app.game_tlm = None, types.SimpleNamespace(events=deque(maxlen=20), status="LIVE")
    app.popup = None
    app.goto("SHIP", remember=False)
    step(3.0)
    sent.clear()


class Lines(logging.Handler):
    def __init__(self):
        super().__init__()
        self.lines = []

    def emit(self, record):
        self.lines.append(record.getMessage())


said = Lines()
logging.getLogger("scmfd").addHandler(said)
logging.getLogger("scmfd").setLevel(logging.INFO)


def eject():
    """Both presses: EJECT is sent."""
    app.press_osb(17)
    step(0.5)
    app.press_osb(17)
    step(0.1)


def leave():
    """What the game says once you've ejected: out of your seat, in EVA."""
    tel.locomotion, tel.ship, tel.on_foot = "EVA", None, True
    step(0.1)


ship = app.pages["SHIP"]
fresh()
assert not ship.warning_up
app.press_osb(17)
step(0.1)
w = words()
assert ship.warning_up and "EJECT?" in w and "PRESS AGAIN" in w and not sent, "the first press: a big warning, nothing sent"
assert not any("PRESS AGAIN" in t and t != "PRESS AGAIN" for t in w), "instead of the small prompt"
# it's big, solid, and stays inside the middle of the screen, clear of the side labels
box = pygame.Rect(0, 0, round(S * ship.WARNING_SIZE[0]), round(S * ship.WARNING_SIZE[1]))
box.center = (round(S / 2), round(S * 0.445))
assert box.top >= S * 0.26 and box.bottom <= S * 0.655 and box.left >= S * 0.18 and box.right <= S * 0.82, box
app.popup_brt()
w = words()
assert "EJECT?" in w and "BRT" not in w, "nothing covers it, not even the knob's popup"
step(ship.CONFIRM_S + 0.2)
assert not ship.warning_up and "EJECT?" not in words() and not sent, "it times out, and nothing is sent"
print("EJECT's first press: a big warning that nothing covers, in the middle of the screen, until it times out")

# the second press sends it, and once the game says you've left the ship, SIGNAL LOST
fresh()
said.lines.clear()
eject()
assert len(sent) == 1 and not ship.warning_up and app.signal_lost_until < app.t, "sent, but nothing more yet"
step(1.0)
assert app.signal_lost_until < app.t and "GEAR" in words(), "you're still in your seat"
leave()
assert app.t < app.signal_lost_until, "the game says you've left: SIGNAL LOST"
assert any("watching" in line and "RSI ZEUS CL" in line for line in said.lines), said.lines
assert any("locomotion SEATED -> EVA" in line for line in said.lines) and any("left RSI ZEUS CL" in line for line in said.lines), \
    ("the log says what the game reported", said.lines)
w = words()
assert "SIGNAL LOST" in w and "NO CARRIER" in w and "EJECT" not in w and "GEAR" not in w, ("only SIGNAL LOST", w)
app.popup_text("MFD CONNECTED")
assert "MFD CONNECTED" not in words(), "nothing covers it"
pictures = set()
for _ in range(6):
    app.render()
    pictures.add(pygame.image.tobytes(app.panel, "RGB"))
    step(0.1)
assert len(pictures) > 1, "the static moves"
step(A.SIGNAL_LOST_S)
assert "SIGNAL LOST" not in words() and "GEAR" in words(), "then the page is back by itself"
fresh()
eject()
leave()
tel.annun = {"HIT": "MAJOR_FLASHING"}
step(0.3)
assert app.t < app.signal_lost_until and app._alert_color() is None, "you've ejected: the ship's HIT alert doesn't show"
app.alert_flash = 100
assert app._light_level(True) == A.percent_to_level(app.lights), "and the button lights don't flash"
step(A.SIGNAL_LOST_S)
assert app._alert_color() is not None and app._light_level(True) in (0, 255), "a HIT that's still going shows afterwards"
tel.annun = {}
step(3.0)
app.signal_lost_until = app.t + 1.0
app.on_input(("button", 0, False))
assert app.t < app.signal_lost_until, "letting go doesn't"
app.on_input(("button", 0, True))
assert app.signal_lost_until < app.t, "any button brings the picture back"
print("the second press sends EJECT, and once you've left the ship, SIGNAL LOST: faint moving static, nothing over it, "
      "not even HIT, any button ends it")

# a ship without an ejection seat: you're still in it, so nothing more happens, and the log says so
fresh()
said.lines.clear()
eject()
step(A.EJECT_WATCH_S + 0.5)
assert app.signal_lost_until < app.t and app._eject_watch is None, "still seated in the same ship: no SIGNAL LOST"
assert any("still in RSI ZEUS CL" in line for line in said.lines), said.lines
leave()
assert app.signal_lost_until < app.t, "getting up later on isn't an eject"
# the other ways the game can say you've left
for how in ("on foot", "falling over a planet", "escape pod", "leave seat event"):
    fresh()
    tel.game_events = app.game_tlm.events
    app.game_tlm.events.append((time.time() - 5.0, "ACTOR_LEAVE_SEAT"))      # from before: never counts
    eject()
    step(0.5)
    assert app.signal_lost_until < app.t, (how, "not yet")
    if how == "on foot":
        tel.locomotion, tel.ship, tel.on_foot = "ON_FOOT", None, True
    elif how == "falling over a planet":                 # not EVA: the game may not say what you are while you fall
        tel.locomotion, tel.ship = "UNSPECIFIED", None
    elif how == "escape pod":
        tel.ship = "ESCAPE POD"
    else:
        app.game_tlm.events.append((time.time(), "ACTOR_LEAVE_SEAT"))
    step(0.1)
    assert app.t < app.signal_lost_until, how
# and what doesn't count
for how in ("enter seat event", "not sent", "no telemetry", "no telemetry when it was sent"):
    fresh()
    said.lines.clear()
    if how == "no telemetry when it was sent":
        tel.live = False
    eject()
    if how == "enter seat event":
        app.game_tlm.events.append((time.time(), "ACTOR_ENTER_SEAT"))
    elif how == "not sent":                              # the game stopped saying, which says nothing
        tel.locomotion, tel.ship = None, None
    elif how == "no telemetry":
        tel.live = False
    step(0.5)
    if how == "no telemetry when it was sent":
        tel.live = True
        leave()
        assert any("can't say" in line for line in said.lines), said.lines
    assert app.signal_lost_until < app.t, how
print("SIGNAL LOST only once the game says you've left: anything but seated (on foot, in EVA, falling over a planet), "
      "in another ship such as an escape pod, or a leave seat event; never still seated, without telemetry, or later on")

# not without EJECT being sent, not for other buttons that always need two presses, and not when it's off
fresh()
active[0] = "notepad.exe"
step(1.0)
app.press_osb(17)
step(0.5)
app.press_osb(17)
step(0.1)
assert not sent and app.signal_lost_until < app.t, "nothing was sent, so no SIGNAL LOST"
fresh()
app.press_osb(9)
step(0.1)
w = words()
assert ship.warning_up and "SELF DESTRUCT SEQUENCE?" in [t.replace("\n", " ") for t in w], \
    "any button that always needs two presses gets the big warning"
step(0.5)
app.press_osb(9)
step(0.1)
leave()
assert len(sent) == 1 and app.signal_lost_until < app.t and app._eject_watch is None, "but only EJECT gets SIGNAL LOST"
fresh()
app.on_tray("signal-lost:off")
assert saved[-1] == {"signal_lost": False} and app.settings_state()["signal_lost"] is False
eject()
leave()
assert len(sent) == 1 and app.signal_lost_until < app.t and "SIGNAL LOST" not in words(), "switched off in Settings"
for junk in ("signal-lost:", "signal-lost:yes", "signal-lost"):
    app.on_tray(junk)
assert app.cfg["eject"]["signal_lost"] is False
app.on_tray("signal-lost:on")
assert app.settings_state()["signal_lost"] is True and config.DEFAULTS["eject"] == {"signal_lost": True}
print("SIGNAL LOST: only after EJECT has really been sent, only for EJECT, and it can be switched off in Settings")

# a long name still fits inside the warning
fresh()
ship.binds[9] = ("X", ship.binds[9][1], "A VERY LONG NAME FOR A BUTTON", ship.binds[9][3])
app.press_osb(9)
step(0.1)
drawn.clear()
app.render()
p = app.paint
names = [(t, pos, size) for t, pos, size in drawn if t.endswith("?")]
assert len(names) == 1 and names[0][0].replace("\n", " ") == "A VERY LONG NAME FOR A BUTTON?", names
text, pos, size = names[0]
assert abs(pos[0] - S / 2) < 2 and size < 54 and p.measure(text, size)[0] <= box.w - p.px(80), (pos, size)
assert text.count("\n") == 1 and p.measure(text, size)[1] <= p.px(84) - p.px(10), "on two lines, inside its box"
fit = ship._warning_text("A" * 30, p.px(300), p.px(70))
assert p.measure(*fit)[0] <= p.px(300) and fit[0].endswith("?") and len(fit[0]) < 31, ("one long word is cut short", fit)
assert ship._warning_text("EJECT", box.w - p.px(80), p.px(74)) == ("EJECT?", 54), "EJECT itself is as big as it gets"
print("a long name gets smaller, then goes on two lines, and is cut short only if it has to be")
print("ALL OK")
