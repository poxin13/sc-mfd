"""Executive hangar (PYAM) status, using the schedule published by exec.xyxyll.com
(MIT licensed, by Xyxyll).

The site has no API: its timing constants live in app.js and are updated by hand
when a patch shifts the cycle. So this downloads app.js now and then, reads those
constants out of it, and runs the same calculation locally. The last good values are
cached in hangar_cache.json so it also works offline, and Settings can switch the
downloads off: then it keeps using the last timings it has."""
import json
import logging
import math
import re
import threading
import time
import urllib.request
from datetime import datetime

from .config import DATA

log = logging.getLogger("scmfd.hangar")

APP_JS_URL = "https://exec.xyxyll.com/app.js"
PAGE_URL = "https://exec.xyxyll.com/"
CACHE_PATH = DATA / "hangar_cache.json"
USER_AGENT = "scmfd-hangar/1.0"

# Values from app.js v2.2.33 (2026-11-12), used until the first download works.
BUILTIN = {
    "initial_open": "2026-11-12T15:01:40.977-04:00",
    "online_min": 65,
    "offline_min": 120,
    "drift_ms": 295,
    "online_until": [12 / 65, 24 / 65, 36 / 65, 48 / 65, 60 / 65, 1.0],
    "offline_until": [1 / 5, 2 / 5, 3 / 5, 4 / 5, 1.0],
    "version": "2.2.33",
    "patch": "4.10.3-LIVE",
    "updated": "November 12, 2026",
}


def _num(expr):
    """'12/65' -> 0.1846; '1' -> 1.0"""
    a, _, b = expr.strip().partition("/")
    return float(a) / float(b) if b else float(a)


def parse_app_js(js):
    """Read the timing constants out of app.js. Raises ValueError if they can't be
    found or look wrong (for example because the site's code changed)."""
    def grab(pattern, what):
        m = re.search(pattern, js)
        if not m:
            raise ValueError(f"{what} not found in app.js")
        return m.group(1)

    p = {
        "drift_ms": int(grab(r"CYCLE_DRIFT_MS\s*=\s*(-?\d+)", "CYCLE_DRIFT_MS")),
        "online_min": float(grab(r"DESIGN_ONLINE_MIN\s*=\s*(\d+(?:\.\d+)?)", "DESIGN_ONLINE_MIN")),
        "offline_min": float(grab(r"DESIGN_OFFLINE_MIN\s*=\s*(\d+(?:\.\d+)?)", "DESIGN_OFFLINE_MIN")),
        "initial_open": grab(r"INITIAL_OPEN_TIME\s*=\s*new Date\(\s*['\"]([^'\"]+)['\"]", "INITIAL_OPEN_TIME"),
    }
    m = re.search(r"@version\s+([\w.\-]+)", js)
    p["version"] = m.group(1) if m else "?"
    datetime.fromisoformat(p["initial_open"])  # must parse
    if not (1 <= p["online_min"] <= 1000 and 1 <= p["offline_min"] <= 1000 and abs(p["drift_ms"]) < 600000):
        raise ValueError(f"implausible values in app.js: {p}")
    # light thresholds: 6 "until" fractions while online, then 5 while offline
    block = js[js.find("thresholds"):]
    untils = [_num(u) for u in re.findall(r"until:\s*([\d.]+(?:\s*/\s*[\d.]+)?)", block)]
    if len(untils) >= 11:
        p["online_until"], p["offline_until"] = untils[:6], untils[6:11]
    else:
        p["online_until"], p["offline_until"] = BUILTIN["online_until"], BUILTIN["offline_until"]
    return p


def parse_page(html):
    """'Updated November 12, 2026 for Star Citizen Patch 4.10.3-LIVE ...' -> fields."""
    m = re.search(r"Updated\s+(.+?)\s+for Star Citizen Patch\s+([\w.\-]+)", re.sub(r"<[^>]+>", " ", html))
    return {"updated": m.group(1), "patch": m.group(2)} if m else {}


def _fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=15) as r:
        return r.read().decode("utf-8", errors="replace")


class HangarStatus:
    def __init__(self, refresh_hours=6.0, network=True):
        self.params = dict(BUILTIN)
        self.fetched_at = None       # epoch seconds of the last good download
        self.error = None            # text of the last failed download, if any
        self.refresh_s = max(0.25, float(refresh_hours)) * 3600
        self.network = network       # may it download new timings? (switched off in Settings, it uses the last ones)
        self._running = False
        self._wake = threading.Event()
        self._load_cache()
        self._set(self.params)

    # ---- data ---------------------------------------------------------------
    def _load_cache(self):
        try:
            c = json.loads(CACHE_PATH.read_text(encoding="utf-8"))
            p = dict(BUILTIN)
            p.update(c["params"])
            datetime.fromisoformat(p["initial_open"])
            self.params, self.fetched_at = p, c.get("fetched_at")
        except (OSError, ValueError, KeyError, TypeError):
            pass

    def _set(self, p):
        """Precompute durations exactly as app.js does."""
        online_ms = p["online_min"] * 60000
        design_cycle = (p["online_min"] + p["offline_min"]) * 60000
        cycle = design_cycle + p["drift_ms"]
        open_ms = math.floor(cycle * online_ms / design_cycle + 0.5)   # JS Math.round
        self._calc = {
            "initial": datetime.fromisoformat(p["initial_open"]).timestamp() * 1000,
            "cycle": cycle, "open": open_ms, "close": cycle - open_ms,
            "on_until": list(p["online_until"]), "off_until": list(p["offline_until"]),
        }
        self.params = p

    def start(self):
        if self.network and not self._running:
            self._running = True
            threading.Thread(target=self._loop, name="hangar", daemon=True).start()

    def choose(self, network):
        """Downloading switched on or off in Settings. Switched on, it looks straight away."""
        self.network = bool(network)
        if self._running:
            self._wake.set()
        self.start()

    def status(self):
        """For the Settings tab: which patch the timings are for, and how the last download went."""
        return {"patch": str(self.params.get("patch") or ""), "updated": str(self.params.get("updated") or ""),
                "checked": self.fetched_at is not None, "problem": self.error is not None}

    def _loop(self):
        while True:
            if self.network:
                self.refresh()
            self._wake.wait(self.refresh_s if self.error is None else min(self.refresh_s, 900))
            self._wake.clear()

    def refresh(self):
        try:
            p = parse_app_js(_fetch(APP_JS_URL))
            try:
                p.update(parse_page(_fetch(PAGE_URL)))
            except Exception as e:  # the patch line is only nice to have
                log.info("hangar page text not read: %s", e)
            for k in ("patch", "updated"):
                p.setdefault(k, self.params.get(k, "?"))
            changed = any(p.get(k) != self.params.get(k) for k in ("initial_open", "online_min", "offline_min", "drift_ms"))
            self._set(p)
            self.fetched_at, self.error = time.time(), None
            CACHE_PATH.write_text(json.dumps({"params": p, "fetched_at": self.fetched_at}, indent=2), encoding="utf-8")
            log.info("hangar schedule %s: app.js v%s, patch %s, first open %s",
                     "UPDATED" if changed else "checked", p["version"], p.get("patch"), p["initial_open"])
        except Exception as e:
            self.error = str(e)
            log.warning("hangar schedule download failed, keeping the last one: %s", e)

    def lengths(self):
        """(seconds it's open each time round, seconds it's closed)."""
        return self._calc["open"] / 1000, self._calc["close"] / 1000

    # ---- status ---------------------------------------------------------------
    def state(self, now=None):
        """{'online': bool, 'remaining_s': float, 'lights': ['green'|'red'|'empty' x5],
        'next_change': epoch seconds}"""
        c = self._calc
        now_ms = (time.time() if now is None else now) * 1000
        t = (now_ms - c["initial"]) % c["cycle"]
        if t < c["open"]:
            online, remaining = True, c["open"] - t
            frac, untils = t / c["open"], c["on_until"]
        else:
            online, remaining = False, c["close"] - (t - c["open"])
            frac, untils = (t - c["open"]) / c["close"], c["off_until"]
        i = next((k for k, u in enumerate(untils) if frac < u), len(untils) - 1)
        if online:   # 5 green, counting down to none
            lights = ["green"] * max(0, 5 - i) + ["empty"] * min(5, i)
        else:        # all red, filling up with green
            lights = ["green"] * min(5, i) + ["red"] * max(0, 5 - i)
        return {"online": online, "remaining_s": remaining / 1000, "lights": lights[:5],
                "next_change": (now_ms + remaining) / 1000}


def clock(when, style="12h", meridiem=True):
    """A time on this PC's clock, as the MFD's corner clock shows it: 9:42 PM, or 21:42."""
    if style == "24h":
        return time.strftime("%H:%M", time.localtime(when))
    return time.strftime("%I:%M %p" if meridiem else "%I:%M", time.localtime(when)).lstrip("0")


def window(opens, closes, style="12h"):
    """When it's open, from and to: 9:42-10:47 PM, 11:42 PM-12:47 AM, or 21:42-22:47."""
    same = style != "24h" and time.strftime("%p", time.localtime(opens)) == time.strftime("%p", time.localtime(closes))
    return f"{clock(opens, style, meridiem=not same)}-{clock(closes, style)}"


def closing_soon(state, minutes):
    """True while the hangars are open and close within this many minutes (0 = never)."""
    return bool(state["online"]) and state["remaining_s"] <= minutes * 60 and minutes > 0


def format_countdown(seconds):
    """Always HH:MM:SS, e.g. 01:05:09 or 00:00:09. Also used for the time on the server."""
    s = max(0, int(seconds))
    return f"{s // 3600:02d}:{s // 60 % 60:02d}:{s % 60:02d}"
