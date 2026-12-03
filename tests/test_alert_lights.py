"""Flashing the button lights during HIT and missile alerts (an option), and the screen backlight as a percentage. The
lights are compared with the screen's own alert border, frame by frame. Stand-ins for the MFD's screen, lights, tray
and game: nothing real is changed, and no keys are sent."""
import copy
import os
import pathlib
import sys
import types

os.environ["SDL_VIDEODRIVER"] = "dummy"
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import scmfd.app as app_mod  # noqa: E402
from scmfd import config, keys as K, pages, panel as P  # noqa: E402
from scmfd.lights import percent_to_level  # noqa: E402
from scmfd.power import PowerRules  # noqa: E402


def never(*args, **kwargs):
    raise SystemExit("FAILED: tried to send a real key")


K._key_event = K.KeySender.__init__ = never
ARGS = types.SimpleNamespace(snapshot="x", window=False, map=False, list=False, verbose=False)
# every button mapped, as on a real MFD (Windows button number -> what it is)
BUTTONS = {**{str(n): f"osb{n}" for n in range(1, 21)}, **{str(20 + n): f"inner{n}" for n in range(1, 17)},
           **{str(40 + n): a for n, a in enumerate(("brt_up", "brt_down", "brt_push", "cont_up", "cont_down", "mode_day",
                                                     "mode_ngt", "profile_1", "profile_2", "profile_3", "sym_up", "sym_down",
                                                     "gain_up", "gain_down"))}}


def test_panel():
    """The usual panel, with a key on every button (a new panel has none, because everyone's are different)."""
    panel = P.starter()
    for n, b in enumerate(panel["buttons"].values()):
        if "choices" in b:
            b["choices"] = ["period", "rctrl+period", "ralt+rctrl+period"]
        elif not b.get("in_game"):
            b["keys"] = f"ralt+{'abcdefghijklmnopqrstuvwxyz'[n]}"
    return panel


CFG = config._merge(config.DEFAULTS, {"gamelog": {"enabled": False}, "telemetry": {"enabled": False},
                                      "hangar": {"enabled": False}, "controls": {"mapped": True, "buttons": BUTTONS},
                                      "alerts": {"hit": "blink", "missile": "fade"}})       # (test_alerts.py has the other styles)
P.apply(test_panel(), CFG)
KEYS = types.SimpleNamespace(send=lambda k: None, hold=lambda *a, **k: None, release=lambda: None, close=lambda **k: None)

saved = []
app_mod.save_config = lambda cfg: saved.append(dict(cfg["alert_lights"]))
app_mod.save_state = pages.save_config = lambda *a: None
app_mod.checks.telemetry_enabled = lambda: None          # (it never looks at Windows' settings)
pages.keys.foreground_exe = lambda: "starcitizen.exe"
app = app_mod.App(ARGS, cfg=copy.deepcopy(CFG), keys=KEYS)
app.start()
assert config.DEFAULTS["alert_lights"] == {"flash": 50}, "50% unless you choose something else"
assert app.alert_flash == app.cfg["alert_lights"]["flash"], "your saved choice is used"
app.alert_flash = app.cfg["alert_lights"]["flash"] = 0     # start from the default, whatever you've chosen


class FakeLights:
    def __init__(self):
        self.level, self.changes = None, []

    def set(self, level):
        if level != self.level:
            self.level = level
            self.changes.append((app.t, level))


now = [1000.0]
lights, screen, commands = FakeLights(), [], []
app.hardware, app.clock = True, lambda: now[0]
app.check_monitor = lambda: None              # (no real screen to look for)
app.game_watch = types.SimpleNamespace(running=True, session=1, started_at=0.0, seen_at=0.0)
app._ready_session = 1
app.mfd_lights = lights
app.mfd_screen = types.SimpleNamespace(set=lambda on, backlight: screen.append((on, backlight)), backlight=4, backlight_max=9)
app.tray = types.SimpleNamespace(poll=lambda: [commands.pop(0)] if commands else [], show=lambda *a: None)
app.power = PowerRules(auto=True, now=now[0], awake=True)
app.cfg["startup_animation"]["enabled"] = False
tel = app.tel
tel.update = lambda dt: None
tel.live, tel.annun = True, {}
DT = 1 / 30
usual = percent_to_level(app.lights)


def run(secs):
    """Frames of (time, the lights' level, the border's color)."""
    out = []
    for _ in range(round(secs / DT)):
        now[0] += DT
        app.update(DT)
        out.append((app.t, lights.level, app._alert_color()))
    return out


def follows_border(frames, bright):
    """The lights match the screen's border in every frame: on/off with HIT, the same fade with a missile."""
    red, orange = app.paint.color("alert"), app.paint.color("missile")
    for t, level, color in frames:
        if color is None:
            assert level == usual, (t, level, "no alert: the usual level")
        elif color == red or color == (0, 0, 0):
            assert level == (bright if color == red else 0), (t, level, color, "HIT: on and off with the border")
        else:
            border = color[0] / orange[0]
            assert abs(level / bright - border) < 0.15, (t, level / bright, border, "missile: the same fade as the border")
    return True


run(1.0)
assert lights.level == usual and screen[-1] == (True, None)
brightness = app.brt

# ================================================================ off: nothing changes
tel.annun = {"HIT": "MAJOR_FLASHING", "MISL": "MAJOR_FLASHING"}
frames = run(3.0)
assert {level for _, level, _ in frames} == {usual} and all(c is not None for _, _, c in frames), "off: the usual level"
tel.annun = {}
run(3.0)
app.misl_ignored = False
print("off: the lights never flash")

# ================================================================ choosing a brightness shows it
assert app.settings_state()["flash_choices"] == [0, 25, 50, 75, 100] and app.settings_state()["flash"] == 0
assert not any("flash" in i.text.lower() for i in app.tray_menu()), "it's in the editor's Settings tab, not the tray"
commands.append("flash:100")
frames = run(0.1)
assert app.alert_flash == 100 and saved[-1] == {"flash": 100}
frames += run(sum(app_mod.FLASH_PREVIEW_S) + 0.5)
levels = [level for _, level, _ in frames]
hit_part = [lv for t, lv, _ in frames if t - app._flash_preview_at < 1.5]
fade_part = [lv for t, lv, _ in frames if 1.5 < t - app._flash_preview_at < 4.0]
assert set(hit_part) == {255, 0}, "HIT's blink first"
assert len(set(fade_part)) > 10 and min(fade_part) >= round(255 * 0.35) - 1 and max(fade_part) <= 255, "then the missile fade"
assert levels[-1] == usual, "then back to normal"
assert all(c is None for _, _, c in frames), "only the lights: no border on the screen"
print("choosing a brightness: you see HIT's blink, then the missile fade, then the usual level")

# ================================================================ HIT and missile
for flash in (100, 75, 50, 25):
    commands.append(f"flash:{flash}")
    run(5.0)
    bright = percent_to_level(flash)
    tel.annun = {"HIT": "MAJOR_FLASHING"}
    frames = run(2.0)
    tel.annun = {}
    frames += run(app_mod.HIT_HOLD_S + 0.5)
    assert follows_border(frames, bright) and {lv for _, lv, _ in frames} == {bright, 0, usual}
    hit_frames = [f for f in frames if f[2] is not None]
    assert len(hit_frames) >= round((2.0 + app_mod.HIT_HOLD_S - 0.1) / DT), "for as long as the border shows, including its hold"
    assert frames[-1][1] == usual
    tel.annun = {"MISL": "MAJOR_FLASHING"}
    frames = run(3.0)
    assert follows_border(frames, bright) and len({lv for _, lv, _ in frames}) > 10, "a smooth fade"
    per_second = sum(1 for t, _ in lights.changes if frames[0][0] <= t <= frames[-1][0]) / 3.0
    assert per_second <= app_mod.FADE_STEPS_HZ + 1, ("not every frame", per_second)
    app.press_osb(18)                            # MISL CLR, on MENU's button
    frames = run(0.2)
    assert all(lv == usual for _, lv, _ in frames) and not app.misl_alert, "MISL CLR stops it straight away"
    tel.annun = {}
    run(1.0)
    app.misl_ignored = False
tel.annun = {"HIT": "MAJOR_FLASHING", "MISL": "MAJOR_FLASHING"}
assert follows_border(run(1.5), percent_to_level(25)), "both at once: HIT's blink, as on the screen"
tel.annun = {}
run(3.0)
app.misl_ignored = False
print("HIT blinks and a missile fades, exactly with the screen's border, at each brightness, and MISL CLR stops it")

# ================================================================ the rest
commands.append("flash:100")
run(5.0)
app.lights = 75
app.preview_alert("hit")
frames = run(0.5)
app.step_lights(+1)                            # DAY, during the alert
frames += run(app_mod.HIT_HOLD_S + 0.5)
assert app.lights == 80 and frames[-1][1] == percent_to_level(80), "afterwards, your new level"
usual = percent_to_level(app.lights)
app.preview_alert("missile")                    # TEST page: MISL TEST
assert follows_border(run(2.0), 255)
app.misl_preview_until = -1.0
run(1.0)
app.power.toggle(now[0])                       # the knob: MFD off
tel.annun = {"HIT": "MAJOR_FLASHING", "MISL": "MAJOR_FLASHING"}
frames = run(2.0)
assert {lv for _, lv, _ in frames} == {0} and screen[-1][0] is False, "off is off, even during an alert"
tel.annun = {}
app.power.toggle(now[0])
run(3.0)
app.misl_ignored = False
assert lights.level == usual
assert {b for _, b in screen} == {None} and app.brt == brightness, "the screen's brightness is never changed"
for junk in ("flash:", "flash:x", "flash:30", "flash:-5", "flash:1000"):
    commands.append(junk)
    run(0.1)
assert app.alert_flash == 100 and saved[-1] == {"flash": 100}, "anything else is ignored"
commands.append("flash:0")
run(0.1)
assert app.alert_flash == 0 and saved[-1] == {"flash": 0} and lights.level == usual
for value, want in ((50, 50), (30, 0), ("100", 0), (True, 0), (None, 0), (-1, 0), ([25], 0)):
    cfg = config._merge(CFG, {"alert_lights": {"flash": value}})
    assert app_mod.App(ARGS, cfg=cfg, keys=KEYS).alert_flash == want, value
print("DAY and NGT, TEST's alerts, the MFD being off, and odd settings all work")

# ================================================================ Test HIT and Test missile (the Settings tab)
assert app.settings_state()["flash"] == 0
for flash in (0, 50):
    commands.append(f"flash:{flash}")
    run(5.0)
    bright = percent_to_level(flash)
    commands.append("alert-test:hit")
    frames = run(app_mod.HIT_HOLD_S + 0.5)
    shown = [f for f in frames if f[2] is not None]
    assert len(shown) >= round((app_mod.HIT_HOLD_S - 0.1) / DT) and shown[0][2] in (app.paint.color("alert"), (0, 0, 0)), "the HIT border"
    if flash:
        assert follows_border(frames, bright) and {lv for _, lv, _ in frames} == {bright, 0, usual}, "and the lights blink with it"
    else:
        assert {lv for _, lv, _ in frames} == {usual}, "with the flash off, only the border"
    commands.append("alert-test:missile")
    frames = run(3.0)
    assert all(c is not None for _, _, c in frames[1:]) and app.misl_alert, "the missile border"
    if flash:
        assert follows_border(frames, bright) and len({lv for _, lv, _ in frames}) > 10, "and the lights fade with it"
    else:
        assert {lv for _, lv, _ in frames} == {usual}
    app.press_osb(18)                             # MISL CLR, on MENU's button
    frames = run(0.5)
    assert not app.misl_alert and all(c is None for _, _, c in frames) and frames[-1][1] == usual, "MISL CLR stops it"
    tel.annun = {"MISL": "MAJOR_FLASHING"}        # a real missile lock straight afterwards
    run(0.2)
    assert app.misl_alert, "a real missile warning still shows after a cleared test"
    tel.annun = {}
    run(1.0)
commands.append("flash:100")
run(5.0)
app.power.toggle(now[0])                          # the MFD is off...
run(1.0)
assert not app.power.on and lights.level == 0
commands.append("alert-test:hit")
frames = run(1.0)
assert app.power.on and screen[-1][0] is True and {lv for _, lv, _ in frames[2:]} == {255, 0}, "...so the test turns it on"
run(app_mod.HIT_HOLD_S + 1.0)
for junk in ("alert-test:", "alert-test:both", "alert-test:HIT"):
    commands.append(junk)
    frames = run(0.5)
    assert all(c is None for _, _, c in frames), junk
print("Test HIT and Test missile: the whole alert, with your settings, and they turn the MFD on to show it")

# ================================================================ the screen backlight as a percentage
app.backlight = 5
tab = app.settings_state()
assert [t for _, t in tab["backlight_levels"]] == ["1 (dimmest)", "2", "3", "4", "5", "6", "7", "8", "9 (brightest)"], tab
assert [v for v, _ in tab["backlight_levels"]] == list(range(1, 10)) and tab["backlight"] == 5, "still the screen's own levels"
commands.append("backlight:9")
run(0.1)
assert app.backlight == 9 and screen[-1] == (True, 9)
for junk in ("backlight:0", "backlight:10", "backlight:x", "backlight:", "backlight:-1"):
    commands.append(junk)
    run(0.1)
assert app.backlight == 9 and app.running, "only the screen's own levels"
app.mfd_screen.backlight_max, app.backlight = 100, 37
tab = app.settings_state()
assert [t for _, t in tab["backlight_levels"]] == ["10%", "20%", "30%", "37%", "40%", "50%", "60%", "70%", "80%", "90%", "100%"], tab
app.mfd_screen.backlight_max = 0
assert app.settings_state()["backlight_levels"] == [], "until the screen has answered"
print("screen backlight: each of the screen's own steps, 1 (dimmest) to 9; a screen with lots shows about every 10%")
print("ALL OK")
