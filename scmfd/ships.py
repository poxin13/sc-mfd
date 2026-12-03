"""What's known about each ship besides what the game says: its usual name, and how many ejection seats it has.

The game's telemetry names a ship by its class, such as RSI_Zeus_CL. This list, from the community-run Star Citizen
Wiki (api.star-citizen.wiki), has the name players know it by (Zeus Mk II CL) and a little about it. Everything here is
a hint, never the truth: the list can be out of date, or wrong, so nothing is ever stopped because of it, and a ship
that isn't in it works exactly as before.

The app comes with a copy (ships.json, made by packaging/update_ships.py). The MFD app also looks for a newer one now
and then, in this project's own files on GitHub, and keeps it in my-setup/ships_cache.json: one small file, the same
for everyone, so nothing about you or your ship is sent anywhere. The editor only ever reads the copies on this PC."""
import json
import logging
import re
import threading
import time
import urllib.request
from pathlib import Path

from .gamelog import MAKERS

log = logging.getLogger("scmfd.ships")
FORMAT = 1
BUNDLED = Path(__file__).with_name("ships.json")
CACHE_NAME = "ships_cache.json"
URL = "https://raw.githubusercontent.com/poxin13/sc-mfd/main/scmfd/ships.json"
USER_AGENT = "scmfd-ships/1.0"
MAX_BYTES = 1024 * 1024
MIN_SHIPS, MAX_SHIPS = 50, 3000        # fewer than this isn't the list, and more isn't either
CLASS = re.compile(r"[A-Za-z0-9_]{2,64}")
DATE = re.compile(r"\d{4}-\d\d-\d\d")
CHECK_EVERY_S = 24 * 3600              # how often to look for a newer list
NAME_LETTERS = 40


def _words(value, most=NAME_LETTERS):
    """Text from a file as something that's safe to show, or None."""
    if not isinstance(value, str):
        return None
    text = " ".join(value.split())
    return text if 0 < len(text) <= most and text.isprintable() else None


def clean(data):
    """A ship list with only what's known and right, or a ValueError. Ships that aren't right are left out."""
    if not isinstance(data, dict) or type(data.get("format")) is not int or data["format"] != FORMAT:
        raise ValueError("that isn't a ship list this version can read")
    if not isinstance(data.get("made"), str) or not DATE.fullmatch(data["made"]):
        raise ValueError("the ship list doesn't say when it was made")
    raw = data.get("ships")
    if not isinstance(raw, list) or not MIN_SHIPS <= len(raw) <= MAX_SHIPS:
        raise ValueError("that isn't the whole ship list")
    ships, seen = [], set()
    for item in raw:
        if not isinstance(item, dict) or not isinstance(item.get("class"), str) or not CLASS.fullmatch(item["class"]):
            continue
        name, eject = _words(item.get("name")), item.get("eject")
        if name is None or key(item["class"]) in seen:
            continue
        seen.add(key(item["class"]))
        maker = item.get("maker") if isinstance(item.get("maker"), str) and CLASS.fullmatch(item["maker"]) else ""
        ships.append({"class": item["class"], "name": name, "maker": maker,
                      "eject": eject if type(eject) is int and 0 <= eject <= 50 else None})
    if len(ships) < MIN_SHIPS:
        raise ValueError("too few of the ships in that list can be read")
    return {"format": FORMAT, "made": data["made"], "game": _words(data.get("game"), 60) or "", "ships": ships}


def key(class_name):
    """How a ship's class is looked up: the game adds a number to it for each ship that exists (RSI_Zeus_CL_123456)."""
    return re.sub(r"_\d{5,}$", "", str(class_name)).casefold()


def title(ship):
    """A ship's name as the MFD shows it: its maker, then its name, such as RSI ZEUS MK II CL."""
    maker = MAKERS.get(ship["maker"]) or MAKERS.get(ship["class"].split("_")[0], "")
    name = ship["name"].upper()
    return name if not maker or name.startswith(maker) else f"{maker} {name}"


class Ships:
    """One ship list. find() takes whatever the game calls the ship."""

    def __init__(self, data=None):
        data = data or {"made": "", "game": "", "ships": []}
        self.made, self.game = data["made"], data["game"]
        self._by_class = {key(s["class"]): s for s in data["ships"]}

    def __len__(self):
        return len(self._by_class)

    def find(self, *names):
        """What's known about a ship, or None. names: the game's names for it, the likeliest first."""
        for name in names:
            found = self._by_class.get(key(name)) if name else None
            if found is not None:
                return found
        return None

    def titles(self):
        """Every ship's name as the MFD shows it, in order."""
        return sorted({title(s) for s in self._by_class.values()})


def read(path):
    """The ship list in a file, or None if there isn't one that can be used."""
    try:
        if path.stat().st_size > MAX_BYTES:
            raise ValueError("it's too big to be the ship list")
        return clean(json.loads(path.read_text(encoding="utf-8")))
    except FileNotFoundError:
        return None
    except (OSError, ValueError, RecursionError) as e:
        log.warning("%s can't be used: %s", path.name, e)
        return None


def load(folder=None):
    """The newest ship list on this PC: the one the app came with, or a newer one it has fetched since. An empty one
    if neither can be read, so every ship is simply unknown."""
    found = [d for d in (read(BUNDLED), read(Path(folder) / CACHE_NAME) if folder is not None else None) if d is not None]
    return Ships(max(found, key=lambda d: d["made"])) if found else Ships()


def fetch(url=URL):
    """The ship list from this project's files on GitHub, checked. Raises OSError or ValueError."""
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=20) as reply:
        body = reply.read(MAX_BYTES + 1)
    if len(body) > MAX_BYTES:
        raise ValueError("it's too big to be the ship list")
    return clean(json.loads(body.decode("utf-8")))


class ShipList:
    """The ship list for the MFD app: the newest one on this PC, kept up to date in the background."""

    def __init__(self, folder, network=True, get=None, use=True, update=True):
        """network: may it use the internet at all (never in tests, previews or the editor). use: you want the list
        used. update: you want it to look for a newer one, when the app starts and once a day."""
        self.folder, self.network, self._get = Path(folder), network, get
        self.use, self.update = bool(use), bool(update)
        self.ships = load(self.folder)
        self.error = None
        self._wake = threading.Event()
        self._thread = None

    def find(self, *names):
        """What's known about a ship, or None: it isn't in the list, or you've switched the list off."""
        return self.ships.find(*names) if self.use else None

    def choose(self, use=None, update=None):
        """Switch the list, or looking for a newer one, on or off. Switching looking on looks straight away."""
        if use is not None:
            self.use = bool(use)
        if update is not None:
            self.update = bool(update)
        self._wake.set()

    def start(self):
        if self.network and self._thread is None:
            self._thread = threading.Thread(target=self._loop, name="ships", daemon=True)
            self._thread.start()

    def _loop(self):
        checked = None
        while True:
            if self.use and self.update and (checked is None or time.monotonic() - checked >= CHECK_EVERY_S):
                checked = time.monotonic()
                self.refresh()
            self._wake.wait(600)
            if self._wake.is_set():           # a setting changed: if looking was just switched on, look now
                self._wake.clear()
                checked = None if self.update and self.error is not None else checked

    def refresh(self):
        """Look for a newer list. A problem never matters: the one that's here carries on being used."""
        try:
            data = (self._get or fetch)()
            if data["made"] > self.ships.made:
                cache = self.folder / CACHE_NAME
                cache.parent.mkdir(parents=True, exist_ok=True)
                tmp = cache.with_name(cache.name + ".tmp")
                tmp.write_text(json.dumps(data), encoding="utf-8")
                tmp.replace(cache)
                self.ships = Ships(data)
                log.info("ship list updated: %d ships, made %s for %s", len(self.ships), data["made"], data["game"] or "?")
            self.error = None
        except Exception as e:
            self.error = str(e)
            log.info("no newer ship list this time (%s): using the one from %s", e, self.ships.made or "nowhere")
