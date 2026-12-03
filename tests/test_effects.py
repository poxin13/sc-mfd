"""Effects: dimming while the game isn't in front, the data link when you sit down and get up, the ship's power
collapsing and warming up the picture, and static when you die. Each one can be switched off, any button ends it and
still does its job, and alerts still show over them (except once you're dead). With stand-ins for the game and the key
sender: no keys are really sent, and nothing touches the MFD."""
import logging
import os
import pathlib
import sys
import time
import types
from collections import deque

os.environ["SDL_VIDEODRIVER"] = "dummy"
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import pygame  # noqa: E402

import scmfd.app as A  # noqa: E402
from scmfd import config, crt, effects as FX, keys as K, mirror, pages, panel as P, situation as SIT  # noqa: E402
from scmfd.lights import percent_to_level  # noqa: E402


def never(*args, **kwargs):
    raise SystemExit("FAILED: tried to send a real key")


K._key_event = K.KeySender.__init__ = never
saved = []
A.save_config = lambda cfg: saved.append(dict(cfg.get("effects") or {}))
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
panel.pop("preset", None)
cfg = config._merge(config.DEFAULTS, {"gamelog": {"enabled": False}, "telemetry": {"enabled": False}, "hangar": {"enabled": False},
                                      "alerts": {"hit": "blink", "missile": "fade"},        # (test_alerts.py has the other styles)
                                      "effects": {"link_style": "scan"}})                   # (and test_link_styles.py)
P.apply(P.clean(panel), cfg)
sent = []
args = types.SimpleNamespace(snapshot="x", window=False, map=False, list=False, verbose=False)
app = A.App(args, cfg=cfg, keys=types.SimpleNamespace(send=sent.append, hold=lambda *a, **k: None, release=lambda: None,
                                                      close=lambda **k: None))
app.start()
assert not app.fx.live, "snapshots and the saved-record checks never show effects: their ship data is made up"
app.fx.live = True
tel = app.tel
tel.update = lambda dt: None
vx, vy, S = app.viewport()
ON = ("PWR", "THR", "WPN", "SHLD", "COOL", "RADR", "LIFE", "GRAV", "EMIT")
USUAL, LOW = percent_to_level(app.lights), percent_to_level(min(app.lights, A.LIGHT_STEP))
assert USUAL > LOW > 0, (app.lights, USUAL, LOW)


class Lines(logging.Handler):
    def __init__(self):
        super().__init__()
        self.lines = []

    def emit(self, record):
        self.lines.append(record.getMessage())


said = Lines()
logging.getLogger("scmfd").addHandler(said)
logging.getLogger("scmfd").setLevel(logging.INFO)


def step(secs, dt=0.02):
    for _ in range(max(1, round(secs / dt))):
        app.update(dt)


def settle():
    """Long enough for what the game says to count (see situation.py), and a moment more."""
    step(SIT.SETTLE_S + 0.04)


def words():
    drawn.clear()
    app.render()
    return [t for t, _ in drawn]


drawn = []
real_text = A.Painter.text


def note(self, surface, text, pos, size=24, *a, **k):
    drawn.append((str(text), size))
    return real_text(self, surface, text, pos, size, *a, **k)


A.Painter.text = note


def picture():
    app.render()
    return app.panel.subsurface(pygame.Rect(vx, vy, S, S)).copy()


def brightness(img, rect):
    r, g, b, _ = pygame.transform.average_color(img, pygame.Rect(rect))
    return r + g + b


LEFT = (0, round(S * 0.12), round(S * 0.13), round(S * 0.76))      # the left column of labels and their marks


def seat(ship="RSI ZEUS CL", locomotion="SEATED", role="PILOT"):
    tel.ship, tel.locomotion, tel.on_foot, tel.crew_role = ship, locomotion, locomotion in ("ON_FOOT", "EVA"), role


def fresh(ship="RSI ZEUS CL", locomotion="SEATED"):
    """Seated (or not) and flying normally, with the game in front, and nothing playing."""
    active[0] = "starcitizen.exe"
    app.cfg["effects"] = dict(config.DEFAULTS["effects"], link_style="scan")      # (test_link_styles.py has the other styles)
    tel.live, tel.source = True, "TLM"
    seat(ship, locomotion)
    tel.power = {k: True for k in ON}
    tel.annun, tel.ifcs = {}, {"CPLD": True, "ESP": True}
    app.hit_until, app.misl_preview_until, app.misl_ignored, app.signal_lost_until = -1.0, -1.0, False, -1.0
    app._eject_watch, app.game_tlm, app.gamelog = None, types.SimpleNamespace(events=deque(maxlen=20), status="LIVE"), None
    app.alert_flash = 0
    app.popup = None
    app.crt.stop()
    app.crt_off.stop()
    app.goto("SHIP", remember=False)
    app.page.fg_ok, app.page._next_fg = True, -1.0
    app.fx.reset()
    app.situation.reset()
    step(0.5)
    sent.clear()
    said.lines.clear()


ship_page = app.pages["SHIP"]
labels = len(set(ship_page.labels()) | {18}) + len(ship_page.inner_labels())      # and MENU
OSB11 = next(int(b) - 1 for b, act in app.cfg["controls"]["buttons"].items() if act == "osb11")


def press():
    """Press and let go of the MFD's button 11 (DOCK), as the MFD would."""
    app.on_input(("button", OSB11, True))
    app.on_input(("button", OSB11, False))


# ---- the game isn't in front: the labels and lights dim, after the glow, and come back
fresh()
normal = picture()
assert not app.fx_boxes and app._light_level(True) == USUAL
active[0] = "notepad.exe"
step(0.15)
assert 0 < app.fx.dim_k < 1 and LOW < app._light_level(True) < USUAL, ("it fades", app.fx.dim_k, app._light_level(True))
step(1.0)
dim = picture()
assert ship_page.paused and app.fx.dim_k == 1 and app._light_level(True) == LOW
assert len(app.fx_boxes) == labels and all(abs(level - FX.DIM_LEVEL) < 1e-9 for _, level in app.fx_boxes), app.fx_boxes
assert brightness(dim, LEFT) < 0.6 * brightness(normal, LEFT), (brightness(dim, LEFT), brightness(normal, LEFT))
assert "BUTTONS PAUSED: GAME NOT ACTIVE" in words(), "and it still says why"
middle = (round(S * 0.3), round(S * 0.3), round(S * 0.4), round(S * 0.1))
assert brightness(dim, middle) == brightness(normal, middle), "only the buttons dim, not the page"
ship_page.on_osb(11)
assert not sent, "and nothing is sent, as before"
# an alert still shows in full, and still flashes the lights
app.alert_flash, app.hit_until = 100, app.t + 2.0
while not app._hit_blink_on():
    step(0.02)
frame = (0, 0, S, round(A.FRAME_PX * S / A.BASE))
hit_dim = brightness(picture(), frame)
assert app._light_level(True) == percent_to_level(100), "HIT still flashes the lights"
active[0] = "starcitizen.exe"
step(1.0)
while not app._hit_blink_on():
    step(0.02)
hit_back = brightness(picture(), frame)
assert app.fx.dim_k == 0 and not app.fx_boxes, "back as soon as the game is in front"
assert abs(hit_dim - hit_back) < 3, ("the HIT frame is never dimmed", hit_dim, hit_back)
app.hit_until, app.alert_flash = -1.0, 0
step(0.5)
assert app._light_level(True) == USUAL
# not on the other pages, and not when it's off
active[0] = "notepad.exe"
app.goto("MENU", remember=False)
step(1.0)
assert app.fx.label_k(1, 0.5) == 0 and app._light_level(True) == USUAL, "only on your panel"
app.goto("SHIP", remember=False)
app.on_tray("effect:dim:off")
assert saved[-1]["dim"] is False and app.settings_state()["effects"]["dim"] is False
step(1.0)
assert ship_page.paused and app.fx.dim_k == 0 and app._light_level(True) == USUAL, "switched off in Settings"
print("the game isn't in front: labels, marks and lights fade down to dim, and back; alerts still show in full")

# ---- sitting down: DATA LINK, the buttons come in from the top, and the lights come up
fresh(None, "ON_FOOT")
seat()
step(0.1)
assert app.fx.link is None, "not until it's settled: the game may not have said which seat yet"
waited = 0.1
while app.fx.link is None and waited < 1.0:        # (it has said which seat, so it's sooner than the usual moment)
    step(0.02)
    waited += 0.02
assert waited <= SIT.SIT_SETTLE_S + 0.06, ("sitting down counts as soon as the game has named the seat", waited)
assert app.fx.link is not None and app.fx.link[0] == "up", "you sat down"
kind, (title, name, _), _ = app.popup
assert kind == "link" and title == "DATA LINK · PILOT" and name == "RSI ZEUS CL", app.popup
assert any("data link with RSI ZEUS CL (PILOT)" in line for line in said.lines), said.lines
assert app.fx.label_k(1, 0.1) == FX.LINK_DARK and app.fx.label_k(1, 0.9) == FX.LINK_DARK, "the buttons start dark"
assert app._light_level(True) < (LOW + USUAL) / 2, "and so do the lights"
step(0.15)
w = words()
assert "DATA LINK · PILOT" in w and w.count("RSI ZEUS CL") == 1 and \
    any(t and t != "RSI ZEUS CL" and "RSI ZEUS CL".startswith(t) for t in w), \
    ("the ship's name types itself out (it's also at the top of the page)", w)
step(FX.LINK_UP_S / 2 - 0.15)
assert app.fx.label_k(1, 0.05) == 0 and app.fx.label_k(1, 0.95) == FX.LINK_DARK, "the top first, then the bottom"
levels = [app._light_level(True)]
for _ in range(28):
    step(FX.LINK_UP_S / 30)
    levels.append(app._light_level(True))
assert levels == sorted(levels) and levels[-1] == USUAL, ("the lights come up, and never down", levels)
picture()
assert app.fx.link is None and not app.fx_boxes and app.fx.label_k(1, 0.95) == 0
assert "RSI ZEUS CL" in words() and app.popup_showing, "the whole name, where popups go"
step(FX.LINK_BANNER_S)
assert not app.popup_showing
for role, title in (("GUNNER", "DATA LINK · GUNNER"), ("UNSPECIFIED", "DATA LINK"), (None, "DATA LINK")):
    fresh(None, "ON_FOOT")
    seat(role=role)
    settle()
    assert app.popup[1][0] == title, (role, app.popup)
# any button ends it, and still sends its key
fresh(None, "EVA")
seat()
settle()
press()
assert app.fx.link is None and len(sent) == 1, ("a press ends it, and still works", sent)
# alerts still show over it
fresh(None, "ON_FOOT")
seat()
app.hit_until = app.t + 2.0
settle()
assert app.fx.link is not None and app._alert_color() is not None, "HIT shows over the data link"
print("sitting down: DATA LINK and your seat over the ship's name, which types out; the buttons come in from the top "
      "and the lights come up; any button ends it; HIT still shows")

# what isn't sitting down
fresh(None, "ON_FOOT")
tel.live = False
step(0.2)
tel.live = True
seat()
step(0.5)
assert app.fx.link is None, "the game had stopped saying, so it doesn't know you've only just sat down"
fresh(None, None)
seat()
step(0.5)
assert app.fx.link is None, "nor before it's said what you are"
fresh()
seat("ESCAPE POD")
settle()
assert app.fx.link == ("up", app.fx.link[1]) and app.popup[1][1] == "ESCAPE POD", "but another ship is"
fresh(None, "ON_FOOT")
app.cfg["effects"]["link"] = False
seat()
step(0.5)
assert app.fx.link is None and app.popup is None, "switched off in Settings"
fresh(None, "ON_FOOT")
app.goto("MENU", remember=False)
seat()
step(0.5)
assert app.fx.link is None and app.popup is None, "only on your panel"
print("not when the game has only just started saying, not on other pages, and not when it's off")

# ---- getting up: the buttons and lights flicker as the link drops
fresh()
seat(None, "ON_FOOT")
settle()
assert app.fx.link is not None and app.fx.link[0] == "down" and any("dropped" in line for line in said.lines)
ks, lights = set(), set()
for _ in range(20):
    ks.update(app.fx.label_k(n, 0.5) for n in range(1, 21))
    lights.add(app._light_level(True))
    step(FX.LINK_DOWN_S / 22)
assert 0 in ks and len(ks) > 2 and lights == {LOW, USUAL}, ("they flicker", ks, lights)
step(0.1)
assert app.fx.link is None and app._light_level(True) == USUAL and not app.popup_showing
fresh(None, "ON_FOOT")
seat()
step(0.5)
seat(None, "EVA")
settle()
assert app.fx.link[0] == "down" and app.popup is None, "the DATA LINK popup goes with it"
fresh()
seat(None, None)
step(0.5)
assert app.fx.link is None, "the game stopping saying isn't getting up"
# EJECT: SIGNAL LOST instead
fresh()
app.eject_sent()
step(0.1)
seat(None, "EVA")
settle()
assert app.t < app.signal_lost_until and app.fx.link is None, "ejecting is SIGNAL LOST, not the link dropping"
seat("ESCAPE POD")
settle()
assert app.fx.link is None and app.popup is None, "nor the escape pod's link, during SIGNAL LOST"
print("getting up: the buttons and lights flicker as the link drops; never after EJECT")

# ---- the ship's power: the picture collapses, and warms up again
fresh()
tel.power = {k: False for k in ON}
step(0.02)
assert app.crt_off.active and not app.crt.active and any("power went off" in line for line in said.lines)
pictures = []
for _ in range(12):
    pictures.append(pygame.image.tobytes(picture(), "RGB"))
    step(crt.COLLAPSE_S / 12)
assert len(set(pictures)) > 8, "it moves"
assert not app.crt_off.active, "then it's over"
dark = pygame.Surface((S, S))
app.crt_off.start()
app.crt_off.t = crt.FADE_AT + crt.FADE_S + crt.DARK_S / 2
assert pygame.image.tobytes(picture(), "RGB") == pygame.image.tobytes(dark, "RGB"), "it goes black for a moment"
step(crt.COLLAPSE_S)
assert not app.crt_off.active and "POWERED DOWN" in " ".join(words()), "then the page is back, powered down"
tel.power = {k: True for k in ON}
step(0.02)
assert app.crt.active and not app.crt_off.active and any("power came on" in line for line in said.lines)
step(crt.TOTAL_S + 0.1)
assert not app.crt.active
# any button skips it and still works; HIT shows over it
fresh()
tel.power["PWR"] = False
step(0.1)
press()
assert not app.crt_off.active and len(sent) == 1, "a press skips it, and still works"
fresh()
app.hit_until = app.t + 3.0
tel.power["PWR"] = False
step(0.02)
app.crt_off.t = crt.FADE_AT + crt.FADE_S + crt.DARK_S / 2
while not app._hit_blink_on():
    app.t += 0.02
assert brightness(picture(), frame) > 0 and app._alert_color() is not None, "HIT shows over it"
# what isn't the ship's power changing
for how in ("another ship", "sitting down", "off", "other page"):
    fresh(None if how == "sitting down" else "RSI ZEUS CL", "ON_FOOT" if how == "sitting down" else "SEATED")
    if how == "another ship":
        seat("ANVIL ARROW")
        tel.power = {"PWR": False}
        step(0.5)
    elif how == "sitting down":
        tel.power = {}
        seat()
        step(0.1)
        tel.power = {"PWR": False}
        step(0.5)
    elif how == "off":
        app.cfg["effects"]["ship_power"] = False
        tel.power["PWR"] = False
    else:
        app.goto("MENU", remember=False)
        tel.power["PWR"] = False
    step(0.1)
    assert not app.crt_off.active and not app.crt.active, how
print("the ship's power: off collapses the picture (it goes black for a moment), on warms it up; HIT shows over it; "
      "any button skips it")

# ---- dying: static, then dim until you respawn, which warms it up again
fresh()
app.game_tlm.events.append((time.time() - 30, "ACTOR_DEAD"))     # from before: never counts
app.fx.reset()
step(0.1)
assert app.fx.dead is None
app.game_tlm.events.append((time.time(), "ACTOR_DEAD"))
step(0.05)
assert app.fx.dead is not None and any("game event: ACTOR_DEAD (from telemetry)" in line for line in said.lines)
w = words()
assert "SIGNAL LOST" in w and "NO LIFE SIGNS" in w and "GEAR" not in w, w
app.alert_flash, app.hit_until = 100, app.t + 2.0
app.popup_text("MFD CONNECTED")
assert app._alert_color() is None and "MFD CONNECTED" not in words(), "nothing over it, not even HIT: it isn't yours"
assert app._light_level(True) == LOW, "and the lights don't flash"
app.alert_flash, app.hit_until, app.popup = 0, -1.0, None
step(FX.DEAD_STATIC_S)
w = words()
assert "GEAR" in w and "SIGNAL LOST" not in w and all(abs(level - FX.DIM_LEVEL) < 1e-9 for _, level in app.fx_boxes) and app.fx_boxes
assert app._light_level(True) == LOW, "then the page, dimmed, until you respawn"
app.game_tlm.events.append((time.time(), "ACTOR_RESPAWN"))
step(0.05)
assert app.fx.dead is None and app.crt.active and any("respawned (ACTOR_RESPAWN)" in line for line in said.lines)
step(crt.TOTAL_S + 0.1)
picture()
assert not app.fx_boxes and app._light_level(True) == USUAL
# Game.log's line counts too, once, and only if it's new
for when, counts in ((time.time(), True), (time.time() - 60, False)):
    fresh()
    lines = [(when, "YOU DIED - SELF", "alert")]
    app.gamelog = types.SimpleNamespace(state=lambda: types.SimpleNamespace(events=lines))
    step(0.1)
    assert (app.fx.dead is not None) == counts, when
fresh()
app.gamelog = types.SimpleNamespace(state=lambda: types.SimpleNamespace(events=lines))
app.fx.reset()
lines.append((time.time(), "YOU DIED - SELF", "alert"))
app.game_tlm.events.append((time.time(), "ACTOR_DEAD"))
step(0.1)
app.game_tlm.events.append((time.time(), "ACTOR_SPAWN"))
step(0.1)
assert app.fx.dead is None, "both said it, then you spawned"
step(1.0)
assert app.fx.dead is None, "and the same line never counts twice"
# any button brings it back and still works; so does sitting down in a ship; and it doesn't last for ever
fresh()
app.fx.event("ACTOR_DEAD")
step(0.1)
press()
assert app.fx.dead is None and len(sent) == 1, "a press brings the picture back, and still works"
fresh(None, "ON_FOOT")
app.fx.event("ACTOR_DEAD")
seat()
settle()
assert app.fx.dead is None and app.fx.link is not None, "you're seated in a ship, so you're not dead"
fresh()
app.fx.event("ACTOR_DEAD")
step(0.1)
app.t += FX.DEAD_MAX_S
step(0.1)
assert app.fx.dead is None, "if the game never says you've respawned"
fresh()
app.cfg["effects"]["death"] = False
app.fx.event("ACTOR_DEAD")
app.fx.event("ACTOR_DOWNED")
step(0.1)
assert app.fx.dead is None and "GEAR" in words(), "switched off in Settings"
print("dying: static with nothing over it, not even HIT; then dim until you respawn, which warms it up; from the "
      "game's telemetry or Game.log, once")

# ---- settings, and what the editor may ask for
fresh()
assert app.settings_state()["effects"] == {"dim": True, "link": True, "ship_power": True, "death": True}
assert config.DEFAULTS["effects"] == {"dim": True, "link": True, "ship_power": True, "death": True, "link_style": "plate"}
before = len(saved)
for junk in ("effect:", "effect:nope:on", "effect:link:yes", "effect:link", "effect:dim:on:off", "effect::on"):
    app.on_tray(junk)
assert len(saved) == before and app.settings_state()["effects"]["link"] is True, "nonsense changes nothing"
for name in FX.NAMES:
    app.on_tray(f"effect:{name}:off")
    assert saved[-1][name] is False and app.settings_state()["effects"][name] is False
    app.on_tray(f"effect:{name}:on")
    assert app.settings_state()["effects"][name] is True
assert mirror.usable("effect:dim:on") and not mirror.usable("effects:dim:on")
print("Settings: each effect switches on and off, and nonsense is ignored")

# ---- in snapshots and the saved-record checks: never, whatever the ship data does
app.fx.live = False
fresh(None, "ON_FOOT")
active[0] = "notepad.exe"
seat()
tel.power["PWR"] = False
app.fx.event("ACTOR_DEAD")
step(1.0)
picture()
assert not app.fx_boxes and app.fx.link is None and app.fx.dead is None and not app.crt_off.active
assert app._light_level(True) == USUAL and app.popup is None
app.fx.live = True
print("never in snapshots: their pictures stay exactly as they were")

# ---- the editor's situations
from scmfd.preview import SITUATIONS, Preview  # noqa: E402

pv = Preview(P.example())
assert {"seat", "ship_power", "death"} <= set(SITUATIONS) and pv.app.fx.live


def play(secs):
    for _ in range(round(secs / 0.05)):
        pv.tick(0.05)


pv.show("seat")
play(2.0)
assert pv.app.fx.link is not None and pv.app.fx.link[0] == "up" and pv.app.popup[0] == "link"
play(3.3)
assert pv.app.fx.link is not None and pv.app.fx.link[0] == "down"
pv.show("ship_power")
play(1.2)
assert pv.app.crt_off.active
play(2.4)
assert pv.app.crt.active
pv.show("death")
play(2.0)
assert pv.app.fx.static
pv.show("flying")
play(0.1)
assert pv.app.fx.dead is None and not pv.app.crt_off.active and not pv.app.crt.active, "another situation ends it"
pv.show("inactive")
play(1.5)
assert pv.app.fx.dim_k == 1 and pv.app.fx_boxes
still = pv.pictures("marks")
pv.show("flying")
play(0.5)
assert pv.pictures("marks") == still, "the style pictures never show an effect"
pv.close()
print("the editor's situations: sitting down, ship power and death, and none carries into another")
print("ALL OK")
