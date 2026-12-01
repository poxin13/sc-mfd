"""Panels: their buttons, widgets, groups, colors and style, as plain data that can be saved in a file.

A panel never contains code, and only known settings are kept. What a button *does* (GEAR blinking while it moves,
EJECT needing two presses) is part of the app, so editing a panel can't remove it."""
import copy
import json
import logging
import time
from pathlib import Path

from . import keys, layout, styles
from .config import DATA, DEFAULTS, load_config, save_config
from .pages import ShipPage

log = logging.getLogger("scmfd.panel")
FORMAT = 1
KEEP_OLDER = 20        # saved versions to keep of each panel
PRESETS = json.loads((Path(__file__).parent / "presets.json").read_text(encoding="utf-8"))
PRESET = {p["id"]: p for p in PRESETS}

# Status lights: what the app can tell from telemetry, and how the button behaves.
STATES = {
    "gear": ("Landing gear", ["Lit when the gear is down", "Blinks amber while it moves, but never in quantum travel"]),
    "vtol": ("VTOL", ["Lit when VTOL is on", "Blinks amber while it moves, but never in quantum travel"]),
    "weapons": ("Weapons", ["Lit when the weapons have power"]),
    "engines": ("Thrusters", ["Lit when the thrusters have power"]),
    "shields": ("Shields", ["Lit when the shield generators and emitters both have power"]),
    "flight_ready": ("Flight ready", ["Lit when the ship and its thrusters have power"]),
    "power_all": ("All power", ["Lit when every system has power"]),
    "lights": ("Headlights", ["Lit when the headlights are on"]),
    "light_amp": ("Light amplification", ["Lit when light amplification is on"]),
    "doors_locked": ("Doors locked", ["Lit when the doors are locked"]),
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
# A new panel: the usual places for things, but with no keys, because everyone's are different.
STARTER = {
    "1": "weapons_up", "i1": "weapons", "2": "weapons_down", "i2": "thrusters_up", "3": "thrusters", "i3": "thrusters_down",
    "4": "shields_up", "i4": "shields", "5": "shields_down", "6": "flight_ready", "7": "power_all", "9": "accept",
    "10": "atc", "11": "gear", "i9": "vtol", "12": "dock", "i10": "light_amp", "13": "headlights", "14": "doors",
    "15": "port_lock", "16": "repair", "17": "eject", "19": "stagger", "20": "turrets"}
STARTER_GROUPS = [["1", "2"], ["i2", "i3"], ["4", "5"], ["11", "12"], ["i10", "13"]]


class PanelError(ValueError):
    """Something in a panel isn't allowed. where = the part to fix, such as "button 11" or "groups"."""
    def __init__(self, message, where=""):
        super().__init__(message)
        self.where = where


def button_key(b):
    """The app's button -> its name in a panel: 4 -> "4", "i4" -> "i4"."""
    return str(b)


def _text(value, what, where, longest, lines=1):
    if not isinstance(value, str):
        raise PanelError(f"{what} must be text", where)
    parts = [" ".join(part.split()) for part in value.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    text = "\n".join(parts).strip("\n")
    if text.count("\n") >= lines:
        raise PanelError(f"{what} can have {lines} line{'' if lines == 1 else 's'} at most", where)
    if any(len(part) > longest for part in text.split("\n")):
        raise PanelError(f"{what} can have {longest} letters{' on each line' if lines > 1 else ''} at most", where)
    if not all(c.isprintable() or c == "\n" for c in text):
        raise PanelError(f"{what} has a character that can't be shown", where)
    return text.upper()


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
    for what, value in (("in_game", in_game), ("on_foot", b.get("on_foot", False))):
        if not isinstance(value, bool):
            raise PanelError(f"{what} must be on or off", where)
    if not (isinstance(confirm, bool) or confirm == "off"):
        raise PanelError("A second press is needed always, only to turn off, or never", where)
    hold = _text(b.get("hold", ""), "The message for holding", where, MAX_NAME)
    if sum(map(bool, (in_game, confirm, hold, choices, action))) > 1:
        raise PanelError("A button can only be one type", where)
    if choices is not None:
        if not isinstance(choices, list) or not 2 <= len(choices) <= MAX_CHOICES:
            raise PanelError(f"A menu needs 2 to {MAX_CHOICES} choices", where)
        out["choices"] = [_combo(c, where) for c in choices]
    else:
        out["keys"] = "" if in_game or action else _combo(b.get("keys", ""), where)
    if action:
        out["action"] = action
    if name:
        out["name"] = name
    if confirm:
        out["confirm"] = confirm
    if hold:
        out["hold"] = hold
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


def _around(key):
    side, k = _side(ShipPage.button_id(key))
    return "LTRB".index(side), k


def clean(data):
    """A copy of a panel with only known settings, or a PanelError that says what's wrong."""
    if not isinstance(data, dict):
        raise PanelError("That isn't a panel")
    if type(data.get("format")) is not int or data["format"] != FORMAT:
        raise PanelError("This panel was made by a different version of the app")
    out = {"format": FORMAT, "name": _text(data.get("name", ""), "The panel's name", "name", 20) or "PANEL", "buttons": {}}
    buttons = data.get("buttons", {})
    if not isinstance(buttons, dict) or len(buttons) > 36:
        raise PanelError("The buttons aren't right")
    for key, b in buttons.items():
        bid = ShipPage.button_id(key)
        if bid is None or button_key(bid) != key:
            raise PanelError(f"Button {str(key)[:8]!r} can't be used" if key not in ("18", "i16") else
                             "MENU and MISL CLR can't be changed", f"button {str(key)[:8]}")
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
        if s0 != s1 or s0 not in "LR":
            raise PanelError("A group must be on the left side or the right side", "groups")
        if k0 == k1:
            raise PanelError("A group needs two different buttons", "groups")
        pair = pair if k0 < k1 else pair[::-1]
        low, high = min(k0, k1), max(k0, k1)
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


def starter():
    """A new panel with the usual buttons, but no keys."""
    return clean({"format": FORMAT, "name": "SHIP", "groups": copy.deepcopy(STARTER_GROUPS),
                  "buttons": {k: dict(copy.deepcopy(PRESET[p]["button"]), preset=p) for k, p in STARTER.items()}})


def which_preset(b):
    """The preset a button from older settings matches, or None. Both its message and its behavior must match."""
    for p in PRESETS:
        if all(p["button"].get(k) == b.get(k) for k in ("name", "state", "confirm", "hold", "in_game", "action")) and (
                ("choices" in p["button"]) == ("choices" in b)):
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
    return [] if b.get("in_game") or b.get("action") else b["choices"] if "choices" in b else [b["keys"]]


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


def check(panel):
    """Things worth pointing out. None of them stop a panel from being saved."""
    notes, seen = [], {}
    for key, b in panel["buttons"].items():
        where = f"button {key}"
        if not b["label"]:
            notes.append({"where": where, "text": f"{place(key)} has no words, so only its mark shows."})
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
    shown = [item["type"] for items in panel["widgets"].values() for item in items]
    has_button = any(b.get("action") == "stopwatch" for b in panel["buttons"].values())
    if "warnings" not in shown:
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
def _write(path, panel):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(panel, indent=2), encoding="utf-8")
    tmp.replace(path)


class Store:
    """Your panel's files, all inside my-setup:
    panels/ship.json    the saved panel
    original/ship.json  the panel you started with, which is never changed
    older/              earlier saved versions (the last 20)
    colors.json         your own color sets, for any panel"""

    def __init__(self, folder=DATA):
        self.folder = Path(folder)
        self.path = self.folder / "panels" / "ship.json"
        self.original_path = self.folder / "original" / "ship.json"
        self.older = self.folder / "older"
        self.sets_path = self.folder / "colors.json"

    @staticmethod
    def read(path):
        return clean(json.loads(Path(path).read_text(encoding="utf-8")))

    def load(self):
        """(saved panel, a message if something went wrong)"""
        if not self.path.exists():
            return self.original(), ""
        try:
            return self.read(self.path), ""
        except (OSError, ValueError) as e:
            kept = self._keep_unreadable(self.path)
            return self.original(), f"Your saved panel couldn't be read ({e}), so this is the one you started with. " \
                                    f"The unreadable file was kept as {kept}."

    def _keep_unreadable(self, path):
        bad = self.older / f"unreadable {path.stem} {time.strftime('%Y-%m-%d %H-%M-%S')}.json"
        bad.parent.mkdir(parents=True, exist_ok=True)
        bad.write_bytes(path.read_bytes())
        return bad.name

    def load_sets(self):
        """(your color sets, a message if something went wrong)"""
        if not self.sets_path.exists():
            return [], ""
        try:
            return clean_sets(json.loads(self.sets_path.read_text(encoding="utf-8"))), ""
        except (OSError, ValueError) as e:
            kept = self._keep_unreadable(self.sets_path)
            return [], f"Your color sets couldn't be read ({e}). The file was kept as {kept}."

    def save_sets(self, sets):
        sets = clean_sets(sets)
        _write(self.sets_path, sets)
        return sets

    def original(self):
        return self.read(self.original_path) if self.original_path.exists() else starter()

    def save(self, panel):
        panel = clean(panel)
        if self.path.exists():
            before = self.path.read_bytes()
            stamp, k = time.strftime("%Y-%m-%d %H-%M-%S"), 1
            self.older.mkdir(parents=True, exist_ok=True)
            while (copy_to := self.older / f"ship {stamp}{f' {k}' if k > 1 else ''}.json").exists():
                k += 1
            copy_to.write_bytes(before)
            kept = sorted(self.older.glob("ship *.json"), key=lambda f: (f.stat().st_mtime_ns, f.name))
            for old in kept[:-KEEP_OLDER]:
                old.unlink()
        _write(self.path, panel)
        return panel

    def start_from(self, cfg):
        """Use the panel in older settings as the one to start with. Never replaces one that's already there."""
        if self.original_path.exists():
            raise FileExistsError(f"{self.original_path} already exists")
        panel = from_settings(cfg)
        _write(self.original_path, panel)
        return panel
