"""Where widgets go in the middle of the screen. This file only works out positions; widgets.py does the drawing.

There are three areas, and widgets stack from top to bottom in each one. A panel whose widgets don't fit is refused, so
they can never overlap each other, the button labels or the prompts. All sizes are fractions of the visible square."""
import copy
from typing import NamedTuple


class LayoutError(ValueError):
    """Widgets that aren't allowed or don't fit."""


class Area(NamedTuple):
    title: str
    start: float
    end: float
    width: float        # the widest widget that fits between the side buttons' labels


class Kind(NamedTuple):
    title: str
    about: str
    group: str
    height: float
    width: float
    space: float = 0.012          # preferred gap above it. Gaps shrink first when there isn't much room
    areas: tuple = ("top", "middle", "bottom")
    most: int = 1                 # how many a panel can have
    fills: bool = False           # uses whatever room is left (height is the least it needs)


# Between the areas are the dividers, at 0.26 and 0.655. From 0.535 to 0.655 is only for prompts, popups, menus and
# "buttons paused".
AREAS = {
    "top": Area("Top", 0.0810, 0.2456, 0.74),
    "middle": Area("Middle", 0.26 + 12 / 768, 0.535, 0.74),
    "bottom": Area("Bottom", 0.6600, 0.8300, 0.72),
}
SIZES = {"small": 0.85, "normal": 1.0, "large": 1.2}
KINDS = {
    "ship": Kind("Ship name", "The ship you're flying", "Ship", 0.044, 0.50),
    "warnings": Kind("Warnings", "Cautions, systems that are off, and changed flight assists", "Ship", 0.110, 0.70,
                     areas=("middle",), fills=True),
    "cautions": Kind("Caution lights", "All ten caution lights", "Ship", 0.110, 0.62),
    "power": Kind("Power", "Which systems have power", "Ship", 0.100, 0.62),
    "modes": Kind("Flight modes", "Coupled, ESP, G-safe, speed limiter and proximity assist", "Ship", 0.050, 0.62),
    "flight": Kind("Flight data", "Speed, vertical speed and G", "Ship", 0.042, 0.58),
    "heading": Kind("Heading", "Your heading on a moving scale", "Ship", 0.096, 0.56),
    "fuel": Kind("Hydrogen", "Hydrogen fuel", "Ship", 0.046, 0.60),
    "boost": Kind("Boost", "Boost left", "Ship", 0.046, 0.60),
    "place": Kind("Location", "Who's in charge here, and LANDED", "Place", 0.042, 0.60, 0.004),
    "status": Kind("Zone and air", "Armistice, monitored space, air and temperature", "Place", 0.050, 0.68, 0.0146),
    "vitals": Kind("Health and oxygen", "Works on foot too", "You", 0.092, 0.60),
    "hangar": Kind("Exec hangar", "Whether it's open, its countdown, and when it opens and closes", "Timers", 0.080, 0.60),
    "server": Kind("Server", "Your server's region, and how long you've been on it", "Timers", 0.034, 0.335, 0.020),
    "stopwatch": Kind("Stopwatch", "Needs a stopwatch button to start and stop it", "Timers", 0.054, 0.26),
    "note": Kind("Note", "Your own words", "Timers", 0.042, 0.0, most=3),
}
STATUS_PARTS = {"armistice": "Armistice", "monitored": "Monitored", "air": "Air", "temperature": "Temperature"}
FLIGHT_PARTS = {"speed": "Speed", "vsi": "Vertical speed", "g": "G"}
VITALS_PARTS = {"health": "Health", "oxygen": "Oxygen"}
SERVER_SHOWS = {"both": "Region and time", "region": "Region only", "time": "Time only"}
# The exec hangar's clock times, on this PC's clock. The first is the usual one.
HANGAR_TIMES = {"window": "The next window: when it opens and closes", "next": "Only when it next opens or closes",
                "none": "No clock times"}
NOTE_COLORS = {"fg": "Main", "info": "Softer", "dim": "Dim"}
ASSISTS = {"ESP": "ESP", "GSAFE": "G-safe", "LIMIT": "Speed limiter"}
# How wide each part is at its longest, and the gap between them
PART_WIDTHS = {"status": ({"armistice": 0.178, "monitored": 0.178, "air": 0.178, "temperature": 0.102}, 0.011),
               "flight": ({"speed": 0.172, "vsi": 0.188, "g": 0.140}, 0.038)}
PARTS = {"status": STATUS_PARTS, "flight": FLIGHT_PARTS, "vitals": VITALS_PARTS}
NOTE_LINES, NOTE_LETTERS = 2, 26
NOTE_LETTER = 13 / 756          # how wide one letter is
MAX_MINUTES = 180
DEFAULT = {"top": [{"type": "ship"}, {"type": "place"}, {"type": "status"}],
           "middle": [{"type": "warnings"}],
           "bottom": [{"type": "hangar"}, {"type": "server"}]}


def default():
    return copy.deepcopy(DEFAULT)


def parts_of(item):
    """The parts a widget shows, always in the usual order. It shows them all unless you choose."""
    every = PARTS[item["type"]]
    chosen = item.get("show")
    return [p for p in every if chosen is None or p in chosen]


def size_of(item):
    """(height, width) of a widget."""
    kind, name = KINDS[item["type"]], item["type"]
    height, width = kind.height, kind.width
    if name == "note":
        lines = item.get("text", "").split("\n")
        height += 0.034 * (len(lines) - 1)
        width = max(0.10, max(map(len, lines)) * NOTE_LETTER + 0.02)
    elif name == "hangar" and not item.get("lights", True) and item.get("times", "window") == "none":
        height = 0.046           # just the one line
    elif name == "vitals":
        height = 0.046 * len(parts_of(item))
    elif name in PART_WIDTHS:
        widths, gap = PART_WIDTHS[name]
        shown = parts_of(item)
        width = sum(widths[p] for p in shown) + gap * (len(shown) - 1) + 0.006
    k = SIZES[item.get("size", "normal")]
    return height * k, width * k


def arrange(name, items):
    """Each widget's (top, bottom) in this area, or a LayoutError if they don't fit."""
    area = AREAS[name]
    room = area.end - area.start
    sizes = [size_of(item) for item in items]
    for item, (_, width) in zip(items, sizes):
        if width > area.width + 1e-9:
            raise LayoutError(f"{KINDS[item['type']].title} is too wide for the {area.title.lower()}. Try a smaller size")
    spaces = [0.0] + [KINDS[item["type"]].space for item in items[1:]]
    needed, gaps = sum(h for h, _ in sizes), sum(spaces)
    if needed > room + 1e-9:
        raise LayoutError(f"There isn't enough room in the {area.title.lower()} area")
    if any(KINDS[item["type"]].fills for item in items):
        extra = max(0.0, room - needed - gaps)      # one widget uses all the room that's left
    else:
        extra = 0.0
    shrink = min(1.0, (room - needed) / gaps) if gaps else 1.0
    total = needed + gaps * shrink + extra
    out, y = [], area.start + max(0.0, room - total) / 2          # centred in its area
    for k, (item, (height, _)) in enumerate(zip(items, sizes)):
        y += spaces[k] * shrink
        bottom = y + height + (extra if KINDS[item["type"]].fills else 0.0)
        out.append((y, min(bottom, area.end)))
        y = bottom
    return out


def arrange_all(widgets):
    """[(area, index, widget, top, bottom), ...] for every widget."""
    return [(area, i, item, top, bottom) for area in AREAS
            for i, (item, (top, bottom)) in enumerate(zip(widgets[area], arrange(area, widgets[area])))]


# ---- checking -----------------------------------------------------------------
def _text(value):
    if not isinstance(value, str):
        raise LayoutError("A note must be text")
    lines = [" ".join(line.split()) for line in value.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    text = "\n".join(lines).strip("\n").upper()
    if text.count("\n") >= NOTE_LINES:
        raise LayoutError(f"A note can have {NOTE_LINES} lines at most")
    if any(len(line) > NOTE_LETTERS for line in text.split("\n")):
        raise LayoutError(f"A note can have {NOTE_LETTERS} letters on each line at most")
    if not all(c.isprintable() or c == "\n" for c in text):
        raise LayoutError("The note has a character that can't be shown")
    return text


def clean_widget(item):
    """A widget with only known settings, or a LayoutError."""
    if not isinstance(item, dict) or not isinstance(item.get("type"), str) or item["type"] not in KINDS:
        raise LayoutError("That isn't a widget")
    name = item["type"]
    out = {"type": name}
    size = item.get("size", "normal")
    if not isinstance(size, str) or size not in SIZES:
        raise LayoutError("That isn't a widget size")
    if size != "normal" and not KINDS[name].fills:
        out["size"] = size
    if name in PARTS and item.get("show") is not None:
        show = item["show"]
        if not isinstance(show, list) or not show or not all(isinstance(p, str) and p in PARTS[name] for p in show):
            raise LayoutError(f"{KINDS[name].title} needs at least one thing to show")
        if set(show) != set(PARTS[name]):
            out["show"] = [p for p in PARTS[name] if p in show]
    if name == "server" and item.get("show") is not None:
        if not isinstance(item["show"], str) or item["show"] not in SERVER_SHOWS:
            raise LayoutError("That isn't something the server widget can show")
        if item["show"] != "both":
            out["show"] = item["show"]
    if name == "hangar":
        if not isinstance(item.get("lights", True), bool):
            raise LayoutError("The hangar's lights must be on or off")
        if not item.get("lights", True):
            out["lights"] = False
        times = item.get("times", "window")
        if not isinstance(times, str) or times not in HANGAR_TIMES:
            raise LayoutError("That isn't something the hangar widget can show")
        if times != "window":
            out["times"] = times
        if item.get("minutes") is not None:
            if type(item["minutes"]) is not int or not 0 <= item["minutes"] <= MAX_MINUTES:
                raise LayoutError(f"The hangar's amber time must be from 0 to {MAX_MINUTES} minutes")
            out["minutes"] = item["minutes"]
    if name == "warnings" and item.get("assists") is not None:
        assists = item["assists"]
        if not isinstance(assists, dict) or not all(k in ASSISTS and isinstance(v, bool) for k, v in assists.items()):
            raise LayoutError("The flight assists must each be on or off")
        out["assists"] = {k: assists[k] for k in ASSISTS if k in assists}
    if name == "warnings" and item.get("doors") is not None:
        if not isinstance(item["doors"], bool):
            raise LayoutError("The door warnings must be on or off")
        if not item["doors"]:
            out["doors"] = False        # (they're on unless a panel says otherwise)
    if name == "note":
        out["text"] = _text(item.get("text", ""))
        color = item.get("color", "info")
        if not isinstance(color, str) or color not in NOTE_COLORS:
            raise LayoutError("That isn't a color for a note")
        if color != "info":
            out["color"] = color
    return out


def clean(data):
    """A panel's widgets with only known settings, or a LayoutError if something's wrong or they don't fit."""
    if not isinstance(data, dict) or not all(isinstance(data.get(area, []), list) for area in AREAS):
        raise LayoutError("The widgets aren't right")
    out = {}
    for area in AREAS:
        if len(data.get(area, [])) > 12:
            raise LayoutError("There are too many widgets")
        out[area] = [clean_widget(item) for item in data.get(area, [])]
        for item in out[area]:
            if area not in KINDS[item["type"]].areas:
                raise LayoutError(f"{KINDS[item['type']].title} can only go in the middle")
    every = [item["type"] for items in out.values() for item in items]
    for name, kind in KINDS.items():
        if every.count(name) > kind.most:
            raise LayoutError(f"A panel can have one {kind.title}" if kind.most == 1 else
                              f"A panel can have {kind.most} of {kind.title} at most")
    arrange_all(out)
    return out


def where_fits(widgets):
    """Widget type -> the areas where another one would fit, at the end."""
    out = {}
    for name, kind in KINDS.items():
        out[name] = []
        if sum(item["type"] == name for items in widgets.values() for item in items) >= kind.most:
            continue
        for area in kind.areas:
            try:
                arrange(area, widgets[area] + [new(name)])
            except LayoutError:
                continue
            out[name].append(area)
    return out


def new(name):
    """A new widget with its usual settings."""
    return {"type": name, "text": "YOUR NOTE"} if name == "note" else {"type": name}


def room(widgets):
    """Area -> how much of it is used, from 0 to 1. A widget that fills the area only counts what it needs."""
    return {name: min(1.0, sum(size_of(item)[0] for item in widgets[name]) / (area.end - area.start))
            for name, area in AREAS.items()}
