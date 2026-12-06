"""Configuration (config.json, user-editable) and runtime state (state.json)."""
import copy
import json
import logging
import math
import os
import sys
import time
from pathlib import Path

log = logging.getLogger("scmfd.config")
RETRY_S = (0.02, 0.04, 0.08, 0.15, 0.3, 0.6, 1.2)      # waits between tries when another program has a file open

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
        # true = power down the moment Star Citizen closes: the picture collapses like an old CRT, then they turn
        # off. false = they stay on for off_after_min first, and turn off without the animation.
        "down_on_close": True,
        # Turn off this many minutes after Star Citizen closes (when down_on_close is false).
        "off_after_min": 1,
        # While it isn't running, pressing any MFD button turns them on for this many minutes.
        "wake_min": 1,
    },
    "alert_lights": {
        # flash the button lights during a HIT or missile alert, at this brightness (percent): 0 = off,
        # or 25, 50, 75 or 100. HIT flashes as the screen's border does, and a missile fades in and out.
        "flash": 50,
    },
    "alerts": {
        # how the HIT and missile alerts look around the edge of the screen: one of the styles in alerts.py.
        # hit: strike, blink, double or corners. missile: spin, fade, crawl or closing. A missile warning always wins.
        "hit": "strike", "missile": "spin",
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
        # death: static when you die, then dim until you respawn. link_style: how sitting down looks, one of the
        # styles in effects.py: plate, scan, handshake, tune or decode.
        "dim": True, "link": True, "ship_power": True, "death": True, "link_style": "plate",
    },
    "ships": {
        # Each ship's usual name and ejection seats, from the Star Citizen Wiki (see ships.py). They're hints, and
        # everything works without them. enabled: use the list. update: look for a newer list when the app starts, and
        # once a day (one small file, from this project's own files on GitHub).
        "enabled": True, "update": True,
    },
    "updates": {
        # check: look for a newer version of the app when it starts, and once a day (see release.py). It only says
        # that there is one, in MENU, the tray menu and the Settings tab. Nothing is downloaded or installed.
        "check": True,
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
    # in a gap. 18 is always MENU (and MISL CLR during a missile warning). Buttons are dimmed (but still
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
    # update: download the exec hangar's timings from exec.xyxyll.com every refresh_hours. Switched off (in Settings
    # too), nothing is downloaded and the widget keeps using the last timings it has.
    "hangar": {"enabled": True, "update": True, "refresh_hours": 6, "closing_soon_min": 30},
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


def _number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _fits(default, value):
    """Is this the kind of thing this setting holds? Only the kind is checked: the app keeps each value within its own
    limits where it's used."""
    if default is None:
        return True
    if isinstance(default, dict):
        return isinstance(value, dict)
    if isinstance(default, bool):
        return isinstance(value, bool)
    if _number(default):
        return _number(value)
    if isinstance(default, str):
        return isinstance(value, (str, int)) and not isinstance(value, bool)       # (a monitor can be a number)
    if isinstance(default, list):
        if value is None:
            return True                  # such as "viewport": null
        if not isinstance(value, list):
            return False
        if default and all(_number(d) for d in default):       # a position, a range or a color
            return len(value) == len(default) and all(_number(v) for v in value)
    return True


def _merge(base, over):
    out = copy.deepcopy(base)
    for k, v in over.items():
        if k in REPLACE_KEYS or not (isinstance(v, dict) and isinstance(out.get(k), dict)):
            out[k] = copy.deepcopy(v)
        else:
            out[k] = _merge(out[k], v)
    return out


def _usable(user, base, where=""):
    """What's in a settings file, without anything that holds the wrong kind of thing (text where a number goes, say):
    the default is used for that, and the log says which. Settings the app doesn't know are kept."""
    out = {}
    for k, v in user.items():
        name = f"{where}{k}"
        if (k in base and not _fits(base[k], v)) or (k in REPLACE_KEYS and not isinstance(v, dict)):
            log.warning("config.json: %s isn't the kind of setting it should be, so its default is used", name)
        elif isinstance(v, dict) and isinstance(base.get(k), dict) and k not in REPLACE_KEYS:
            out[k] = _usable(v, base[k], f"{name}.")
        else:
            out[k] = v
    return out


def with_defaults(user):
    """Every setting: what a settings file has, and the default for anything it doesn't have or that can't be used."""
    cfg = _merge(DEFAULTS, _usable(user, DEFAULTS) if isinstance(user, dict) else {})
    controls = cfg["controls"]         # each button has an action's name, and each axis has its own settings
    controls["buttons"] = {k: v for k, v in controls["buttons"].items() if isinstance(v, str)}
    controls["axes"] = {k: v for k, v in controls["axes"].items() if isinstance(v, dict)}
    return cfg


def _retry(work):
    """Do something with a file. If another program is using it for a moment, try again."""
    for wait in RETRY_S:
        try:
            return work()
        except PermissionError:
            time.sleep(wait)
    return work()


def _read_user():
    """What's in config.json, or {} if there isn't one. A damaged file is kept as config.broken.json and the defaults
    are used. A file that can't even be opened is an error: carrying on would replace your settings with the defaults."""
    try:
        raw = _retry(CONFIG_PATH.read_bytes)
    except FileNotFoundError:
        return {}
    except OSError as e:
        log.error("config.json couldn't be opened (%s), so nothing was changed. Close whatever is using it, then start again", e)
        raise
    try:
        user = json.loads(raw.decode("utf-8"))
        if not isinstance(user, dict):
            raise ValueError("it isn't a set of settings")
        return user
    except (ValueError, RecursionError) as e:
        bad, n = CONFIG_PATH.with_name("config.broken.json"), 1
        while bad.exists():
            n += 1
            bad = CONFIG_PATH.with_name(f"config.broken {n}.json")
        _retry(lambda: CONFIG_PATH.replace(bad))
        log.error("config.json unreadable (%s); moved to %s and using defaults", e, bad.name)
        return {}


def load_config(write_back=True):
    user = _read_user()
    cfg = with_defaults(user)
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
    """Save the settings. False if Windows wouldn't allow it: the app carries on with them as they are, and the log
    says why they weren't kept."""
    out = copy.deepcopy(cfg)
    for *parents, last in PANEL_PARTS:
        part = out
        for name in parents:
            part = part.get(name, {})
        part.pop(last, None)
    try:
        _write_json(CONFIG_PATH, out)
        return True
    except OSError as e:
        log.error("config.json couldn't be saved: %s", e)
        return False


def load_state():
    """What the app remembered last time, or {} if there's nothing usable."""
    try:
        state = json.loads(STATE_PATH.read_text(encoding="utf-8"))
        return state if isinstance(state, dict) else {}
    except (OSError, ValueError, RecursionError):
        return {}


def switch_position(state):
    """The switch position the app was on last time: 1, 2 or 3."""
    value = state.get("profile", 1)
    return int(value) if type(value) in (int, str) and str(value) in ("1", "2", "3") else 1


def save_state(state):
    try:
        _write_json(STATE_PATH, state)
    except OSError as e:
        log.warning("could not save state: %s", e)


def _write_json(path, data):
    """Replace a file all at once, so it's never half written."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.stem}.{os.getpid()}.tmp")
    try:
        tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
        _retry(lambda: tmp.replace(path))
    finally:
        tmp.unlink(missing_ok=True)
