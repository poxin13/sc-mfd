"""The styles of the HIT and missile alerts: what each one draws, how the button lights follow, a missile warning
always winning, choosing a style in the Settings tab, and showing it in the editor's preview. Stand-ins for the MFD's
screen, lights, tray and game: nothing real is changed, and no keys are sent."""
import copy
import os
import pathlib
import sys
import types

os.environ["SDL_VIDEODRIVER"] = "dummy"
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import pygame  # noqa: E402

import scmfd.app as A  # noqa: E402
from scmfd import alerts, config, keys as K, pages, panel as P  # noqa: E402
from scmfd.lights import percent_to_level  # noqa: E402
from scmfd.power import PowerRules  # noqa: E402
from scmfd.preview import Preview  # noqa: E402


def never(*args, **kwargs):
    raise SystemExit("FAILED: tried to send a real key")


K._key_event = K.KeySender.__init__ = never

# ---- the styles
assert list(alerts.HIT) == ["strike", "blink", "double", "corners"] and list(alerts.MISSILE) == ["spin", "fade", "crawl", "closing"]
assert alerts.DEFAULT == {"hit": "strike", "missile": "spin"} == config.DEFAULTS["alerts"], "what a new setup starts with"
assert alerts.clean(None) == alerts.clean({}) == alerts.clean({"hit": "loud", "missile": 5}) == alerts.DEFAULT
assert alerts.clean({"hit": "corners", "missile": "crawl", "x": 1}) == {"hit": "corners", "missile": "crawl"}
assert alerts.clean({"hit": "spin", "missile": "strike"}) == alerts.DEFAULT, "a missile style isn't a HIT style"
print("styles: four for HIT and four for a missile. Strike and spin unless you choose others")

# ---- HIT: how bright, since a pulse began
level = alerts.hit_level
assert level("strike", 0.0, 0) == 1 and level("strike", 0.69, 0) > 0 and level("strike", 0.7, 0) == 0 and level("strike", -1, 0) == 0
steps = [level("strike", n / 100, 0) for n in range(70)]
assert steps == sorted(steps, reverse=True) and len(set(steps)) == alerts.STRIKE_STEPS, "it dies away, in steps"
assert [level("double", s, 0) for s in (0.0, 0.11, 0.15, 0.2, 0.31, 0.33, 0.8)] == [1, 1, 0, 1, 1, 0, 0], "two flashes"
assert [level("corners", s, 0) for s in (0.0, 0.15, 0.25, 0.5, 0.99, 1.0)] == [1, 0.35, 1, 0.35, 0.35, 0], "two flashes, then a glow"
assert [level("blink", 99, t) for t in (0.0, 0.1, 0.2, 0.25, 0.3)] == [1, 1, 0, 1, 1], "blink keeps time by itself, four a second"
assert alerts.hit_look("strike", 0.0, 0) == (1.0, []) and alerts.hit_look("double", 0.15, 0) == (0.0, [])
whole, parts = alerts.hit_look("corners", 0.0, 0)
assert whole == 0 and parts == [(-0.05, 0.05, 1.0), (0.2, 0.3, 1.0), (0.45, 0.55, 1.0), (0.7, 0.8, 1.0)], "only the corners"
assert alerts.hit_look("corners", 2.0, 0) == (0.0, [])
assert all(alerts.HIT_LASTS[s] <= 1.0 for s in alerts.HIT_LASTS) and set(alerts.HIT_LASTS) == set(alerts.HIT) - {"blink"}
print("HIT: a strike dies away in steps, a double tap and the corners flash twice, and blink is as it was")

# ---- missile: what moves
assert alerts.missile_look("fade", 3.3) == (alerts.missile_light(3.3), []), "fade: the whole border, as it was"
assert 0.35 <= min(alerts.missile_light(t / 50) for t in range(100)) < 0.4 and max(alerts.missile_light(t / 50) for t in range(100)) > 0.99
whole, parts = alerts.missile_look("spin", 0.0)
assert whole == alerts.SPIN_BASE and len(parts) == 8 and all(lv > whole for _, _, lv in parts), "never dimmer than the border under it"
fronts = [p for p in parts if p[2] == 1.0]
assert [round(a, 3) for a, _, _ in fronts] == [0.0, 0.5], "two of them, opposite each other"
later = [p for p in alerts.missile_look("spin", alerts.SPIN_S / 4)[1] if p[2] == 1.0]
assert [round(a, 3) for a, _, _ in later] == [0.25, 0.75], "clockwise, a quarter of the way round in a quarter of the time"
again = [p for p in alerts.missile_look("spin", alerts.SPIN_S)[1] if p[2] == 1.0]
assert [round(a % 1, 3) for a, _, _ in again] == [0.0, 0.5], "and round again"
whole, parts = alerts.missile_look("crawl", 0.0)
assert whole == 0 and len(parts) == alerts.CRAWL_DASHES and abs(sum(b - a for a, b, _ in parts) - 0.5) < 1e-9, "dashes: half the border"
assert alerts.missile_look("crawl", alerts.CRAWL_S / 2)[1][0][0] > parts[0][0], "moving on"
whole, parts = alerts.missile_look("closing", 0.0)
assert whole == alerts.SPIN_BASE and len(parts) == 8 and parts[0][0] == 0.0 and parts[1][1] == 0.25, "bars start at the corners"
met = alerts.missile_look("closing", alerts.CLOSING_S * 0.9)[1]
assert abs(met[0][1] - 0.125) < 1e-9 and abs(met[1][0] - 0.125) < 1e-9 and met[0][2] == 1.0, "and meet in the middle of each side"
print("missile: fade as it was, two segments going round, dashes crawling, or bars closing in")

# ---- a part of the border as straight pieces
assert alerts.pieces(0.0, 0.25) == [(0, 0.0, 1.0)] and alerts.pieces(0.25, 0.5) == [(1, 0.0, 1.0)]
assert alerts.pieces(0.2, 0.3) == [(0, 0.8, 1.0), (1, 0.0, 0.2)] or [round(x, 6) for p in alerts.pieces(0.2, 0.3) for x in p] == [0, 0.8, 1, 1, 0, 0.2]
round_corner = [(side, round(a, 6), round(b, 6)) for side, a, b in alerts.pieces(-0.05, 0.05)]
assert round_corner == [(3, 0.8, 1.0), (0, 0.0, 0.2)], round_corner
assert [(s, round(a, 6), round(b, 6)) for s, a, b in alerts.pieces(0.95, 1.3)] == [(3, 0.8, 1.0), (0, 0.0, 1.0), (1, 0.0, 0.2)]
assert alerts.pieces(0.3, 0.3) == [] and alerts.pieces(0.5, 0.4) == []
assert sum(b - a for _, a, b in alerts.pieces(0.1, 5.0)) == 4.0, "never more than once round"
print("the border: parts carry on round the corners, and round past the start")

# ================================================================ in the MFD app
ARGS = types.SimpleNamespace(snapshot="x", window=False, map=False, list=False, verbose=False)
CFG = config._merge(config.DEFAULTS, {"gamelog": {"enabled": False}, "telemetry": {"enabled": False}, "hangar": {"enabled": False},
                                      "controls": {"mapped": True}})
panel = P.starter()
for n, b in enumerate(panel["buttons"].values()):
    if "choices" in b:
        b["choices"] = ["f1", "f2", "f3"]
    elif not b.get("in_game"):
        b["keys"] = f"ralt+{'abcdefghijklmnopqrstuvwxyz'[n]}"
P.apply(panel, CFG)
KEYS = types.SimpleNamespace(send=lambda k: None, hold=lambda *a, **k: None, release=lambda: None, close=lambda **k: None)
saved = []
A.save_config = lambda cfg: saved.append(copy.deepcopy(cfg["alerts"]))
A.save_state = pages.save_config = lambda *a: None
A.checks.telemetry_enabled = lambda: None
pages.keys.foreground_exe = lambda: "starcitizen.exe"
app = A.App(ARGS, cfg=copy.deepcopy(CFG), keys=KEYS)
app.start()
assert app.alert_styles == {"hit": "strike", "missile": "spin"}
elsewhere = A.App(ARGS, cfg=config._merge(CFG, {"alerts": {"hit": "corners", "missile": "nonsense"}}), keys=KEYS)
assert elsewhere.alert_styles == {"hit": "corners", "missile": "spin"}, "your saved choice is used, and one that isn't a style isn't"


class FakeLights:
    def __init__(self):
        self.level = None

    def set(self, level):
        self.level = level


now = [1000.0]
lights, commands = FakeLights(), []
app.hardware, app.clock = True, lambda: now[0]
app.check_monitor = lambda: None
app.game_watch = types.SimpleNamespace(running=True, session=1, started_at=0.0, seen_at=0.0)
app._ready_session = 1
app.mfd_lights = lights
app.mfd_screen = types.SimpleNamespace(set=lambda on, backlight: None, backlight=4, backlight_max=9)
app.tray = types.SimpleNamespace(poll=lambda: [commands.pop(0)] if commands else [], show=lambda *a: None)
app.power = PowerRules(auto=True, now=now[0], awake=True)
app.cfg["startup_animation"]["enabled"] = False
app.alert_flash = 100
tel = app.tel
tel.update = lambda dt: None
tel.live, tel.annun = True, {}
DT = 1 / 30
usual, RED, ORANGE = percent_to_level(app.lights), app.paint.color("alert"), app.paint.color("missile")


def run(secs):
    """Frames of (time, the lights' level, the alert's look)."""
    out = []
    for _ in range(round(secs / DT)):
        now[0] += DT
        app.update(DT)
        out.append((app.t, lights.level, app._alert_look()))
    return out


def quiet():
    tel.annun = {}
    app.misl_preview_until = app.hit_test_until = -1.0
    run(2.5)
    assert app._alert_look() is None and lights.level == usual


def edge():
    """The border as it's drawn: {where: color}, in the middle of its solid band."""
    app.render()
    x, y, size = app.viewport()
    square = app.panel.subsurface(pygame.Rect(x, y, size, size))
    mid, at = size // 2, 4
    return {"top": square.get_at((mid, at))[:3], "right": square.get_at((size - 1 - at, mid))[:3],
            "bottom": square.get_at((mid, size - 1 - at))[:3], "left": square.get_at((at, mid))[:3],
            "corner": square.get_at((at, at))[:3], "near": square.get_at((round(size * 0.08), at))[:3], "line": [square.get_at((px, at))[:3] for px in range(at, size - at)]}


def reddish(color):
    return color[0] > 120 and color[1] < 110 and color[2] < 110


def orangish(color):
    return color[0] > 60 and 0.3 < color[1] / color[0] < 0.75 and color[2] < color[1]


app.brt = app.glow = 1.0
app.glow = 0.0
run(1.0)

# ---- strike: once when the HIT light comes on, and again for as long as it stays on
tel.annun = {"HIT": "MAJOR_ON"}
frames = run(3.0)
begun = [t for (t, _, look), (_, _, before) in zip(frames[1:], frames) if look[1] == 1.0 and before[1] < 1.0]
assert len(begun) + 1 == 4, ("a strike at the start, then one every 0.9 s", begun)
assert all(abs((b - a) - alerts.PULSE_S) < 2 * DT for a, b in zip(begun, begun[1:]))
assert all(look is not None and look[0] == RED and look[2] == [] for _, _, look in frames)
assert {round(look[1], 3) for _, _, look in frames} == {round(n / 6, 3) for n in range(7)}, "each one dies away to nothing"
assert all(lv == round(255 * look[1]) for _, lv, look in frames), "and the button lights flash exactly as the border does"
tel.annun = {}
frames = run(2.0)
assert not any(look is not None and look[1] == 1.0 for _, _, look in frames[2:]), "no more once the light goes out"
assert frames[-1][2] is None and lights.level == usual
print("strike: a flash that dies away when the HIT light comes on, and one every 0.9 s while it stays on")

# ---- what's drawn
tel.annun = {"HIT": "MAJOR_ON"}
run(DT)
drawn = edge()
assert all(reddish(drawn[k]) for k in ("top", "right", "bottom", "left", "corner")), drawn
quiet()
app.alert_styles["hit"] = "corners"
tel.annun = {"HIT": "MAJOR_ON"}
run(DT)
drawn = edge()
assert reddish(drawn["corner"]) and all(drawn[k] == (0, 0, 0) for k in ("top", "right", "bottom", "left")), "corners: only the corners"
assert lights.level == 255
run(0.15)
assert app._alert_look()[2][0][2] == alerts.CORNER_GLOW and lights.level == round(255 * alerts.CORNER_GLOW), "a glow between its two flashes"
run(0.1)
assert app._alert_look()[2][0][2] == 1.0 and lights.level == 255, "the second flash"
run(0.3)
assert app._alert_look()[2][0][2] == alerts.CORNER_GLOW and lights.level == round(255 * alerts.CORNER_GLOW), "then the glow again"
drawn = edge()
assert reddish((drawn["corner"][0] * 3, drawn["corner"][1], drawn["corner"][2])) and drawn["top"] == (0, 0, 0)
quiet()
app.alert_styles["hit"] = "double"
tel.annun = {"HIT": "MAJOR_ON"}
frames = run(0.85)
ons = [look[1] for _, _, look in frames]
assert ons[0] == 1 and ons[-1] == 0 and sum(1 for a, b in zip(ons, ons[1:]) if b > a) == 1, "double tap: on, off, on, off"
quiet()
app.alert_styles["hit"] = "blink"
tel.annun = {"HIT": "MAJOR_ON"}
frames = run(1.0)
assert {look[1] for _, _, look in frames} == {0.0, 1.0} and {lv for _, lv, _ in frames} == {0, 255}
tel.annun = {}
frames = run(A.HIT_HOLD_S - 0.2)
assert all(look is not None for _, _, look in frames), "blink: it stays for a moment after the light goes out, as it did"
quiet()
app.alert_styles["hit"] = "strike"
print("HIT: every style draws what it says, and the lights follow it")

# ---- missile styles
tel.annun = {"MISL": "MAJOR_ON"}
frames = run(alerts.SPIN_S)
assert all(look[0] == ORANGE and look[1] == alerts.SPIN_BASE and len(look[2]) == 8 for _, _, look in frames)
assert all(abs(lv / 255 - alerts.missile_light(t)) < 0.15 for t, lv, _ in frames), "the lights fade in and out: they can't go round"
seen = []
for _ in range(12):
    run(alerts.SPIN_S / 12)
    row = edge()["line"]
    assert all(orangish(c) for c in row), "spin: the border under the segments is never dark"
    brightest = max(range(len(row)), key=lambda i: row[i][0])
    seen.append((brightest, row[brightest][0], min(c[0] for c in row)))
assert max(b for _, b, _ in seen) > 2.5 * min(d for _, _, d in seen), "a bright segment on a dim border"
assert len({i for i, _, _ in seen}) > 4, "and it moves"
app.alert_styles["missile"] = "crawl"
run(DT)
row = edge()["line"]
changes = sum(1 for a, b in zip(row, row[1:]) if (a == (0, 0, 0)) != (b == (0, 0, 0)))
assert alerts.CRAWL_DASHES / 4 * 2 - 2 <= changes <= alerts.CRAWL_DASHES / 4 * 2 + 2, ("crawl: dashes and gaps along each side", changes)
before = row
run(alerts.CRAWL_S / 2)
assert edge()["line"] != before
app.alert_styles["missile"] = "closing"
app.t = alerts.CLOSING_S * (round(app.t / alerts.CLOSING_S) + 1.03) - DT          # (just after the start of a round)
run(DT)
drawn = edge()
assert drawn["near"][0] > 2 * drawn["top"][0] > 0, "closing in: the bars start by the corners, over a dim border"
app.t += alerts.CLOSING_S * 0.9 - DT
run(DT)
drawn = edge()
assert drawn["top"][0] > 2 * drawn["near"][0] > 0, "and meet in the middle"
app.alert_styles["missile"] = "fade"
frames = run(1.0)
assert all(look[2] == [] and abs(look[1] - alerts.missile_light(t)) < 1e-9 for t, _, look in frames), "fade: the whole border, as it was"
assert all(abs(lv / 255 - look[1]) < 0.15 for _, lv, look in frames)
app.alert_styles["missile"] = "spin"
quiet()
print("missile: spin, crawl, closing in and fade each draw what they say, and the lights fade with all of them")

# ---- a missile warning always wins
for hit in alerts.HIT:
    for missile in alerts.MISSILE:
        app.alert_styles.update(hit=hit, missile=missile)
        tel.annun = {"HIT": "MAJOR_ON", "MISL": "MAJOR_ON"}
        frames = run(1.5)
        assert all(look[0] == ORANGE for _, _, look in frames), (hit, missile, "the border is the missile's")
        assert all(abs(lv / 255 - alerts.missile_light(t)) < 0.15 for t, lv, _ in frames), (hit, missile, "and so are the lights")
        tel.annun = {"HIT": "MAJOR_ON"}
        run(0.3)
        assert app._alert_look()[0] == RED, (hit, missile, "HIT shows again as soon as the warning ends")
        quiet()
app.alert_styles.update(hit="strike", missile="spin")
tel.annun = {"HIT": "MAJOR_ON", "MISL": "MAJOR_ON"}
run(0.5)
app.press_osb(18)                       # MISL CLR
frames = run(0.5)
assert all(look[0] == RED for _, _, look in frames), "cleared: the hits you're still taking show"
quiet()
print("a missile warning always wins: with all 16 pairs of styles, hits only show once it's over or cleared")

# ---- choosing a style: saved, and shown straight away
state = app.settings_state()
assert state["alert_hit"] == "strike" and state["alert_missile"] == "spin"
assert state["alert_hit_choices"] == [list(x) for x in alerts.HIT.items()] and len(state["alert_missile_choices"]) == 4
for style in alerts.HIT:
    assert A.editor_may_ask(f"alert-hit:{style}")
    commands.append(f"alert-hit:{style}")
    frames = run(0.3)
    assert app.alert_styles["hit"] == style and saved[-1]["hit"] == style and app.settings_state()["alert_hit"] == style
    assert any(look is not None and look[0] == RED for _, _, look in frames), (style, "choosing it shows it")
    quiet()
for style in alerts.MISSILE:
    assert A.editor_may_ask(f"alert-missile:{style}")
    commands.append(f"alert-missile:{style}")
    frames = run(0.3)
    assert app.alert_styles["missile"] == style and saved[-1]["missile"] == style
    assert frames[-1][2][0] == ORANGE, (style, "choosing it shows it")
    commands.append("alert-hit:strike")
    frames = run(0.3)
    assert frames[-1][2][0] == RED, "a test of HIT ends a test of a missile, so you can see it"
    quiet()
kept = dict(app.alert_styles)
for junk in ("alert-hit:", "alert-hit:spin", "alert-missile:strike", "alert-hit:STRIKE", "alert-missile:../x", "alert-hit"):
    commands.append(junk)
    run(0.1)
assert app.alert_styles == kept and app._alert_look() is None, "anything that isn't a style changes nothing"
commands.append("alert-missile:spin")
run(0.1)
commands.append("alert-test:hit")
frames = run(A.HIT_TEST_S + 1.5)
strikes = sum(1 for (_, _, look), (_, _, before) in zip(frames[1:], frames) if look and look[1] == 1.0 and (not before or before[1] < 1.0))
assert strikes + (1 if frames[0][2] and frames[0][2][1] == 1.0 else 0) == 3 and frames[-1][2] is None, "a test of HIT: three strikes"
assert P.backup_commands({"alert_hit": "double", "alert_missile": "crawl"}) == ["alert-hit:double", "alert-missile:crawl"]
assert P.backup_commands({"alert_hit": "../x", "alert_missile": 5}) == [], "a backup's styles are checked like everything else in it"
assert {"alert_hit", "alert_missile"} <= set(P.BACKUP_SETTINGS)
print("the Settings tab: each choice is saved and shown at once, a test of HIT is three pulses, and backups keep them")

# ================================================================ in the editor's preview
pv = Preview(P.clean(panel))
assert pv.app.alert_styles == alerts.DEFAULT
pv.use_alerts({"hit": "corners"})
assert pv.app.alert_styles == {"hit": "corners", "missile": "spin"}
for junk in (None, [], "corners", {"hit": "spin"}, {"missile": 5}, {"other": "fade"}):
    pv.use_alerts(junk)
assert pv.app.alert_styles == {"hit": "corners", "missile": "spin"}, "anything that isn't a style changes nothing"
for style in alerts.HIT:
    pv.use_alerts({"hit": style})
    assert pv.show("hit")
    looks = []
    for _ in range(40):
        pv.tick(0.05)
        looks.append(pv.app._alert_look())
    assert any(look is not None and look[0] == pv.app.paint.color("alert") for look in looks), (style, "the preview shows it")
for style in alerts.MISSILE:
    pv.use_alerts({"missile": style})
    assert pv.show("missile")
    for _ in range(10):
        pv.tick(0.05)
    look = pv.app._alert_look()
    assert look is not None and look[0] == pv.app.paint.color("missile") and (look[2] != []) == (style != "fade"), style
pv.show("flying")
for _ in range(10):
    pv.tick(0.05)
assert pv.app._alert_look() is None, "and nothing carries into another situation"
print("the editor's preview: HIT and missile show in whichever style you've just chosen")
