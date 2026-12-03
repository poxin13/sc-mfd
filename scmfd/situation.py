"""What you're doing in the game, from its telemetry: on foot, or seated in which ship and which kind of seat, and
whether that ship's power is on. The effects and the panels that change by themselves both follow this, so they never
disagree.

A new situation only counts once it has lasted SETTLE_S: the game says you're on foot for a moment as you change
seats, and on some ships it says you're seated a moment before it says which seat. Sitting down is quicker when
there's nothing to wait for: once the game has said which seat, it counts after SIT_SETTLE_S. The game also drops
which seat for an instant just after you sit (seen in a Paladin on 2026-12-02: PILOT, nothing for 0.07 s, PILOT again),
and that doesn't start the wait over. The game says nothing before you're seated, so this is as early as it can be.

The panels that change by themselves use situation keys, one panel for each, on each switch position:
    foot                    on foot or in EVA
    seat                    in a ship, any seat
    seat:PILOT, seat:GUNNER that kind of seat, in any ship (the MOLE's mining turrets are gunner seats)
    ship:NAMES              in one of these ships, any seat: names or parts of names, with commas between. Each word
                            must start one of the ship's words, so MOLE fits ARGO MOLE and PROSP fits MISC PROSPECTOR.
    ship:NAMES:PILOT, ...   that kind of seat in one of those ships
The most particular one that fits wins: a ship and seat, then a ship, then a kind of seat, then any seat.
Ships are only ever matched by the name the game gives them, so ships that don't exist yet work as well."""
import re
from typing import NamedTuple

SETTLE_S = 0.35
SIT_SETTLE_S = 0.15                 # sitting down, when the game has already said which seat
ROLES = ("PILOT", "GUNNER")         # the kinds of seat a panel can be for (the game also says CREW and UNSPECIFIED)
MAX_SHIP_NAME = 30                  # letters in each name
MAX_SHIPS_IN_RULE = 6               # names in one rule
SHIP_NAME = re.compile(r"[A-Z0-9][A-Z0-9 .'-]*")


class Now(NamedTuple):
    where: str            # "seat" (in a ship), "foot" (on foot or EVA), or "other" (anything else the game says)
    ship: str | None
    role: str | None      # PILOT, GUNNER or CREW while seated, else None
    alias: str | None = None     # the ship's name in the game's own words, if the ship list has a better one to show


def read(tel):
    """What the game says right now, or None if it isn't saying."""
    if not tel.live or tel.locomotion is None:
        return None
    role = tel.crew_role if tel.crew_role in (*ROLES, "CREW") else None
    if tel.locomotion == "SEATED" and tel.ship:
        return Now("seat", tel.ship, role, getattr(tel, "ship_alias", None))
    if tel.locomotion in ("ON_FOOT", "EVA"):
        return Now("foot", None, None)
    return Now("other", None, None)


class Situation:
    def __init__(self):
        self.reset()

    def reset(self):
        """Forget what the game said: the next thing it says isn't a change."""
        self.now = None           # the situation that counts, or None while the game isn't saying
        self._seen, self._since = None, 0.0
        self._power = None
        self._seat = (None, None, 0.0)      # the last seat the game named: (ship, which seat, when)

    def update(self, tel, t):
        """Follow the game. Returns what changed, as a list of ("sit", ship, role), ("stand", ship) and
        ("power", on, ship)."""
        seen = read(tel)
        if seen is not None and seen.where == "seat":
            ship, role, when = self._seat
            if seen.role is not None:
                self._seat = (seen.ship, seen.role, t)
            elif ship == seen.ship and t - when < SETTLE_S:
                seen = seen._replace(role=role)       # dropped for an instant: it's still that seat
        if seen != self._seen:
            self._seen, self._since = seen, t
        changes = []
        if seen is None:
            self.now, self._power = None, None
            return changes
        sitting = seen.where == "seat" and seen.role is not None and self.now is not None and self.now.where != "seat"
        if seen != self.now and t - self._since >= (SIT_SETTLE_S if sitting else SETTLE_S):
            was, self.now = self.now, seen
            if was is not None and seen.where == "seat" and (was.where != "seat" or was.ship != seen.ship):
                changes.append(("sit", seen.ship, seen.role))
            elif was is not None and was.where == "seat" and seen.where != "seat":
                changes.append(("stand", was.ship))
            if was is None or was.ship != seen.ship:
                self._power = None            # another ship: its power starts again
        if self.now is not None and self.now.where == "seat" and seen == self.now:
            power = tel.power.get("PWR")
            if None not in (power, self._power) and power != self._power:
                changes.append(("power", power, self.now.ship))
            if power is not None:
                self._power = power
        return changes


def describe(now):
    """For the log: "on foot", or "in ARGO MOLE (gunner seat)"."""
    if now.where == "foot":
        return "on foot"
    return f"in {now.ship}" + (f" ({now.role.lower()} seat)" if now.role else "")


# ---- the panels that change by themselves -------------------------------------------------
def ship_name(name):
    """A ship's name as a rule has it (capitals, single spaces), or None if it can't be one."""
    if not isinstance(name, str):
        return None
    name = " ".join(name.upper().split())
    return name if 0 < len(name) <= MAX_SHIP_NAME and SHIP_NAME.fullmatch(name) else None


def clean_key(key):
    """A situation key as it's kept, or None if it isn't one."""
    if not isinstance(key, str):
        return None
    kind, _, rest = key.partition(":")
    if key == "foot":
        return key
    if kind == "seat":
        return "seat" if key == "seat" else f"seat:{rest.upper()}" if rest.upper() in ROLES else None
    if kind != "ship":
        return None
    names, _, role = rest.partition(":")
    names, role = ship_names(names), role.upper()
    if names is None or (role and role not in ROLES):
        return None
    return f"ship:{', '.join(names)}" + (f":{role}" if role else "")


def ship_names(text):
    """The ships a rule is for: names or parts of names, with commas between, such as "MOLE, PROSPECTOR, ROC". Any
    name works, so new ships need nothing new here. None if it can't be one."""
    if not isinstance(text, str):
        return None
    names = [ship_name(part) for part in text.split(",")]
    names = list(dict.fromkeys(n for n in names if n))           # each once, in the order you typed them
    ok = names and len(names) <= MAX_SHIPS_IN_RULE and all(ship_name(part) or not part.strip() for part in text.split(","))
    return names if ok else None


def ship_matches(names, ship):
    """Does a rule's ship fit this ship? It's for a list of names (see ship_names), and one of them must fit: each of
    its words must start one of the ship's words, so MOLE fits ARGO MOLE, PROSP fits MISC PROSPECTOR, and DRAKE fits
    every Drake ship."""
    if not ship:
        return False
    words = ship.upper().split()
    return any(all(any(w.startswith(part) for w in words) for part in name.split()) for name in names.split(", "))


def fits(key, now):
    """How well a situation key fits what you're doing: None if it doesn't, otherwise higher for a more particular one."""
    kind, _, rest = key.partition(":")
    if kind == "foot":
        return 0 if now.where == "foot" else None
    if now.where != "seat":
        return None
    if kind == "seat":
        return 0 if not rest else 1 if now.role == rest else None
    names, _, role = rest.partition(":")
    if not ship_matches(names, now.ship) and not ship_matches(names, now.alias):       # (a rule can use either name)
        return None
    return 2 if not role else 3 if now.role == role else None
