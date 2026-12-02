"""Groups on any side: every style draws the top and bottom rows' groups too, only near their own buttons, and the line at
the edge is exactly where the left and right sides have theirs. With a made-up panel: no keys are sent."""
import os
import pathlib
import sys
import types

os.environ["SDL_VIDEODRIVER"] = "dummy"
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import pygame  # noqa: E402

from scmfd import app as A, config, keys, pages, panel as P, styles  # noqa: E402
from scmfd.render import EDGE_LINE_PX, inner_edge_point, osb_anchor, osb_edge_point  # noqa: E402


def never(*args, **kwargs):
    raise SystemExit("FAILED: tried to send a real key")


keys._key_event = keys.KeySender.__init__ = never
A.save_config = A.save_state = pages.save_config = lambda *a: None
LABELS = {"1": "+", "i1": "WPN", "2": "-", "6": "FLT RDY", "i5": "X", "7": "PWR ALL", "8": "ACCEPT", "9": "ATC",
          "11": "GEAR", "12": "DOCK", "16": "REPAIR", "17": "EJECT", "19": "STAG\nFIRE", "20": "TRT\n1-3"}
panel = P.starter()
panel["buttons"] = {k: {"label": v, "keys": "f1"} for k, v in LABELS.items()}
GROUPS = [["1", "2"], ["6", "8"], ["11", "12"], ["16", "17"]]
panel["groups"] = GROUPS
cfg = config._merge(config.DEFAULTS, {"gamelog": {"enabled": False}, "telemetry": {"enabled": False}, "hangar": {"enabled": False}})
P.apply(P.clean(panel), cfg)
app = A.App(types.SimpleNamespace(snapshot="x", window=False, map=False, list=False, verbose=False), cfg=cfg,
            keys=types.SimpleNamespace(send=lambda k: None, hold=lambda *a, **k: None, release=lambda: None, close=lambda **k: None))
app.start()
app.goto("SHIP", remember=False)
ship = app.page
S = 768
lay = app.osb_layout()
ship.p.scale = 1.0


def point(b):
    return inner_edge_point(int(b[1:]), S, lay) if isinstance(b, str) else osb_edge_point(b, S, lay)


def draw(style, groups):
    ship.groups = [tuple(ship.button_id(k) for k in g) for g in groups]
    app.style["groups"] = style
    s = pygame.Surface((S, S))
    s.fill((0, 0, 0))
    ship._draw_groups(s)
    return s


def lit(s):
    return {(x, y) for x in range(S) for y in range(S) if s.get_at((x, y))[:3] != (0, 0, 0)}


def zone(group):
    """Where a group's drawing may go: near its own buttons and labels."""
    (x0, y0, side), (x1, y1, _) = point(ship.button_id(group[0])), point(ship.button_id(group[1]))
    if side in "LR":
        xs = (0, 260) if side == "L" else (S - 260, S)
        return side, (xs[0], min(y0, y1) - 70, xs[1], max(y0, y1) + 70)
    ys = (0, 200) if side == "T" else (S - 200, S)
    return side, (min(x0, x1) - 110, ys[0], max(x0, x1) + 110, ys[1])


ZONES = [zone(g) for g in GROUPS]
row_zones = [z for side, z in ZONES if side in "TB"]
for style in styles.CHOICES["groups"]:
    every = lit(draw(style, GROUPS))
    sides_only = lit(draw(style, [g for g in GROUPS if point(ship.button_id(g[0]))[2] in "LR"]))
    rows_only = lit(draw(style, [g for g in GROUPS if point(ship.button_id(g[0]))[2] in "TB"]))
    if style == "none":
        assert not every, style
        continue
    assert every == sides_only | rows_only, (style, "each side's groups are drawn on their own")
    for side, (a, b, c, d) in ZONES:
        if style == "dividers" and side in "LR":
            continue           # (each of those groups has every button on its side, so there's nothing to divide)
        inside = {(x, y) for x, y in every if a <= x <= c and b <= y <= d}
        assert inside, (style, side, "something is drawn for this group")
    for x, y in every:
        assert any(a <= x <= c and b <= y <= d for _, (a, b, c, d) in ZONES), (style, (x, y), "only near its own buttons")
    assert rows_only and all(any(a <= x <= c and b <= y <= d for a, b, c, d in row_zones) for x, y in rows_only)
    # nothing on the top or bottom row is drawn over a label (the faint panels are behind them, so they can be)
    if style not in ("panels",):
        for key, label in LABELS.items():
            if key.startswith("i") or int(key) not in range(6, 11) and int(key) not in range(16, 21):
                continue
            x, y, anchor = osb_anchor(int(key), S, lay, app.cfg["osb"]["inset"])
            w, h = ship.p.measure(label, app.cfg["osb"]["font_size"])
            r = pygame.Rect(0, 0, w, h)
            setattr(r, anchor, (round(x), round(y)))
            r = r.inflate(-4, -4)
            assert not any(r.collidepoint(px) for px in rows_only), (style, key, "never over a label")
print(f"every style ({len(styles.CHOICES['groups'])}) draws groups on the top and bottom rows too, only near their own buttons")

# dividers on a row go in the middle of the space between two labels (MENU counts: it's always there)
def label_x(n, label):
    x = osb_edge_point(n, S, lay)[0]
    half = ship.p.measure(label, app.cfg["osb"]["font_size"])[0] / 2
    return x - half, x + half


top = (label_x(8, "ACCEPT")[1] + label_x(9, "ATC")[0]) / 2
bottom = (label_x(18, "MENU")[1] + label_x(17, "EJECT")[0]) / 2
xs = {x for x, y in lit(draw("dividers", [g for g in GROUPS if point(ship.button_id(g[0]))[2] in "TB"]))}
assert xs and all(min(abs(x - top), abs(x - bottom)) <= 2 for x in xs), (sorted(xs), top, bottom)
assert any(abs(x - top) <= 2 for x in xs) and any(abs(x - bottom) <= 2 for x in xs), "one for each row's group"
print("dividers on the top and bottom rows: in the middle of the space between two labels")

# the line at the edge: as far in from the top and bottom as the sides' are from the left and right
s = draw("edge_line", GROUPS)
end = EDGE_LINE_PX
for g, edge in ((["6", "8"], "T"), (["16", "17"], "B")):
    (x0, _, side), (x1, _, _) = point(ship.button_id(g[0])), point(ship.button_id(g[1]))
    y = end - 1 if side == "T" else S - end
    lo, hi = round(min(x0, x1)), round(max(x0, x1))
    row = [x for x in range(S) if s.get_at((x, y))[:3] != (0, 0, 0)]
    assert row == list(range(lo - 1, hi + 1)), (edge, row[:3], row[-3:], lo, hi)
    assert not any(s.get_at((x, y + (1 if side == "T" else -1)))[:3] != (0, 0, 0) for x in range(S)), "1 px"
(x, y0, _), (_, y1, _) = point(1), point(2)
column = [y for y in range(S) if s.get_at((end - 1, y))[:3] != (0, 0, 0)]
assert column == list(range(round(min(y0, y1)) - 1, round(max(y0, y1)) + 1)), "the left side is as it was"
print("the line at the edge: 1 px, 12 px in from the top and bottom, from one end button to the other")
print("ALL OK")
