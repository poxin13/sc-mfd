"""Powering down when Star Citizen closes: the picture collapses like an old CRT, then the screen and lights turn off.
Uses a temporary folder, and stand-ins for the MFD's screen, lights, tray icon, game watcher and key sender."""
import logging
import os
import pathlib
import sys
import tempfile
import types

os.environ["SDL_VIDEODRIVER"] = "dummy"
APP = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(APP))
import pygame  # noqa: E402

import scmfd.app as A  # noqa: E402
from scmfd import config, crt, keys, mirror as M, pages, panel as P  # noqa: E402
from scmfd.power import PowerRules  # noqa: E402


def never(*args, **kwargs):
    raise SystemExit("FAILED: tried to send a real key")


keys._key_event = keys.KeySender.__init__ = never

# ================================================================ the rules
p = PowerRules(auto=True, off_after_min=5, now=0.0, awake=False, down_on_close=True)
assert p.update(10, True)
assert not p.update(20, False), "off the moment the game closes"
assert p.describe(20) == "Off: press any MFD button to turn it on"
assert p.button(30) and p.on and not p.update(30 + 5 * 60 + 1, False), "a button still wakes it for a few minutes"

p = PowerRules(auto=True, off_after_min=5, now=0.0, awake=False, down_on_close=False)
p.update(10, True)
assert p.update(20, False) and p.update(20 + 299, False) and not p.update(20 + 301, False), "without it: on for the minutes chosen"
assert not PowerRules().down_on_close, "(the rules alone don't assume it: the app's settings say)"

p = PowerRules(auto=False, now=0.0, awake=True, down_on_close=True)
p.update(10, True)
assert p.update(20, False) and p.update(99999, False), "not following the game: closing it changes nothing"
print("rules: off as soon as the game closes, or after the minutes chosen, and only when it follows the game")

# ================================================================ the animation
down, back = crt.CrtPowerDown(), crt.CrtCollapse()
for c in (down, back):
    c.start()
    assert c.active and c.shows_page
seen, t = [], 0.0
while down.active:
    seen.append((t, down.shows_page))
    down.update(0.02)
    t += 0.02
assert abs(t - crt.POWER_DOWN_S) < 0.05 and crt.POWER_DOWN_S < crt.COLLAPSE_S
gone = next(n for n, (_, shows) in enumerate(seen) if not shows)
assert abs(seen[gone][0] - crt.SHRINK_AT) < 0.03 and not any(shows for _, shows in seen[gone:]), \
    "the page squeezes away and never comes back"
back.t = crt.BACK_AT + 0.01
assert back.active and back.shows_page, "(the ship's power going off still brings the page back)"
print(f"animation: the same collapse as the ship's power going off, {crt.POWER_DOWN_S:.2f} s, and it stays dark")


# ================================================================ the MFD app
class Device:
    lit, backlight, backlight_max = True, None, 9

    def __init__(self):
        self.calls = []

    def set(self, *a):
        self.calls.append(a)

    def refresh(self):
        pass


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


class Said(logging.Handler):
    def __init__(self):
        super().__init__()
        self.lines = []

    def emit(self, record):
        self.lines.append(record.getMessage())


said = Said()
logging.getLogger("scmfd").addHandler(said)
logging.getLogger("scmfd").setLevel(logging.INFO)
assert config.DEFAULTS["power"]["down_on_close"] is True, "a fresh install powers down when the game closes"
assert "power-down" in M.COMMANDS and "power_down" in P.BACKUP_SETTINGS

tmp = tempfile.TemporaryDirectory()
folder = pathlib.Path(tmp.name) / "my setup"
saved = []
A.save_config = pages.save_config = lambda cfg: saved.append({k: dict(v) if isinstance(v, dict) else v for k, v in cfg.items()})
A.save_state = lambda state: None
pages.keys.foreground_exe = lambda: "starcitizen.exe"
store = P.Store(folder)
store.save(P.clean(P.starter()))
cfg = config._merge(config.DEFAULTS, {"gamelog": {"enabled": False}, "telemetry": {"enabled": False}, "hangar": {"enabled": False},
                                      "controls": {"mapped": True, "buttons": {
                                          **{str(n): f"osb{n}" for n in range(1, 21)}, "45": "brt_push"}}})
P.apply(store.load()[0], cfg)
app = A.App(types.SimpleNamespace(snapshot="x", window=False, map=False, list=False, verbose=False, editor=True), cfg=cfg,
            keys=Keys(), store=store)
app.start()
now = [1000.0]
app.clock = lambda: now[0]
app.show_hidden_area = False
app.check_monitor = lambda: None
app.hardware, app.mon = True, object()
watch = app.game_watch = types.SimpleNamespace(running=False, session=0, started_at=None, seen_at=None)
screen, lights = Device(), Device()
app.mfd_screen, app.mfd_lights = screen, lights
app.tray = types.SimpleNamespace(poll=lambda: [], show=lambda *a: None, close=lambda: None)
app.mirror = None
app.power = PowerRules(auto=True, off_after_min=1, wake_min=1, now=now[0], awake=False, down_on_close=True)
app.cfg["startup_animation"]["enabled"] = False
app.goto("SHIP", remember=False)
app.tel.update = lambda dt: None
S = app.viewport()[2]


def step(secs=0.1):
    for _ in range(max(1, round(secs / 0.05))):
        now[0] += 0.05
        app.update(0.05)


def button(act, down=True):
    app.on_input(("button", app.hw.buttons_for(act)[0], down))


def picture():
    app.render()
    return pygame.image.tobytes(app.panel.subsurface(pygame.Rect(app.viewport()[:2], (S, S))), "RGB")


def game(running):
    watch.running = running
    if running:
        watch.session += 1


def is_on():
    return bool(screen.calls[-1][0]), lights.calls[-1][0] > 0


BLACK = bytes(len(picture()))
step()
assert not app.power.on and is_on() == (False, False) and picture() == BLACK

# ---- the game closes: the picture collapses, and only then do the screen and lights turn off
game(True)
step(0.5)
assert app.power.on and is_on() == (True, True) and app.settings_state()["power_down"] is True
page = picture()
assert page != BLACK
said.lines.clear()
game(False)
step(0.05)
assert app.crt_down.active and not app.power.on, "it starts at once"
assert is_on() == (True, True) and app.display_on and app.animating, "the screen and lights stay on while it plays"
assert any("powers down" in line for line in said.lines), said.lines
frames = [picture()]
while app.crt_down.active:
    step(0.05)
    frames.append(picture())
assert frames[0] != page and frames[0] != BLACK and len(set(frames)) > 5, "the picture squeezes into a line, then a dot"
assert frames[-1] == BLACK
step(0.1)
assert is_on() == (False, False) and picture() == BLACK and not app.display_on, "then everything is off"
assert not app.crt.active and not app.crt_off.active and app._status() == "Off: press any MFD button to turn it on"
took = len(frames) * 0.05
assert took < crt.POWER_DOWN_S + 0.3, took
step(90)
assert is_on() == (False, False) and not app.power.on, "and it stays off"

# ---- a button wakes it as always, and the game starting again turns it on with the startup animation
button("osb11")
button("osb11", False)
step(0.2)
assert app.power.on and is_on() == (True, True) and not app.keys.calls, "the press only woke it"
step(61)
assert not app.power.on and not app.crt_down.active, "the minute after a press ends without the animation: the game didn't close"
app.cfg["startup_animation"]["enabled"] = True
game(True)
step(0.1)
assert app.power.on and app.crt.active and not app.crt_down.active
step(crt.TOTAL_S + 0.2)
app.cfg["startup_animation"]["enabled"] = False

# ---- a button pressed while it's collapsing stops it, and the MFD stays on
game(False)
step(0.1)
assert app.crt_down.active
button("osb11")
button("osb11", False)
step(0.1)
assert not app.crt_down.active and app.power.on and is_on() == (True, True) and not app.keys.calls
assert picture() != BLACK
step(61)
assert not app.power.on and is_on() == (False, False)

# ---- switched off by hand before the game closes: nothing to play
game(True)
step(0.3)
button("brt_push")
button("brt_push", False)
step(0.2)
assert not app.power.on and is_on() == (False, False)
game(False)
step(0.2)
assert not app.crt_down.active and is_on() == (False, False) and picture() == BLACK

# ---- switched off in Settings: it stays on for the minutes chosen, then turns off without the animation
game(True)
step(0.3)
assert app.power.on
saved.clear()
app.on_tray("power-down:off")
assert app.power.down_on_close is False and saved[-1]["power"]["down_on_close"] is False
assert app.settings_state()["power_down"] is False
for junk in ("power-down", "power-down:", "power-down:yes", "power-down:ON", "power-down:1"):
    app.on_tray(junk)
    assert app.power.down_on_close is False and len(saved) == 1, junk
game(False)
step(0.2)
assert not app.crt_down.active and app.power.on and is_on() == (True, True)
step(58)
assert app.power.on
step(3)
assert not app.power.on and not app.crt_down.active and is_on() == (False, False)
app.on_tray("power-down:on")
assert app.power.down_on_close is True and saved[-1]["power"]["down_on_close"] is True

# ---- while the editor's preview is showing on the MFD, it stays on
game(True)
step(0.3)
app.power.show(True, now[0])
game(False)
step(0.2)
assert app.power.on and not app.crt_down.active and is_on() == (True, True)
app.power.show(False, now[0])
print("the MFD app: the picture collapses when the game closes, then the screen and lights turn off; a button stops it; "
      "off in Settings, it waits the minutes chosen")

# ================================================================ a backup carries it
assert P.backup_commands({"power_down": False}) == ["power-down:off"] and P.backup_commands({"power_down": True}) == ["power-down:on"]
assert P.backup_commands({"power_down": "off"}) == [] and P.backup_commands({"power_down": 0}) == []
print("backups: the choice is kept, and anything that isn't on or off is left out")

# ================================================================ the editor's preview
from scmfd.preview import SITUATIONS, Preview  # noqa: E402

assert SITUATIONS["closing"] == ("Star Citizen closes", "")
pv = Preview(P.clean(P.starter()))
assert pv.app.power.down_on_close is True and pv.show("closing")


def look(secs):
    """What the preview shows over this long: (collapsing?, drawn?) for each moment."""
    out = []
    for _ in range(round(secs / 0.05)):
        pv.tick(0.05)
        out.append((pv.app.crt_down.active, pv.app.display_on, pv.text))
    return out


first = look(1.4)
assert all(not collapsing and drawn for collapsing, drawn, _ in first) and "running" in first[0][2]
rest = look(crt.POWER_DOWN_S + 2.0)
assert any(collapsing and "collapses" in text for collapsing, _, text in rest), "then it collapses"
assert any(not collapsing and not drawn and "off" in text for collapsing, drawn, text in rest), "then the MFD is off"
again = look(1.0)
assert any(drawn and not collapsing for collapsing, drawn, _ in again), "and it comes round again"
pv.show("flying")
assert pv.app.display_on and not pv.app.crt_down.active, "another situation ends it, with the MFD on"

pv.use_power_down("no")
assert pv.app.power.down_on_close is True, "(anything that isn't on or off changes nothing)"
pv.use_power_down(False)
pv.show("closing")
seen = look(7.0)
assert not any(collapsing for collapsing, _, _ in seen), "switched off: it's never played"
assert any(not drawn for _, drawn, _ in seen) and any("minutes" in text for _, _, text in seen)
print("preview: Star Citizen closing is a situation, as the setting has it")
print("ALL OK")
