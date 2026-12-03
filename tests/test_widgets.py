"""Widgets: where they can go, that they never draw outside their own space, and the stopwatch. No keys are sent."""
import copy
import itertools
import math
import os
import pathlib
import random
import sys
import time
import types

os.environ["SDL_VIDEODRIVER"] = "dummy"
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import pygame  # noqa: E402

from scmfd import app as A, config, keys, layout as L, pages, panel as P, widgets as W  # noqa: E402


def never(*args, **kwargs):
    raise SystemExit("FAILED: tried to send a real key")


keys._key_event = keys.KeySender.__init__ = never
from scmfd.preview import NORMAL_LIGHTS, SITUATIONS, Preview  # noqa: E402

EPS = 1e-9


def refused(data, words=""):
    try:
        L.clean(data)
    except L.LayoutError as e:
        assert words in str(e), (words, str(e))
        return
    raise AssertionError(f"this should have been refused: {data}")


def one(area, *items):
    return {area: [{"type": i} if isinstance(i, str) else i for i in items]}


# ================================================================ the rules
usual = L.arrange_all(L.default())
middle = {item["type"]: (top + bottom) / 2 for _, _, item, top, bottom in usual}
for name, y in (("ship", 0.108), ("place", 0.155), ("status", 0.2156), ("server", 0.795)):
    assert abs(middle[name] - y) < EPS, name
tops = {item["type"]: (top, bottom) for _, _, item, top, bottom in usual}
assert abs(tops["hangar"][0] - 0.678) < EPS and tops["warnings"] == (L.AREAS["middle"].start, 0.535)
assert L.clean(L.default()) == L.default() and L.clean({}) == {"top": [], "middle": [], "bottom": []}

for bad in (None, [], "x", {"top": None}, {"top": {}}, {"top": ["ship"]}, {"top": [{}]}, {"top": [{"type": 5}]}, {"top": [{"type": ["ship"]}]},
            one("top", "nope"), one("top", "warnings"), one("bottom", "warnings"), one("top", "ship", "ship"),
            {"top": [{"type": "ship"}], "bottom": [{"type": "ship"}]}, {"top": [{"type": "note", "text": "A"}] * 4},
            {"top": [{"type": "note", "text": ""}] * 13},
            one("top", {"type": "ship", "size": "huge"}), one("top", {"type": "ship", "size": 2}), one("top", {"type": "ship", "size": None}),
            one("top", {"type": "status", "show": []}), one("top", {"type": "status", "show": ["nope"]}),
            one("top", {"type": "status", "show": "air"}), one("top", {"type": "status", "show": [["air"]]}),
            one("top", {"type": "server", "show": "x"}), one("top", {"type": "server", "show": ["time"]}),
            one("top", {"type": "hangar", "lights": 1}), one("top", {"type": "hangar", "minutes": 1.5}),
            one("top", {"type": "hangar", "minutes": True}), one("top", {"type": "hangar", "minutes": -1}),
            one("top", {"type": "hangar", "minutes": 999}), one("middle", {"type": "warnings", "assists": {"X": True}}),
            one("middle", {"type": "warnings", "assists": {"ESP": 1}}), one("middle", {"type": "warnings", "assists": []}),
            one("top", {"type": "note", "text": 5}), one("top", {"type": "note", "text": "A" * 27}),
            one("top", {"type": "note", "text": "A\nB\nC"}), one("top", {"type": "note", "text": "A\x07"}),
            one("top", {"type": "note", "text": "A", "color": "alert"}), one("top", {"type": "note", "text": "A", "color": []})):
    refused(bad)
refused(one("top", "cautions", "power"), "enough room")
refused(one("bottom", "cautions", "power"), "enough room")
refused(one("top", {"type": "status", "size": "large"}), "too wide")
refused(one("bottom", "server", "hangar", "server"), "one Server")
assert L.clean(one("bottom", "server", "modes", "boost")), "the whole bottom area can be used: MISL CLR is on MENU's button"
assert L.clean(one("top", {"type": "ship", "run": "calc.exe", "size": "normal"}))["top"] == [{"type": "ship"}], "unknown settings are dropped"
assert L.clean(one("top", {"type": "status", "show": ["temperature", "armistice", "armistice"]}))["top"][0]["show"] == ["armistice", "temperature"]
assert "show" not in L.clean(one("top", {"type": "status", "show": list(L.STATUS_PARTS)}))["top"][0]
assert L.clean(one("top", {"type": "note", "text": " meet  at\r\n 9pm "}))["top"] == [{"type": "note", "text": "MEET AT\n9PM"}]
assert "size" not in L.clean(one("middle", {"type": "warnings", "size": "large"}))["middle"][0]
print("the rules: the usual layout is exactly where it was, and anything else that isn't allowed is refused")


def variations(name):
    """Every kind of setting for a widget (sizes are tried separately)."""
    if name in L.PARTS:
        every = list(L.PARTS[name])
        return [{"type": name, "show": list(s)} for n in range(1, len(every) + 1) for s in itertools.combinations(every, n)]
    if name == "server":
        return [{"type": name, "show": s} for s in L.SERVER_SHOWS]
    if name == "hangar":
        return [{"type": name}, {"type": name, "lights": False}, {"type": name, "minutes": 180},
                *[{"type": name, "times": t, "lights": on} for t in L.HANGAR_TIMES for on in (True, False)]]
    if name == "note":
        return [{"type": name, "text": t} for t in ("", "A", "W" * 26, "W" * 26 + "\n" + "W" * 26, "ONE\nTWO")]
    return [{"type": name}]


rng = random.Random(11)
allowed = tried = 0
for _ in range(6000):
    widgets = {}
    for area in L.AREAS:
        widgets[area] = []
        for _ in range(rng.choice((0, 1, 1, 2, 2, 3, 4))):
            item = dict(rng.choice(variations(rng.choice(list(L.KINDS)))))
            if rng.random() < 0.4:
                item["size"] = rng.choice(list(L.SIZES))
            widgets[area].append(item)
    tried += 1
    try:
        clean = L.clean(widgets)
    except L.LayoutError:
        continue
    allowed += 1
    assert L.clean(clean) == clean
    for area in L.AREAS:
        last = L.AREAS[area].start
        for item, (top, bottom) in zip(clean[area], L.arrange(area, clean[area])):
            height, width = L.size_of(item)
            assert top >= last - EPS and bottom <= L.AREAS[area].end + EPS and bottom - top >= height - 1e-6, (area, clean[area])
            assert width <= L.AREAS[area].width + EPS
            last = bottom
    for name, areas in L.where_fits(clean).items():
        for area in L.KINDS[name].areas:
            more = copy.deepcopy(clean)
            more[area].append(L.new(name))
            try:
                L.clean(more)
                fits = True
            except L.LayoutError:
                fits = False
            assert fits == (area in areas), (name, area)
assert allowed > 300, allowed
assert L.AREAS["middle"].end == 0.535 and L.AREAS["bottom"].start >= 0.655, "the space for prompts is always free"
print(f"{tried} random layouts ({allowed} allowed): never overlap, and always leave room for prompts")

# ================================================================ what's drawn stays inside its box
pv = Preview(P.starter())
app, page, ship, p = pv.app, pv.page, pv.ship, pv.app.paint
A.time = types.SimpleNamespace(strftime=lambda f: "3:00 PM", monotonic=time.monotonic, time=time.time)
S = app.viewport()[2]
BAD = (None, 0, -1, 3.4e38, -3.4e38, float("nan"), float("inf"), 0.5, 1.0, 2.0, 1e5)
ALL_ON = {k: "MAJOR_ON" for row in pages.SysPage.ANNUN_ROWS for k in row}
fresh_zone = dict(vars(app.gamelog.now))


def data(case):
    """Put the ship, place and timers into an awkward state."""
    ship.reset()
    zone = app.gamelog.now
    vars(zone).update(fresh_zone)
    app.gamelog.path = "Game.log"
    pv.hangar = {"online": False, "minutes": 47.5, "lights": ["green"] * 2 + ["red"] * 3}
    if case == "longest":
        ship.ship, ship.landed, ship.ext_temp, ship.breathable = "W" * 40, True, -999.4, True
        zone.jurisdiction, zone.region, zone.joined_at = "W" * 40, "W" * 30, time.time() - 99 * 3600
        zone.armistice = True
        ship.heading, ship.speed, ship.vsi, ship.g = 359.9, 99999.0, -99999.0, (-99.9, 1)
        pv.hangar = {"online": True, "minutes": 9999, "lights": ["green"] * 5}
        app.stopwatch._before = 99 * 3600 + 59 * 60
    elif case == "everything wrong":
        ship.annun, ship.power = dict(ALL_ON), {k: False for k in ship.power}
        ship.power.update(PWR=True, THR=True)
        ship.ifcs = {"CPLD": False, "ESP": False, "GSAFE": True, "LIMIT": True, "PROX": True}
    elif case == "powered down":
        ship.annun, ship.power = dict(ALL_ON), {k: False for k in ship.power}
    elif case == "nothing":
        ship.live, ship.ship = False, None
        app.gamelog.path = None
    elif case == "on foot":
        ship.ship, ship.locomotion, ship.power, ship.ifcs = None, "ON_FOOT", {}, {}
        zone.joined_at, zone.jurisdiction = None, None
    elif case == "last session":
        zone.quit, zone.region = True, "AUSTRALIA SOUTHEAST"
    elif isinstance(case, tuple):
        v = case[1]
        ship.heading = ship.speed = ship.vsi = ship.h2 = ship.health = ship.oxygen = ship.ext_temp = v
        ship.g, ship.boost = (v, v), (True, v)
    elif case == "decoupled":
        ship.ifcs["CPLD"] = False


def draw(item, area, top, bottom):
    """One widget on a black page, without the glow: where its pixels are, or None if it draws nothing."""
    s = pygame.Surface((S, S), 0, 32)
    p.scale = S / 768
    app.soft_areas.clear()
    spot = W.Spot(page, s, app.gamelog.now, item, area, top, bottom)
    p.scale = S / 768 * spot.k
    W.DRAW[item["type"]](spot)
    p.scale = S / 768
    mask = pygame.mask.from_threshold(s, (0, 0, 0), (1, 1, 1, 255))
    mask.invert()
    rects = mask.get_bounding_rects()
    return rects[0].unionall(rects[1:]) if rects else None


cases = ["normal", "longest", "everything wrong", "powered down", "nothing", "on foot", "last session", "decoupled"] + \
    [("value", v) for v in BAD]
drawn = 0
for name, kind in L.KINDS.items():
    for item in variations(name):
        for size in (["normal"] if kind.fills else L.SIZES):
            item = dict(item, size=size)
            for area in kind.areas:
                try:
                    (top, bottom), = L.arrange(area, [item])
                except L.LayoutError:
                    continue
                height, width = L.size_of(item)
                boxes = [(top, bottom)]
                if kind.fills:         # any height it could have
                    boxes += [(top, top + h) for h in (height, height * 1.3, height * 1.7)]
                for y0, y1 in boxes:
                    for case in cases:
                        data(case)
                        app.t += 0.13             # at different points of a blink
                        r = draw(item, area, y0, y1)
                        if r is None:
                            continue
                        drawn += 1
                        wide = L.AREAS[area].width if name == "place" else width       # (a long place name shrinks to fit)
                        left, right = S * (0.5 - wide / 2), S * (0.5 + wide / 2)
                        where = (name, item, area, case, r, [round(v, 1) for v in (left, S * y0, right, S * y1)])
                        assert r.left >= left - 1.5 and r.right <= right + 1.5, ("too wide", where)
                        assert r.top >= S * y0 - 3 and r.bottom <= S * y1 + 3, ("too tall", where)
print(f"{drawn} widgets drawn with awkward data: every pixel stays in its own box")

# warnings that don't all fit say how many more there are, and the most important are kept
shown = []
real_row = W.word_row
W.word_row = lambda pg, s, items, *a, **k: (shown.append(list(items)), real_row(pg, s, items, *a, **k))[1]
data("everything wrong")
start = L.AREAS["middle"].start
full_words = None
for share in (1.0, 0.75, 0.6, 0.5, L.KINDS["warnings"].height / (0.535 - start)):
    shown.clear()
    draw({"type": "warnings"}, "middle", start, start + (0.535 - start) * share)
    words = [t for row in shown for t, _ in row]
    more = [int(t[1:].split()[0]) for t in words if t.startswith("+")]

    def count(ws):
        return sum(len(t.split()) - t.endswith(" OFF") if not t.endswith(" ON") and (" OFF" in t or t.isupper() and " " in t) and
                   t.split()[0] in ship.power and t not in ("ESP OFF",) else 1 for t in ws if not t.startswith("+"))

    total = count(words) + sum(more)
    full_words = full_words or total
    assert total == full_words and len(more) <= 1, (share, words, total, full_words)
    assert words[0] in ALL_ON, "caution lights are always kept first"
assert more and more[0] > 0, "in the smallest space, some don't fit"
W.word_row = real_row
print(f"warnings: {full_words} at once in the smallest space shows \"+{more[0]} MORE\", and none is ever hidden without saying so")

# ================================================================ the warning rules
def said(item, change=None):
    """The words a widget draws, with their colors or styles."""
    out, real_text = [], p.text
    W.word_row = lambda pg, s, items, *a, **k: out.extend(items)
    p.text = lambda s, t, pos, *a, **k: (out.append((str(t), k.get("color", "fg"))), real_text(s, t, pos, *a, **k))[1]
    try:
        data("normal")
        if change is not None:
            change()
        draw(item, "middle", start, 0.535)
    finally:
        W.word_row = real_row
        del p.text
    return out


def off(*names, **more):
    def change():
        ship.power.update({n: False for n in names})
        for k, v in more.items():
            ship.ifcs.update(v) if k == "ifcs" else ship.annun.update(v) if k == "annun" else setattr(ship, k, v)
    return change


WARN = {"type": "warnings"}
NORMAL = [("SYSTEMS NORMAL", "dim")]
JUMP = {"ESP": False, "LIMIT": True}
for change, expected in (
        (None, NORMAL),
        (off("SHLD", "EMIT"), [("SHLD OFF", "fault")]), (off("SHLD"), [("SHLD OFF", "fault")]), (off("EMIT"), [("SHLD OFF", "fault")]),
        (off("SHLD", "EMIT", nav=True), NORMAL),                         # the game turns them off in NAV mode
        (off("SHLD", "EMIT", "COOL", nav=True), [("COOL OFF", "fault")]),
        (off("GRAV"), NORMAL),                                           # small ships have no gravity generator
        (off("THR"), [("THR OFF", "fault")]),
        (off(ifcs=JUMP), [("ESP OFF", "minor"), ("LIMIT ON", "minor")]),
        (off("THR", ifcs=JUMP), [("THR OFF", "fault")]),                 # assists don't matter without thrusters
        (off(quantum=True, taken_over=True, ifcs=JUMP), NORMAL),         # the game changes them itself in a jump
        (off(taken_over=True, ifcs=JUMP), NORMAL),                       # ...and while it docks the ship for you
        (off("THR", quantum=True, taken_over=True, annun={"THR": "MAJOR_ON"}, ifcs=JUMP), NORMAL),
        (off(taken_over=True, annun={"THR": "MAJOR_ON"}, ifcs=JUMP), [("THR", "major")]),      # docking isn't a jump: a thruster fault shows
        (off("COOL", quantum=True, annun={"WPN": "MINOR_ON"}), [("WPN", "minor"), ("COOL OFF", "fault")]),
        (off(annun={"THR": "MAJOR_ON"}), [("THR", "major")]),
        (off(annun={"HIT": "MINOR_ON"}), [("HIT", "major_flash")]), (off(annun={"MISL": "MAJOR_ON"}), [("MISL", "major_flash")]),
        (off(annun={"QTM": "MAJOR_ON"}), NORMAL),                        # it's on the HUD
        (off(ifcs={"CPLD": False}), NORMAL + [("DECOUPLED", "status")]),
        (off("THR", ifcs={"CPLD": False}), [("THR OFF", "fault")]),
        (off(*ship.power), [("POWERED DOWN", "dim")]),
        (off(*ship.power, annun={"WPN": "MAJOR_ON"}), [("WPN", "major"), ("POWERED DOWN", "dim")])):
    assert said(WARN, change) == expected, (said(WARN, change), expected)
assert said(WARN, lambda: setattr(ship, "ship", None)) == [], "nothing on foot"
assert said(WARN, lambda: (setattr(ship, "live", False), setattr(ship, "ship", None))) == [("NO TELEMETRY\nOFF", "dim")]
for place, color in (("UEE", "info"), ("UNGOVERNED", "warn"), ("LAWLESS SPACE", "warn"), ("ROUGH AND READY", "info")):
    assert said({"type": "place"}, lambda: setattr(app.gamelog.now, "jurisdiction", place)) == [(place, color)], place
for temp, shown_ in ((21.4, "21°C"), (-154.0, "-154°C"), (3.4e38, None), (1000, None), (None, None)):
    got = [t for t, _ in said({"type": "status", "show": ["temperature"]}, lambda: setattr(ship, "ext_temp", temp))]
    assert got == ([shown_] if shown_ else []), (temp, got)
# while the game isn't running, Game.log is the last session's: where you were then isn't shown, as if it were now
ZONES = {"type": "status", "show": ["armistice", "monitored"]}
assert said({"type": "place"}) == [("UEE", "info")] and {t for t, _ in said(ZONES)} == {"ARMISTICE", "MONITORED"}
assert [t for t, _ in said({"type": "server"})][0].startswith("US EAST")
for running, quit_game in ((False, False), (True, True), (False, True)):
    def gone():
        app.gamelog.running, app.gamelog.now.quit = running, quit_game
    try:
        assert said({"type": "place"}, gone) == [] and said(ZONES, gone) == [], (running, quit_game)
        assert [t for t, _ in said({"type": "server"}, gone)] == ["GAME NOT RUNNING"], (running, quit_game)
    finally:
        del app.gamelog.running          # back to the stand-in's own: running
print("warnings: every rule works, including NAV, quantum travel, powered down, and HIT and missile; and nothing from "
      "the last session while the game isn't running")

# ================================================================ whole panels
W_USUAL = P.clean(dict(P.starter(), widgets=L.default()))
no_widgets = {k: v for k, v in P.starter().items() if k != "widgets"}
assert P.clean(no_widgets)["widgets"] == L.default() and P.clean(dict(no_widgets, widgets=None))["widgets"] == L.default()
try:
    P.clean(dict(no_widgets, widgets=one("top", "cautions", "power")))
    raise AssertionError("a panel whose widgets don't fit must be refused")
except P.PanelError as e:
    assert e.where == "widgets" and "enough room" in str(e)
app.gamelog.now.joined_at = None


def frame(panel, situation="flying", secs=1.0):
    pv.set_panel(panel)
    pv.show(situation)
    for _ in range(round(secs * 20)):
        pv.tick(0.05)
    return pv.frame


app.gamelog.path = "Game.log"
vars(app.gamelog.now).update(fresh_zone, joined_at=None)
usual_frames = {n: frame(W_USUAL, n) for n in ("flying", "warnings", "on_foot", "landed")}
assert frame(P.clean(no_widgets)) == usual_frames["flying"], "older panels get the usual widgets"


def rows_used(data_):
    """Which rows of the middle of the picture aren't black."""
    image = pygame.image.frombuffer(data_, (S, S), "RGBA")
    return {y for y in range(S) if any(max(image.get_at((x, y))[:3]) > 100 for x in range(int(S * 0.23), int(S * 0.77), 3))}


empty = P.clean(dict(no_widgets, buttons={"1": {"label": "A", "keys": "f1"}}, widgets={}))
app.glow = 0.0
blank = rows_used(frame(empty))
assert not {y for y in blank if S * 0.09 < y < S * 0.85}, "with no widgets, the middle is empty, without dividers"
assert {y for y in rows_used(frame(P.clean(dict(empty, buttons={})))) if S * 0.09 < y < S * 0.85}, "an empty panel says so"
for area, line in (("top", 0.26), ("bottom", 0.655)):
    with_one = rows_used(frame(P.clean(dict(empty, widgets=one(area, {"type": "note", "text": "HI"})))))
    other = 0.655 if area == "top" else 0.26
    assert any(abs(y - S * line) < 4 for y in with_one) and not any(abs(y - S * other) < 4 for y in with_one), area

def below(panel, share):
    """The picture below this height (with the glow off, so nothing above can spread into it)."""
    return frame(panel)[int(S * share) * S * 4:]


for size in ("small", "large"):
    resized = copy.deepcopy(W_USUAL)
    resized["widgets"]["top"][0]["size"] = size
    assert frame(resized) != frame(W_USUAL) and below(resized, 0.262) == below(W_USUAL, 0.262), \
        "one widget's size never changes another"
    for first in (size, "normal"):
        two = copy.deepcopy(W_USUAL)
        two["widgets"]["middle"] = [{"type": "flight", "size": first}, {"type": "modes"}]
        pv.set_panel(P.clean(two))
        capture = []
        W.word_row = lambda pg, s, items, *a, **k: (capture.append((items[0][0], round(p.scale / (S / 768), 4))), real_row(pg, s, items, *a, **k))[1]
        pv.draw()
        W.word_row = real_row
        assert ("CPLD", 1.0) in capture and any(t.startswith("SPD") and k == L.SIZES[first] for t, k in capture), capture
assert p.scale == S / 768
app.glow = pv.defaults["glow"]
print("whole panels: one widget's size never changes another")
print("whole panels: older ones get the usual widgets, and a divider is only drawn when its area has something in it")

rng = random.Random(5)
for _ in range(60):
    widgets = {}
    for area in L.AREAS:
        widgets[area] = [dict(rng.choice(variations(rng.choice(list(L.KINDS)))), size=rng.choice(list(L.SIZES)))
                         for _ in range(rng.choice((0, 1, 1, 2)))]
    try:
        panel = P.clean(dict(P.starter(), widgets=widgets))
    except P.PanelError:
        continue
    P.check(panel)
    for name in rng.sample(list(SITUATIONS), 4):
        if pv.can_show(name):
            frame(panel, name, 0.6)
    assert len(pv.widget_places()) == sum(map(len, panel["widgets"].values()))
keep = frame(W_USUAL, "landed"), app.tel, app.stopwatch, p.scale, dict(p.colors)
pictures = pv.widget_pictures()
pv.draw()
assert list(pictures) == list(L.KINDS) and len(set(pictures.values())) == len(L.KINDS)
assert keep == (pv.frame, app.tel, app.stopwatch, p.scale, dict(p.colors)), "making their pictures doesn't change the preview"
assert not pv.sent
print("random panels in random situations: no problems, and each widget has its own picture")

# ---- widgets that can't be used never stop the app
app.cfg["ship_page"]["widgets"] = one("top", "cautions", "power")
broken = pages.ShipPage(app)
assert broken.widgets == L.default()
app.cfg["ship_page"]["widgets"] = L.default()

# ---- each setting does something
changes = {
    "status": {"show": ["air"]}, "flight": {"show": ["g"]}, "vitals": {"show": ["oxygen"]}, "server": {"show": "time"},
    "hangar": {"lights": False}, "note": {"text": "HI", "color": "dim"}, "ship": {"size": "large"}}
vars(app.gamelog.now).update(fresh_zone)
for name, change in changes.items():
    base = L.new(name)
    data("normal")
    a = draw(base, "middle", 0.30, 0.30 + L.size_of(base)[0])
    b = draw(dict(base, **change), "middle", 0.30, 0.30 + L.size_of(dict(base, **change))[0])
    assert a is not None and b is not None and a != b, name
words = []
W.word_row = lambda pg, s, items, *a_, **k: words.extend(items)
data("normal")
pv.hangar = {"online": True, "minutes": 40, "lights": ["green"] * 5}
for minutes, amber in ((None, False), (45, True), (39, False), (0, False)):
    words.clear()
    draw({"type": "hangar", **({} if minutes is None else {"minutes": minutes})}, "bottom", 0.66, 0.74)
    assert (words[-1][1] == "soft_warn") == amber, minutes
for assists, expected in ((None, []), ({"ESP": True, "GSAFE": False, "LIMIT": False}, []), ({"ESP": False}, ["ESP ON"]),
                          ({"ESP": True, "GSAFE": True, "LIMIT": True}, ["GSAFE OFF", "LIMIT OFF"])):
    words.clear()
    draw({"type": "warnings", **({} if assists is None else {"assists": assists})}, "middle", start, 0.535)
    assert [t for t, style in words if style == "minor"] == expected, (assists, words)
W.word_row = real_row

# the exec hangar's clock times: the next window (the usual one), only the next change, or none, as it always was
assert list(L.HANGAR_TIMES) == ["window", "next", "none"]
assert L.clean_widget({"type": "hangar", "times": "window"}) == {"type": "hangar"}, "the usual one isn't written down"
assert L.clean_widget({"type": "hangar", "times": "next", "lights": False}) == {"type": "hangar", "lights": False, "times": "next"}
for bad in ("later", "", 5, None, ["next"], True):
    refused({"top": [{"type": "hangar", "times": bad}], "middle": [], "bottom": []}, "hangar widget")
assert L.size_of({"type": "hangar", "lights": False, "times": "none"})[0] < L.size_of({"type": "hangar", "lights": False})[0]     == L.size_of({"type": "hangar"})[0] == L.size_of({"type": "hangar", "times": "none"})[0], "the same space as before, or one line"
H = W.hangar
at = time.mktime((2026, 12, 3, 21, 42, 0, 0, 0, -1))
assert H.clock(at) == "9:42 PM" and H.clock(at, "24h") == "21:42" and H.clock(at, meridiem=False) == "9:42"
assert H.clock(at + 3 * 3600 + 5 * 60) == "12:47 AM" and H.clock(at - 9 * 3600 - 37 * 60, "24h") == "12:05"
assert H.window(at, at + 65 * 60) == "9:42-10:47 PM" and H.window(at + 7200, at + 7200 + 65 * 60) == "11:42 PM-12:47 AM"
assert H.window(at, at + 65 * 60, "24h") == "21:42-22:47"
open_s, shut_s = app.hangar.lengths()
assert abs(open_s - 65 * 60) < 2 and abs(shut_s - 120 * 60) < 2, "65 minutes open, then 120 closed"
drawn = []
real_text = p.text


def note_text(s, text, pos, **more):
    drawn.append((text, more.get("color", "fg")))
    return real_text(s, text, pos, **more)


def hangar_says(item, online, clock="12h"):
    """What the hangar widget writes under its first line: [(words, color), ...]."""
    left = 21.2 * 60 if online else 47.5 * 60
    app.hangar.state = lambda now=None: {"online": online, "remaining_s": left, "lights": ["green"] * 2 + ["red"] * 3,
                                         "next_change": at}
    app.cfg["display"]["clock"] = clock
    drawn.clear()
    p.text = note_text
    try:
        draw(dict({"type": "hangar"}, **item), "bottom", 0.66, 0.74)
    finally:
        del p.text
    return [d for d in drawn if d[0] not in ("EXEC HANGAR", "ONLINE", "OFFLINE") and not (len(d[0]) == 8 and d[0][2] == d[0][5] == ":")]       # (not the countdown)


keep_state, keep_clock = app.hangar.state, app.cfg["display"].get("clock")
closed = [("OPEN", "dim"), ("9:42-10:47 PM", "info")]
assert [d for d in hangar_says({}, False) if d in closed] == closed, hangar_says({}, False)
assert ("21:42-22:47", "info") in hangar_says({}, False, "24h"), "it follows the corner clock's 12 or 24 hours"
texts = [t for t, _ in hangar_says({}, True)]
assert texts[-4:] == ["CLOSES", "9:42 PM", "NEXT", "11:42 PM"], ("open: when it closes, and when the next one starts", texts)
assert ("9:42 PM", "warn") in hangar_says({}, True), "amber for the last half hour, as the countdown is"
assert [t for t, _ in hangar_says({"times": "next"}, False)][-2:] == ["OPENS", "9:42 PM"]
assert [t for t, _ in hangar_says({"times": "next"}, True)][-2:] == ["CLOSES", "9:42 PM"]
for item in ({"times": "none"}, {"times": "none", "lights": False}):
    assert not any(t in ("OPEN", "OPENS", "CLOSES", "NEXT") for t, _ in hangar_says(item, False) + hangar_says(item, True)), item
assert [t for t, _ in hangar_says({"lights": False}, False)][-2:] == ["OPEN", "9:42-10:47 PM"], "with or without the lights"
quiet = {color for item in ({}, {"times": "next"}) for online in (False, True) for text, color in hangar_says(item, online)
         if text in ("OPEN", "OPENS", "CLOSES", "NEXT") or text[0].isdigit()}
assert quiet <= {"dim", "info", "warn"} and "fg" not in quiet, ("the times are never the brightest thing on the panel", quiet)
a = draw({"type": "hangar"}, "bottom", 0.66, 0.74)
b = draw({"type": "hangar", "times": "none"}, "bottom", 0.66, 0.74)
assert a.h <= round(S * 0.08) + 2 and abs(a.h - b.h) <= 4, ("it takes the same space as it always has", a, b)
app.hangar.state, app.cfg["display"]["clock"] = keep_state, keep_clock or "12h"
print("the exec hangar: the next window, only the next change, or no clock times, always in the same space and never bright")
assert W.number(3.4e38) is None and W.number(float("nan")) is None and W.number(None) is None and W.number(5) == 5
print("settings: each one works, and impossible numbers from the game are never shown")

# ================================================================ the stopwatch
now = [100.0]
watch = A.Stopwatch(lambda: now[0])
assert not watch.running and watch.seconds == 0
watch.toggle()
now[0] += 65
assert watch.running and watch.seconds == 65
watch.toggle()
now[0] += 1000
assert not watch.running and watch.seconds == 65
watch.toggle()
now[0] += 5
assert watch.seconds == 70
watch.reset()
assert not watch.running and watch.seconds == 0

for bad in ({"action": "reboot"}, {"action": ["stopwatch"]}, {"action": True}, {"action": "stopwatch", "confirm": True},
            {"action": "stopwatch", "hold": "X"}, {"action": "stopwatch", "in_game": True}, {"action": "stopwatch", "choices": ["a", "b"]}):
    try:
        P.clean_button(dict({"label": "T"}, **bad), "x")
        raise AssertionError(bad)
    except P.PanelError:
        pass
assert P.clean_button({"label": "T", "action": "stopwatch", "keys": "ralt+y"}, "x") == {"label": "T", "keys": "", "action": "stopwatch"}, \
    "a stopwatch button never has keys"

panel = P.starter()
for n, b in enumerate(panel["buttons"].values()):
    if not b.get("in_game") and "choices" not in b:
        b["keys"] = f"ralt+{'abcdefghijklmnopqrstuvwxyz'[n]}"
panel["buttons"]["8"] = dict(P.PRESET["stopwatch"]["button"], preset="stopwatch")
panel["buttons"]["i13"] = {"label": "T2", "action": "stopwatch"}
panel["widgets"]["middle"].append({"type": "stopwatch"})
panel = P.clean(panel)
assert not [n for n in P.check(panel) if "stopwatch" in n["text"].lower() or "TIMER" in n["text"]]
assert any("needs a button" in n["text"] for n in P.check(dict(panel, buttons={})))
assert any("doesn't show warnings" in n["text"] for n in P.check(dict(panel, widgets={"top": [], "middle": [], "bottom": []})))
assert "stopwatch" in P.PRESET and P.which_preset(P.PRESET["stopwatch"]["button"]) == "stopwatch"


def step(secs):
    while secs > EPS:
        pv.tick(min(0.05, secs))
        secs -= 0.05


def looks(bid):
    return page._looks()[bid]


for situation in ("flying", "on_foot", "inactive", "powered_down"):
    for key, bid in (("8", 8), ("i13", "i13")):
        pv.set_panel(panel)
        pv.show(situation)
        watch = app.stopwatch = A.Stopwatch(lambda: now[0])
        step(0.3)
        assert looks(bid)[1:] == (False, "fg"), (situation, "never dimmed")
        pv.press(key, True, yours=True)
        pv.press(key, False, yours=True)
        step(0.2)
        assert watch.running and looks(bid)[1] is True and page.note[0] == "STOPWATCH STARTED", situation
        now[0] += 83
        pv.press(key, True, yours=True)
        step(0.5)
        pv.press(key, False, yours=True)
        step(1.5)
        assert not watch.running and watch.seconds == 83 and looks(bid)[1] is False, "letting go early doesn't reset it"
        pv.press(key, True, yours=True)              # starts again...
        assert watch.running
        step(1.2)                                    # ...but keeping it down resets it
        assert not watch.running and watch.seconds == 0 and page.note[0] == "STOPWATCH RESET"
        pv.press(key, False, yours=True)
        step(0.5)
        assert watch.seconds == 0 and not watch.running
assert not pv.sent and not pv.keys.events, "nothing is ever sent"

# using it cancels a prompt, and changing the panel or leaving the page while it's held never resets it
pv.show("flying")
pv.tap("17")
assert page._is_armed(17)
pv.tap("8")
assert not page._is_armed(17)
for interrupt in (lambda: pv.set_panel(panel), lambda: (app.goto("MENU", remember=False), app.goto("SHIP", remember=False)),
                  lambda: pv.tap("15"), lambda: pv.set_panel(P.starter())):
    pv.set_panel(panel)
    pv.show("flying")
    watch = app.stopwatch = A.Stopwatch(lambda: now[0], 50.0)
    pv.press("8", True)
    step(0.4)
    interrupt()
    step(2.0)
    assert watch.seconds == 50.0, "not reset"
    pv.let_go()
before = {k: b.get("keys") for k, b in panel["buttons"].items()}
pv.set_panel(panel)
assert pv.show_button("8")
step(10)
assert not pv.sent and {k: b.get("keys") for k, b in pv.panel["buttons"].items()} == before
print("stopwatch: starts, stops and resets, works on foot and while the game isn't active, and never sends anything")

# ================================================================ telemetry and settings files
cfg = config._merge(config.DEFAULTS, {})
P.apply(panel, cfg)
assert cfg["ship_page"]["widgets"] == panel["widgets"] and cfg["ship_page"]["widgets"] is not panel["widgets"]
assert ("ship_page", "widgets") in config.PANEL_PARTS, "never saved in config.json as well"
assert P.from_settings(cfg)["widgets"] == panel["widgets"]
assert math.isclose(L.AREAS["middle"].start, 0.26 + 12 / 768) and NORMAL_LIGHTS
pv.close()
print("ALL OK")
