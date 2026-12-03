"""The editor's live preview: the app's own drawing code, with a made-up ship.

It can't send keys (the key sender is replaced by one that only writes down what it's asked to send). It has no
window, and doesn't use game controllers, the MFD's screen or lights, Star Citizen's files or telemetry, or the
internet. It never saves settings. Everything here must be called from one thread."""
import base64
import copy
import io
import logging
import math
import os
import time
import types
from collections import deque

os.environ["SDL_VIDEODRIVER"] = "dummy"      # no window: this must come before the app is loaded
import pygame  # noqa: E402

from . import app as app_mod, config, crt as crt_mod, effects as fx_mod, layout, pages, panel as panels, styles, widgets, wizard  # noqa: E402
from .render import apply_glow, inner_anchor, inner_edge_point, osb_anchor, osb_edge_point  # noqa: E402
from .telemetry import ShipData  # noqa: E402

log = logging.getLogger("scmfd.preview")
MOVE_S = 3.0           # how long the made-up ship's gear and VTOL take to move
MAX_DOWN_S = 10.0      # let go of a button if the browser never says it was released
SYSTEMS = ("PWR", "THR", "WPN", "SHLD", "COOL", "RADR", "LIFE", "GRAV", "EMIT")
POWER_OF = {"weapons": ("WPN",), "engines": ("THR",), "shields": ("SHLD", "EMIT")}
NORMAL_LIGHTS = {name: "NOMINAL" for name in ("PWR", "WPN", "THR", "SHLD", "COOL", "RADR")}
SWITCHES = ("lights", "light_amp", "doors_locked", "doors_open", "staggered_fire", "landed")


def _never(*args, **kwargs):
    """Stands in for saving settings."""


class Recorder:
    """Stands in for the key sender. It writes down what it's asked to send, and nothing is sent."""
    def __init__(self):
        self.events, self.held = [], []

    def send(self, keys):
        self.events.append(("sends", list(keys)))

    def hold(self, keys, ok=None):
        self.held = list(keys)
        self.events.append(("holds", list(keys)))

    def release(self):
        self.events.append(("lets go of", self.held))
        self.held = []

    def close(self, timeout=0):
        pass


class Zone:
    """Stands in for the Game.log reader."""
    path, running = "Game.log", True

    def __init__(self):
        self.now = types.SimpleNamespace(jurisdiction="UEE", armistice=False, monitored=True, region="US EAST",
                                         joined_at=time.time() - 5000, quit=False)

    def state(self):
        return self.now


class MadeUpShip(ShipData):
    """Telemetry for a ship that doesn't exist. Buttons with a status light switch its systems on and off."""
    source, live = "TLM", True

    def __init__(self):
        super().__init__()
        self.moving = {}       # "gear" or "vtol" -> seconds left
        self.reset()

    def reset(self):
        self.ship, self.locomotion, self.on_foot, self.live, self.source = "RSI ZEUS CL", "SEATED", False, True, "TLM"
        self.landed, self.breathable, self.ext_temp, self.nav, self.quantum = False, False, -52.0, False, False
        self.taken_over = False
        self.gear = self.vtol = self.transform = "RETRACTED"
        self.eject_seats = self.ship_alias = None          # nothing from the ship list
        self.lights = self.light_amp = self.staggered_fire = False
        self.doors_locked, self.doors_open = True, False        # flying: closed and locked
        self.annun = dict(NORMAL_LIGHTS)
        self.ifcs = {"CPLD": True, "ESP": True, "GSAFE": False, "LIMIT": False, "PROX": False}
        self.power = {k: True for k in SYSTEMS}
        self.heading, self.speed, self.vsi, self.g, self.boost = 47.0, 212.0, -4.0, (1.2, 3.0), (False, 0.8)
        self.h2, self.health, self.oxygen = 0.76, 1.0, 0.92
        self.moving.clear()

    def move(self, part, down):
        setattr(self, part, "DEPLOYING" if down else "RETRACTING")
        self.moving[part] = MOVE_S

    def toggle(self, state):
        """What the game would do when this button's key is pressed."""
        if state in ("gear", "vtol", "transform"):
            self.move(state, not self.state_of(state))
        elif state in POWER_OF:
            on = not self.state_of(state)
            self.power.update({k: on for k in POWER_OF[state]})
        elif state == "flight_ready":
            self.power.update({k: True for k in SYSTEMS})       # it only ever turns things on
        elif state == "power_all":
            on = not self.state_of(state)
            self.power.update({k: on for k in SYSTEMS})
        elif state in SWITCHES:
            setattr(self, state, not getattr(self, state))

    def update(self, dt):
        if self.heading is not None:
            self.heading = (self.heading + 3.0 * dt) % 360       # turning slowly
        for part in list(self.moving):
            self.moving[part] -= dt
            if self.moving[part] <= 0:
                del self.moving[part]
                setattr(self, part, "DEPLOYED" if getattr(self, part) == "DEPLOYING" else "RETRACTED")


# id -> (title, needs a button with this, or "")
SITUATIONS = {
    "flying": ("Flying", ""),
    "gear": ("Gear moving", "gear"),
    "vtol": ("VTOL moving", "vtol"),
    "landed": ("Landed", ""),
    "second_press": ("Second press", "off"),
    "turrets": ("Turret menu", "menu"),
    "eject": ("Eject", "always"),
    "hit": ("HIT", ""),
    "missile": ("Missile", ""),
    "warnings": ("Warnings", ""),
    "powered_down": ("Powered down", ""),
    "nav": ("NAV mode", ""),
    "quantum": ("Quantum travel", ""),
    "on_foot": ("On foot", ""),
    "seat": ("Sitting down", ""),
    "ship_power": ("Ship power", ""),
    "death": ("Death", ""),
    "hangar": ("Hangar closing", ""),
    "inactive": ("Game not active", ""),
    "startup": ("Startup animation", ""),
    "closing": ("Star Citizen closes", ""),
}


class Preview:
    def __init__(self, panel, cfg=None, state=None, panel_id=None):
        """panel_id: which of your panels this is, for buttons that open one."""
        logging.getLogger("scmfd.pages").setLevel(logging.WARNING)      # it logs "sent", but nothing is
        logging.getLogger("scmfd.effects").setLevel(logging.WARNING)    # ...and every effect, each time round
        for module in (app_mod, pages, wizard, config, panels):
            module.save_config = _never
        app_mod.save_state = config.save_state = _never
        cfg = copy.deepcopy(cfg) if cfg is not None else config._merge(config.DEFAULTS, {})
        cfg["gamelog"]["enabled"] = cfg["telemetry"]["enabled"] = False      # both are made up instead
        cfg["display"]["viewport"] = cfg["display"].get("viewport")
        panels.apply(panel, cfg)
        self.keys = Recorder()
        self.active = "starcitizen.exe"
        pages.keys.foreground_exe = lambda: self.active       # never looks at which window is really active
        args = types.SimpleNamespace(snapshot="editor", window=False, map=False, list=False, verbose=False, editor=True)
        self.app = app_mod.App(args, cfg=cfg, keys=self.keys)
        self.app.start()
        self.app.show_hidden_area = False
        self.app.tel, self.app.gamelog = MadeUpShip(), Zone()
        self.app.stopwatch = app_mod.Stopwatch(seconds=83.0)
        self.ship = self.app.tel
        state = state if isinstance(state, dict) else {}
        self.defaults = {"glow": self._number(state.get("glow"), 1.0, 0.0, app_mod.GLOW_MAX),
                         "brightness": self._number(state.get("brt"), 1.0, 0.05, 1.0)}
        self.app.glow, self.app.brt = self.defaults["glow"], self.defaults["brightness"]
        self.hangar = {"online": False, "minutes": 47.5, "lights": ["green"] * 2 + ["red"] * 3}
        if self.app.hangar is not None:
            self.app.hangar.state = self._hangar_state
        self.app.goto("SHIP", remember=False)
        self.page = self.app.page
        self.panel = panel
        self.app.panel_id = panel_id
        self.app.open_panel = self._open_panel
        self.name_of = lambda panel_id: None       # the editor replaces these two
        self.on_open = lambda panel_id: None       # (you opened a panel with one of its buttons)
        self.situation, self.demo = "flying", None
        self.steps, self.step_no, self.step_left, self.text = [], 0, 0.0, ""
        self.down = {}                    # button held down -> for how long
        self.yours = False                # was the last press yours, or part of what's playing?
        self.sent = deque(maxlen=30)      # newest first
        self.sent_count = 0
        self.frame, self.frame_no = None, 0
        self._sample = None
        self.show("flying")

    @staticmethod
    def _number(value, default, low, high):
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            return default
        return max(low, min(high, float(value)))

    def _hangar_state(self, now=None):
        h = self.hangar
        left = h["minutes"] * 60
        now = time.time() if now is None else now
        return {"online": h["online"], "remaining_s": left, "lights": list(h["lights"]), "next_change": now + left}

    # ---- changes from the editor -------------------------------------------------
    def set_panel(self, panel):
        """Show a changed panel straight away. Whatever's playing carries on."""
        self.panel = panel
        self.app.use_panel(panel)
        if self.demo is not None and self.demo not in panel["buttons"]:
            self.show("flying")
        elif self.demo is None and not self.can_show(self.situation):
            self.show("flying")

    def switch_panel(self, panel_id, panel, popup=""):
        """Show a different panel, exactly as the MFD would: nothing carries over, and its buttons do nothing for
        a moment. The made-up ship stays as it is, unless something was playing."""
        self.let_go()
        app = self.app
        self.page.forget()
        self.keys.events.clear()
        app.osb_flash = app.inner_flash = (0, -1.0)
        app.panel_guard = app.t + app_mod.PANEL_GUARD_S
        app.panel_id = panel_id
        playing = self.demo is not None or len(self.steps) > 1
        if self.demo is not None:
            self.situation = "flying"
        self.set_panel(panel)
        if playing:
            self.show(self.situation)
        app.popup = None
        if popup:
            app.popup_text(popup)

    def _open_panel(self, panel_id):
        """A button that opens a panel. In "Show it", it only says which one."""
        name = self.name_of(panel_id)
        if name is None:
            self.app.popup_text("PANEL NOT FOUND" if panel_id else "NO PANEL CHOSEN")
        elif self.yours:
            self.on_open(panel_id)
        else:
            self.app.popup_text(name)

    def view(self, glow=None, brightness=None):
        self.app.glow = self._number(glow, self.app.glow, 0.0, app_mod.GLOW_MAX)
        self.app.brt = self._number(brightness, self.app.brt, 0.05, 1.0)

    def _find(self, kind):
        """The first button for a situation, or None."""
        for key, b in self.panel["buttons"].items():
            if kind in ("gear", "vtol") and b.get("state") == kind:
                return key
            if kind == "off" and b.get("confirm") == "off" and b.get("state") in POWER_OF and b["keys"]:
                return key
            if kind == "always" and b.get("confirm") is True and b["keys"]:
                return key
            if kind == "menu" and all(b.get("choices") or [""]):
                return key
        return None

    def can_show(self, name):
        return name in SITUATIONS and (not SITUATIONS[name][1] or self._find(SITUATIONS[name][1]) is not None)

    # ---- buttons -------------------------------------------------------------------
    @staticmethod
    def _action(key):
        return f"inner{key[1:]}" if key.startswith("i") else f"osb{key}"

    def press(self, key, down=True, yours=False):
        """Press or release a button, exactly as the MFD would. Nothing is sent. Only your presses are listed."""
        if key == "18":
            if not self.app._misl_button() and key not in self.down:
                return     # MENU would leave the panel. During a missile warning it's MISL CLR, which works here
        elif pages.ShipPage.button_id(key) is None:
            return
        if down:
            if key in self.down:
                return
            self.down[key] = 0.0
            self.yours = yours
            self.app.held.add(self._action(key))
            self.app.do_action(self._action(key), True)
            self._collect(key)
        elif key in self.down:
            del self.down[key]
            self.app.held.discard(self._action(key))
            self.app.do_action(self._action(key), False)
            self.page.update(0.0)      # notices straight away that it was let go
            self._collect(key)

    def tap(self, key):
        self.press(key)
        self.press(key, False)

    def let_go(self):
        for key in list(self.down):
            self.press(key, False)

    def _collect(self, key=None):
        """Write down what would have been sent, and let the made-up ship react."""
        events, self.keys.events = self.keys.events, []
        for what, parsed in events:
            b = self.panel["buttons"].get(key or "", {})
            if self.yours:
                self.sent.appendleft({"what": what, "keys": panels.pretty_sent(parsed), "button": key or "",
                                      "name": panels.title(key, b) if b else ""})
                self.sent_count += 1
            if what == "sends" and b.get("state"):
                self.ship.toggle(b["state"])

    # ---- situations ------------------------------------------------------------------
    def _base(self):
        self.let_go()
        self.app.crt.stop()
        self.app.crt_off.stop()
        self.app.crt_down.stop()
        self.app.power.set(True, self.app.clock())       # (the last situation may have been the MFD turning off)
        self.ship.reset()
        self.active = "starcitizen.exe"
        zone = self.app.gamelog.now
        zone.jurisdiction, zone.armistice, zone.monitored = "UEE", False, True
        self.hangar = {"online": False, "minutes": 47.5, "lights": ["green"] * 2 + ["red"] * 3}
        app, page = self.app, self.page
        if app.page is not page:
            app.goto("SHIP", remember=False)
        page.on_leave()                        # clears prompts, menus and held buttons
        page.switched_on, page.note = {}, ("", "fg", -1.0)
        app.popup, app.hit_until, app.misl_ignored, app.misl_preview_until = None, -1.0, False, -1.0
        app.hit_at, app.hit_test_until, app._hit_lit = -99.0, -1.0, False
        app.signal_lost_until, app._eject_watch = -1.0, None    # an eject never carries into another situation
        app.fx.reset()                                          # ...and nor does any other effect
        app.situation.reset()
        app.osb_flash = app.inner_flash = (0, -1.0)
        page.fg_ok, page._next_fg = True, -1.0
        self.keys.events.clear()

    def show(self, name):
        """Show a situation. The ones with more than one step repeat until you choose another."""
        if not self.can_show(name):
            return False
        self.situation, self.demo = name, None
        self._base()
        self._start(getattr(self, f"_steps_{name}")())
        return True

    def show_button(self, key):
        """Show what one button does."""
        if key not in self.panel["buttons"]:
            return False
        self.demo = key
        self._base()
        self._start(self._steps_button(key, self.panel["buttons"][key]))
        return True

    def _start(self, steps):
        self.steps, self.step_no = steps, -1
        self._next_step()

    def _next_step(self):
        self.step_no = (self.step_no + 1) % len(self.steps)
        self.step_left, self.text, change = self.steps[self.step_no]
        if change is not None:
            change()

    @staticmethod
    def _still(text="", change=None):
        return [(math.inf, text, change)]

    def _steps_flying(self):
        return self._still()

    def _moving(self, part, name, up, down):
        ship = self.ship
        return [(1.4, f"{name}: {up}", None),
                (MOVE_S, f"{name}: moving, so it blinks", lambda: ship.move(part, True)),
                (2.0, f"{name}: {down}, so it's lit", None),
                (MOVE_S, f"{name}: moving, so it blinks", lambda: ship.move(part, False))]

    def _steps_gear(self):
        return self._moving("gear", "Gear", "up", "down")

    def _steps_vtol(self):
        return self._moving("vtol", "VTOL", "off", "on")

    def _steps_landed(self):
        def change():
            self.ship.landed, self.ship.breathable, self.ship.ext_temp, self.ship.gear = True, True, 21.0, "DEPLOYED"
            zone = self.app.gamelog.now
            zone.jurisdiction, zone.armistice = "CRUSADER INDUSTRIES", True
        return self._still("", change)

    def _steps_second_press(self):
        key = self._find("off")
        return [(1.0, "On", None),
                (2.2, "One press: it waits for another", lambda: self.tap(key)),
                (1.6, "No second press, so nothing is sent", None),
                (0.8, "One press...", lambda: self.tap(key)),
                (2.0, "...and a second turns it off", lambda: self.tap(key)),
                (2.4, "One press turns it back on", lambda: self.tap(key))]

    def _steps_eject(self):
        key = self._find("always")
        return [(1.0, "Ready", self._sit_down),
                (2.2, "One press: a big warning, and it waits", lambda: self.tap(key)),
                (2.0, "No second press, so nothing is sent", None),
                (0.8, "One press...", lambda: self.tap(key)),
                (1.2, "...and a second sends it", lambda: self.tap(key)),
                (app_mod.SIGNAL_LOST_S + 0.7, "The game says you've left the ship: SIGNAL LOST, unless it's off in Settings",
                 self._leave_ship)]

    def _leave_ship(self):
        """What the game reports once you've ejected: out of your seat, in EVA."""
        self.ship.ship, self.ship.locomotion, self.ship.on_foot = None, "EVA", True

    def _sit_down(self):
        """Back in your seat, so the next time round ejects again."""
        self.ship.reset()
        self.app.signal_lost_until, self.app._eject_watch = -1.0, None

    def _steps_turrets(self):
        key = self._find("menu")
        count = len(self.panel["buttons"][key]["choices"])
        steps = [(1.2, "Ready", None), (0.7, "First press: the menu opens on 1", lambda: self.tap(key))]
        steps += [(0.7, f"Next press: {n}", lambda: self.tap(key)) for n in range(2, count + 1)]
        steps.append((self.page.choose_s + 0.1, "Another press goes back to 1. Now it waits...", lambda: self.tap(key)))
        return steps + [(2.0, "...and only that one is sent", None)]

    def _steps_hit(self):
        def light(on):
            self.ship.annun = dict(NORMAL_LIGHTS, **({"HIT": "MAJOR_FLASHING"} if on else {}))
        if self.app.alert_styles["hit"] == "blink":
            return [(2.5, "HIT light on", lambda: light(True)),
                    (app_mod.HIT_HOLD_S, f"HIT light off: the border stays for {app_mod.HIT_HOLD_S:g} seconds", lambda: light(False)),
                    (1.2, "Over", None)]
        return [(3.0, "HIT light on: it flashes again for as long as the light stays on", lambda: light(True)),
                (1.5, "HIT light off", lambda: light(False))]

    def use_alerts(self, styles):
        """Show HIT and missile alerts in these styles from now on (the Settings tab's choices, as you make them).
        Anything that isn't a style is left as it was."""
        if isinstance(styles, dict):
            for kind, known in app_mod.alerts.STYLES.items():
                if isinstance(styles.get(kind), str) and styles[kind] in known:
                    self.app.alert_styles[kind] = styles[kind]

    def _steps_missile(self):
        def change():
            self.ship.annun = dict(NORMAL_LIGHTS, MISL="MAJOR_FLASHING")
        return self._still("Try MISL CLR: it's on MENU's button until the warning is cleared", change)

    def _steps_warnings(self):
        def change():
            ship = self.ship
            ship.annun = dict(NORMAL_LIGHTS, WPN="MINOR_ON", COOL="MAJOR_FLASHING")
            ship.power.update(SHLD=False, EMIT=False, RADR=False)
            ship.ifcs.update(CPLD=False, LIMIT=True)
        return self._still("", change)

    def _steps_powered_down(self):
        return self._still("", lambda: self.ship.power.update({k: False for k in SYSTEMS}))

    def _steps_nav(self):
        def change():
            self.ship.nav = True
            self.ship.power.update(SHLD=False, EMIT=False)
        return self._still("The game turns the shields off, so there's no SHLD OFF warning", change)

    def _steps_quantum(self):
        def change():
            ship = self.ship
            ship.quantum, ship.gear, ship.annun = True, "RETRACTING", dict(NORMAL_LIGHTS, THR="MAJOR_ON")
            ship.ifcs.update(ESP=False, LIMIT=True)
        return self._still("GEAR doesn't blink, and there are no thruster warnings", change)

    def _steps_on_foot(self):
        def change():
            ship = self.ship
            ship.ship, ship.locomotion, ship.on_foot, ship.power, ship.ifcs = None, "ON_FOOT", True, {}, {}
            ship.gear = ship.vtol = None
            ship.heading = ship.speed = ship.vsi = ship.g = ship.boost = ship.h2 = None
            ship.health, ship.oxygen = 0.64, 0.28
        return self._still("Ship buttons are dimmed", change)

    def _steps_hangar(self):
        def change():
            self.hangar = {"online": True, "minutes": 29.9, "lights": ["green"] * 2 + ["empty"] * 3}
        return self._still("The timer turns amber for the last 30 minutes", change)

    def _steps_inactive(self):
        def change():
            self.active = "notepad.exe"
        return self._still("Buttons never send keys to other programs, and they dim", change)

    def _steps_seat(self):
        def stand():
            ship = self.ship
            ship.ship, ship.locomotion, ship.on_foot, ship.crew_role = None, "ON_FOOT", True, None

        def sit():
            ship = self.ship
            ship.ship, ship.locomotion, ship.on_foot, ship.crew_role = "RSI ZEUS CL", "SEATED", False, "PILOT"
        lasts = fx_mod.LINK_BANNER[self.app.fx.link_style] + 0.8
        return [(1.4, "On foot", stand),
                (lasts, "You sit down: DATA LINK, and the buttons come in. Unless it's off in Settings", sit),
                (2.0, "You get up: the buttons flicker as the link drops", stand)]

    def use_link(self, style):
        """Show sitting down in this style from now on (the Settings tab's choice, as you make it). Anything that
        isn't a style is left as it was."""
        if isinstance(style, str) and style in fx_mod.LINK_STYLES:
            self.app.cfg.setdefault("effects", {})["link_style"] = style

    def _steps_ship_power(self):
        def power(on):
            self.ship.power.update({k: on for k in SYSTEMS})
        return [(1.0, "Ready", lambda: power(True)),
                (2.4, "The ship's power goes off: the picture collapses. Unless it's off in Settings", lambda: power(False)),
                (2.6, "Back on: it warms up", lambda: power(True))]

    def _steps_death(self):
        fx = self.app.fx
        return [(1.0, "Flying", None),
                (fx_mod.DEAD_STATIC_S + 1.8, "You die: static, then dim until you respawn. Unless it's off in Settings",
                 lambda: fx.event("ACTOR_DEAD", "the preview")),
                (2.6, "You respawn: it warms up", lambda: fx.event("ACTOR_RESPAWN", "the preview"))]

    def _steps_startup(self):
        def play():
            self.app.crt.start(0.0)
        return [(4.0, "It plays when the MFD turns on, and at Star Citizen's menu", play)]

    def use_power_down(self, on):
        """Show Star Citizen closing as the Settings tab's choice has it from now on. Anything else is left as it was."""
        if isinstance(on, bool):
            self.app.power.down_on_close = on

    def _steps_closing(self):
        app = self.app

        def power(on):
            app.power.set(on, app.clock())
        if not app.power.down_on_close:
            return [(1.5, "Still running", lambda: power(True)),
                    (2.5, "Closed: the MFD stays on for the minutes chosen in Settings...", None),
                    (2.0, "...then it turns off", lambda: power(False))]
        return [(1.5, "Still running", lambda: power(True)),
                (crt_mod.POWER_DOWN_S, "Closed: the picture collapses. Unless it's off in Settings", app.crt_down.start),
                (2.0, "Then the MFD is off, until you press one of its buttons or the game starts again", lambda: power(False))]

    def _steps_button(self, key, b):
        """What this button does, based on its type and status light."""
        state, ship = b.get("state"), self.ship
        missing = any(not c for c in panels.combos(b))
        if b.get("action") == "stopwatch":
            watch = self.app.stopwatch

            def restart():
                watch.reset()

            return [(0.6, "Ready", restart), (3.2, "A press starts it", lambda: self.tap(key)),
                    (2.0, "Another press stops it", lambda: self.tap(key)),
                    (2.0, "Keep it down for a second to reset it", lambda: self.press(key)),
                    (1.0, "Reset", lambda: self.press(key, False))]
        if "open" in b:
            name = self.name_of(b["open"])
            return [(0.8, "Ready", None), (2.2, f"Pressed: it opens {name}" if name else "It doesn't have a panel to open yet"
                                           if not b["open"] else "Its panel has been deleted", lambda: self.tap(key))]
        if b.get("in_game"):
            return [(1.5, "The game reads this button itself", lambda: self.tap(key)), (1.0, "", None)]
        if missing:
            return [(2.0, "It has no key yet, so nothing is sent", lambda: self.tap(key)), (1.0, "", None)]
        if "choices" in b:
            count = len(b["choices"])
            steps = [(1.0, "Ready", None), (0.7, "First press: the menu opens on 1", lambda: self.tap(key))]
            steps += [(0.7, f"Next press: {n}", lambda: self.tap(key)) for n in range(2, count + 1)]
            return steps + [(self.page.choose_s + 1.5, "When the bar runs out, that one is sent", None)]
        if b.get("hold") and b.get("hold_alone"):
            moves = state in ("gear", "vtol", "transform")
            return [(1.0, "Ready", None),
                    (MOVE_S if moves else 1.6, "A tap sends its keys when you let go" + (": it blinks while it moves" if moves else ""),
                     lambda: self.tap(key)),
                    (2.2, "Kept down, its keys are held instead, with no tap first", lambda: self.press(key)),
                    (1.2, "Let go", lambda: self.press(key, False))]
        if b.get("hold"):
            return [(0.8, "Ready", None), (1.6, "A tap sends its keys once", lambda: self.tap(key)),
                    (2.0, "Keep it down, and its keys are held down too", lambda: self.press(key)),
                    (1.2, "Let go", lambda: self.press(key, False))]
        if b.get("confirm") is True:
            return [(1.0, "Ready", None), (1.0, "One press: it waits for another", lambda: self.tap(key)),
                    (2.5, "The second press sends its keys", lambda: self.tap(key))]
        if b.get("confirm") == "off" and state in POWER_OF:
            return [(1.0, "On", None), (1.0, "To turn it off, one press...", lambda: self.tap(key)),
                    (2.4, "...then a second", lambda: self.tap(key)),
                    (2.4, "To turn it on, just one press", lambda: self.tap(key))]
        if b.get("confirm") == "off":
            return [(1.0, "Ready", None), (1.0, "One press: it waits for another", lambda: self.tap(key)),
                    (2.4, "The second press sends its keys", lambda: self.tap(key))]
        if state in ("gear", "vtol", "transform"):
            down, up = ("down", "up") if state == "gear" else ("on", "off") if state == "vtol" else ("deployed", "retracted")
            return [(1.2, up.capitalize(), None), (MOVE_S, "Pressed: it blinks while it moves", lambda: self.tap(key)),
                    (1.8, f"{down.capitalize()}, so it's lit", None),
                    (MOVE_S, "Pressed again: it blinks while it moves", lambda: self.tap(key))]
        if state == "flight_ready":
            return [(1.2, "Thrusters off", lambda: ship.power.update(THR=False)),
                    (2.4, "Pressed: everything is on, so it's lit", lambda: self.tap(key))]
        if state in ("power_all", *POWER_OF):
            return [(1.4, "On, so it's lit", None), (2.0, "Pressed: off", lambda: self.tap(key)),
                    (2.0, "Pressed: on again", lambda: self.tap(key))]
        if state:
            return [(1.2, "Off", lambda: setattr(ship, state, False) if state in SWITCHES else None),
                    (2.0, "Pressed: on, so it's lit", lambda: self.tap(key)),
                    (1.6, "Pressed: off again", lambda: self.tap(key))]
        return [(0.8, "Ready", None), (2.2, "Pressed: its keys are sent", lambda: self.tap(key))]

    # ---- frames ------------------------------------------------------------------------
    def tick(self, dt):
        """Move on by dt seconds and draw. True if there's something new to show."""
        pygame.event.clear()
        left = min(max(dt, 0.0), 0.25)
        while left > 1e-9:
            part = min(left, 0.05)
            left -= part
            if self.step_left != math.inf:
                self.step_left -= part
                if self.step_left <= 0:
                    self._next_step()
            for key in list(self.down):
                self.down[key] += part
                if self.down[key] > MAX_DOWN_S:
                    self.press(key, False)
            menu = self.page.choosing[0] if self.page.choosing is not None else None
            held = self.page.hold[0] if self.page.hold is not None else None
            self.app.update(part)
            source = menu if menu is not None else held
            self._collect(None if source is None else str(source))
        return self.draw()

    def draw(self):
        app = self.app
        app.render()
        image = pygame.image.tobytes(app.panel.subsurface(self.area()), "RGBA")
        if image == self.frame:
            return False
        self.frame = image
        self.frame_no += 1
        return True

    def area(self):
        x, y, size = self.app.viewport()
        return pygame.Rect(x, y, size, size)

    def status(self):
        return {"situation": self.situation, "demo": self.demo, "text": self.text, "sent": list(self.sent),
                "sent_count": self.sent_count, "down": sorted(self.down), "playing": len(self.steps) > 1,
                "glow": self.app.glow, "brightness": self.app.brt}

    # ---- where things are ----------------------------------------------------------------
    def places(self):
        """Where each physical button is, as fractions of the visible square: key -> (x, y, side)."""
        lay = self.app.osb_layout()
        out = {str(n): osb_edge_point(n, 1.0, lay) for n in range(1, 21)}
        out.update({f"i{i}": inner_edge_point(i, 1.0, lay) for i in range(1, 17)})
        return out

    def labels(self):
        """Each label's box, as fractions of the visible square (x, y, width, height), and any that don't fit."""
        app, p = self.app, self.app.paint
        S = app.viewport()[2]
        p.scale = S / 768
        lay, inset, size = app.osb_layout(), app.cfg["osb"]["inset"] * S / 768, app.cfg["osb"]["font_size"]
        slider = self.page.slider_parts(S)
        rects, sides = {}, {}
        for key, text in [(k, b["label"]) for k, b in self.panel["buttons"].items()] + [("18", "MENU")]:
            black = key.startswith("i")
            n = int(key[1:] if black else key)
            x, y, anchor = (inner_anchor if black else osb_anchor)(n, S, lay, inset)
            side = (inner_edge_point if black else osb_edge_point)(n, S, lay)[2]
            if text in ("+", "-"):
                look = self.page.symbol_style(key if black else n)
                w, h = {"boxed": (38, 30), "circled": (34, 34), "soft_keys": (38, 32),
                        "bent_arrows": (24, 42)}.get(look, (24, 20))
                w, h = p.px(w), p.px(h)
                if look == "words":
                    w, h = p.measure("INC", size)
            else:
                w, h = p.measure(text or " ", size)
            r = pygame.Rect(0, 0, w, h)
            setattr(r, anchor, (round(x), round(y)))
            if slider.get(key if black else n) == "middle":
                r.move_ip(styles.INWARD[side][0] * p.px(styles.SLIDER_SHIFT), 0)
            rects[key], sides[key] = r.inflate(p.px(12), 0), side
        notes = []
        names = {k: panels.title(k, b) for k, b in self.panel["buttons"].items()} | {"18": "MENU"}
        twice = {t for t in names.values() if list(names.values()).count(t) > 1}
        names = {k: f"{t} ({panels.place(k)})" if t in twice else t for k, t in names.items()}
        order = list(rects)
        for i, a in enumerate(order):
            for b in order[i + 1:]:
                if rects[a].colliderect(rects[b]):
                    where = b if b != "18" else a
                    notes.append({"where": f"button {where}", "text": f"{names[a]} and {names[b]} overlap."})
            r = rects[a]
            if sides[a] in "LR" and max(r.right if sides[a] == "L" else 0, S - r.left if sides[a] == "R" else 0) > S * 0.19:
                notes.append({"where": f"button {a}", "text": f"{names[a]} may run into the middle. Try shorter words, or two lines."})
        for _, _, item, top, bottom in layout.arrange_all(self.panel["widgets"]):
            width = layout.size_of(item)[1]
            box = pygame.Rect(round(S * (0.5 - width / 2)), round(S * top), round(S * width), round(S * (bottom - top)))
            for key, r in rects.items():
                if sides[key] in "TB" and key != "18" and r.inflate(-p.px(12), -p.px(4)).colliderect(box):
                    notes.append({"where": f"button {key}", "text": f"{names[key]} runs into the {layout.KINDS[item['type']].title} "
                                                                    "widget. Try fewer lines, or move the widget."})
        return {k: [r.x / S, r.y / S, r.w / S, r.h / S] for k, r in rects.items()}, notes

    def widget_places(self):
        """Each widget's box, as fractions of the visible square."""
        return [{"area": area, "index": i, "type": item["type"],
                 "box": [0.5 - layout.size_of(item)[1] / 2, top, layout.size_of(item)[1], bottom - top]}
                for area, i, item, top, bottom in layout.arrange_all(self.panel["widgets"])]

    def widget_pictures(self):
        """A small picture of every widget, drawn by the app in the panel's own colors: {type: PNG as base64}."""
        app, p, out = self.app, self.app.paint, {}
        keep = app.tel, p.scale, list(app.soft_areas), app.stopwatch
        S = app.viewport()[2]
        try:
            app.tel, app.stopwatch = MadeUpShip(), app_mod.Stopwatch(seconds=83.0)
            app.tel.landed, app.tel.annun = True, {"WPN": "MINOR_ON", "COOL": "MAJOR_ON", "PWR": "NOMINAL", "THR": "NOMINAL"}
            app.tel.power["RADR"] = False
            for name, kind in layout.KINDS.items():
                item = layout.new(name)
                height, width = layout.size_of(item)
                image = pygame.Surface((S, S), 0, 32)
                p.scale = S / 768
                app.soft_areas.clear()
                widgets.DRAW[name](widgets.Spot(self.page, image, app.gamelog.now, item, "top", 0.4, 0.4 + height))
                apply_glow(image, self.defaults["glow"])
                for rect, level in app.soft_areas:
                    m = round(255 * level)
                    image.fill((m, m, m), rect, special_flags=pygame.BLEND_MULT)
                wide = max(width, 0.30)
                area = pygame.Rect(round(S * (0.5 - wide / 2)), round(S * 0.394), round(S * wide), round(S * (height + 0.012)))
                picture = io.BytesIO()
                pygame.image.save(image.subsurface(area), picture, "x.png")
                out[name] = base64.b64encode(picture.getvalue()).decode("ascii")
        finally:
            app.tel, p.scale, soft, app.stopwatch = keep
            app.soft_areas[:] = soft
        return out

    # ---- pictures of each style --------------------------------------------------------------
    SAMPLE = {"1": ("+", None), "i1": ("WPN", "weapons"), "2": ("-", None), "i2": ("GEAR", "gear"), "3": ("VTOL", "vtol")}

    def pictures(self, kind):
        """A small picture of every choice for one style, drawn by the app in the panel's own colors.
        Returns {choice: PNG as base64}."""
        app = self.app
        keep = app.page, app.style, app.tel, app.popup, app.glow, app.brt, app.hit_until, app.misl_alert
        own = {k: v for k, v in app.paint.colors.items() if k.startswith("button ")}
        app.fx.quiet = True             # whatever's playing doesn't get into the pictures
        buttons, groups = app.cfg["sc_keys"]["buttons"], app.cfg["ship_page"]["groups"]
        out = {}
        try:
            app.cfg["sc_keys"]["buttons"] = {k: {"label": text, "keys": "f1", **({"state": state} if state else {})}
                                             for k, (text, state) in self.SAMPLE.items()}
            app.cfg["ship_page"]["groups"] = [["1", "2"], ["i2", "3"]]
            page = pages.ShipPage(app)
            page.fg_ok, page.armed = True, (None, -9.0)
            app.page, app.tel, app.popup, app.hit_until, app.misl_alert = page, MadeUpShip(), None, -1.0, False
            app.glow, app.brt = self.defaults["glow"], 1.0
            S = app.viewport()[2]
            (_, top, _), (_, bottom, _) = osb_edge_point(1, S, app.osb_layout()), osb_edge_point(3, S, app.osb_layout())
            last = osb_edge_point(2, S, app.osb_layout())[1] if kind != "groups" else bottom
            area = pygame.Rect(0, round(top - 34 * S / 768), round(124 * S / 768), round(last - top + 68 * S / 768))
            if kind == "black_marks":        # a close-up of one green and one black button's marks
                area = pygame.Rect(0, round(top - 22 * S / 768), round(66 * S / 768),
                                   round(inner_edge_point(1, S, app.osb_layout())[1] - top + 44 * S / 768))
            for choice in styles.CHOICES[kind]:
                app.style = dict(keep[1], **{kind: choice})
                if kind == "black_marks":
                    app.style["marks"] = "upright"
                picture = io.BytesIO()
                image = app._draw_page(S).subsurface(area)
                if kind == "black_marks":
                    image = pygame.transform.scale_by(image, 2)
                pygame.image.save(image, picture, "x.png")
                out[choice] = base64.b64encode(picture.getvalue()).decode("ascii")
        finally:
            app.page, app.style, app.tel, app.popup, app.glow, app.brt, app.hit_until, app.misl_alert = keep
            app.cfg["sc_keys"]["buttons"], app.cfg["ship_page"]["groups"] = buttons, groups
            app.fx.quiet = False
            app.paint.colors.update(own)        # the sample page doesn't have the buttons' own colors
        return out

    def close(self):
        self.let_go()
        pygame.quit()
