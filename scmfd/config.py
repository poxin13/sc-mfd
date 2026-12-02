"""Configuration (config.json, user-editable) and runtime state (state.json)."""
import copy
import json
import logging
import os
import sys
from pathlib import Path

log = logging.getLogger("scmfd.config")

FROZEN = bool(getattr(sys, "frozen", False))      # the built program, SC-MFD.exe, rather than Python
# The app's folder: the project's, or the one SC-MFD.exe is in
ROOT = Path(sys.executable).resolve().parent if FROZEN else Path(__file__).resolve().parent.parent


def _data_folder():
    """Everything that's yours (settings and panels) is in one folder, and it's never part of the app: my-setup, next to
    the app. If SC-MFD.exe is somewhere it can't write, such as Program Files, it's in your own app data instead."""
    here = ROOT / "my-setup"
    if not FROZEN or here.is_dir():
        return here
    try:
        here.mkdir(parents=True, exist_ok=True)
        probe = here / ".can-write"
        probe.write_bytes(b"")
        probe.unlink()
        return here
    except OSError:
        return Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "SC MFD" / "my-setup"


DATA = _data_folder()


def program(part="scmfd", *args):
    """The command that starts a part of this app: the MFD app ("scmfd") or the editor ("scmfd.editor")."""
    if FROZEN:
        return [sys.executable, *{"scmfd": [], "scmfd.editor": ["--editor"]}[part], *args]
    return [sys.executable, "-m", part, *args]
CONFIG_PATH = DATA / "config.json"
STATE_PATH = DATA / "state.json"

# Dict keys whose value from config.json replaces the default wholesale instead of
# being merged into it (otherwise default button mappings would linger).
REPLACE_KEYS = {"buttons", "axes"}

DEFAULTS = {
    "display": {
        # "auto" picks the 768x1024 WINWING USB display. Or e.g. "\\\\.\\DISPLAY5".
        "monitor": "auto",
        # Visible square [x, y, size] in panel pixels (the CAL page sets it). null = bottom square of the panel.
        "viewport": [6, 264, 756],
        "fps": 30,
        # Phosphor glow strength, 0 = off.
        "glow": 1.0,
        "topmost": True,
        # Never take keyboard focus away from the game.
        "no_activate": True,
        "font": "consolas,lucidaconsole,couriernew",
        # Corner clock: "12h" or "24h".
        "clock": "12h",
    },
    "osb": {
        # Where the end buttons are, as fractions of the visible square (set them on the
        # CAL page). row = x of the leftmost and rightmost button of the top/bottom rows,
        # col = y of the top and bottom button of the left/right columns.
        "row": [0.1752, 0.83],
        "col": [0.196, 0.856],
        # Gap between the screen edge and the label, in pixels (at 768 px).
        "inset": 34,
        "font_size": 24,
    },
    "brightness": {
        "steps": 20,
        # Output intensity range; BRT moves within it.
        "day": [0.35, 1.0],
        # When BRT is an analog axis: below this (0-1) the display is OFF.
        "axis_off_threshold": 0.03,
        # Turning the knob all the way down switches the display off. false = it stops
        # at the lowest step and the knob push switches off (this MFD's knob spins freely).
        "knob_turns_off": False,
        # Steps per click when the knob is spun fast (1 = no acceleration).
        "knob_accel": 3,
        "popup": True,
    },
    # The MFD's screen and button lights are on from Star Citizen's menu until it closes. The tray icon's menu
    # changes these too.
    "power": {
        # false = only the knob push and the tray menu turn them on and off.
        "auto": True,
        # Turn off this many minutes after Star Citizen closes.
        "off_after_min": 1,
        # While it isn't running, pressing any MFD button turns them on for this many minutes.
        "wake_min": 1,
    },
    "alert_lights": {
        # flash the button lights during a HIT or missile alert, at this brightness (percent): 0 = off,
        # or 25, 50, 75 or 100. HIT blinks with the screen's border, and a missile fades with it.
        "flash": 50,
    },
    "eject": {
        # after EJECT is sent, the screen shows SIGNAL LOST for a moment, as if the ship's feed had cut out
        "signal_lost": True,
    },
    "auto_panels": {
        # each switch position can show a panel by itself for what you're doing in the game (set in the editor's
        # Panels tab, saved in auto.json): this switches all of that on or off
        "enabled": True,
    },
    "effects": {
        # Short effects, each one on or off. dim: the button labels and lights dim while the game isn't the window in
        # front. link: DATA LINK and the ship's name when you sit down, and a flicker when you get up. ship_power:
        # the picture collapses like an old CRT when the ship's power goes off, and warms up when it comes on.
        # death: static when you die, then dim until you respawn.
        "dim": True, "link": True, "ship_power": True, "death": True,
    },
    "sounds": {
        # a short sound when you press a button around the screen: "off", or one of the styles in sounds.py
        "style": "tick",
        "volume": 50,
    },
    # The picture comes on like an old CRT whenever the MFD turns on, and at Star Citizen's menu. The tray
    # icon's menu switches this too.
    "startup_animation": {
        "enabled": True,
        # Seconds to wait for the MFD screen to light up after it turns on. If you miss the start of the
        # animation, make this longer.
        "wake_delay_s": 1.5,
    },
    "device": {
        # WINCTRL CarrierAce MFD 1.0 (USB HID game controller).
        "vid": "4098",
        "pid": "BEE0",
        "name_contains": ["MFD"],
    },
    "controls": {
        # Every CarrierAce MFD numbers its buttons the same way, so these are already right. If a button does the wrong
        # thing, map them again on the MFD: MENU, then MAP.
        "mapped": True,
        # Windows button number (1-based, as in joy.cpl / SimAppPro) -> action.
        "buttons": {
            "1": "osb1", "2": "inner1", "3": "osb2", "4": "inner2", "5": "osb3", "6": "inner3",
            "7": "osb4", "8": "inner4", "9": "osb5", "10": "gain_up", "11": "gain_down", "12": "osb20",
            "13": "inner16", "14": "osb19", "15": "inner15", "16": "osb18", "17": "inner14", "18": "osb17",
            "19": "inner13", "20": "osb16", "21": "cont_down", "22": "cont_up", "23": "osb15", "24": "inner12",
            "25": "osb14", "26": "inner11", "27": "osb13", "28": "inner10", "29": "osb12", "30": "inner9",
            "31": "osb11", "32": "sym_down", "33": "sym_up", "34": "osb10", "35": "inner8", "36": "osb9",
            "37": "inner7", "38": "osb8", "39": "inner6", "40": "osb7", "41": "inner5", "42": "osb6",
            "43": "mode_day", "44": "mode_ngt", "45": "profile_3", "46": "profile_2", "47": "profile_1", "48": "brt_push",
            "49": "brt_down", "50": "brt_up",
        },
        # Axis number (1-based) -> {"action": "brightness", "invert": bool}.
        "axes": {},
    },
    # SHIP page: buttons that send key presses to Star Citizen. "4" is a green button, "i4" a black one
    # in a gap. 18 is always MENU, and i16 is kept for MISL CLR. Buttons are dimmed (but still
    # work) on foot and in EVA, unless they have "on_foot": true.
    # keys: "ralt+l", "period", "k", "f1", "lshift+np5" ... (see scmfd/keys.py for names)
    "sc_keys": {
        # Only send while this program is the active window ("" = whatever is active).
        "send_to": "StarCitizen.exe",
        "hold_ms": 60,
        # + and - buttons kept down hold their keys (max/min pips), but never longer than this (seconds)
        "max_hold_s": 2.0,
        # "choices" buttons (turrets): the selected choice is sent this long after your last press (seconds)
        "choose_s": 1.0,
        "buttons": {},
    },
    # Executive hangar (PYAM) status at the top of the SHIP page. The schedule is read
    # from exec.xyxyll.com's app.js and checked again every refresh_hours.
    # While the hangars are open, the countdown turns amber for the last closing_soon_min minutes (0 = never).
    "hangar": {"enabled": True, "refresh_hours": 6, "closing_soon_min": 30},
    # Status from Star Citizen's Game.log on the SHIP page. path "" = find it automatically.
    "gamelog": {"enabled": True, "path": ""},
    # The game's local telemetry stream (needs GRPC_CLIENT_SERVER_ENABLED=true for 4.10 LIVE).
    "telemetry": {"enabled": True, "address": "127.0.0.1:2942"},
    # SHIP page: flight assists are only shown when they differ from these (DECOUPLED always warns)
    # groups: [first, last] side buttons whose marks are joined by a line at the screen edge
    "ship_page": {
        "assist_defaults": {"ESP": True, "GSAFE": False, "LIMIT": False},
        "groups": [],
        # The widgets in the middle of the page, see layout.py. null = the usual ones
        "widgets": None,
        "name": "",
    },
    # How + and -, button marks and groups are drawn. See styles.py for the choices.
    "style": {},
    "profiles": {
        "1": {"name": "FLT", "home": "SHIP"},
        "2": {"name": "SYS", "home": "SYS"},
        "3": {"name": "SUPT", "home": "MENU"},
    },
    "colors": {
        "fg": [80, 255, 100],
        "info": [70, 205, 95],
        "dim": [40, 150, 60],
        "warn": [255, 200, 40],
        "missile": [255, 130, 20],
        "alert": [255, 70, 50],
        "prompt": [226, 237, 226],      # soft white, as it looks with the glow: waiting for your next press
    },
}


def _merge(base, over):
    out = copy.deepcopy(base)
    for k, v in over.items():
        if k in REPLACE_KEYS or not (isinstance(v, dict) and isinstance(out.get(k), dict)):
            out[k] = copy.deepcopy(v)
        else:
            out[k] = _merge(out[k], v)
    return out


def load_config(write_back=True):
    user = {}
    if CONFIG_PATH.exists():
        try:
            user = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            bad = CONFIG_PATH.with_name("config.broken.json")
            CONFIG_PATH.replace(bad)
            log.error("config.json unreadable (%s); moved to %s and using defaults", e, bad.name)
    cfg = _merge(DEFAULTS, user)
    # v0.1 had a single "spread" (pitch between buttons); turn it into end positions
    spread = cfg["osb"].pop("spread", None)
    if spread is not None and "row" not in user.get("osb", {}):
        ends = [round(0.5 - 2 * float(spread), 4), round(0.5 + 2 * float(spread), 4)]
        cfg["osb"]["row"], cfg["osb"]["col"] = list(ends), list(ends)
    if write_back:
        save_config(cfg)  # adds any new keys so they are visible for editing
    return cfg


# These belong to the panel, which has its own file (see panel.py), so they aren't saved here as well.
PANEL_PARTS = (("sc_keys", "buttons"), ("ship_page", "groups"), ("ship_page", "widgets"), ("ship_page", "name"), ("colors",), ("style",))


def save_config(cfg):
    out = copy.deepcopy(cfg)
    for *parents, last in PANEL_PARTS:
        part = out
        for name in parents:
            part = part.get(name, {})
        part.pop(last, None)
    _write_json(CONFIG_PATH, out)


def load_state():
    try:
        return json.loads(STATE_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_state(state):
    try:
        _write_json(STATE_PATH, state)
    except OSError as e:
        log.warning("could not save state: %s", e)


def _write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    tmp.replace(path)
