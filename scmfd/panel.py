"""Panels: their buttons, widgets, groups, colors and style, as plain data that can be saved in a file.

A panel never contains code, and only known settings are kept. What a button *does* (GEAR blinking while it moves,
EJECT needing two presses) is part of the app, so editing a panel can't remove it."""
import copy
import json
import logging
import os
import re
import time
from pathlib import Path

from . import keys, layout, situation, styles
from .effects import NAMES as EFFECTS
from .config import DATA, DEFAULTS, load_config, save_config
from .pages import ShipPage

log = logging.getLogger("scmfd.panel")
FORMAT = 1
POSITIONS = ("1", "2", "3")        # the switch
FIRST = "ship"                    # the panel you started with
MAX_PANELS, MAX_ON_POSITION, MAX_PANEL_NAME = 30, 10, 12
MAX_SHIP_RULES = 8                 # particular ships on each position, for the panels that change by themselves
KEPT_DELETED = re.compile(r"deleted ([a-z0-9-]{1,24}) (\d{4}-\d\d-\d\d) (\d\d)-(\d\d)-(\d\d)(?: \d{1,3})?\.json")
RESERVED = {"con", "prn", "aux", "nul", *(f"{n}{i}" for n in ("com", "lpt") for i in range(10))}   # Windows won't allow these
KEEP_OLDER = 20        # saved versions to keep of each panel
PRESETS = json.loads((Path(__file__).parent / "presets.json").read_text(encoding="utf-8"))
PRESET = {p["id"]: p for p in PRESETS}

# Status lights: what the app can tell from telemetry, and how the button behaves.
STATES = {
    "gear": ("Landing gear", ["Lit when the gear is down", "Blinks amber while it moves, but never in quantum travel"]),
    "vtol": ("VTOL", ["Lit when VTOL is on", "Blinks amber while it moves, but never in quantum travel"]),
    "transform": ("Ship transform", ["Lit when the game says it's deployed, such as wings unfolded",
                                     "Blinks amber while it moves, but never in quantum travel"]),
    "weapons": ("Weapons", ["Lit when the weapons have power"]),
    "engines": ("Thrusters", ["Lit when the thrusters have power"]),
    "shields": ("Shields", ["Lit when the shield generators and emitters both have power"]),
    "flight_ready": ("Flight ready", ["Lit when the ship and its thrusters have power"]),
    "power_all": ("All power", ["Lit when every system has power"]),
    "lights": ("Headlights", ["Lit when the headlights are on"]),
    "light_amp": ("Light amplification", ["Lit when light amplification is on"]),
    "doors_locked": ("Doors locked", ["Lit when the doors are locked", "Its words turn amber while they're unlocked"]),
    "doors_open": ("Doors open", ["Lit amber while a door is open"]),
    "staggered_fire": ("Staggered fire", ["Lit when staggered fire is on"]),
    "landed": ("Landed", ["Lit when you've landed"]),
}
COLORS = {
    "fg": ("Main", "Labels and lit buttons"),
    "info": ("Softer", "Ship name, location and status"),
    "dim": ("Dim", "Anything that's off, and the group lines"),
    "warn": ("Caution", "Cautions, and gear or VTOL moving"),
    "missile": ("Missile", "The missile border and MISL CLR"),
    "alert": ("Alert", "HIT, faults and EJECT"),
    "prompt": ("Your next press", "Second-press prompts and the turret menu"),
}
THEMES = {
    "Hornet green": {k: list(DEFAULTS["colors"][k]) for k in COLORS},
    "Teal": dict({k: list(DEFAULTS["colors"][k]) for k in COLORS},
                 fg=[95, 225, 240], info=[85, 205, 225], dim=[45, 125, 145]),
}
MAX_LINES, MAX_LINE, MAX_NAME, MAX_CHOICES = 3, 12, 30, 6
MAX_SETS, MAX_SET_NAME = 40, 24      # your own color sets
# The usual layout: the example panel's buttons, as presets, with no keys. The example (example_panel.json) is the panel
# a new setup starts with on switch position 1, keys and all.
STARTER = {
    "1": "weapons_up", "i1": "weapons", "2": "weapons_down", "i2": "thrusters_up", "3": "thrusters", "i3": "thrusters_down",
    "4": "shields_up", "i4": "shields", "5": "shields_down", "6": "flight_ready", "7": "power_all", "9": "accept",
    "10": "atc", "11": "gear", "i9": "vtol", "12": "dock", "13": "headlights", "i11": "light_amp", "i12": "port_lock",
    "15": "doors", "16": "repair", "17": "eject", "19": "transform", "i16": "stagger", "20": "turrets"}
STARTER_WORDS = {"i16": "STG"}       # STAG FIRE's usual words are too wide for a black button between two others
STARTER_GROUPS = [["1", "2"], ["i2", "i3"], ["4", "5"], ["11", "12"], ["13", "i11"]]
EXAMPLE = Path(__file__).with_name("example_panel.json")


class PanelError(ValueError):
    """Something in a panel isn't allowed. where = the part to fix, such as "button 11" or "groups"."""
    def __init__(self, message, where=""):
        super().__init__(message)
        self.where = where


def is_id(pid):
    """Is this a panel's id? It's also its file name, so it can only have these letters."""
    return isinstance(pid, str) and re.fullmatch(r"[a-z0-9-]{1,24}", pid) is not None and pid not in RESERVED


def button_key(b):
    """The app's button -> its name in a panel: 4 -> "4", "i4" -> "i4"."""
    return str(b)


def _text(value, what, where, longest, lines=1):
    if not isinstance(value, str):
        raise PanelError(f"{what} must be text", where)
    parts = [" ".join(part.split()) for part in value.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    # In capitals before it's measured: some letters are longer that way (the German sharp s becomes SS), and what's
    # kept must always be readable again.
    text = "\n".join(parts).strip("\n").upper()
    if text.count("\n") >= lines:
        raise PanelError(f"{what} can have {lines} line{'' if lines == 1 else 's'} at most", where)
    if any(len(part) > longest for part in text.split("\n")):
        raise PanelError(f"{what} can have {longest} letters{' on each line' if lines > 1 else ''} at most", where)
    if not all(c.isprintable() or c == "\n" for c in text):
        raise PanelError(f"{what} has a character that can't be shown", where)
    return text


def _combo(value, where):
    """A key combo, tidied up. "" means there isn't one yet."""
    if not isinstance(value, str) or len(value) > 120:
        raise PanelError("That isn't a key combo", where)
    combo = value.lower().replace(" ", "")
    if not combo:
        return ""
    try:
        parsed = keys.parse(combo)
    except ValueError as e:
        raise PanelError(f"{str(e)[:1].upper()}{str(e)[1:]}", where) from None
    if len(parsed) > 6:
        raise PanelError("Use 6 keys at most", where)
    if len(set(parsed)) != len(parsed):
        raise PanelError("The same key is in there twice", where)
    return combo


def _rgb(value, where):
    if not ShipPage._is_color(value):
        raise PanelError("That isn't a color", where)
    return list(value)


def clean_button(b, where):
    """A button with only known settings, or a PanelError that says what's wrong."""
    if not isinstance(b, dict):
        raise PanelError("That isn't a button", where)
    out = {"label": _text(b.get("label", ""), "The words", where, MAX_LINE, MAX_LINES)}
    name = _text(b.get("name", ""), "The message", where, MAX_NAME)
    in_game, confirm, choices = b.get("in_game", False), b.get("confirm", False), b.get("choices")
    action = b.get("action")       # something the MFD does itself, without sending anything
    if action is not None and action != "stopwatch":
        raise PanelError("That isn't something the MFD can do", where)
    opens = b.get("open")          # the panel it opens ("" = not chosen yet)
    if opens is not None:
        if opens != "" and not is_id(opens):
            raise PanelError("That isn't a panel", where)
        b = {k: v for k, v in b.items() if k not in ("state", "on_foot")}      # it has its own light, and always works
    for what, value in (("in_game", in_game), ("on_foot", b.get("on_foot", False))):
        if not isinstance(value, bool):
            raise PanelError(f"{what} must be on or off", where)
    if not (isinstance(confirm, bool) or confirm == "off"):
        raise PanelError("A second press is needed always, only to turn off, or never", where)
    hold = _text(b.get("hold", ""), "The message for holding", where, MAX_NAME)
    if not isinstance(b.get("hold_alone", False), bool):
        raise PanelError("hold_alone must be on or off", where)
    if sum(map(bool, (in_game, confirm, hold, choices, action, opens is not None))) > 1:
        raise PanelError("A button can only be one type", where)
    if choices is not None:
        if not isinstance(choices, list) or not 2 <= len(choices) <= MAX_CHOICES:
            raise PanelError(f"A menu needs 2 to {MAX_CHOICES} choices", where)
        out["choices"] = [_combo(c, where) for c in choices]
    else:
        out["keys"] = "" if in_game or action or opens is not None else _combo(b.get("keys", ""), where)
    if action:
        out["action"] = action
    if opens is not None:
        out["open"] = opens
    if name:
        out["name"] = name
    if confirm:
        out["confirm"] = confirm
    if hold:
        out["hold"] = hold
        if b.get("hold_alone"):         # holding is a different command in the game, so there's no tap first
            out["hold_alone"] = True
    for what, value in (("in_game", in_game), ("on_foot", b.get("on_foot", False))):
        if value:
            out[what] = True
    if b.get("state") is not None:
        if not isinstance(b["state"], str) or b["state"] not in STATES:
            raise PanelError("That isn't a status light", where)
        out["state"] = b["state"]
    if b.get("color") is not None:
        out["color"] = _rgb(b["color"], where)
    if b.get("symbol") is not None:
        if not isinstance(b["symbol"], str) or b["symbol"] not in styles.CHOICES["plus_minus"]:
            raise PanelError("That isn't a + and - style", where)
        out["symbol"] = b["symbol"]
    if b.get("preset") is not None:
        if not isinstance(b["preset"], str) or b["preset"] not in PRESET:
            raise PanelError("That isn't a preset", where)
        out["preset"] = b["preset"]
        if out["preset"] == "eject" and out.get("confirm") is not True:
            raise PanelError("Eject always needs two presses", where)
    return out


def _side(bid):
    """Side and position of a button: "L", "T", "R" or "B", and how far along it is."""
    if isinstance(bid, str):
        return "LTRB"[(int(bid[1:]) - 1) // 4], (int(bid[1:]) - 1) % 4 + 0.5
    return "LTRB"[(bid - 1) // 5], (bid - 1) % 5


# MENU is always on the bottom row, and is never in a group (during a missile warning, it's MISL CLR)
FIXED_SPOTS = (_side(18),)


def _around(key):
    side, k = _side(ShipPage.button_id(key))
    return "LTRB".index(side), k


def clean(data):
    """A copy of a panel with only known settings, or a PanelError that says what's wrong."""
    if not isinstance(data, dict):
        raise PanelError("That isn't a panel")
    if type(data.get("format")) is not int or data["format"] != FORMAT:
        raise PanelError("This panel was made by a different version of the app")
    out = {"format": FORMAT, "name": _text(data.get("name", ""), "The panel's name", "name", MAX_PANEL_NAME) or "PANEL", "buttons": {}}
    buttons = data.get("buttons", {})
    if not isinstance(buttons, dict) or len(buttons) > 36:
        raise PanelError("The buttons aren't right")
    for key, b in buttons.items():
        bid = ShipPage.button_id(key)
        if bid is None or button_key(bid) != key:
            raise PanelError(f"Button {str(key)[:8]!r} can't be used" if key != "18" else
                             "MENU can't be changed", f"button {str(key)[:8]}")
        out["buttons"][key] = clean_button(b, f"button {key}")
    # always in order around the MFD, because browsers can change it
    out["buttons"] = dict(sorted(out["buttons"].items(), key=lambda item: _around(item[0])))
    out["groups"], taken = [], []
    groups = data.get("groups", [])
    if not isinstance(groups, list) or len(groups) > 10:
        raise PanelError("The groups aren't right", "groups")
    for pair in groups:
        if not isinstance(pair, list) or len(pair) != 2 or not all(isinstance(b, str) for b in pair):
            raise PanelError("A group needs a first and a last button", "groups")
        ids = [ShipPage.button_id(b) for b in pair]
        if None in ids or [button_key(b) for b in ids] != pair:
            raise PanelError("A group uses a button that can't be used", "groups")
        (s0, k0), (s1, k1) = _side(ids[0]), _side(ids[1])
        if s0 != s1:
            raise PanelError("A group's first and last buttons must be on the same side", "groups")
        if k0 == k1:
            raise PanelError("A group needs two different buttons", "groups")
        pair = pair if k0 < k1 else pair[::-1]
        low, high = min(k0, k1), max(k0, k1)
        if any(s == s0 and low <= k <= high for s, k in FIXED_SPOTS):
            raise PanelError("A group can't include MENU", "groups")
        if any(s == s0 and low <= b and a <= high for s, a, b in taken):
            raise PanelError("Two groups can't share a button", "groups")
        taken.append((s0, low, high))
        out["groups"].append(list(pair))
    colors = data.get("colors", {})
    if not isinstance(colors, dict):
        raise PanelError("The colors aren't right", "colors")
    out["colors"] = {k: _rgb(colors[k], f"color {k}") if k in colors else list(DEFAULTS["colors"][k]) for k in COLORS}
    style = data.get("style", {})
    if not isinstance(style, dict):
        raise PanelError("The style isn't right", "style")
    for k, v in style.items():
        if k in styles.CHOICES and (not isinstance(v, str) or v not in styles.CHOICES[k]):
            raise PanelError("That isn't one of the styles", f"style {k}")
    out["style"] = styles.clean(style)
    try:
        out["widgets"] = layout.default() if data.get("widgets") is None else layout.clean(data["widgets"])
    except layout.LayoutError as e:
        raise PanelError(str(e), "widgets") from None
    return out


def clean_sets(data):
    """Your color sets, as [{"name": ..., "colors": {...}}], or a PanelError. A panel has its own copy of its
    colors, so changing or deleting a set never changes a panel."""
    if not isinstance(data, list) or len(data) > MAX_SETS:
        raise PanelError(f"You can have {MAX_SETS} color sets at most", "sets")
    out, taken = [], {name.casefold() for name in THEMES}
    for item in data:
        if not isinstance(item, dict):
            raise PanelError("That isn't a color set", "sets")
        name = clean_set_name(item.get("name"))
        if name.casefold() in taken:
            raise PanelError(f"There's already a color set called {name}", "sets")
        taken.add(name.casefold())
        colors = item.get("colors")
        if not isinstance(colors, dict) or any(k not in colors for k in COLORS):
            raise PanelError("A color set needs every color", "sets")
        out.append({"name": name, "colors": {k: _rgb(colors[k], "sets") for k in COLORS}})
    return out


def clean_set_name(name):
    if not isinstance(name, str):
        raise PanelError("Give the color set a name", "sets")
    name = " ".join(name.split())
    if not name:
        raise PanelError("Give the color set a name", "sets")
    if len(name) > MAX_SET_NAME or not name.isprintable():
        raise PanelError(f"A color set's name can have {MAX_SET_NAME} letters at most", "sets")
    return name


# The MFD's other controls, and what each one usually does. Any of them can be given another job instead (controls.json).
# The knob and the 1/2/3 switch aren't here: they always turn the MFD on and off, and choose the panel.
CONTROLS = {
    "mode_day": ("DAY", "button lights brighter"),
    "mode_ngt": ("NGT", "button lights dimmer"),
    "sym_up": ("SYM up", "the previous panel"),
    "sym_down": ("SYM down", "the next panel"),
    "cont_up": ("CONT up", "more glow"),
    "cont_down": ("CONT down", "less glow"),
    "gain_up": ("GAIN up", "nothing (it's spare)"),
    "gain_down": ("GAIN down", "nothing (it's spare)"),
}
JOBS = {"keys": "Send keys", "panel_next": "Show the next panel", "panel_prev": "Show the previous panel", "open": "Open a panel",
        "stopwatch": "Start and stop the stopwatch", "nothing": "Do nothing"}


def clean_control(job, where="controls"):
    """What a control does instead of its usual job, with only known settings, or a PanelError."""
    if not isinstance(job, dict) or not isinstance(job.get("does"), str) or job["does"] not in JOBS:
        raise PanelError("That isn't something a control can do", where)
    out = {"does": job["does"]}
    if out["does"] == "keys":
        out["keys"] = _combo(job.get("keys", ""), where)
        name = _text(job.get("name", ""), "The message", where, MAX_NAME)
        if name:
            out["name"] = name
    elif out["does"] == "open":
        opens = job.get("panel", "")
        if opens != "" and not is_id(opens):
            raise PanelError("That isn't a panel", where)
        out["panel"] = opens
    return out


def clean_controls(data):
    """{control: what it does instead of its usual job}, or a PanelError. A control that isn't there does its usual job."""
    if not isinstance(data, dict) or not all(isinstance(k, str) and k in CONTROLS for k in data):
        raise PanelError("That isn't one of the MFD's controls", "controls")
    return {k: clean_control(data[k], f"control {k}") for k in CONTROLS if data.get(k) is not None}


def tidy_controls(rules):
    """What the controls do, from a file. Anything that isn't right is left out, so that control does its usual job."""
    out = {}
    for control in CONTROLS:
        try:
            if isinstance(rules, dict) and rules.get(control) is not None:
                out[control] = clean_control(rules[control])
        except PanelError:
            continue
    return out


def starter():
    """A new panel with the usual buttons, but no keys."""
    return clean({"format": FORMAT, "name": "SHIP", "groups": copy.deepcopy(STARTER_GROUPS),
                  "buttons": {k: dict(copy.deepcopy(PRESET[p]["button"]), preset=p, **({"label": STARTER_WORDS[k]} if k in STARTER_WORDS else {}))
                              for k, p in STARTER.items()}})


def example():
    """The panel a new setup starts with on switch position 1: a whole one, keys and all, to change as you like. Its
    keys are one player's binds, so check them against yours."""
    try:
        return clean(json.loads(EXAMPLE.read_text(encoding="utf-8")))
    except (OSError, ValueError, PanelError) as e:
        log.error("the example panel couldn't be read, so a new setup starts with the usual layout: %s", e)
        return starter()


def blank(name, like):
    """An empty panel, in another one's colors and style."""
    return clean({"format": FORMAT, "name": name, "colors": like["colors"], "style": like["style"],
                  "widgets": {area: [] for area in layout.AREAS}})


def is_blank(panel):
    return not panel["buttons"] and not any(panel["widgets"].values())


def which_preset(b):
    """The preset a button from older settings matches, or None. Both its message and its behavior must match."""
    for p in PRESETS:
        ours = p["button"]
        # Holding is something extra on a preset where it's a command of its own (GEAR's auto land), and came later:
        # a button from before then, without it, is still that preset.
        held = (ours.get("hold"), ours.get("hold_alone")) == (b.get("hold"), b.get("hold_alone")) or (
            bool(ours.get("hold_alone")) and not b.get("hold"))
        if held and all(ours.get(k) == b.get(k) for k in ("name", "state", "confirm", "in_game", "action")) and (
                ("choices" in ours) == ("choices" in b)) and ("open" in ours) == ("open" in b):
            return p["id"]
    return None


def from_settings(cfg):
    """A panel from older settings (one config.json for everything). Everything else in them is left alone."""
    buttons = {}
    for key, b in cfg["sc_keys"]["buttons"].items():
        bid = ShipPage.button_id(key)
        if bid is None or not isinstance(b, dict):
            continue
        b = {k: v for k, v in copy.deepcopy(b).items()
             if k not in ("preset", "color", "symbol") and not (k in ("confirm", "in_game", "on_foot") and not v)}
        preset = which_preset(b)
        buttons[button_key(bid)] = dict(b, preset=preset) if preset else b
    page = cfg.get("ship_page", {})
    return clean({"format": FORMAT, "name": "SHIP", "buttons": buttons,
                  "groups": copy.deepcopy(page.get("groups", [])), "widgets": copy.deepcopy(page.get("widgets")),
                  "colors": {k: v for k, v in cfg["colors"].items() if k in COLORS}, "style": cfg.get("style", {})})


def apply(panel, cfg):
    """Put a panel into the app's settings."""
    cfg["sc_keys"]["buttons"] = copy.deepcopy(panel["buttons"])
    cfg.setdefault("ship_page", {})["groups"] = copy.deepcopy(panel["groups"])
    cfg["ship_page"]["widgets"] = copy.deepcopy(panel["widgets"])
    cfg["ship_page"]["name"] = panel["name"]
    cfg["colors"].update(copy.deepcopy(panel["colors"]))
    cfg["style"] = copy.deepcopy(panel["style"])


def load_settings(store, write=True):
    """The app's settings with the saved panel in them. If config.json still has its own buttons (from before
    panels had their own files), they become the panel first, so they're never lost."""
    cfg = load_config(write_back=False)
    if write and cfg["sc_keys"]["buttons"] and not store.original_path.exists() and not store.path.exists():
        try:
            store.start_from(cfg)
        except (PanelError, OSError) as e:
            log.error("config.json's buttons couldn't be made into a panel, so it's been left alone: %s", e)
            return cfg
    if write:
        try:
            store.set_up()
        except (PanelError, OSError) as e:
            log.error("your panels couldn't be set up: %s", e)
    panel, message = store.load()
    if message:
        log.warning("%s", message)
    if write:
        save_config(cfg)
    apply(panel, cfg)
    return cfg


# ---- things to point out ---------------------------------------------------------
RISKY = [({"lalt", "f4"}, "closes the game"), ({"ralt", "f4"}, "closes the game"),
         ({"lalt", "tab"}, "switches to another window"), ({"lalt", "esc"}, "switches to another window"),
         ({"lctrl", "esc"}, "opens the Start menu"), ({"rctrl", "esc"}, "opens the Start menu")]


def combos(b):
    return [] if b.get("in_game") or b.get("action") or "open" in b else b["choices"] if "choices" in b else [b["keys"]]


def place(key):
    """A name for a button: "Button 6", or "Black button 6/7" for the one between 6 and 7."""
    if not key.startswith("i"):
        return f"Button {key}"
    side, k = divmod(int(key[1:]) - 1, 4)
    return f"Black button {side * 5 + k + 1}/{side * 5 + k + 2}"


def title(key, b):
    return " ".join(b["label"].split()) if b["label"] and b["label"] not in ("+", "-") else b.get("name") or place(key)


def _light(c):
    """How bright a color looks: 0 = black, 1 = white."""
    lin = [v / 3294.6 if v <= 10 else ((v / 255 + 0.055) / 1.055) ** 2.4 for v in c]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def _lab(c):
    r, g, b = (v / 3294.6 if v <= 10 else ((v / 255 + 0.055) / 1.055) ** 2.4 for v in c)
    xyz = ((0.4124 * r + 0.3576 * g + 0.1805 * b) / 0.9505, 0.2126 * r + 0.7152 * g + 0.0722 * b,
           (0.0193 * r + 0.1192 * g + 0.9505 * b) / 1.089)
    x, y, z = (v ** (1 / 3) if v > 0.008856 else 7.787 * v + 16 / 116 for v in xyz)
    return 116 * y - 16, 500 * (x - y), 200 * (y - z)


def difference(a, b):
    """How different two colors look. Below about 25, they're easy to mix up at a glance."""
    return sum((p - q) ** 2 for p, q in zip(_lab(a), _lab(b))) ** 0.5


def check(panel, library=None):
    """Things worth pointing out. None of them stop a panel from being saved. library: all your panels, as
    {id: panel}, to check the buttons that open one, and the ones Star Citizen reads itself."""
    notes, seen = [], {}
    in_game = {key: title(key, b) for other in (library or {}).values() for key, b in other["buttons"].items()
               if b.get("in_game")}
    for key, b in panel["buttons"].items():
        where = f"button {key}"
        if not b["label"]:
            notes.append({"where": where, "text": f"{place(key)} has no words, so only its mark shows."})
        if b.get("open") == "":
            notes.append({"where": where, "text": f"{title(key, b)} needs a panel to open."})
        elif "open" in b and library is not None and b["open"] not in library:
            notes.append({"where": where, "text": f"{title(key, b)} opens a panel that's been deleted."})
        if key in in_game and not b.get("in_game"):
            notes.append({"where": where, "text": f"Star Citizen reads {place(key).lower()} itself on every panel, so this "
                                                  f"also does {in_game[key]}. Use a different button."})
        used = [c for c in combos(b) if c]
        if len(used) < len(combos(b)):
            notes.append({"where": where, "text": f"{title(key, b)} still needs {'keys' if 'choices' in b else 'a key'}."})
        for combo in used:
            parts = frozenset(keys.parse(combo))
            for risky, why in RISKY:
                if {keys.SCAN[k] for k in risky} <= parts:
                    notes.append({"where": where, "text": f"{title(key, b)} sends {pretty(combo)}, which {why}."})
            first = seen.setdefault(parts, key)
            if first != key:
                a, z = title(key, b), title(first, panel["buttons"][first])
                if a == z:
                    a, z = f"{a} ({place(key)})", f"{z} ({place(first)})"
                notes.append({"where": where, "text": f"{a} sends the same keys as {z}."})
            elif used.count(combo) > 1 and not any("more than once" in n["text"] and n["where"] == where for n in notes):
                notes.append({"where": where, "text": f"{title(key, b)} uses {pretty(combo)} more than once."})
        if "color" in b and _light(b["color"]) < 0.12:
            notes.append({"where": where, "text": f"{title(key, b)}'s color may be too dark to read."})
        for name in ("warn", "missile", "alert", "prompt"):
            if "color" in b and difference(b["color"], panel["colors"][name]) < 25:
                notes.append({"where": where, "text": f"{title(key, b)}'s color looks like {COLORS[name][0]}, which has its own meaning."})
                break
    if sum(other["name"] == panel["name"] for other in (library or {}).values()) > 1:
        notes.append({"where": "panels", "text": f"Another panel is called {panel['name']} too."})
    shown = [item["type"] for items in panel["widgets"].values() for item in items]
    has_button = any(b.get("action") == "stopwatch" for b in panel["buttons"].values())
    if "warnings" not in shown and not is_blank(panel):
        notes.append({"where": "widgets", "text": "This panel doesn't show warnings. HIT and missile borders still appear."})
    if "stopwatch" in shown and not has_button:
        notes.append({"where": "widgets", "text": "The stopwatch needs a button to start it. Add the Stopwatch preset to one."})
    if any(item["type"] == "note" and not item["text"] for items in panel["widgets"].values() for item in items):
        notes.append({"where": "widgets", "text": "A note is empty, so nothing shows there."})
    c = panel["colors"]
    for name, darkest in (("fg", 0.2), ("info", 0.15), ("dim", 0.04), ("warn", 0.15), ("missile", 0.12), ("alert", 0.1), ("prompt", 0.5)):
        if _light(c[name]) < darkest:
            notes.append({"where": f"color {name}", "text": f"{COLORS[name][0]} may be too dark to read."})
    names = ("fg", "warn", "missile", "alert", "prompt")
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            if difference(c[a], c[b]) < 25:
                notes.append({"where": f"color {b}", "text": f"{COLORS[a][0]} and {COLORS[b][0]} look too alike."})
    if _light(c["dim"]) > 0.75 * _light(c["fg"]):
        notes.append({"where": "color dim", "text": "Dim is nearly as bright as Main, so it's hard to tell what's off."})
    return notes


KEY_NAMES = {"lalt": "Left Alt", "ralt": "Right Alt", "lctrl": "Left Ctrl", "rctrl": "Right Ctrl", "lshift": "Left Shift",
             "rshift": "Right Shift", "lbracket": "[", "rbracket": "]", "semicolon": ";", "apostrophe": "'", "comma": ",",
             "period": ".", "slash": "/", "backslash": "\\", "minus": "-", "equals": "=", "grave": "`", "esc": "Esc",
             "pageup": "Page Up", "pagedown": "Page Down", "capslock": "Caps Lock", "np_plus": "Num +", "np_minus": "Num -",
             "np_multiply": "Num *", "np_divide": "Num /", "np_period": "Num .", "np_enter": "Num Enter"}
KEY_NAMES.update({f"np{n}": f"Num {n}" for n in range(10)})
BY_SCAN = {scan: name for name, scan in keys.SCAN.items()}


def key_name(key):
    key = keys.ALIASES.get(key, key)
    return KEY_NAMES.get(key) or (key.upper() if len(key) <= 3 else key.capitalize())


def pretty(combo):
    """"ralt+l" -> "Right Alt + L"."""
    return " + ".join(key_name(k) for k in combo.split("+")) if combo else ""


def pretty_sent(parsed):
    """The same, from what's actually given to the key sender."""
    return " + ".join(key_name(BY_SCAN[tuple(k)]) for k in parsed)


# ---- files -------------------------------------------------------------------------
def _retry(work):
    """Do something with a file. If another program is using it for a moment, try again."""
    for wait in (0.02, 0.04, 0.08, 0.15, 0.3):
        try:
            return work()
        except PermissionError:
            time.sleep(wait)
    return work()


def _write(path, data):
    """Replace a file all at once, so it's never half written. Each program uses its own temporary file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.stem}.{os.getpid()}.tmp")
    try:
        tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
        _retry(lambda: tmp.replace(path))
    finally:
        tmp.unlink(missing_ok=True)


def _made(name):
    """When a file in older/ was made, from its name: ("2026-12-01 18-00-00", 3) for "ship 2026-12-01 18-00-00 3.json".
    ("", 0) for a name that doesn't say."""
    found = re.search(r" (\d{4}-\d\d-\d\d \d\d-\d\d-\d\d)(?: (\d{1,9}))?\.json$", name)
    return (found.group(1), int(found.group(2) or 1)) if found else ("", 0)


def _write_new(path, data):
    """Write a new file. It's an error if there's already one there."""
    with open(path, "xb") as f:
        f.write(data)


def _order(pid):
    """The order of your library: the first panel, then the rest as they were added."""
    number = re.search(r"-(\d+)$", pid)
    return pid != FIRST, int(number[1]) if number else 0, pid


class Store:
    """Your files, all inside my-setup:
    panels/<id>.json    your library, with one file for each saved panel ("ship" is the first)
    switch.json         the panels on each switch position. Both the editor and the MFD app change this.
    auto.json           for each switch position, the panel it shows by itself in each situation (the editor
                        changes this, and the MFD app only reads it)
    controls.json       what DAY/NGT, SYM, CONT and GAIN do, for any that don't do their usual job (the editor
                        changes this, and the MFD app only reads it)
    drafts/<id>.json    changes you haven't saved yet
    original/ship.json  the panel you started with, which is never changed
    older/              each panel's last 20 saved versions, deleted panels, and any file that couldn't be read
    colors.json         your own color sets, for any panel"""

    def __init__(self, folder=DATA):
        self.folder = Path(folder)
        self.panels, self.drafts, self.older = (self.folder / name for name in ("panels", "drafts", "older"))
        self.original_path = self.folder / "original" / "ship.json"
        self.switch_path = self.folder / "switch.json"
        self.auto_path = self.folder / "auto.json"
        self.controls_path = self.folder / "controls.json"
        self.sets_path = self.folder / "colors.json"
        self.path = self.file(FIRST)

    def file(self, pid):
        if not is_id(pid):
            raise PanelError("That isn't a panel")
        return self.panels / f"{pid}.json"

    def draft_file(self, pid):
        return self.drafts / self.file(pid).name

    @staticmethod
    def read(path):
        return clean(json.loads(_retry(lambda: Path(path).read_text(encoding="utf-8"))))

    def _keep(self, name, put):
        """Put a new file in older/, such as "ship 2026-12-01 18-00-00.json". It never replaces one that's there, even
        if another program is doing the same thing. Returns its name."""
        self.older.mkdir(parents=True, exist_ok=True)
        name, busy = f"{name} {time.strftime('%Y-%m-%d %H-%M-%S')}", 0
        # after any from this same second, even if earlier ones have been cleared away since: the numbers are the
        # order they were made in (see _versions)
        k = max((_made(f.name)[1] for f in self.older.iterdir() if f.name.startswith(name) and _made(f.name)[0] == name[-19:]),
                default=0) + 1
        while True:
            path = self.older / f"{name}{f' {k}' if k > 1 else ''}.json"
            try:
                put(path)
                return path.name
            except FileExistsError:
                k += 1
            except PermissionError:
                # Windows can say this, and not that the file is there, about a name another program is making or
                # removing at this very moment. The next name is free. A folder that really can't be written to
                # still fails, after a few tries.
                busy += 1
                if busy > 20:
                    raise
                time.sleep(0.01 * busy)
                k += 1

    def _keep_unreadable(self, path):
        """Copy a file that can't be read, once. Returns what to say about it."""
        try:
            data = _retry(path.read_bytes)
            same = [kept.name for kept in self.older.glob(f"unreadable {path.stem} *.json") if kept.read_bytes() == data]
            name = same[0] if same else self._keep(f"unreadable {path.stem}", lambda new: _write_new(new, data))
            return f" The file was kept as {name}."
        except OSError as e:
            log.warning("couldn't keep a copy of %s: %s", path.name, e)
            return ""

    def _versions(self, pid):
        """A panel's earlier saved versions, oldest first. The order is in their names (the time, then a number for
        each one made in the same second), not in the times the disk keeps: some disks only keep those to the second
        or two, and then twenty saves in a row would all look as old as each other."""
        return sorted(self.older.glob(f"{pid} [0-9][0-9][0-9][0-9]-*.json"), key=lambda f: (_made(f.name), f.name))

    # ---- your library
    def set_up(self):
        """The first time, put the panel you started with on position 1, and blank ones on 2 and 3. It never changes
        anything that's already there."""
        if self.switch_path.exists():
            return
        first = self.load()[0]
        for pid, panel in ((FIRST, first), ("panel-2", blank("PANEL 2", first)), ("panel-3", blank("PANEL 3", first))):
            if not self.file(pid).exists():
                _write(self.file(pid), panel)
        self.save_switch(self.tidy_switch(None, self.ids()), self.ids())

    def ids(self):
        """The id of every panel in your library, in order."""
        return sorted((f.stem for f in self.panels.glob("*.json") if is_id(f.stem)), key=_order)

    def load(self, pid=FIRST):
        """(a saved panel, a message if something went wrong). If it can't be read, you get the newest version that
        can be, then (for the first panel) the one you started with. Otherwise, you get None."""
        path = self.file(pid)
        if not path.exists():
            return (self.original() if pid == FIRST else None), ""
        try:
            return self.read(path), ""
        except (OSError, ValueError) as e:
            problem = f"{path.name} couldn't be read ({e}).{self._keep_unreadable(path)}"
        for older in reversed(self._versions(pid)):
            try:
                return self.read(older), f"{problem} This is the version saved before it."
            except (OSError, ValueError):
                continue
        if pid == FIRST:
            return self.original(), f"{problem} This is the panel you started with."
        return None, f"{problem} There's no earlier version, so it isn't in your library."

    def library(self):
        """({id: panel}, [messages about any that couldn't be read]). There's always at least one panel."""
        out, problems = {}, []
        for pid in self.ids():
            panel, message = self.load(pid)
            if panel is not None:
                out[pid] = panel
            if message:
                problems.append(message)
        return out or {FIRST: self.original()}, problems

    def save(self, panel, pid=FIRST):
        panel, path = clean(panel), self.file(pid)
        if path.exists():
            before = _retry(path.read_bytes)
            self._keep(pid, lambda new: _write_new(new, before))
        _write(path, panel)
        for old in self._versions(pid)[:-KEEP_OLDER]:
            try:
                old.unlink(missing_ok=True)
            except OSError as e:          # it's saved, so this can wait until next time
                log.info("couldn't remove %s: %s", old.name, e)
        return panel

    def new_id(self):
        """An id that has never been used, so a button can't open the wrong panel after another one is deleted."""
        used = [int(m[1]) for folder in (self.panels, self.drafts, self.older) for f in folder.glob("*.json")
                for m in [re.search(r"(?:^|\s)panel-(\d{1,6})(?:\s|$)", f.stem)] if m]
        return f"panel-{max([1, *used]) + 1}"

    def add(self, panel):
        """Add a new panel to your library. Returns its id."""
        panel = clean(panel)
        if len(self.ids()) >= MAX_PANELS:
            raise PanelError(f"You can have {MAX_PANELS} panels. Delete one first")
        pid = self.new_id()
        _write(self.file(pid), panel)
        return pid

    def delete(self, pid):
        """Take a panel out of your library. It's kept in older/, so it can be put back. Returns its file name there."""
        path = self.file(pid)
        try:         # (on Windows, rename never replaces a file that's already there)
            name = self._keep(f"deleted {pid}", lambda new: _retry(lambda: path.rename(new)))
        except FileNotFoundError:
            raise PanelError("That panel isn't in your library any more") from None
        try:
            (self.older / name).touch()          # so deleted() knows which was deleted last, even in the same second
        except OSError as e:
            log.info("couldn't set the time of %s: %s", name, e)
        return name

    def deleted(self, most=10):
        """The panels deleted most recently, newest first: [{"file", "name", "when"}, ...]."""
        found = []
        for f in self.older.glob("deleted *.json"):
            try:
                if m := KEPT_DELETED.fullmatch(f.name):
                    found.append((f"{m[2]} {m[3]}:{m[4]}:{m[5]}", f.stat().st_mtime_ns, f))
            except OSError:
                continue
        out = []
        for when, _, f in sorted(found, reverse=True):
            if len(out) == most:
                break
            try:
                out.append({"file": f.name, "name": self.read(f)["name"], "when": when})
            except (OSError, ValueError):
                continue
        return out

    def restore(self, name):
        """Put a deleted panel back in your library. Returns its id, which is the same as before if it's still free."""
        found = KEPT_DELETED.fullmatch(name) if isinstance(name, str) else None
        if not found or not (self.older / name).is_file():
            raise PanelError("That panel isn't there any more")
        pid, panel = found[1], self.read(self.older / name)
        if len(self.ids()) >= MAX_PANELS:
            raise PanelError(f"You can have {MAX_PANELS} panels. Delete one first")
        if not is_id(pid) or self.file(pid).exists():
            pid = self.new_id()
        _write(self.file(pid), panel)
        (self.older / name).unlink(missing_ok=True)
        return pid

    # ---- the switch
    @staticmethod
    def tidy_switch(data, ids):
        """The panels on each position: {"1": [id, ...], ...}. Anything that isn't in your library is left out, and
        every position always has at least one."""
        ids = list(ids)
        positions = data.get("positions") if isinstance(data, dict) else None
        positions = positions if isinstance(positions, dict) else {}
        out = {}
        for position in POSITIONS:
            chosen = positions.get(position)
            chosen = [pid for pid in chosen if isinstance(pid, str) and pid in ids] if isinstance(chosen, list) else []
            out[position] = list(dict.fromkeys(chosen))[:MAX_ON_POSITION]
        for position, usual in zip(POSITIONS, (FIRST, "panel-2", "panel-3")):
            if not out[position]:
                taken = {pid for chosen in out.values() for pid in chosen}
                out[position] = [next((pid for pid in (usual, *ids) if pid in ids and pid not in taken), ids[0])]
        return out

    def switch(self, ids):
        """The panels on each position. A missing or unreadable file never stops anything."""
        try:
            data = json.loads(_retry(lambda: self.switch_path.read_text(encoding="utf-8")))
        except FileNotFoundError:
            data = None
        except ValueError as e:
            data = None
            log.warning("switch.json couldn't be read (%s).%s", e, self._keep_unreadable(self.switch_path))
        return self.tidy_switch(data, ids)

    def save_switch(self, positions, ids):
        """Save which panels are on each position. Anything that isn't right is refused."""
        if not isinstance(positions, dict) or set(positions) != set(POSITIONS):
            raise PanelError("The switch has positions 1, 2 and 3", "switch")
        for position, chosen in positions.items():
            if not isinstance(chosen, list) or not all(isinstance(pid, str) for pid in chosen):
                raise PanelError("The switch isn't right", "switch")
            if not chosen:
                raise PanelError(f"Position {position} needs at least one panel", "switch")
            if len(chosen) > MAX_ON_POSITION:
                raise PanelError(f"A position can have {MAX_ON_POSITION} panels at most", "switch")
            if len(set(chosen)) != len(chosen):
                raise PanelError(f"That panel is already on position {position}", "switch")
            if not all(pid in ids for pid in chosen):
                raise PanelError("That panel isn't in your library any more", "switch")
        positions = {position: list(positions[position]) for position in POSITIONS}
        _write(self.switch_path, {"format": FORMAT, "positions": positions})
        return positions

    # ---- the panels that change by themselves
    @staticmethod
    def tidy_auto(data, ids):
        """{"1": {situation key: panel id, ...}, ...}. Anything that isn't right is left out."""
        positions = data.get("positions") if isinstance(data, dict) else None
        positions = positions if isinstance(positions, dict) else {}
        out = {}
        for position in POSITIONS:
            rules = positions.get(position)
            rules = rules if isinstance(rules, dict) else {}
            kept = {}
            for key, pid in rules.items():
                key = situation.clean_key(key)
                if key is not None and key not in kept and isinstance(pid, str) and pid in ids and \
                        (not key.startswith("ship:") or sum(k.startswith("ship:") for k in kept) < MAX_SHIP_RULES):
                    kept[key] = pid
            out[position] = kept
        return out

    def auto(self, ids):
        """Which panel each position shows by itself. A missing or unreadable file means none do."""
        try:
            data = json.loads(_retry(lambda: self.auto_path.read_text(encoding="utf-8")))
        except FileNotFoundError:
            data = None
        except ValueError as e:
            data = None
            log.warning("auto.json couldn't be read (%s).%s", e, self._keep_unreadable(self.auto_path))
        return self.tidy_auto(data, ids)

    def save_auto(self, positions, ids):
        """Save which panel each position shows by itself. Anything that isn't right is refused."""
        if not isinstance(positions, dict) or set(positions) != set(POSITIONS):
            raise PanelError("The switch has positions 1, 2 and 3", "auto")
        for rules in positions.values():
            if not isinstance(rules, dict):
                raise PanelError("That isn't right", "auto")
            for key, pid in rules.items():
                if situation.clean_key(key) != key:
                    raise PanelError("That isn't a situation", "auto")
                if pid not in ids:
                    raise PanelError("That panel isn't in your library any more", "auto")
            if sum(key.startswith("ship:") for key in rules) > MAX_SHIP_RULES:
                raise PanelError(f"A position can have {MAX_SHIP_RULES} ships at most", "auto")
        positions = {position: dict(positions[position]) for position in POSITIONS}
        _write(self.auto_path, {"format": FORMAT, "positions": positions})
        return positions

    # ---- the MFD's other controls
    def controls(self):
        """What each of the MFD's other controls does instead of its usual job. A missing or unreadable file means
        they all do their usual jobs, and anything in it that isn't right is left out."""
        try:
            data = json.loads(_retry(lambda: self.controls_path.read_text(encoding="utf-8")))
        except FileNotFoundError:
            return {}
        except ValueError as e:
            log.warning("controls.json couldn't be read (%s).%s", e, self._keep_unreadable(self.controls_path))
            return {}
        return tidy_controls(data.get("controls") if isinstance(data, dict) else None)

    def save_controls(self, rules):
        """Save what the controls do. Anything that isn't right is refused."""
        rules = clean_controls(rules)
        _write(self.controls_path, {"format": FORMAT, "controls": rules})
        return rules

    # ---- color sets and the original
    def load_sets(self):
        """(your color sets, a message if something went wrong)"""
        if not self.sets_path.exists():
            return [], ""
        try:
            return clean_sets(json.loads(_retry(lambda: self.sets_path.read_text(encoding="utf-8")))), ""
        except (OSError, ValueError) as e:
            return [], f"Your color sets couldn't be read ({e}).{self._keep_unreadable(self.sets_path)}"

    def save_sets(self, sets):
        sets = clean_sets(sets)
        _write(self.sets_path, sets)
        return sets

    def original(self):
        """The panel you started with: the one from older settings, or for a new setup, the example."""
        return self.read(self.original_path) if self.original_path.exists() else example()

    def start_from(self, cfg):
        """Use the panel in older settings as the one to start with. Never replaces one that's already there."""
        if self.original_path.exists():
            raise FileExistsError(f"{self.original_path} already exists")
        panel = from_settings(cfg)
        _write(self.original_path, panel)
        return panel


# ---- a backup: your whole setup in one file, to keep somewhere safe or take to another PC ---------------
BACKUP = 1
# The Settings tab's settings that go in a backup, as the MFD app names them (see App.settings_state). Nothing about
# this PC is in one: not where Game.log is, the screen's backlight, or whether the app starts with Windows.
BACKUP_SETTINGS = ("auto", "power_down", "off_after", "wake", "lights", "flash", "animation", "signal_lost", "effects", "auto_panels",
                   "sound", "volume", "alert_hit", "alert_missile", "link_style", "clock")


def backup_commands(settings):
    """A backup's settings, as what the Settings tab would ask the MFD app for. Anything that isn't right is left
    out, and the MFD app checks each one again, as it always does."""
    if not isinstance(settings, dict):
        return []
    out = []
    for key, command in (("auto", "auto"), ("power_down", "power-down"), ("animation", "animation"), ("signal_lost", "signal-lost"),
                         ("auto_panels", "auto-panels")):
        if isinstance(settings.get(key), bool):
            out.append(f"{command}:{'on' if settings[key] else 'off'}")
    for key, command in (("off_after", "off_after"), ("wake", "wake"), ("lights", "lights"), ("flash", "flash"), ("volume", "sound-volume")):
        if type(settings.get(key)) is int and 0 <= settings[key] <= 100000:
            out.append(f"{command}:{settings[key]}")
    effects = settings.get("effects")
    for name in EFFECTS:
        if isinstance(effects, dict) and isinstance(effects.get(name), bool):
            out.append(f"effect:{name}:{'on' if effects[name] else 'off'}")
    for key, command in (("sound", "sound"), ("alert_hit", "alert-hit"), ("alert_missile", "alert-missile"), ("link_style", "link-style"),
                         ("clock", "clock")):
        if isinstance(settings.get(key), str) and re.fullmatch(r"[a-z0-9]{1,12}", settings[key]):
            out.append(f"{command}:{settings[key]}")
    return out


def clean_backup(data):
    """Everything in a backup file, checked, or a PanelError. Its panels and color sets must all be right. The switch,
    the rules and the controls are tidied as they are when their own files are read: what isn't right is left out."""
    if not isinstance(data, dict) or "sc_mfd_backup" not in data:
        raise PanelError("That isn't an SC MFD backup file", "backup")
    if type(data["sc_mfd_backup"]) is not int or data["sc_mfd_backup"] != BACKUP:
        raise PanelError("This backup was made by a different version of the app", "backup")
    raw = data.get("panels")
    if not isinstance(raw, dict) or not raw:
        raise PanelError("This backup has no panels in it", "backup")
    if len(raw) > MAX_PANELS:
        raise PanelError(f"This backup has more than {MAX_PANELS} panels", "backup")
    found = {}
    try:
        for pid, panel in raw.items():
            if not is_id(pid):
                raise PanelError("its name in the file isn't one a panel can have")
            found[pid] = clean(panel)
        original = clean(data["original"]) if data.get("original") is not None else None
    except PanelError as e:
        raise PanelError(f"A panel in this backup can't be used ({e})", "backup") from None
    ids = sorted(found, key=_order)

    def words(value):
        return "".join(c for c in str(value if isinstance(value, str) else "")[:40] if c.isprintable())

    return {"panels": {pid: found[pid] for pid in ids}, "original": original,
            "switch": Store.tidy_switch({"positions": data.get("switch")}, ids),
            "auto": Store.tidy_auto({"positions": data.get("auto")}, ids),
            "controls": tidy_controls(data.get("controls")), "colors": clean_sets(data.get("colors", [])),
            "editor": data["editor"] if isinstance(data.get("editor"), dict) else {},
            "commands": backup_commands(data.get("settings")), "made": words(data.get("made")), "app": words(data.get("app"))}
