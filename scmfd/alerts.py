"""How the HIT and missile alerts look around the edge of the screen. You choose one style for each, in the editor's
Settings tab.

They're made to be told apart out of the corner of your eye: HIT is sudden and stays where it is, and a missile
warning keeps going, and (in most styles) moves. A missile warning always wins: while one is up, hits don't show.

This file only works out what to draw. A look is (how bright the whole border is from 0 to 1, parts): each part is
(start, end, brightness) along the border, as fractions of the way round, clockwise from the top left corner. A part
can start before 0 or end after 1: it carries on round. app.py does the drawing, and the button lights follow
hit_level() and missile_light(): they're one backlight, so they can flash and fade, but nothing can move round them."""
import math

# style -> what the Settings tab calls it. The first one in each is what a new setup starts with.
HIT = {
    "strike": "Strike: one hard flash that dies away",
    "blink": "Blink: the whole border blinks",
    "double": "Double tap: two sharp flashes, then quiet",
    "corners": "Corners: only the corners flash, then glow",
}
MISSILE = {
    "spin": "Spin: two segments circle a dim border",
    "fade": "Fade: the whole border breathes in and out",
    "crawl": "Crawl: dashes move slowly around the border",
    "closing": "Closing in: bars close in on the middle of each side",
}
DEFAULT = {"hit": "strike", "missile": "spin"}
STYLES = {"hit": HIT, "missile": MISSILE}

# HIT. Every style but blink is a pulse: one when the game's HIT light comes on, and another this often for as long
# as it stays on, so a fight is a steady beat and not one long blink.
PULSE_S = 0.9
HIT_LASTS = {"strike": 0.7, "double": 0.32, "corners": 1.0}        # how long one pulse shows
STRIKE_STEPS = 6                 # a strike dies away in steps, like the border's stepped edge
TAPS = ((0.0, 0.12), (0.2, 0.32))
CORNER_GLOW, CORNER = 0.35, 0.05        # after its taps, and how far a corner reaches along each side (of the way round)
# Missile
SPIN_S, SPIN_PIECE, SPIN_BASE = 1.8, 0.08, 0.28          # seconds a lap, each piece's length, and the border under them
SPIN_TAIL = ((0.4, 3), (0.55, 2), (0.75, 1), (1.0, 0))  # (brightness, pieces behind the front), dimmest first
CRAWL_DASHES, CRAWL_S, CRAWL_LEVEL = 36, 0.85, 0.9      # dashes all the way round, and seconds to move on by one
CLOSING_S, CLOSING_BAR, CLOSING_MEET = 1.1, 0.035, 0.85    # seconds each time, a bar's length, and when they meet (0-1)


def clean(value):
    """{"hit": style, "missile": style} from config.json: anything that isn't a style is the usual one."""
    value = value if isinstance(value, dict) else {}
    return {kind: value[kind] if isinstance(value.get(kind), str) and value[kind] in STYLES[kind] else DEFAULT[kind]
            for kind in STYLES}


def _tapping(since):
    return any(start <= since < end for start, end in TAPS)


def hit_level(style, since, t):
    """How bright HIT is, from 0 to 1. since: seconds since this pulse began. t: the time now (blink keeps its own
    time, four blinks a second, as it always has)."""
    if style == "blink":
        return 1.0 if (t * 4.0) % 1 < 0.6 else 0.0
    if since < 0:
        return 0.0
    if style == "strike":
        return 1 - math.floor(since / HIT_LASTS["strike"] * STRIKE_STEPS) / STRIKE_STEPS if since < HIT_LASTS["strike"] else 0.0
    if style == "double":
        return 1.0 if _tapping(since) else 0.0
    return 1.0 if _tapping(since) else CORNER_GLOW if since < HIT_LASTS["corners"] else 0.0       # corners


def hit_look(style, since, t):
    level = hit_level(style, since, t)
    if style != "corners":
        return level, []
    return 0.0, [(corner - CORNER, corner + CORNER, level) for corner in (0.0, 0.25, 0.5, 0.75)] if level else []


def missile_light(t):
    """How bright the button lights are during a missile warning, from 0.35 to 1: they fade in and out about once a
    second, whichever style the border has. (The fade style's border does exactly this too.)"""
    return 0.35 + 0.65 * (0.5 + 0.5 * math.sin(t * 2 * math.pi * 1.2))


def missile_look(style, t):
    if style == "fade":
        return missile_light(t), []
    if style == "spin":
        front, parts = (t / SPIN_S) % 1, []
        for level, behind in SPIN_TAIL:
            start = front - behind * SPIN_PIECE * 0.9
            parts += [(start, start + SPIN_PIECE, level), (start + 0.5, start + 0.5 + SPIN_PIECE, level)]
        return SPIN_BASE, parts
    if style == "crawl":
        each = 1 / CRAWL_DASHES
        moved = (t / CRAWL_S % 1) * each
        return 0.0, [(n * each + moved, n * each + moved + each / 2, CRAWL_LEVEL) for n in range(CRAWL_DASHES)]
    now = (t / CLOSING_S) % 1                # closing in
    gone = (0.125 - CLOSING_BAR) * min(1.0, now / CLOSING_MEET)
    level, parts = (1.0 if now > CLOSING_MEET else 0.85), []
    for side in range(4):
        parts += [(side / 4 + gone, side / 4 + gone + CLOSING_BAR, level),
                  ((side + 1) / 4 - gone - CLOSING_BAR, (side + 1) / 4 - gone, level)]
    return SPIN_BASE, parts


def pieces(start, end):
    """A part of the border as straight pieces: [(side, from, to), ...]. side: 0 top (left to right), 1 right (down),
    2 bottom (right to left), 3 left (up). from and to: 0 to 1 along that side."""
    length = min(1.0, end - start)
    if length <= 1e-9:
        return []
    at = start % 1.0
    stop, out = at + length, []
    while stop - at > 1e-9:
        side = math.floor(at * 4 + 1e-9)
        upto = min(stop, (side + 1) / 4)
        out.append((side % 4, max(0.0, at * 4 - side), min(1.0, upto * 4 - side)))
        at = upto
    return out
