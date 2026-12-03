"""Ship data for the pages: live from the game's telemetry stream when it is running,
otherwise simulated so the pages still show something sensible.

Both sources fill the same attributes, and `source` says which one is in use
("TLM" live, "SIM" simulated). Fields the game doesn't send stay None in live mode,
and the pages leave them out."""
import logging
import math
import time

from .gamelog import pretty_ship
from .sctelemetry import enum_name
from .ships import title as ship_title

log = logging.getLogger("scmfd.telemetry")
# Going back to SCM, the quantum drive light goes out up to 0.2 s before the shields come on. Counting as NAV
# for a little longer stops SHLD OFF flashing up in between.
NAV_HOLD_S = 1.0
# Likewise at the end of a jump: the limiter goes back to normal up to 0.1 s before ESP and the THR light do.
JUMP_HOLD_S = 1.0

# (proto field, short label). Labels match the caution strip in the game's cockpits where it has one.
POWER = [("powerplants", "PWR"), ("engines", "THR"), ("weapons", "WPN"), ("shield_generators", "SHLD"),
         ("coolers", "COOL"), ("sensors", "RADR"), ("life_support", "LIFE"), ("gravity_generators", "GRAV"),
         ("shield_emitters", "EMIT")]
ANNUN = [("pwr", "PWR"), ("wpn", "WPN"), ("thr", "THR"), ("shld", "SHLD"), ("cool", "COOL"),
         ("qdrv", "QTM"), ("radr", "RADR"), ("prox", "PROX"), ("hit", "HIT"), ("misl", "MISL")]
IFCS = [("ifcs_coupled", "CPLD"), ("ifcs_esp", "ESP"), ("ifcs_g_safe", "GSAFE"),
        ("ifcs_speed_limiter", "LIMIT"), ("ifcs_proximity_assist", "PROX")]


def flying_itself(limiter_enabled, limiter_active, esp_active, quantum_light):
    """(the game has taken over the flight assists, it's for a quantum jump), from what it reports.

    The game doesn't report quantum travel, or docking. But when it flies the ship itself it switches ESP off and the
    speed limiter on, although the limiter isn't enabled, and changes both back afterwards. It does that about 4 s
    before a quantum jump and until you arrive (two jumps in a Zeus CL on 2026-11-30, three in a Paladin on
    2026-12-02), and also while it docks the ship for you (a Paladin on 2026-12-02, twice). Checking both assists
    means that changing just one of them yourself doesn't look like either.

    What tells them apart is the quantum drive's light: every jump had it lit (NAV mode), and the docking had it OFF
    (SCM mode). So it's only a jump when that light isn't OFF. A light that says nothing still counts as a jump, as
    it always did: missing a jump would show the thrusters' warning for the whole trip."""
    taken_over = bool(limiter_active and not limiter_enabled and not esp_active)
    return taken_over, taken_over and quantum_light != "OFF"


MOVING_PARTS = ("gear", "vtol", "transform")       # each is RETRACTED, DEPLOYING, DEPLOYED or RETRACTING


def name_ship(ships, name, class_name):
    """(the name to show, the name the game's own words make if that's different, its ejection seats) for the ship the
    game calls this. ships: the ship list (ships.py), or None. A ship that isn't in the list is named as it always
    was, from the game's own name for it, and nothing else is known about it."""
    raw = name or class_name
    plain = pretty_ship(raw) if "_" in raw else raw.upper()
    found = ships.find(name, class_name) if ships is not None else None
    if found is None:
        return plain, None, None
    shown = ship_title(found)
    return shown, plain if plain != shown else None, found["eject"]


def _moving_part(msg, field):
    """RETRACTED, DEPLOYING, DEPLOYED or RETRACTING, or None if the game doesn't say (or this version doesn't have it)."""
    if field not in msg.DESCRIPTOR.fields_by_name:
        return None
    try:
        if not msg.HasField(field):
            return None
    except ValueError:
        pass                    # (it's always sent)
    return enum_name(msg, field)


class ShipData:
    source = "SIM"
    live = False

    def __init__(self):
        self.ship = None
        self.ship_alias = None         # the name the game's own words for it make, when the ship list has a better one
        self.eject_seats = None        # how many ejection seats the ship list says it has, None = not known
        self.transform = None          # like gear: a ship that folds its wings, say
        self.heading = self.speed = self.altitude = self.radar_alt = self.vsi = None
        self.g = None                  # (current, max)
        self.boost = None              # (engaged, reserves 0-1)
        self.h2 = self.qt = None       # 0-1
        self.landed = None
        self.gear = self.vtol = None   # "RETRACTED" / "DEPLOYING" / "DEPLOYED" / "RETRACTING"
        self.lights = self.light_amp = None
        self.doors_locked = self.doors_open = None      # None = the game hasn't said
        self.staggered_fire = None
        self.quantum = False           # in quantum travel, or just about to jump
        self.taken_over = False        # the game is flying the ship itself, and has changed the flight assists to do it:
        #                                a quantum jump, or docking. They aren't your settings then, so nothing warns
        self.nav = False               # in NAV mode, when the game turns the shields off
        self.power = {}                # label -> bool
        self.annun = {}                # label -> NOMINAL / OFF / MINOR_ON / MINOR_FLASHING / MAJOR_...
        self.ifcs = {}                 # label -> bool (active)
        self.on_foot = None
        self.locomotion = None         # ON_FOOT / EVA / SEATED / UNSPECIFIED, None = not sent
        self.crew_role = None          # PILOT / GUNNER / CREW / UNSPECIFIED, None = not sent
        self.health = self.oxygen = None   # 0-1
        self.breathable = None         # outside air is breathable
        self.ext_temp = None           # outside temperature, deg C
        self.wp_name = self.wp_bearing = self.wp_range = None   # simulated only

    def transit_of(self, key):
        """True while landing gear, VTOL or the ship's transform is moving (deploying or retracting). Never in quantum
        travel: if you jump while the gear is still moving, the game keeps reporting RETRACTING until you arrive."""
        if self.quantum:
            return False
        return key in MOVING_PARTS and getattr(self, key) in ("DEPLOYING", "RETRACTING")

    def caution_of(self, key):
        """A status light that's showing a caution instead: "lit" (an amber box) while a door is open, or "words"
        (amber words) while the doors are unlocked. None if there's nothing to say, or the game hasn't said."""
        if key == "doors_open" and self.doors_open is True:
            return "lit"
        if key == "doors_locked" and self.doors_locked is False:
            return "words"
        return None

    @property
    def gunner(self):
        """In a gunner's seat, such as a turret: flying the ship is the pilot's job. (Copilot seats aren't counted.)"""
        return self.crew_role == "GUNNER"

    def state_of(self, key):
        """On/off state for SHIP page buttons ('lights', 'vtol', ...), None if unknown."""
        if key == "power_all":
            # GRAV left out: small ships have no gravity generator, so it always reads off
            return all(v for k, v in self.power.items() if k != "GRAV") if self.power else None
        if key == "flight_ready":
            # flight ready = powered up AND engines (thrusters) online
            return bool(self.power.get("PWR") and self.power.get("THR")) if self.power else None
        if key == "shields":
            return bool(self.power.get("SHLD") and self.power.get("EMIT", True)) if self.power else None
        if key == "weapons":
            return self.power.get("WPN") if self.power else None
        if key == "engines":
            return self.power.get("THR") if self.power else None
        if key in MOVING_PARTS:
            v = getattr(self, key)
            return None if v is None else v in ("DEPLOYED", "DEPLOYING")
        return getattr(self, key, None) if key in ("lights", "light_amp", "doors_locked", "doors_open", "landed",
                                                      "staggered_fire") else None


class SimTelemetry(ShipData):
    source = "SIM"

    def __init__(self):
        super().__init__()
        self.t = 0.0
        self.heading = 274.0
        self.update(0.0)

    def update(self, dt):
        self.t += dt
        t = self.t
        self.ship = "SIMULATED SHIP"
        self.heading = (self.heading + 4.0 * dt) % 360
        self.speed = 212 + 35 * math.sin(t / 9)
        self.altitude = 12000 + 800 * math.sin(t / 30)
        self.radar_alt = None
        self.vsi = 26 * math.cos(t / 30)
        self.g = (1.0 + 0.6 * abs(math.sin(t / 4)), 9.0)
        self.boost = (math.sin(t / 6) > 0.8, 0.5 + 0.5 * math.sin(t / 20))
        self.h2 = 0.25 + 0.70 * (1 - (t / 900) % 1)
        self.qt = 0.64
        self.landed, self.gear, self.vtol = False, "RETRACTED", "RETRACTED"
        self.lights, self.light_amp, self.doors_locked, self.doors_open = False, False, True, False
        self.staggered_fire = False
        self.power = {label: True for _, label in POWER}
        self.annun = {label: "NOMINAL" for _, label in ANNUN}
        self.annun["HIT"] = "MAJOR_FLASHING" if (t % 20) < 3 else "NOMINAL"
        self.annun["COOL"] = "MINOR_ON" if (t % 45) > 35 else "NOMINAL"
        self.ifcs = {"CPLD": True, "ESP": True, "GSAFE": True, "LIMIT": True, "PROX": True}
        self.breathable, self.ext_temp = False, -270.0 + 3 * math.sin(t / 50)
        self.wp_name = "ARC-L1"
        self.wp_bearing = (318 + 25 * math.sin(t / 23)) % 360
        self.wp_range = 38.0 * (1 - (t % 240) / 240) + 0.4


def _on_off(v):
    return "on" if v else "off"


class Level:
    """A level from the game, such as hydrogen, as 0 to 1. The game may send it as 0 to 1 or as a percentage, and one
    reading can't always say which: 1.2 is "full" in one and "nearly empty" in the other. Anything above 1.5 can only be
    a percentage, so once one of those has been seen, every reading is a percentage from then on."""

    def __init__(self):
        self.percent = False

    def read(self, v):
        """0 to 1, or None for something that isn't a reading."""
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
            return None
        if v > 1.5:
            self.percent = True
        return max(0.0, min(1.0, v / 100 if self.percent else v))


class LiveTelemetry(ShipData):
    """Live values from GameTelemetry when the stream is up, the simulation otherwise."""

    def __init__(self, game=None, ships=None):
        """ships: the ship list (ships.py), for each ship's usual name and ejection seats, or None."""
        super().__init__()
        self.game = game
        self.ships = ships
        self._named = {}             # the game's name for a ship -> what name_ship() said, the first time it was seen
        self.sim = SimTelemetry()
        # Ships without VTOL thrusters report a fixed VTOL value that ignores the toggle
        # (Gladius: always DEPLOYED, Arrow: always RETRACTED), so VTOL only counts once
        # the game has reported a change in this ship.
        self._moves_ship, self._moves_first, self._moves_seen = None, {}, set()
        self._levels = {name: Level() for name in ("h2", "qt", "boost")}
        self._logged = None          # flight state last written to the log
        self._role_logged = None     # ... and crew role
        self._nav_left = 0.0         # seconds left to count as being in NAV mode
        self._jump_left = 0.0        # ... and in a jump
        self._taken_left = 0.0       # ... and with the game flying the ship itself
        self.update(0.0)

    def update(self, dt):
        self.sim.update(dt)
        g = self.game
        if g is None or not g.live:
            self.__dict__.update({k: v for k, v in self.sim.__dict__.items() if k != "t"})
            self.source, self.live = "SIM", False
            self._nav_left = self._jump_left = self._taken_left = 0.0
            return
        self.source, self.live = "TLM", True
        fresh = ShipData()
        act = g.frame("actor")
        if act is not None and act.HasField("state"):
            fresh.locomotion = enum_name(act.state, "locomotion")
            fresh.on_foot = fresh.locomotion in ("ON_FOOT", "EVA")
            if "crew_role" in act.state.DESCRIPTOR.fields_by_name:      # (older versions of the game may not send it)
                fresh.crew_role = enum_name(act.state, "crew_role")
            if fresh.crew_role != self._role_logged and fresh.locomotion == "SEATED":
                self._role_logged = fresh.crew_role
                log.info("crew role: %s", fresh.crew_role)         # so the log says which seats count as gunners
        # Ship data only counts while you're in a seat. On foot, in EVA or dead, a leftover
        # or nearby vehicle frame must not show up as "your" ship.
        seated = fresh.locomotion in (None, "SEATED")
        veh = g.frame("vehicle") if seated else None
        if veh is not None and veh.HasField("state") and veh.state.name:
            st = veh.state
            raw = st.name or st.class_name
            # The game sends entity ids like "ANVL_Arrow_200000439556": show "ANVIL ARROW", or the name the ship list
            # has for it. Once for each ship, so a newer list never renames the ship you're sitting in.
            if raw not in self._named:
                if len(self._named) > 50:
                    self._named.clear()
                self._named[raw] = name_ship(self.ships, st.name, st.class_name)
            fresh.ship, fresh.ship_alias, fresh.eject_seats = self._named[raw]
            fresh.lights = st.lights_enabled
            guns = g.frame("weapons")
            if guns is not None and guns.HasField("settings"):
                fresh.staggered_fire = guns.settings.staggered_fire
            if st.HasField("doors"):
                lock, opened = enum_name(st.doors, "lock_state"), enum_name(st.doors, "open_state")
                fresh.doors_locked = None if lock == "UNSPECIFIED" else lock == "LOCKED"
                fresh.doors_open = None if opened == "UNSPECIFIED" else opened == "OPENED"
            if st.HasField("flight"):
                fl = st.flight
                ins = fl.instruments
                fresh.heading = ins.heading % 360
                fresh.speed = ins.speed
                fresh.altitude = ins.altitude
                fresh.radar_alt = ins.radar_altitude
                fresh.vsi = ins.vertical_speed_indicator
                levels = self._levels
                fresh.h2, fresh.qt = levels["h2"].read(ins.hydrogen_fuel), levels["qt"].read(ins.quantum_fuel)
                if ins.HasField("g_meter"):
                    fresh.g = (ins.g_meter.current, ins.g_meter.max)
                if ins.HasField("boost"):
                    fresh.boost = (ins.boost.engaged, levels["boost"].read(ins.boost.reserves))
                fresh.landed = fl.state.is_landed
                if fl.state.HasField("gear"):
                    fresh.gear = enum_name(fl.state, "gear")
                if fl.state.HasField("vtol"):
                    fresh.vtol = enum_name(fl.state, "vtol")
                fresh.transform = _moving_part(fl.state, "transformation")
                fresh.light_amp = fl.settings.flight_light_amplification
                fresh.ifcs = {label: getattr(fl.settings, f).active for f, label in IFCS}
            if st.HasField("power"):
                fresh.power = {label: getattr(st.power, f) for f, label in POWER}
            if st.HasField("annunciators"):
                fresh.annun = {label: enum_name(st.annunciators, f) for f, label in ANNUN}
            if st.HasField("flight"):
                limiter = st.flight.settings.ifcs_speed_limiter         # (after the lights: see flying_itself)
                fresh.taken_over, fresh.quantum = flying_itself(
                    limiter.enabled, limiter.active, st.flight.settings.ifcs_esp.active, fresh.annun.get("QTM"))
            self._log_flight_state(fresh, st)
            if fresh.ship != self._moves_ship:
                self._moves_ship, self._moves_seen = fresh.ship, set()
                self._moves_first = {}
            for part in ("vtol", "transform"):       # (the same goes for a ship that doesn't transform)
                value = getattr(fresh, part)
                if self._moves_first.get(part) is None:
                    self._moves_first[part] = value          # the first thing it says, whenever that comes
                elif value is not None and value != self._moves_first[part]:
                    self._moves_seen.add(part)
                if part not in self._moves_seen:
                    setattr(fresh, part, None)
        if act is not None:
            if act.HasField("environment"):
                fresh.breathable = act.environment.breathable_atmosphere
                fresh.ext_temp = act.environment.external_temperature
            if act.HasField("vitals") and act.vitals.HasField("health") and act.vitals.health.max:
                fresh.health = act.vitals.health.current / act.vitals.health.max
            if act.HasField("vitals") and act.vitals.HasField("oxygen") and act.vitals.oxygen.max:
                fresh.oxygen = act.vitals.oxygen.current / act.vitals.oxygen.max
        # The game doesn't report NAV or SCM mode. But its quantum drive light is NOMINAL in NAV and OFF in
        # SCM, and the shields switch with it (all 5 switches recorded in a Paladin on 2026-11-30). Any other
        # state could be a fault in either mode, so it doesn't count: a real shield problem must still show.
        if fresh.annun.get("QTM") == "NOMINAL":
            self._nav_left = NAV_HOLD_S
        elif fresh.annun:
            self._nav_left = max(0.0, self._nav_left - dt)
        else:
            self._nav_left = 0.0         # not in a ship
        fresh.nav = self._nav_left > 0
        if fresh.quantum:
            self._jump_left = JUMP_HOLD_S
        else:
            self._jump_left = max(0.0, self._jump_left - dt) if fresh.ship else 0.0
        fresh.quantum = self._jump_left > 0
        if fresh.taken_over:
            self._taken_left = JUMP_HOLD_S
        else:
            self._taken_left = max(0.0, self._taken_left - dt) if fresh.ship else 0.0
        fresh.taken_over = self._taken_left > 0
        self.__dict__.update(fresh.__dict__)

    def _log_flight_state(self, fresh, st):
        """Log what the game says about jumps, thrusters and shields whenever it changes, so odd warnings can
        be explained afterwards. Ship data only."""
        s = st.flight.settings
        state = (fresh.ship, f"jump: {'yes' if fresh.quantum else 'no'}",
                 f"the game flying it: {'yes' if fresh.taken_over else 'no'}",
                 f"thrusters {_on_off(fresh.power.get('THR'))}, light {fresh.annun.get('THR')}",
                 f"shields {_on_off(fresh.power.get('SHLD'))}",
                 f"quantum drive light {fresh.annun.get('QTM')}",
                 f"ESP {_on_off(s.ifcs_esp.enabled)}/{_on_off(s.ifcs_esp.active)}",
                 f"limiter {_on_off(s.ifcs_speed_limiter.enabled)}/{_on_off(s.ifcs_speed_limiter.active)} (setting/now)")
        if state != self._logged:
            self._logged = state
            log.info("flight state: %s", ", ".join(str(x) for x in state))
