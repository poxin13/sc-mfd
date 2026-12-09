"""Main application: borderless window on the MFD screen, MFD input -> actions,
render loop."""
import argparse
import ctypes
import json
import math
import random
import logging
import os
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
# Keep receiving MFD buttons while Star Citizen has focus.
os.environ.setdefault("SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS", "1")

import pygame  # noqa: E402

from . import __version__, alerts, checks, panel as panels, startup, styles, winmon  # noqa: E402
from .config import DATA, FROZEN, ROOT, load_config, load_state, program, save_config, save_state, switch_position  # noqa: E402
from .crt import CrtCollapse, CrtPowerDown, CrtStartup  # noqa: E402
from .effects import LINK_STYLES, NAMES as EFFECT_NAMES, Effects, level as fx_level  # noqa: E402
from .hw import InputManager, vidpid  # noqa: E402
from .keys import KeySender  # noqa: E402
from .hangar import HangarStatus  # noqa: E402
from .gamelog import GameLog  # noqa: E402
from .lights import Lights, percent_to_level  # noqa: E402
from .book import Book, panel_popup  # noqa: E402
from .mirror import Mirror, usable as editor_may_ask  # noqa: E402
from .pages import CalPage, HSIPage, MenuPage, ShipPage, SysPage, TestPage, norm_label  # noqa: E402
from .power import GameWatch, PowerRules, reached_menu  # noqa: E402
from .release import PAGE as RELEASE_PAGE, Releases  # noqa: E402
from .render import (BASE, BLACK_MARK_PX, EDGE_LINE_PX, MARK_PX, Painter, apply_glow, inner_anchor, inner_edge_point, osb_anchor,  # noqa: E402
                     osb_edge_point, osb_hit)
from .screen import Screen, find_screen  # noqa: E402
from .ships import ShipList  # noqa: E402
from .sctelemetry import GameTelemetry  # noqa: E402
from .situation import Situation, describe as describe_situation  # noqa: E402
from .sounds import KINDS as SOUND_KINDS, STYLES as SOUND_STYLES, VOLUMES as SOUND_VOLUMES, ButtonSounds  # noqa: E402
from .telemetry import LiveTelemetry  # noqa: E402
from .tray import SEPARATOR, Item, Tray  # noqa: E402
from .wizard import MapWizard  # noqa: E402

log = logging.getLogger("scmfd")
PID_PATH = DATA / "scmfd.pid"
ALREADY_RUNNING = 3     # exit code if an MFD app is already running
HELD_ACTIONS = {"power_off", "profile_1", "profile_2", "profile_3"}
# Started by hand without the MFD's screen: it waits in the tray, and says so if the screen isn't there after this long
NO_SCREEN_NOTICE_S = 5.0
# Windows has stopped the MFD's screen, almost always because DisplayLink's driver crashed
SCREEN_STOPPED_NOTICE = ("The MFD's screen has stopped working",
                         "Windows stopped it because DisplayLink's driver failed. Unplug the MFD's screen cable (not "
                         "the buttons' cable) and plug it back in. If that doesn't bring it back, restart the PC.")
SCREEN_STOPPED_STATUS = "The MFD's screen has stopped: unplug its cable and plug it back in"
NO_SCREEN_NOTICE = ("The MFD's screen isn't connected",
                    "SC MFD is running in the tray, and will use the screen as soon as it appears. Check that "
                    "DisplayLink's driver is installed and both of the MFD's USB cables are plugged in. "
                    "Click here to open the editor and its Setup list.")
ANIMATION_FPS = 60      # while the startup animation plays, so it's smooth
# While Windows sets up its displays (at sign-in, or after sleep, a replug or a display change), the MFD's
# backlight could come back on without the screen reporting it. So if the MFD should be off, it's told
# again this many seconds later.
OFF_AGAIN_S = (2, 5, 15)
MONITOR_CHECK_S = 3.0   # how often to make sure the window is still on the MFD screen
# Measured: the MFD's encoder sends a click at most every ~60 ms. Gaps below this
# (allowing for frame timing) mean the knob is being spun fast.
KNOB_FAST_GAP_S = 0.11
PANEL_GUARD_S = 0.25    # a panel's buttons do nothing for this long after it appears
GLOW_MAX, GLOW_STEP = 1.6, 0.2  # CONT rocker range for the phosphor glow
# DAY / NGT: button lights brighter / dimmer by this many percent; held down, it keeps going
LIGHT_STEP, LIGHT_HOLD_S, LIGHT_REPEAT_S = 10, 0.5, 0.15
# choices in the tray icon's menu (percent, then minutes)
LIGHT_CHOICES, OFF_AFTER_CHOICES, WAKE_CHOICES = (0, 10, 25, 50, 75, 100), (1, 5, 10, 15, 30, 60), (1, 5, 10, 15, 30)
FLASH_CHOICES = (25, 50, 75, 100)     # how bright the button lights flash during an alert, if you've chosen that
FADE_STEPS_HZ = 20                    # the missile fade changes the lights at most this often (each is a USB command)
REFUEL_NEWS_S = 60                    # REFUEL COMPLETE only for one this recent, not old ones already in Game.log
REFUEL_POPUP_S = 5.0                  # how long it stays up
CLOCKS = {"12h": "12-hour, such as 9:55 PM", "24h": "24-hour, such as 21:55"}
FLASH_PREVIEW_S = (1.5, 2.5)          # choosing a brightness shows it: HIT, then the missile fade
HIT_TEST_S = 2.0                      # a test of HIT is as if the game's HIT light were on this long
SIGNAL_LOST_S = 5.0                  # after an eject: SIGNAL LOST, this long (any button ends it sooner)
SHIPS_KEPT = 20                       # ships you've sat in, newest first, for the editor to suggest
EJECT_WATCH_S = 3.0                   # after EJECT is sent: how long the game has to say you've left the ship
#                                       (in game it said so within 0.7 s; any longer and getting up out of a seat
#                                       that can't eject could be taken for an eject)
SETTINGS_EVERY_S, SETTINGS_RESEND_S = 0.5, 5.0     # the editor's Settings tab: how often to check, and to tell it anyway
# Alert frames around the edge of every page
# frame, from the screen edge inward: (offset, thickness, brightness) at 768 px. A solid band, then
# gap/line/gap/line on black, each line dimmer: a retro stepped fade, 20 px in total.
FRAME_BANDS = ((0, 10, 1.0), (12, 3, 0.6), (17, 3, 0.3))
FRAME_PX = 20
# Popups (brightness and so on), as fractions of the visible square: left, top, right, bottom. On the SHIP
# page that's below the warnings, and above the exec hangar and the part hidden by the joystick.
POPUP_AREA = (0.19, 0.537, 0.81, 0.650)
# Keep flashing this long after the game's HIT light goes out. Hits closer together than this make one
# steady alert, instead of it stopping and starting through a fight.
HIT_HOLD_S = 1.5
# White is only for things waiting for your next press. Full glow makes filled boxes about 1.55 times brighter
# and thin parts (text, outlines, edge marks) 1.3-1.4 times, in step with the glow level. White is darkened by
# this much first, so it doesn't turn pure white at full glow or look grey (like an unavailable button) at none.
WHITE_GLOW = {"prompt": 0.38, "prompt_fill": 0.57}


def _whole(value, default, lowest, highest):
    """A whole number from a settings file, kept within its limits."""
    try:
        return max(lowest, min(highest, int(value)))
    except (TypeError, ValueError):
        return default


def _number(text, lowest, highest):
    """A whole number from a command, such as the 5 in "wake:5", or None if it isn't one within its limits."""
    return int(text) if isinstance(text, str) and text.isdigit() and len(text) <= 6 and lowest <= int(text) <= highest else None


def _on_off(value, now):
    """On or off, from a command: "on", "off", or nothing after the : to switch it over. Anything else leaves it."""
    return {"": not now, "on": True, "off": False}.get(value, now)


def _seconds(value, default, highest):
    """A time from a settings file, kept within its limits."""
    try:
        return max(0.0, min(highest, float(value)))
    except (TypeError, ValueError):
        return default


def _lit(state):
    return bool(state) and (state.startswith("MINOR") or state.startswith("MAJOR"))


class Stopwatch:
    """The stopwatch widget's time. It only runs on the MFD."""

    def __init__(self, clock=time.monotonic, seconds=0.0):
        self._clock, self._before, self._since = clock, seconds, None

    @property
    def running(self):
        return self._since is not None

    @property
    def seconds(self):
        return self._before + (self._clock() - self._since if self.running else 0.0)

    def toggle(self):
        if self.running:
            self._before, self._since = self.seconds, None
        else:
            self._since = self._clock()

    def reset(self):
        self._before, self._since = 0.0, None


class App:
    def __init__(self, args, cfg=None, keys=None, store=None):
        """cfg = settings to use instead of config.json. keys = what to use instead of the real key sender.
        store = where your panels are. Without one, the buttons come from cfg and there's only one panel."""
        self.args = args
        self.cfg = load_config(write_back=not args.snapshot) if cfg is None else cfg
        st = {} if args.snapshot else load_state()
        self.profile = switch_position(st)
        self.book = Book(store, st.get("panels")) if store is not None else None
        self.panel_id = self.panel_used = None      # the panel that's loaded, and what was in it
        self.panel_guard = -1.0
        if self.book is not None:
            self.panel_id = self.book.at(str(self.profile))
            self.panel_used = self.book.panels[self.panel_id]
            panels.apply(self.panel_used, self.cfg)
        self.style = styles.clean(self.cfg.get("style"))
        self.window_mode = bool(args.window)
        self.running = True
        self.t = 0.0
        self.brt = max(0.05, _seconds(st.get("brt", 1.0), 1.0, 1.0))
        self.off_switch = False
        try:
            self.glow = max(0.0, min(GLOW_MAX, float(st.get("glow", self.cfg["display"]["glow"]))))
        except (TypeError, ValueError):
            self.glow = 0.8
        self.clock = time.monotonic
        self.stopwatch = Stopwatch(lambda: self.clock())
        # real control of the MFD's screen and lights, and the tray icon: not in previews or snapshots
        self.hardware = not (args.snapshot or args.window)
        self.background = self.hardware and bool(getattr(args, "background", False))
        pcfg = self.cfg["power"]
        self.power = PowerRules(auto=self.hardware and pcfg.get("auto", True),
                                off_after_min=_whole(pcfg.get("off_after_min"), 5, 1, 1440),
                                wake_min=_whole(pcfg.get("wake_min"), 5, 1, 1440),
                                now=self.clock(), awake=not self.background,
                                down_on_close=pcfg.get("down_on_close", True) is not False)
        self.lights = _whole(st.get("lights"), 50, 0, 100)           # button lights, percent
        ships = st.get("ships") if isinstance(st.get("ships"), list) else []
        self.ships_seen = [s for s in ships if isinstance(s, str) and s][:SHIPS_KEPT]     # newest first
        flash = self.cfg["alert_lights"].get("flash")
        self.alert_flash = flash if flash in FLASH_CHOICES and type(flash) is int else 0     # percent, 0 = off
        self._flash_preview_at = -99.0
        # the screen's own backlight, if you've set it from the tray menu (None = leave it alone)
        self.backlight = None if st.get("backlight") is None else _whole(st["backlight"], None, 1, 100)
        self.game_watch = self.mfd_screen = self.mfd_lights = self.tray = None
        self.restore_on_exit = True      # wake the screen before closing, so it's never stuck off
        self._light_repeat = None        # [action, step, when to step again] while DAY / NGT is held
        self._mon_missing = False
        self._no_screen_notice_at = None     # started by hand without the MFD's screen: when to say so
        self._screen_problem = None          # Windows' problem code for the MFD's screen, while it has stopped it
        self._starts_with_windows = False
        self.signal_lost_until = -1.0    # SIGNAL LOST after an eject, until this time
        self._eject_watch = None         # after EJECT is sent: what to look for, to tell whether you really left
        self._settings_sent, self._settings_found, self._settings_at, self._settings_sent_at = None, 0, -99.0, -99.0
        self._gamelog_problem = ""       # why the Game.log chosen in the editor couldn't be used
        self._telemetry = (None, "")     # (switched on in Windows?, what happened when you switched it on)
        self._telemetry_at = -99.0
        self._next_tray = 0.0
        self.crt = CrtStartup()          # startup animation
        self.crt_off = CrtCollapse()     # the ship's power going off
        self.crt_down = CrtPowerDown()   # the MFD powering down as Star Citizen closes
        self._mfd_was_on = None          # None = the app has only just started
        self._ready_session = None       # the launch of Star Citizen that has reached its menu
        self._off_again = []             # when to send "off" again, see OFF_AGAIN_S
        self._knob_last, self._knob_dir = -9.0, 0
        pages_used = st.get("profile_pages") if isinstance(st.get("profile_pages"), dict) else {}
        self.profile_pages = {int(k): v for k, v in pages_used.items() if k in ("1", "2", "3") and isinstance(v, str)}
        self.popup = None
        self.osb_flash = (0, -1.0)
        self.inner_flash = (0, -1.0)
        self.hit_until = -1.0          # the HIT alert is up until then
        self.hit_at = -99.0            # when its latest pulse began (every style but blink: see alerts.py)
        self.hit_test_until, self._hit_lit = -1.0, False
        self.alert_styles = alerts.clean(self.cfg.get("alerts"))      # {"hit": style, "missile": style}
        self.misl_ignored = False      # missile warning cleared by the button
        self.misl_alert = False
        self.misl_preview_until = -1.0
        self.prev_page = None
        self.page = None
        self.sym = None
        self.soft_areas = []      # (rect, level) to dim after the glow, see soften()
        self.fx_boxes = []        # (rect, level): labels an effect dims, after the glow
        self._fx_mask = None
        self.mon = None
        self.hwnd = None
        self._dirty_at = None
        self.mirror = None             # Show on MFD, if there's an MFD to show it on
        self.mirroring = False         # is the editor's preview on the MFD?
        self._mirror_no = self._mirror_image = self._mirror_view = None
        self._next_mon_check = MONITOR_CHECK_S
        self._map_autostarted = False
        tcfg = self.cfg["telemetry"]
        self.game_tlm = GameTelemetry(tcfg.get("address", "127.0.0.1:2942")) if tcfg.get("enabled", True) else None
        ships = self.cfg.get("ships") or {}
        # each ship's usual name and ejection seats, as hints. It only uses the internet in the MFD app itself.
        self.ship_list = ShipList(DATA, network=self.hardware, use=ships.get("enabled", True), update=ships.get("update", True))
        self.tel = LiveTelemetry(self.game_tlm, self.ship_list)
        # is there a newer version of the app? Like the ship list, only the MFD app itself ever asks
        self.releases = Releases(network=self.hardware, check=(self.cfg.get("updates") or {}).get("check", True))
        self.hw = InputManager(self.cfg)
        self.keys = keys if keys is not None else KeySender(
            hold_ms=int(self.cfg["sc_keys"].get("hold_ms", 60)),
            max_hold_s=float(self.cfg["sc_keys"].get("max_hold_s", 2.0)))
        self.held = set()     # MFD buttons physically down right now, e.g. "osb4" or "inner2"
        scfg = self.cfg["sounds"]
        self.sounds = ButtonSounds("off" if args.snapshot else scfg.get("style"), scfg.get("volume"))
        self.sound_result = None      # set while a press is handled: "armed", "confirm" or "refused" instead of the usual sound
        self._refuel_seen = None      # the last REFUEL COMPLETE that was checked
        hcfg = self.cfg["hangar"]
        self.hangar = HangarStatus(refresh_hours=hcfg.get("refresh_hours", 6),
                                   network=not args.snapshot and hcfg.get("update", True) is not False) \
            if hcfg.get("enabled", True) else None
        gcfg = self.cfg["gamelog"]
        self.gamelog = GameLog(gcfg.get("path", "")) if gcfg.get("enabled", True) else None
        d = self.cfg["display"]
        self.paint = Painter(d["font"], self.cfg["colors"])
        self.hint_paint = Painter(d["font"], {"fg": (110, 110, 110)})
        # short effects that follow the game (each one can be switched off in Settings): not in snapshots, whose
        # ship data is made up one picture at a time, but in the MFD app and the editor's preview
        self.fx = Effects(self, live=not args.snapshot or bool(getattr(args, "editor", False)))
        self.situation = Situation()     # what you're doing in the game, for the effects and the panels
        # panels that change by themselves: only in the MFD app (never in snapshots or the editor's preview, which
        # shows the one panel you're editing)
        self.auto_live = not args.snapshot
        self._by_hand = None             # what you were doing when you chose a panel with SYM or MENU

    # ---- setup ----------------------------------------------------------------
    def start(self):
        pygame.display.init()
        pygame.font.init()
        if not getattr(self.args, "editor", False):      # the editor never uses game controllers
            pygame.joystick.init()
        self.open_display()
        if self.hardware:
            self._start_hardware()
        if self.hangar is not None:
            self.hangar.start()
        self.ship_list.start()
        self.releases.start()
        if self.gamelog is not None:
            if self.args.snapshot:
                self.gamelog.poll()  # one synchronous read for the PNGs
            else:
                self.gamelog.start()
        if self.game_tlm is not None and not self.args.snapshot:
            self.game_tlm.start()
        self.pages = {cls.name: cls(self) for cls in (MenuPage, HSIPage, SysPage, ShipPage, TestPage, CalPage, MapWizard)}
        if self.args.map:
            self.goto("MAP")
        else:
            self.go_home()
        self.sounds.prepare()

    def open_display(self):
        if self.args.snapshot:
            self.panel_size = (768, 1024)
            self.screen = self.panel = pygame.display.set_mode(self.panel_size)
            self.show_hidden_area = True
            return
        if self.background:
            mon = find_screen(self.cfg["display"]["monitor"])
            if mon is None:
                self._open_hidden()      # never a window on the main monitor: wait in the tray instead
            else:
                self._open_fullscreen(mon)
            return
        mons = winmon.list_monitors()
        mon = None if self.window_mode else winmon.pick_monitor(mons, self.cfg["display"]["monitor"])
        for m in mons:
            log.info("monitor: %s", m)
        if mon is not None:
            self._open_fullscreen(mon)
        elif self.window_mode:
            self._open_window(mons)
        else:
            # started by hand, but the screen isn't there (often because DisplayLink's driver isn't installed yet):
            # wait for it in the tray, as at sign-in, and say so if it still isn't there in a moment
            self._open_hidden()
            self._no_screen_notice_at = self.t + NO_SCREEN_NOTICE_S

    def _open_window(self, mons):
        self.window_mode = True
        self.show_hidden_area = True
        self.panel_size = (768, 1024)
        prim = next((m for m in mons if m.primary), None)
        k = min(1.0, ((prim.h - 120) if prim else 900) / self.panel_size[1])
        size = (round(self.panel_size[0] * k), round(self.panel_size[1] * k))
        self.screen = pygame.display.set_mode(size)
        pygame.display.set_caption(f"SC MFD {__version__} - window preview")
        self.panel = self.screen if size == self.panel_size else pygame.Surface(self.panel_size)

    def _open_hidden(self):
        log.info("MFD screen not connected: waiting for it in the tray")
        self.panel_size = (768, 1024)
        self.screen = self.panel = pygame.display.set_mode(self.panel_size, pygame.HIDDEN)
        self.show_hidden_area = False

    def _open_fullscreen(self, mon):
        log.info("using MFD screen %s", mon)
        d = self.cfg["display"]
        prev = winmon.foreground_window() if d["no_activate"] else None
        os.environ["SDL_VIDEO_WINDOW_POS"] = f"{mon.x},{mon.y}"
        self.mon = mon
        self.panel_size = (mon.w, mon.h)
        self.screen = self.panel = pygame.display.set_mode(self.panel_size, pygame.NOFRAME)
        self.show_hidden_area = False
        pygame.display.set_caption("SC MFD")
        self.hwnd = pygame.display.get_wm_info().get("window")
        if self.hwnd:
            winmon.style_window(self.hwnd, mon, topmost=d["topmost"], no_activate=d["no_activate"])
        if prev:
            winmon.set_foreground(prev)  # hand focus straight back (e.g. to the game)

    def _check_screen_device(self):
        """While the MFD's screen is missing, ask Windows whether it has stopped it (DisplayLink's driver crashed), and
        if so say what brings it back: once in a notification, and in the tray icon's line and the Setup list."""
        missing = self.hardware and (self.mon is None or self._mon_missing)
        problem = winmon.screen_problem() if missing else None
        if problem == self._screen_problem:
            return
        was, self._screen_problem = self._screen_problem, problem
        if problem is None:
            log.info("Windows no longer reports a problem with the MFD's screen")
            return
        log.warning("Windows has stopped the MFD's screen (problem code %s): DisplayLink's driver failed. Unplugging the "
                    "screen's cable and plugging it back in usually brings it back", problem)
        self._no_screen_notice_at = None        # this says more than "isn't connected"
        if was is None and self.tray is not None:
            self.tray.notify(*SCREEN_STOPPED_NOTICE)

    def check_monitor(self):
        """Follow the MFD screen if Windows moves or re-sizes it, or it's unplugged and plugged back in."""
        if not self.hardware:
            return
        setting = self.cfg["display"]["monitor"]
        mon = find_screen(setting) if self.mon is None else winmon.pick_monitor(winmon.list_monitors(), setting)
        if mon is None:
            if self.mon is not None and not self._mon_missing:
                log.info("MFD screen disconnected")
                self._mon_missing = True
            return
        came_back = self._mon_missing or self.mon is None
        self._mon_missing = False
        if came_back:
            log.info("MFD screen connected")
            self.refresh_devices()
        if self.mon is None:
            self._open_fullscreen(mon)
            return
        moved = (mon.x, mon.y, mon.w, mon.h) != (self.mon.x, self.mon.y, self.mon.w, self.mon.h)
        if not (moved or came_back):
            return
        if moved:
            log.info("MFD screen changed to %s - moving window", mon)
        if (mon.w, mon.h) != self.panel_size:
            self._open_fullscreen(mon)
        else:
            self.mon = mon
            d = self.cfg["display"]
            winmon.style_window(self.hwnd, mon, topmost=d["topmost"], no_activate=d["no_activate"])

    # ---- geometry -------------------------------------------------------------
    def viewport(self):
        """The visible square (x, y, size) inside the panel."""
        pw, ph = self.panel_size
        vp = self.cfg["display"].get("viewport")
        if isinstance(vp, list) and len(vp) == 3:
            S = max(200, min(int(vp[2]), pw, ph))
            return max(0, min(int(vp[0]), pw - S)), max(0, min(int(vp[1]), ph - S)), S
        S = min(pw, ph)
        return (pw - S) // 2, ph - S, S  # bezel hides the top of the panel

    def osb_layout(self):
        """(row, col) end positions of the buttons, see render.py."""
        out = []
        for key in ("row", "col"):
            try:
                a, b = (float(v) for v in self.cfg["osb"][key])
            except (KeyError, TypeError, ValueError):
                a, b = 0.196, 0.804
            out.append((a, b))
        return tuple(out)

    def profile_cfg(self, n):
        return self.cfg["profiles"].get(str(n)) or {"name": f"P{n}", "home": "MENU"}

    # ---- display state --------------------------------------------------------
    @property
    def display_on(self):
        return (self.power.on or self.crt_down.active) and not self.off_switch and self.brt > 0.0

    def intensity(self):
        lo, hi = self.cfg["brightness"].get("day", (0.35, 1.0))
        f = lo + (hi - lo) * self.brt
        if self.page.force_on:
            f = max(f, 0.6)
        return f

    def knob_turn(self, d):
        """One encoder click. The MFD sends at most one click per ~60 ms however fast
        the knob spins, so clicks arriving at that rate mean a fast spin: make each
        one count for several steps."""
        now = self.clock()
        gap = now - self._knob_last if d == self._knob_dir else 9.0
        self._knob_last, self._knob_dir = now, d
        fast = max(1, int(self.cfg["brightness"].get("knob_accel", 3)))
        self.step_brt(d * (fast if gap < KNOB_FAST_GAP_S else 1))

    def step_brt(self, d):
        steps = max(1, int(self.cfg["brightness"]["steps"]))
        if not self.power.on:
            self.power.set(True, self.clock())     # turning the knob always wakes the display
        # A free-spinning knob has no end stop to feel, so turning it only goes down to
        # the lowest step; switching off is the knob push (or an OFF switch). Without
        # either of those, turning to zero is the only way off, so allow it then.
        mapped = self.hw.mapped_actions()
        can_off = self.cfg["brightness"].get("knob_turns_off") or not ({"brt_push", "power_off"} & mapped)
        lowest = 0 if can_off else 1
        self.brt = max(lowest, min(steps, round(self.brt * steps) + d)) / steps
        self.popup_brt()
        self.mark_dirty()

    def set_brt_axis(self, v, m, quiet=False):
        v01 = (v + 1) / 2
        if m.get("invert"):
            v01 = 1 - v01
        thr = float(self.cfg["brightness"]["axis_off_threshold"])
        new = 0.0 if v01 < thr else max(0.01, min(1.0, (v01 - thr) / max(1e-6, 1 - thr)))
        if abs(new - self.brt) > 0.004:
            self.brt = new
            if not self.power.on:
                self.power.set(True, self.clock())
            if not quiet:
                self.popup_brt()
            self.mark_dirty()

    def step_lights(self, d):
        """Button lights one step brighter (+1) or dimmer (-1), down to off."""
        if not self.power.on:
            return          # they're off with the screen, so you couldn't see the change
        down = -(-self.lights // LIGHT_STEP)        # rounded up, so 25% goes down to 20% and up to 30%
        steps = self.lights // LIGHT_STEP + 1 if d > 0 else down - 1
        self.lights = max(0, min(100, steps * LIGHT_STEP))
        self.popup = ("lights", None, self.t + 1.5)
        self.mark_dirty()

    # ---- screen power, button lights and tray icon --------------------------------
    def _start_hardware(self):
        self.game_watch = GameWatch()
        self.game_watch.poll()          # know straight away, so the screen doesn't turn off and back on
        self.game_watch.start()
        self.mfd_screen = Screen(self.cfg["display"]["monitor"])
        self.mfd_lights = Lights(self.cfg["device"])
        self.tray = Tray("SC MFD")
        self.mirror = Mirror()
        self.mirror.start()
        threading.Thread(target=self._check_startup, name="startup", daemon=True).start()
        self._update_power()
        self._plan_off_again()
        self.tray.start()

    def _update_power(self):
        """Apply the on/off rules to the screen and lights, and keep the tray icon up to date."""
        if not self.hardware or self.game_watch is None:
            return
        for command in self.tray.poll():
            self.on_tray(command)
            self._next_tray = 0.0
        self._update_mirror()
        self._update_settings()
        was_on, game_was_running = self.power.on, self.power.game
        self.power.update(self.clock(), self._game_ready())
        if self.power.on != was_on:
            log.info("MFD %s", self.power.describe(self.clock()).lower())
        on = self.power.on and not self.off_switch
        turned_on = on and self._mfd_was_on is False      # by a button, the knob, the tray or the game
        game_started = self.power.game and not game_was_running
        game_closed = game_was_running and self.power.game is False
        if game_closed and was_on and not self.power.on and self._mfd_was_on and self.power.down_on_close:
            self._stop_animation("Star Citizen closed")
            self.crt_down.start()
            log.info("Star Citizen closed, so the MFD powers down: the picture collapses first")
        elif self.crt_down.active and (self.power.on or self.off_switch):
            self.crt_down.stop()        # a button, the knob, the tray or the switch got there first
        # the screen and lights stay on until the picture has collapsed
        on = on or self.crt_down.active
        self._mfd_was_on = on
        if not on:
            self._stop_animation("the MFD was turned off")
        elif (turned_on or game_started) and self.cfg["startup_animation"].get("enabled", True):
            self.play_startup("Star Citizen is ready" if game_started else "turned on")
        self.mfd_screen.set(on, self.backlight)
        self.mfd_lights.set(self._light_level(on))
        if self.t >= self._next_tray:
            self._next_tray = self.t + 0.5
            self.tray.show(f"SC MFD - {self._status()}", self.tray_menu(), on)

    def _light_level(self, on):
        """The button lights' level: your usual one, or following a HIT or missile alert if you've chosen that. HIT
        flashes exactly as the screen's border does. A missile fades in and out, whichever style its border has: the
        lights are one backlight, so nothing can move round them. A missile warning always wins. Off when the MFD is
        off."""
        if not on:
            return 0
        # after an eject, or once you're dead, the ship's alerts aren't yours
        if self.alert_flash and self.t >= self.signal_lost_until and not self.fx.alerts_hidden:
            bright, since, hit = percent_to_level(self.alert_flash), self.t - self._flash_preview_at, self.alert_styles["hit"]
            # in steps, so the lights aren't told something new every frame
            fade = round(bright * alerts.missile_light(math.floor(self.t * FADE_STEPS_HZ) / FADE_STEPS_HZ))
            if self.misl_alert:
                return fade
            if self.t < self.hit_until:
                return round(bright * alerts.hit_level(hit, self.t - self.hit_at, self.t))
            if since < FLASH_PREVIEW_S[0]:          # choosing a brightness shows it: HIT, then the missile fade
                return round(bright * alerts.hit_level(hit, since % alerts.PULSE_S, self.t))
            if since < sum(FLASH_PREVIEW_S):
                return fade
        # dimmed while the game isn't in front, or once you're dead, and coming up with the data link
        return self.fx.light_level(percent_to_level(self.lights), percent_to_level(min(self.lights, LIGHT_STEP)))

    def _hit_blink_on(self):
        """HIT's border blinks four times a second: is it on now?"""
        return (self.t * 4.0) % 1 < 0.6

    _missile_fade = staticmethod(alerts.missile_light)

    # ---- saved panels and Show on MFD ------------------------------------------------
    def go_home(self):
        """This switch position's panel. (Without saved panels, it's the page the position showed last.)"""
        if self.book is not None:
            self.show_panel(self.book.at(str(self.profile)), quiet=True)
        else:
            self.goto(self.profile_pages.get(self.profile) or self.profile_cfg(self.profile)["home"])

    def show_panel(self, panel_id, quiet=False):
        """Show one of your panels. Nothing carries over from the last one: held keys are let go, and prompts, menus
        and messages are cancelled. Its buttons do nothing for a moment, so a press that was meant for the last
        panel can't set off one on this panel."""
        ship = self.pages["SHIP"]
        if panel_id != self.panel_id or self.page is not ship:
            self.osb_flash = self.inner_flash = (0, -1.0)
            self.panel_guard = self.t + PANEL_GUARD_S
        self._load_panel(panel_id)
        if self.page is not ship:
            self.goto("SHIP")
        if not quiet:
            self.popup_panel()
        self.mark_dirty()

    def _load_panel(self, panel_id):
        """Get a panel ready. SHIP shows it, whichever page is up now."""
        panel = self.book.panels[panel_id]
        if panel_id != self.panel_id:
            self.pages["SHIP"].forget()
        if (panel_id, panel) != (self.panel_id, self.panel_used):
            self.panel_id, self.panel_used = panel_id, panel
            self.use_panel(panel)

    def popup_panel(self):
        self.popup_text(panel_popup(self.profile, self.panel_used["name"], self.book.place(str(self.profile))))

    def open_panel(self, panel_id):
        """Open any of your panels, from a button or MENU. Moving the switch or using SYM goes back."""
        if self.book is None or panel_id not in self.book.panels:
            self.popup_text("PANEL NOT FOUND" if panel_id else "NO PANEL CHOSEN")
            return
        self._by_hand = self.situation.now
        self.book.open(str(self.profile), panel_id)
        self.show_panel(panel_id)

    def put_here(self, panel_id):
        """Put a panel on this switch position, in place of the one it's showing. Saved straight away."""
        self._by_hand = self.situation.now
        try:
            self.book.put_here(str(self.profile), panel_id)
        except (OSError, ValueError) as e:
            log.error("couldn't put %s on position %d: %s", panel_id, self.profile, e)
            self._follow_book()
            self.popup_text("COULDN'T SAVE THAT", 2.5)
            return
        log.info("put %s on switch position %d", panel_id, self.profile)
        self.show_panel(panel_id, quiet=True)
        self.popup_text(f"{self.panel_used['name']}\nIS NOW ON {self.profile}", 2.5)

    def step_panel(self, by):
        """SYM: the next or previous panel on this position. From another page, it just goes back to the panel."""
        position = str(self.profile)
        on_panel = self.page is self.pages["SHIP"]
        if on_panel:
            self._by_hand = self.situation.now
        self.show_panel(self.book.step(position, by) if on_panel else self.book.at(position))

    # ---- panels that change by themselves ------------------------------------------------
    def _auto_want(self, position):
        """The panel this position shows by itself for what you're doing now, or None."""
        now = self.situation.now
        if (not self.auto_live or self.book is None or not self.cfg["auto_panels"].get("enabled", True)
                or now is None or now.where not in ("seat", "foot")):
            return None
        return self.book.best(position, now)

    def _auto_waits(self):
        """Something's going on, so a panel that changes by itself waits until it's over."""
        page = self.pages["SHIP"]
        return (self.page is not page or self.mirroring or self.t < self.panel_guard
                or any(act not in HELD_ACTIONS for act in self.held)       # (the 1/2/3 switch is always held)
                or page.hold is not None or page.prompting or page.warning_up or page.action_down is not None
                or self.t < self.signal_lost_until or self.fx.dead is not None)

    def _update_auto(self):
        """Show the panel this position has for what you're doing. A panel you chose with SYM or MENU stays until
        what you're doing changes."""
        if self._by_hand is not None:
            if self._by_hand == self.situation.now:
                return
            self._by_hand = None
        position = str(self.profile)
        want = self._auto_want(position)
        if want is None or (want == self.book.at(position) and want == self.panel_id) or self._auto_waits():
            return
        log.info("auto panel: %s, so position %s shows %s", describe_situation(self.situation.now), position,
                 self.book.panels[want]["name"])
        self.book.choose(position, want)
        self.show_panel(want)

    def _remember_ship(self):
        """The ships you've sat in, newest first, so the editor can suggest them."""
        now = self.situation.now
        if self.args.snapshot or now is None or now.where != "seat" or self.ships_seen[:1] == [now.ship]:
            return
        self.ships_seen = [now.ship] + [s for s in self.ships_seen if s != now.ship][:SHIPS_KEPT - 1]
        self.mark_dirty()

    def _follow_book(self):
        """Something changed in your library, or on the switch."""
        panel_id = self.book.at(str(self.profile))
        same = panel_id == self.panel_id
        if same and self.book.panels[panel_id] == self.panel_used:
            return
        log.info("your panels changed, so the MFD is using the new version")
        if self.page is self.pages["SHIP"] and not same:
            self.show_panel(panel_id, quiet=self.mirroring)
            return
        self._load_panel(panel_id)
        if self.page is self.pages["SHIP"] and not self.mirroring:
            self.popup_text("PANEL UPDATED")

    def use_panel(self, panel):
        """Use a changed panel straight away."""
        panels.apply(panel, self.cfg)
        self.paint.colors.update({k: tuple(v) for k, v in panel["colors"].items()})
        self.style = styles.clean(panel["style"])
        self.pages["SHIP"].reload()

    def _mirror_blocked(self):
        """Why the editor's preview can't be shown right now, or ""."""
        if self.game_watch.running is not False:
            return "game"            # it's running, or Windows can't tell
        if self.mon is None or self._mon_missing:
            return "screen"
        if self.page.exclusive or getattr(self.page, "dirty", False):
            return "setup"           # mapping buttons, or calibration that isn't saved yet
        return ""

    def _update_mirror(self):
        mirror, now = self.mirror, self.clock()
        if mirror is None or self.page is None:
            return                   # there's no MFD to show it on, or the app is still starting
        mirror.blocked = self._mirror_blocked() if not self.mirroring else (
            "game" if self.game_watch.running is not False else "screen" if self.mon is None or self._mon_missing else "")
        showing = mirror.showing
        if showing and not self.mirroring:
            log.info("showing the editor's preview: buttons go to the editor, and nothing is sent to the game")
            self.page.on_leave()           # clears prompts, menus and held keys
            self.popup, self._mirror_view = None, None
            self.mirroring = True
        elif self.mirroring and not showing:
            log.info("stopped showing the editor's preview")
            self.mirroring = False
            self._mirror_no = self._mirror_image = None
            self.page.on_enter()
        if self.power.showing != self.mirroring:
            self.power.show(self.mirroring, now)
        if self.mirroring and (self.glow, self.brt) != self._mirror_view:
            self._mirror_view = (self.glow, self.brt)
            mirror.view(self.glow, self.brt)

    def _stop_mirror(self):
        """Turned off on the MFD or in the tray menu."""
        if self.mirroring:
            self.mirror.stop_showing()
            self._update_mirror()

    def _mirror_page(self, S):
        """The editor's picture, with any popup from the knob or CONT on top."""
        picture = self.mirror.picture()
        if picture is not None and picture[0] != self._mirror_no:
            self._mirror_no, size, pixels = picture
            image = pygame.image.frombuffer(pixels, (size, size), "RGBA").convert()
            self._mirror_image = image if size == S else pygame.transform.smoothscale(image, (S, S))
        if self.sym is None or self.sym.get_width() != S:
            self.sym = pygame.Surface((S, S), 0, 32)
        self.paint.scale = S / BASE
        if self._mirror_image is None or self._mirror_image.get_width() != S:
            self.sym.fill((0, 0, 0))
        else:
            self.sym.blit(self._mirror_image, (0, 0))
        self._draw_popup(self.sym, S)
        return self.sym

    def _game_ready(self):
        """Is Star Citizen running and past its splash and loading screens, with its menu up? None = can't
        tell. Once it has got there, it stays ready until the game closes."""
        watch = self.game_watch
        if not watch.running:
            self._ready_session = None
            return watch.running
        if self._ready_session == watch.session:
            return True
        if self.gamelog is None:
            why = "Game.log is switched off, so there's no way to see its menu"
        elif self.tel.live:
            why = "it's sending telemetry"
        else:
            why = reached_menu(time.time(), watch.started_at, watch.seen_at, self.gamelog.state())
        if why is None:
            return False
        self._ready_session = watch.session
        log.info("Star Citizen is ready: %s", why)
        return True

    def _status(self):
        """Short explanation for the tray icon."""
        if self.hardware and (self.mon is None or self._mon_missing):
            return SCREEN_STOPPED_STATUS if self._screen_problem is not None else "Waiting for the MFD's screen"
        if (self.power.auto and not self.power.on and self.game_watch.running
                and self._ready_session != self.game_watch.session):
            return "Off: waiting for Star Citizen's menu"
        return self.power.describe(self.clock())

    def _stop_animation(self, why):
        if self.crt.active:
            log.info("startup animation stopped: %s", why)
            self.crt.stop()
        if self.crt_off.active:
            log.info("power-off animation stopped: %s", why)
            self.crt_off.stop()

    @property
    def animating(self):
        """Something on the screen is moving, so it's drawn more often."""
        return self.crt.active or self.crt_off.active or self.crt_down.active or self.fx.moving

    def play_startup(self, why="play it now"):
        """Play the startup animation, waiting for the MFD screen to light up first if it was off."""
        waking = self.mfd_screen is not None and not self.mfd_screen.lit
        delay = _seconds(self.cfg["startup_animation"].get("wake_delay_s"), 1.5, 10.0)
        self.crt.start(delay if waking else 0.0)
        log.info("startup animation (%s)%s", why, ", waiting for the screen to light up" if waking else "")

    def refresh_devices(self):
        """Send the screen and light settings again: after a replug or sleep, they may have been forgotten."""
        for device in (self.mfd_screen, self.mfd_lights):
            if device is not None:
                device.refresh()
        self._plan_off_again()

    def _plan_off_again(self):
        self._off_again = [self.t + s for s in OFF_AGAIN_S]

    def _send_off_again(self):
        if self._off_again and self.t >= self._off_again[0]:
            self._off_again.pop(0)
            if self.mfd_screen is not None and self._mfd_was_on is False:
                self.mfd_screen.refresh()

    def _wake(self, act):
        """A button was pressed. True = it only turned the MFD on."""
        if not self.power.button(self.clock()):
            return False
        # switches still have to be followed, because their position is what matters
        return not (act or "").startswith("profile_") and act != "power_off"

    def tray_menu(self):
        """Things to do now. Settings are in the editor's Settings tab."""
        return (
            Item(self._status(), enabled=False),
            SEPARATOR,
            Item("Open the editor (panels and settings)", "editor"),
            SEPARATOR,
            Item(f"Turn screen and button lights {'off' if self.power.on else 'on'}", "toggle", default=True),
            SEPARATOR,
            self._version_item(),
            Item("Restart the MFD app", "restart"),
            Item("Exit", "exit"),
        )

    @property
    def clock_style(self):
        """The corner clock: "12h" or "24h". It's this PC's own time."""
        return "24h" if self.cfg["display"].get("clock") == "24h" else "12h"

    def _version_item(self):
        """The tray menu's line about updates: a newer version that's available, or checking for one now."""
        found = self.releases
        if found.newer:
            return Item(f"Update available: version {found.newer} (open the download page)", "download")
        if found.checking:
            return Item("Checking for updates\u2026", enabled=False)
        if found.error:
            return Item("Update check failed: check now", "check-update")
        if found.checked:
            return Item(f"Version {__version__} is up to date: check now", "check-update")
        return Item(f"Check for updates (version {__version__})", "check-update")

    def open_editor(self):
        """MENU's EDITOR button: the same as the tray menu's."""
        self.on_tray("editor")
        self.popup_text("OPENING THE EDITOR\nON YOUR PC", 2.5)

    def _telemetry_windows(self):
        """Is the game's telemetry switched on in Windows? It's asked again now and then."""
        if self.clock() - self._telemetry_at > SETTINGS_RESEND_S:
            self._telemetry_at = self.clock()
            self._telemetry = (checks.telemetry_enabled(), self._telemetry[1])
        return self._telemetry[0]

    def _setup_state(self):
        """What can be checked about your setup, for the Settings tab's Setup list and MENU."""
        tlm, gl = self.game_tlm, self.gamelog
        return {
            "gamelog": {"chosen": str(self.cfg["gamelog"].get("path") or ""), "reading": (gl.path or "") if gl else "",
                        "problem": self._gamelog_problem},
            "telemetry": {"windows": self._telemetry_windows(), "note": self._telemetry[1], "live": bool(self.tel.live),
                          "status": tlm.status if tlm is not None else "OFF"},
            "mfd": {"controls": self.hw.mfd is not None, "screen": self.mon is not None and not self._mon_missing,
                    "screen_stopped": self._screen_problem is not None,
                    "mapped": bool(self.cfg["controls"].get("mapped")),
                    "calibrated": isinstance(self.cfg["display"].get("viewport"), list)},
        }

    def setup_left(self):
        """What's still to do on the editor's Setup list, for MENU. None where that can't be known: a preview window has
        no MFD to set up."""
        if not self.hardware:
            return None
        folder = self.book.store.folder if self.book is not None else DATA
        try:        # the editor's own tick for "I've checked the keys"
            ticked = json.loads((folder / "editor-settings.json").read_text(encoding="utf-8")).get("keys_checked") is True
        except (OSError, ValueError, AttributeError):
            ticked = False
        return checks.setup_left(self._setup_state(), ticked)

    def _backlight_steps(self):
        """[(level, label), ...]: the screen's own brightness steps. A screen with a few (this MFD's has 9) shows each one,
        from 1 (dimmest); one with lots shows about every 10%, and the one it's on. Empty until the screen has answered."""
        screen = self.mfd_screen
        top = (screen.backlight_max or 0) if screen is not None else 0
        if not top:
            return []
        if top <= 12:
            return [(v, f"{v} (dimmest)" if v == 1 else f"{v} (brightest)" if v == top else str(v)) for v in range(1, top + 1)]
        steps = {max(1, round(top * p / 100)): f"{p}%" for p in range(10, 101, 10)}
        now = screen.backlight if self.backlight is None else self.backlight
        if isinstance(now, int) and 1 <= now <= top and now not in steps:
            steps[now] = f"{round(now * 100 / top)}%"
        return sorted(steps.items())

    def settings_state(self):
        """What the editor's Settings tab shows: your settings, and what can be checked about your setup."""
        rules, screen, found = self.power, self.mfd_screen, self.releases
        return {
            "auto": rules.auto, "off_after": rules.off_after_min, "wake": rules.wake_min,
            "power_down": rules.down_on_close,
            "off_after_choices": sorted({*OFF_AFTER_CHOICES, rules.off_after_min}),
            "wake_choices": sorted({*WAKE_CHOICES, rules.wake_min}),
            "backlight": (screen.backlight if self.backlight is None else self.backlight) if screen is not None else None,
            "backlight_levels": [list(level) for level in self._backlight_steps()],
            "lights": self.lights, "lights_choices": sorted({*LIGHT_CHOICES, self.lights}),
            "clock": self.clock_style, "clocks": [list(x) for x in CLOCKS.items()],
            "flash": self.alert_flash, "flash_choices": [0, *FLASH_CHOICES],
            "alert_hit": self.alert_styles["hit"], "alert_hit_choices": [list(x) for x in alerts.HIT.items()],
            "alert_missile": self.alert_styles["missile"], "alert_missile_choices": [list(x) for x in alerts.MISSILE.items()],
            "animation": bool(self.cfg["startup_animation"].get("enabled", True)),
            "signal_lost": bool(self.cfg["eject"].get("signal_lost", True)),
            "effects": {name: self.fx.on(name) for name in EFFECT_NAMES},
            "link_style": self.fx.link_style, "link_styles": [list(x) for x in LINK_STYLES.items()],
            "auto_panels": bool(self.cfg["auto_panels"].get("enabled", True)),
            "hangar": {"update": self.cfg["hangar"].get("update", True) is not False, **self.hangar.status()}
            if self.hangar is not None else None,
            "ships": {"use": self.ship_list.use, "update": self.ship_list.update, "count": len(self.ship_list.ships),
                      "made": self.ship_list.ships.made, "game": self.ship_list.ships.game},
            "sound": self.sounds.style, "sounds": [list(x) for x in SOUND_STYLES.items()], "volume": self.sounds.volume,
            "volumes": list(SOUND_VOLUMES), "sound_problem": bool(self.sounds.problem),
            "startup": bool(self._starts_with_windows),
            "version": {"have": __version__, "newer": found.newer, "check": found.check, "checking": found.checking,
                        "checked": found.checked is not None, "problem": found.error is not None},
            **self._setup_state(),
        }

    def _update_settings(self):
        """The editor's Settings tab: use what's been chosen there, and tell it how things are now."""
        mirror = self.mirror
        if mirror is None:
            return
        for command in mirror.commands():
            if not editor_may_ask(command):
                log.warning("the editor asked for something the Settings tab can't change")
                continue
            try:
                self.on_tray(command)
            except Exception:
                log.exception("a setting from the editor couldn't be used")
            self._next_tray = 0.0
        now = self.clock()
        if not mirror.connected or now - self._settings_at < SETTINGS_EVERY_S:
            return
        self._settings_at = now
        state = self.settings_state()
        if state != self._settings_sent or mirror.found != self._settings_found or now - self._settings_sent_at >= SETTINGS_RESEND_S:
            mirror.settings(state)
            self._settings_sent, self._settings_found, self._settings_sent_at = state, mirror.found, now

    def _use_gamelog(self, path):
        """Read Game.log from this file, or from a folder with Game.log in it ("" = find it by itself)."""
        path = path.strip().strip('"').strip()
        if path:
            p = Path(path)
            try:
                if p.is_dir() and (p / "Game.log").is_file():
                    p = p / "Game.log"
                usable = p.is_absolute() and p.suffix.lower() == ".log" and p.is_file()
            except OSError:
                usable = False
            if not usable:
                self._gamelog_problem = "That isn't a log file that's there. It's usually Game.log, in the game's LIVE folder."
                return
            path = str(p)
        self._gamelog_problem = ""
        self.cfg["gamelog"].update(path=path, enabled=True)
        save_config(self.cfg)
        if self.gamelog is None:
            self.gamelog = GameLog(path)
            self.gamelog.start()
        else:
            self.gamelog.use(path)
        log.info("Game.log: %s", "chosen in the editor" if path else "found by itself")

    def _switch_telemetry_on(self):
        done = checks.turn_on_telemetry()
        self._telemetry = (checks.telemetry_enabled(), "Switched on. Restart the RSI Launcher, then the game." if done
                           else "Windows didn't allow it. Details are in my-setup\\scmfd.log.")
        self._telemetry_at = self.clock()

    def on_tray(self, command):
        name, _, value = command.partition(":")
        now = self.clock()
        if name == "editor":
            self._start_program(program("scmfd.editor"))
        elif name == "toggle":
            self._stop_mirror()
            self.power.toggle(now)
        elif name == "auto":
            self.power.set_auto(_on_off(value, self.power.auto), now)
            self._save_power()
        elif name == "power-down" and value in ("on", "off"):
            self.power.down_on_close = value == "on"
            self._save_power()
        elif name == "off_after" and _number(value, 1, 1440) is not None:
            self.power.set_times(now, off_after_min=int(value))
            self._save_power()
        elif name == "wake" and _number(value, 1, 1440) is not None:
            self.power.set_times(now, wake_min=int(value))
            self._save_power()
        elif name == "backlight" and _number(value, 1, 100000) in {v for v, _ in self._backlight_steps()}:
            self.backlight = int(value)
            self.mark_dirty()
        elif name == "lights" and _number(value, 0, 100) is not None:
            self.lights = int(value)
            self.mark_dirty()
        elif name == "flash":
            flash = int(value) if value.isdigit() else -1
            if flash == 0 or flash in FLASH_CHOICES:
                self.alert_flash = flash
                self.cfg["alert_lights"]["flash"] = flash
                save_config(self.cfg)
                if flash:
                    self._flash_preview_at = self.t      # so you can see it
        elif name in ("alert-hit", "alert-missile") and value in alerts.STYLES[name[6:]]:
            kind = name[6:]
            self.alert_styles[kind] = value
            self.cfg["alerts"] = dict(self.alert_styles)
            save_config(self.cfg)
            if not self.power.on and not self.power.button(now):
                self.power.set(True, now)        # (so you can see it)
            self.preview_alert(kind)             # choosing one shows it
        elif name == "alert-test" and value in ("hit", "missile"):
            if not self.power.on and not self.power.button(now):
                self.power.set(True, now)        # (so you can see it)
            self.preview_alert(value)
        elif name == "animation":
            settings = self.cfg["startup_animation"]
            settings["enabled"] = _on_off(value, bool(settings.get("enabled", True)))
            save_config(self.cfg)
        elif name == "signal-lost" and value in ("on", "off"):
            self.cfg["eject"]["signal_lost"] = value == "on"
            save_config(self.cfg)
        elif name == "auto-panels" and value in ("on", "off"):
            self.cfg["auto_panels"]["enabled"] = value == "on"
            save_config(self.cfg)
        elif name in ("ships", "ships-update") and value in ("on", "off"):
            which = "enabled" if name == "ships" else "update"
            self.cfg.setdefault("ships", {})[which] = value == "on"
            save_config(self.cfg)
            self.ship_list.choose(**{"use" if name == "ships" else "update": value == "on"})
            self.tel._named.clear()            # the ship you're in is named again, with or without the list
        elif name == "update-check" and value in ("on", "off"):
            self.cfg.setdefault("updates", {})["check"] = value == "on"
            save_config(self.cfg)
            self.releases.choose(value == "on")
        elif name == "hangar-update" and value in ("on", "off"):
            self.cfg["hangar"]["update"] = value == "on"
            save_config(self.cfg)
            if self.hangar is not None and not self.args.snapshot:      # (a preview never downloads anything)
                self.hangar.choose(value == "on")
        elif name == "check-update":
            self.releases.check_now()
        elif name == "download":
            # always this project's own releases page, never an address from GitHub's reply. Nothing is downloaded
            webbrowser.open(RELEASE_PAGE)
        elif name == "clock" and value in CLOCKS:
            self.cfg["display"]["clock"] = value
            save_config(self.cfg)
        elif name == "link-style" and value in LINK_STYLES:
            self.cfg.setdefault("effects", {})["link_style"] = value
            save_config(self.cfg)
            self.fx.demo()                       # choosing one shows it, if your panel is showing
        elif name == "link-demo":
            self.fx.demo()
        elif name == "effect":
            which, _, on = value.partition(":")
            if which in EFFECT_NAMES and on in ("on", "off"):
                self.cfg.setdefault("effects", {})[which] = on == "on"
                save_config(self.cfg)
        elif name == "play-animation":
            if not self.power.on and not self.power.button(now):
                self.power.set(True, now)
            self.play_startup()
        elif name == "sound-test" and value in SOUND_KINDS:
            self.sounds.play(value)            # the Settings tab: hear one of the four
        elif name in ("sound", "sound-volume"):
            if name == "sound":
                self.sounds.set(style=value)
            else:
                self.sounds.set(volume=int(value) if value.isdigit() else None)
            self.cfg["sounds"].update(style=self.sounds.style, volume=self.sounds.volume)
            save_config(self.cfg)
            self.sounds.play("press")          # so you can hear it
        elif name == "startup" and value in ("", "on", "off"):
            want = {"on": True, "off": False}.get(value)
            threading.Thread(target=self._toggle_startup, args=(want,), name="startup", daemon=True).start()
        elif name == "gamelog":
            self._use_gamelog(value)
        elif name == "telemetry-on":
            threading.Thread(target=self._switch_telemetry_on, name="telemetry", daemon=True).start()
        elif name == "restart":
            # a new copy closes this one first, then starts
            self._start_program(program("scmfd", "--replace"))
        elif name == "resume":
            log.info("the PC woke up")
            self.refresh_devices()
        elif name == "display-change":
            log.info("Windows changed its display settings")
            self._plan_off_again()
        elif name == "exit":
            self.quit()
        elif name == "session-end":
            log.info("Windows is shutting down or signing out")
            self.restore_on_exit = False
            self.quit()

    @staticmethod
    def _start_program(command):
        """Start another program that keeps running if this one closes. As SC-MFD.exe, the new one has to unpack its own
        files: otherwise it uses this one's, which are deleted as this one closes (a restart, or the editor staying
        open after the MFD app has gone), and it carries on without half of itself. See PyInstaller's notes on an
        application restarting itself."""
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        try:
            subprocess.Popen(command, cwd=str(ROOT), creationflags=flags, stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             env={**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"})
        except OSError:
            log.exception("couldn't start %s", command[0])

    def _save_power(self):
        rules = self.power
        self.cfg["power"].update(auto=rules.auto, off_after_min=rules.off_after_min, wake_min=rules.wake_min,
                                 down_on_close=rules.down_on_close)
        save_config(self.cfg)

    def _check_startup(self):
        self._starts_with_windows = startup.is_on()      # asks Windows, which can be slow at sign-in

    def _toggle_startup(self, want=None):
        """Switch Start with Windows over, or to want (True or False)."""
        on = startup.is_on()
        if want is None or want != on:
            (startup.turn_off if on else startup.turn_on)()
        self._check_startup()

    def set_profile(self, n, quiet=False):
        if n not in (1, 2, 3) or n == self.profile:
            return
        self.profile = n
        if self.book is not None:
            panel_id = self.book.go(str(n))
            self._by_hand = None
            want = self._auto_want(str(n))           # the panel this position has for what you're doing
            if want is not None:
                self.book.choose(str(n), want)
                panel_id = want
            if self.page.exclusive:
                self._load_panel(panel_id)
            else:
                self.show_panel(panel_id, quiet)
            self.mark_dirty()
            return
        if not self.page.exclusive:
            self.go_home()
        if not quiet:
            self.popup_text(f"PROFILE {n} · {self.profile_cfg(n)['name']}")
        self.mark_dirty()

    def popup_text(self, text, dur=1.5):
        self.popup = ("text", text, self.t + dur)

    def popup_brt(self):
        if self.cfg["brightness"].get("popup", True):
            self.popup = ("brt", None, self.t + 1.5)

    def step_glow(self, d):
        """CONT rocker: phosphor glow from crisp (0) to soft."""
        self.glow = round(max(0.0, min(GLOW_MAX, self.glow + GLOW_STEP * d)), 2)
        self.popup = ("cont", None, self.t + 1.5)
        self.mark_dirty()

    # ---- navigation -----------------------------------------------------------
    def goto(self, name, remember=True):
        page = self.pages.get(name) or self.pages["MENU"]
        if self.book is not None and page is self.pages["SHIP"]:
            self._load_panel(self.book.at(str(self.profile)))         # always this switch position's panel
        if self.page is not None and page is not self.page:
            self.page.on_leave()
            if not self.page.transient:
                self.prev_page = self.page.name
        self.page = page
        if remember and not page.transient:
            self.profile_pages[self.profile] = page.name
            self.mark_dirty()
        page.on_enter()

    def press_inner(self, i):
        """One of the 16 inner buttons in the gaps. Pages decide what they do."""
        if self._too_soon():
            return
        self.inner_flash = (i, self.t)
        self.page.on_inner(i)

    def _too_soon(self):
        """The panel has only just appeared, so this press was probably meant for the last one."""
        return self.page is self.pages["SHIP"] and self.t < self.panel_guard

    def _update_alerts(self):
        annun = self.tel.annun if self.tel.live else {}
        lit = _lit(annun.get("HIT")) or self.t < self.hit_test_until
        if lit and self.alert_styles["hit"] == "blink":
            self.hit_until = self.t + HIT_HOLD_S
        elif lit and (not self._hit_lit or self.t - self.hit_at >= alerts.PULSE_S):
            self._hit_pulse()        # when the game's HIT light comes on, and again for as long as it stays on
        self._hit_lit = lit
        misl = _lit(annun.get("MISL")) or self.t < self.misl_preview_until
        if not misl:
            self.misl_ignored = False   # cleared warnings re-arm once the game drops them
        self.misl_alert = misl and not self.misl_ignored

    def _update_news(self):
        """REFUEL COMPLETE from Game.log."""
        if self.gamelog is None:
            return
        done = getattr(self.gamelog.state(), "refuelled_at", None)
        if done is not None and done != self._refuel_seen:
            self._refuel_seen = done
            if time.time() - done < REFUEL_NEWS_S:
                log.info("Landing Services finished refuelling")
                self.popup_text("REFUEL COMPLETE", REFUEL_POPUP_S)

    def _hit_pulse(self):
        """One pulse of the HIT alert, in every style but blink. The alert stays up until the next one is due, so the
        border doesn't come and go between them."""
        self.hit_at = self.t
        self.hit_until = self.t + max(alerts.PULSE_S, alerts.HIT_LASTS[self.alert_styles["hit"]])

    def preview_alert(self, kind):
        """A test of an alert, without being shot at: TEST's buttons, and the Settings tab's."""
        if kind == "hit":
            self.misl_preview_until = -1.0      # a missile warning always wins, so a test of one ends first
            if self.alert_styles["hit"] == "blink":
                self.hit_until = self.t + HIT_HOLD_S
            else:
                self.hit_test_until, self._hit_lit = self.t + HIT_TEST_S, True
                self._hit_pulse()
        else:
            self.misl_preview_until, self.misl_ignored = self.t + 8.0, False

    def _misl_button(self):
        """While a missile warning is up, MENU's button is MISL CLR instead, on the pages where it would open MENU."""
        return self.misl_alert and not self.page.exclusive and self.page.menu_button and 18 not in self.page.labels()

    def press_osb(self, n):
        menu = n == 18 and self.page.menu_button and 18 not in self.page.labels()
        if not menu and self._too_soon():
            return
        self.osb_flash = (n, self.t)
        if menu and self._misl_button():
            self.misl_ignored = True            # MISL CLR: the warning goes, and MENU is back on this button
            self.misl_preview_until = -1.0      # a test ends now, so a real missile warning straight after it still shows
        elif menu:
            self.goto("MENU")
        else:
            self.page.on_osb(n)

    def finish_mapping(self):
        self.go_home()
        self.sync_held()

    def cancel_mapping(self):
        """Leave the wizard without saving; the previous mapping stays in use."""
        self.goto("MENU")
        self.popup_text("MAPPING CANCELLED\nOLD MAPPING KEPT", 2.5)
        self.sync_held()

    def quit(self):
        self.running = False

    # ---- input ----------------------------------------------------------------
    def handle_event(self, ev):
        t = ev.type
        if t == pygame.QUIT:
            self.quit()
        elif t in (pygame.JOYDEVICEADDED, pygame.JOYDEVICEREMOVED, pygame.JOYBUTTONDOWN,
                   pygame.JOYBUTTONUP, pygame.JOYAXISMOTION):
            for e in self.hw.process(ev):
                self.on_input(e)
        elif t == pygame.KEYDOWN:
            self.on_key(ev.key)
        elif t == pygame.MOUSEBUTTONDOWN and ev.button == 1:
            self.on_click(ev.pos)

    def on_input(self, e):
        """Something from the MFD. Pressing a button around the screen makes a sound, if you've chosen one: a
        different one if it's waiting for a second press, or if nothing was sent. Nothing else makes a sound."""
        page = self.page
        sound = (e[0] == "button" and e[2] and page is not None and not page.exclusive
                 and (self.hw.button_action(e[1]) or "").startswith(("osb", "inner")))
        self.sound_result = None
        if e[0] == "button" and e[2]:
            # any button brings the picture back, or ends an effect, and still does its job
            if self.t < self.signal_lost_until:
                self.signal_lost_until = -1.0
            self.fx.skip()
        self._handle_input(e)
        if sound:
            self.sounds.play(self.sound_result or "press")      # after any keys have been sent

    def eject_sent(self):
        """EJECT was sent. Not every ship can eject, so SIGNAL LOST only comes once the game says you've left the ship.
        Everything it reports in the next few seconds is logged."""
        tel = self.tel
        if not tel.live or tel.locomotion != "SEATED" or not tel.ship:
            self._eject_watch = None
            log.info("eject: sent, but the game's telemetry can't say you're seated in a ship (%s, %s), so no SIGNAL LOST",
                     "live" if tel.live else "no telemetry", tel.locomotion)
            return
        self._eject_watch = {"at": self.t, "epoch": time.time(), "ship": tel.ship, "seen": (tel.ship, tel.locomotion),
                             "events": set()}
        log.info("eject: sent while seated in %s; watching for up to %.0f s to see whether you leave it",
                 tel.ship, EJECT_WATCH_S)

    def _update_eject(self):
        w = self._eject_watch
        if w is None:
            return
        tel, since = self.tel, self.t - w["at"]
        seen = (tel.ship, tel.locomotion) if tel.live else (None, "no telemetry")
        if seen != w["seen"]:
            log.info("eject +%.2f s: ship %s -> %s, locomotion %s -> %s", since, w["seen"][0], seen[0], w["seen"][1], seen[1])
            w["seen"] = seen
        events = list(self.game_tlm.events) if self.game_tlm is not None else []
        for when, name in events:
            if when >= w["epoch"] and (when, name) not in w["events"]:
                w["events"].add((when, name))
                log.info("eject +%.2f s: event %s", when - w["epoch"], name)
        # out of your seat: EVA in space, but over a planet the game may say ON_FOOT or UNSPECIFIED while you fall,
        # so anything but SEATED counts. Seated in another ship (an escape pod) counts too, and so does the event.
        left = tel.live and tel.locomotion is not None and (
            tel.locomotion != "SEATED" or (tel.ship and tel.ship != w["ship"]))
        left = left or any(name == "ACTOR_LEAVE_SEAT" for _, name in w["events"])
        if left:
            self._eject_watch = None
            log.info("eject: the game says you've left %s, after %.2f s", w["ship"], since)
            self.signal_lost()
        elif since > EJECT_WATCH_S:
            self._eject_watch = None
            log.info("eject: still in %s after %.0f s, so no SIGNAL LOST (this ship may not have an ejection seat)",
                     w["ship"], EJECT_WATCH_S)

    def signal_lost(self):
        """You've ejected: SIGNAL LOST for a moment, as if the ship's feed had cut out, if that's on in Settings."""
        if self.cfg["eject"].get("signal_lost", True):
            self.signal_lost_until = self.t + SIGNAL_LOST_S
            log.info("ejected: SIGNAL LOST")

    def _draw_static(self, sym, S, title="SIGNAL LOST", under="NO CARRIER"):
        """Faint static, a rolling band, and SIGNAL LOST. It never flashes, and alert borders still go on top."""
        p = self.paint
        dim = p.color("dim")
        rng = random.Random(int(self.t * 15))         # the static changes 15 times a second
        for _ in range(260):
            k = rng.uniform(0.12, 0.45)
            x, y, w = rng.randrange(S), rng.randrange(S), rng.randrange(p.px(2), p.px(34))
            pygame.draw.rect(sym, tuple(round(c * k) for c in dim), (x, y, w, p.px(2)))
        band = round((self.t * 0.35 % 1.0) * S)
        sym.fill(tuple(round(c * 0.18) for c in dim), (0, band, S, p.px(26)))
        mid = round(S * 0.45)
        r = pygame.Rect(0, 0, round(S * 0.6), p.px(120))
        r.center = (S // 2, mid)
        p.tile(sym, r, (0, 0, 0), cut=8)
        p.text(sym, title, (S / 2, mid - p.px(16) - p.cap_shift(p.px(50))), size=50, color="fg")
        p.text(sym, under, (S / 2, mid + p.px(34) - p.cap_shift(p.px(22))), size=22, color="dim")

    def _handle_input(self, e):
        kind = e[0]
        if kind in ("connected", "disconnected"):
            self.held.clear()
            if kind == "connected" and self.mfd_lights is not None:
                self.mfd_lights.refresh()
        elif kind == "button":     # tracked on every page, so a release is never missed
            act = self.hw.button_action(e[1])
            # Any press skips the startup animation, and still does its job. Turning the knob doesn't skip
            # it, because pushing the knob can easily turn it a notch too.
            if e[2] and act not in ("brt_up", "brt_down"):
                self._stop_animation(f"skipped by {act or f'button {e[1] + 1}'}")
            if act:
                (self.held.add if e[2] else self.held.discard)(act)
            # the knob push is the on/off switch, except while mapping buttons: then it's one more button
            if e[2] and (act != "brt_push" or self.page.exclusive) and self._wake(act):
                return
        if kind == "connected":
            joy = self.hw.mfd
            vid, pid = vidpid(joy)
            log.info("MFD connected: %r %04X:%04X", joy.get_name(), vid, pid)
            held = [b + 1 for b in range(joy.get_numbuttons()) if joy.get_button(b)]
            axes = [round(joy.get_axis(a), 3) for a in range(joy.get_numaxes())]
            log.info("  buttons held now: %s  axes: %s", held, axes)
            self.popup_text("MFD CONNECTED")
            if not self.cfg["controls"]["mapped"] and not self._map_autostarted:
                self._map_autostarted = True
                self.goto("MAP")
            else:
                self.sync_held()
            return
        if kind == "disconnected":
            self.popup_text("MFD DISCONNECTED")
            if self.page.name == "MAP" and not self.page.done:
                self.go_home()
            return
        if self.mirroring and kind == "button":
            act = self.hw.button_action(e[1])
            if act and act.startswith(("osb", "inner")):
                self.mirror.button(act[3:] if act.startswith("osb") else f"i{act[5:]}", e[2])
            elif act in ("sym_up", "sym_down") and self.book is not None:
                if e[2]:
                    self.mirror.step(-1 if act == "sym_up" else +1)       # the next panel in the editor
            elif act:
                before = self.profile
                self.do_action(act, e[2], quiet=True)       # the knob, CONT, lights and switches still work
                if self.profile != before:
                    self.mirror.position(self.profile)
            return
        page = self.page
        if page.raw_input:
            page.on_raw(e)
        if page.exclusive or page is not self.page:
            return
        if kind == "button":
            act = self.hw.button_action(e[1])
            if act:
                self.do_action(act, e[2])
        elif kind == "axis":
            m = self.hw.axis_mapping(e[1])
            if m and m.get("action") == "brightness":
                self.set_brt_axis(e[2], m)

    def _own_job(self, act):
        """What one of the MFD's other controls (DAY/NGT, SYM, CONT, GAIN) does instead of its usual job, if you've given
        it one in the editor. Only while your panel is showing: on MENU and the other pages, and while the editor's
        preview is on the MFD, each control does its usual job, so nothing of yours is ever sent from there."""
        if self.book is None or self.mirroring or self.page is not self.pages["SHIP"]:
            return None
        return self.book.controls.get(act)

    def _do_own_job(self, act, job):
        does, page = job["does"], self.pages["SHIP"]
        if does == "keys":
            if not self._too_soon():
                page.send_own(job["keys"], job.get("name") or panels.CONTROLS[act][0].upper())
        elif does in ("panel_next", "panel_prev"):
            self.step_panel(+1 if does == "panel_next" else -1)
        elif does == "open":
            self.open_panel(job.get("panel", ""))
        elif does == "stopwatch":
            page.toggle_stopwatch()

    def do_action(self, act, down, quiet=False):
        job = self._own_job(act)
        if job is not None:
            if down:
                self._do_own_job(act, job)
            return
        if act.startswith("osb") or act.startswith("inner"):
            if down:
                try:
                    if act.startswith("osb"):
                        self.press_osb(int(act[3:]))
                    else:
                        self.press_inner(int(act[5:]))
                except ValueError:
                    pass
            else:
                self.page.on_release()       # (a button that waits to see whether it's a tap or a hold)
        elif act in ("brt_up", "brt_down"):
            if down:
                self.knob_turn(+1 if act == "brt_up" else -1)
        elif act == "power_off":
            self.off_switch = down
        elif act == "brt_push":
            # The real MFD turns fully off on every page. A preview can't: on always-lit pages (TEST) you
            # couldn't see it was off, and it would only look switched off after leaving the page.
            if down and (self.hardware or not self.page.force_on):
                self._stop_mirror()
                self.power.toggle(self.clock())
        elif act in ("mode_day", "mode_ngt"):
            if down:
                step = +1 if act == "mode_day" else -1
                self.step_lights(step)
                self._light_repeat = [act, step, self.t + LIGHT_HOLD_S]
        elif act.startswith("profile_"):
            if down:
                self.set_profile(int(act[-1]), quiet)
            elif "profile_2" not in self.hw.mapped_actions() and not (
                    self.hw.action_held("profile_1") or self.hw.action_held("profile_3")):
                self.set_profile(2, quiet)  # centre position has no button of its own
        elif act in ("cont_up", "cont_down"):
            if down:
                self.step_glow(+1 if act == "cont_up" else -1)
        elif act in ("sym_up", "sym_down") and self.book is not None and not self.page.raw_input:
            if down:
                self.step_panel(-1 if act == "sym_up" else +1)
        elif down:
            self.popup_text(act.upper().replace("_", " "), 0.8)  # GAIN is spare for now (TEST shows SYM too)

    def sync_held(self):
        """Apply the current position of latching switches (on connect / after mapping)."""
        hw = self.hw
        if not hw.mfd:
            return
        mapped = hw.mapped_actions()
        for act in sorted(HELD_ACTIONS & mapped):
            if hw.action_held(act):
                self.do_action(act, True, quiet=True)
        self.off_switch = hw.action_held("power_off")
        if ({"profile_1", "profile_3"} & mapped and "profile_2" not in mapped
                and not hw.action_held("profile_1") and not hw.action_held("profile_3")):
            self.set_profile(2, quiet=True)
        for k, m in self.cfg["controls"]["axes"].items():
            try:
                a = int(k) - 1
            except ValueError:
                continue
            if m.get("action") == "brightness" and a < hw.mfd.get_numaxes():
                self.set_brt_axis(hw.mfd.get_axis(a), m, quiet=True)

    def on_key(self, key):
        """Keyboard shortcuts (window preview, or whenever the window has focus)."""
        if key == pygame.K_ESCAPE:
            if self.page.name == "MAP":
                self.go_home()
            elif self.window_mode:
                self.quit()
            return
        if self.page.exclusive:
            return
        if key in (pygame.K_1, pygame.K_2, pygame.K_3):
            self.set_profile(key - pygame.K_0)
        elif key == pygame.K_n:
            self.step_lights(-1)
        elif key == pygame.K_d:
            self.step_lights(+1)
        elif key in (pygame.K_UP, pygame.K_EQUALS, pygame.K_PLUS, pygame.K_KP_PLUS):
            self.step_brt(+1)
        elif key in (pygame.K_DOWN, pygame.K_MINUS, pygame.K_KP_MINUS):
            self.step_brt(-1)
        elif key == pygame.K_o:
            self.off_switch = not self.off_switch
        elif key == pygame.K_m:
            self.goto("MAP")
        elif key == pygame.K_t:
            self.goto("TEST")
        elif key == pygame.K_c:
            self.goto("CAL")
        elif key == pygame.K_b:
            self.play_startup()

    def on_click(self, pos):
        """Clicking next to a label presses that OSB (handy in the window preview)."""
        if self.page.exclusive or not (self.display_on or self.page.force_on):
            return
        sw, sh = self.screen.get_size()
        px, py = pos[0] * self.panel_size[0] / sw, pos[1] * self.panel_size[1] / sh
        vx, vy, S = self.viewport()
        lx, ly = px - vx, py - vy
        lay = self.osb_layout()
        for n in range(1, 21):
            if osb_hit(n, S, lay).collidepoint(lx, ly):
                self.press_osb(n)
                return

    # ---- loop -----------------------------------------------------------------
    def run(self):
        clock = pygame.time.Clock()
        fps = max(5, int(self.cfg["display"]["fps"]))
        while self.running:
            on = self.display_on or self.page.force_on
            dt = clock.tick(ANIMATION_FPS if self.animating else fps if on else 10) / 1000.0
            for ev in pygame.event.get():
                self.handle_event(ev)
            self.update(dt)
            self.render()

    def update(self, dt):
        self.t += dt
        for e in self.hw.poll():
            self.on_input(e)
        self._update_power()
        self._send_off_again()
        if self._light_repeat is not None:
            act, step, when = self._light_repeat
            if act not in self.held:
                self._light_repeat = None
            elif self.t >= when:
                self.step_lights(step)
                self._light_repeat[2] = self.t + LIGHT_REPEAT_S
        if self.book is not None and self.book.poll():
            self._follow_book()
        self.tel.update(dt)
        self._update_eject()
        changes = self.situation.update(self.tel, self.t)
        self._remember_ship()
        if self.book is not None:
            self._update_auto()              # before the effects, so DATA LINK brings in the new panel
        self.fx.update(dt, changes)
        self.page.update(dt)
        self._update_alerts()
        self._update_news()
        if self.mfd_lights is not None and self._mfd_was_on is not None:
            self.mfd_lights.set(self._light_level(self._mfd_was_on))     # with this frame's alerts, like the border
        if self.crt.active:
            self.crt.update(dt, self.mfd_screen is None or self.mfd_screen.lit)
            if not self.crt.active:
                log.info("startup animation finished")
        if self.crt_off.active:
            self.crt_off.update(dt)
        if self.crt_down.active:
            self.crt_down.update(dt)
        if self._dirty_at is not None and self.t - self._dirty_at > 2.0:
            self.save_state()
        if self.t >= self._next_mon_check:
            self._next_mon_check = self.t + MONITOR_CHECK_S
            self.check_monitor()
            self._check_screen_device()
        if self._no_screen_notice_at is not None and self.t >= self._no_screen_notice_at:
            self._no_screen_notice_at = None
            if self.mon is None and self.tray is not None:
                log.info("still no MFD screen, so a notification says so")
                self.tray.notify(*NO_SCREEN_NOTICE)

    def mark_dirty(self):
        self._dirty_at = self.t

    def save_state(self):
        self._dirty_at = None
        if self.args.snapshot:
            return
        state = {
            "brt": round(self.brt, 3),
            "glow": self.glow,
            "lights": self.lights,
            "profile": self.profile,
            "profile_pages": {str(k): v for k, v in self.profile_pages.items()},
        }
        if self.backlight is not None:
            state["backlight"] = self.backlight
        if self.book is not None:
            state["panels"] = dict(self.book.current)
        if self.ships_seen:
            state["ships"] = list(self.ships_seen)
        save_state(state)

    # ---- drawing --------------------------------------------------------------
    def render(self):
        panel = self.panel
        panel.fill((0, 0, 0))
        vx, vy, S = self.viewport()
        if self.show_hidden_area:
            self._draw_hidden(panel, vx, vy, S)
        if self.display_on or self.page.force_on:
            alert = None if self.mirroring else self._alert_color()
            crt = next((c for c in (self.crt_down, self.crt, self.crt_off) if c.active), None)
            if crt is None:
                panel.blit(self._mirror_page(S) if self.mirroring else self._draw_page(S, alert), (vx, vy))
            else:
                area = pygame.Rect(vx, vy, S, S)
                page = None
                if crt.shows_page:
                    page = self._mirror_page(S) if self.mirroring else self._draw_page(S)
                crt.draw(panel, area, page, self.paint.color("fg"), self.intensity())
                if alert:
                    self._draw_alert_on_top(panel.subsurface(area), alert)
        if panel is not self.screen:
            self.screen.blit(pygame.transform.smoothscale(panel, self.screen.get_size()), (0, 0))
        pygame.display.flip()

    @property
    def alerting(self):
        """A HIT or missile alert is up. Nothing is white then, so nothing competes with it."""
        return self.t < self.hit_until or self.misl_alert

    def _mix_white(self):
        """Work out "prompt" (thin parts) and "prompt_fill" (filled boxes) for the current glow."""
        for name, boost in WHITE_GLOW.items():
            k = 1 + boost * self.glow
            self.paint.colors[name] = tuple(round(c / k) for c in self.cfg["colors"]["prompt"])

    def _draw_page(self, S, alert=None):
        """The finished page (glow and brightness included) for the visible square, with the alert frame
        around it if a color is given."""
        if self.sym is None or self.sym.get_width() != S:
            self.sym = pygame.Surface((S, S), 0, 32)
        sym = self.sym
        sym.fill((0, 0, 0))
        self.paint.scale = S / BASE
        self._mix_white()
        self.soft_areas.clear()
        self.fx_boxes.clear()
        if self.t < self.signal_lost_until:
            self._draw_static(sym, S)
        elif self.fx.static and self.fx.showing:
            self._draw_static(sym, S, "SIGNAL LOST", "NO LIFE SIGNS")      # you've died
        else:
            self.page.draw(sym)
            self._draw_frame(sym, S)
            self.fx.draw_over(sym, S)
        if alert:
            self._draw_alert_frame(sym, S, alert)
        apply_glow(sym, self.glow)
        if alert:
            self._clear_frame_gaps(sym, S)
        for rect, level in self.soft_areas:
            m = round(255 * level)
            sym.fill((m, m, m), rect, special_flags=pygame.BLEND_MULT)
        self._dim_fx(sym, S, alert)
        self._draw_popup(sym, S)
        self._dim_to_brightness(sym)
        return sym

    def _dim_fx(self, sym, S, alert):
        """Dim the labels an effect has chosen, after the glow, so they really look dimmer. Where two overlap, the
        later one counts, so nothing is dimmed twice. Never the alert frame."""
        if not self.fx_boxes:
            return
        if self._fx_mask is None or self._fx_mask.get_size() != (S, S):
            self._fx_mask = pygame.Surface((S, S), 0, 32)
        mask = self._fx_mask
        mask.fill((255, 255, 255))
        inside = pygame.Rect(0, 0, S, S)
        if alert:
            edge = round(FRAME_PX * S / BASE)
            inside.inflate_ip(-2 * edge, -2 * edge)
        for rect, level in self.fx_boxes:
            m = round(255 * level)
            mask.fill((m, m, m), rect.clip(inside))
        sym.blit(mask, (0, 0), special_flags=pygame.BLEND_MULT)

    def _dim_to_brightness(self, surf):
        f = self.intensity()
        if f < 0.995:
            m = max(0, min(255, int(255 * f)))
            surf.fill((m, m, m), special_flags=pygame.BLEND_MULT)

    def _draw_alert_on_top(self, target, color):
        """The alert frame by itself, over the startup animation, so neither one hides the other."""
        S = target.get_width()
        frame = pygame.Surface((S, S), 0, 32)
        self._draw_alert_frame(frame, S, color)
        apply_glow(frame, self.glow)
        self._clear_frame_gaps(frame, S)
        self._dim_to_brightness(frame)
        self._ring(target, S, 0, FRAME_PX, (0, 0, 0))
        target.blit(frame, (0, 0), special_flags=pygame.BLEND_RGB_ADD)

    def soften(self, rect, level):
        """Dim part of the page this frame, after the glow is added. A darker color isn't enough on
        its own, because the glow can bring it back to full brightness."""
        self.soft_areas.append((pygame.Rect(rect), level))

    def _draw_frame(self, sym, S):
        p = self.paint
        osb = self.cfg["osb"]
        lay, inset, fs = self.osb_layout(), osb["inset"] * S / BASE, osb["font_size"]
        labels = dict(self.page.labels())
        if self.page.menu_button and 18 not in labels:
            # MENU is dim: it's on every page, and it isn't one of the ship's buttons. It's lit while you're in MENU
            labels[18] = ("MISL\nCLR", True, "missile") if self._misl_button() else ("MENU", False, "dim")
        inner = dict(self.page.inner_labels())
        slider = self.page.slider_parts(S)
        osb10 = None   # right edge of the top-right label (when filled), so the clock can avoid it
        for where, edge, labs, flash_state in (
                (osb_anchor, osb_edge_point, labels, self.osb_flash),
                (inner_anchor, inner_edge_point, inner, self.inner_flash)):
            for n, lab in labs.items():
                text, boxed, color = norm_label(lab)
                x, y, anchor = where(n, S, lay, inset)
                black = where is inner_anchor
                ex, ey, side = edge(n, S, lay)
                thin = "prompt" if color == "prompt_fill" else color
                tick = p.dim_of(color) if black and p.is_normal(color) else p.color(thin)
                part = slider.get(f"i{n}" if black else n)
                if part == "middle":
                    x += styles.INWARD[side][0] * p.px(styles.SLIDER_SHIFT)
                look = self.page.symbol_style(f"i{n}" if black else n) if text in ("+", "-") else None
                if look == "words":
                    text, look = "INC" if text == "+" else "DEC", None
                bent = look == "bent_arrows" and side in "LR"
                if look is None:       # (one of the sit-down styles scrambles the words for a moment)
                    text = self.fx.label_text(f"i{n}" if black else n, x / S, y / S, text)
                if self.page.osb_ticks and inset >= p.px(22) and not bent and part != "end":
                    if self.style["marks"] == "upright" and self.style["black_marks"] == "12":
                        self._draw_mark(sym, ex, ey, side, black, tick)
                    else:
                        styles.draw_mark(p, sym, ex, ey, side, black, tick, inset, text, self.style)
                if side in "LR" and text not in ("+", "-"):
                    y -= p.cap_shift(p.px(fs))      # centre the capitals on the mark
                # lit buttons are filled solid (like a backlit switch); a press flips it briefly
                flash = flash_state[0] == n and self.t - flash_state[1] < 0.15
                if boxed == flash:
                    color = thin            # just the text, no box
                k = self.fx.label_k(f"i{n}" if black else n, y / S, x / S)
                if bent:
                    styles.draw_bent_arrow(p, sym, text, ex, ey, side, inset, color, tick, boxed != flash)
                elif look == "hollow_arrows":
                    p.symbol(sym, text, (x, y), color=color, anchor=anchor, inverse=boxed != flash)
                elif look is not None:
                    p.symbol(sym, text, (x, y), color=color, anchor=anchor, inverse=boxed != flash, style=look)
                else:
                    p.text(sym, text, (x, y), size=fs, color=color, anchor=anchor, inverse=boxed != flash)
                if k > 0:      # dimmed while the game isn't in front, or coming in with the data link: the label and its mark
                    w, h = p.measure(text, fs) if look is None and not bent else (p.px(44), p.px(44))
                    box = pygame.Rect(0, 0, w, h)
                    setattr(box, anchor, (round(x), round(y)))
                    box.union_ip(pygame.Rect(round(ex) - p.px(14), round(ey) - p.px(16), p.px(28), p.px(32)))
                    self.fx_boxes.append((box.inflate(p.px(16), p.px(12)), fx_level(k)))
                if where is osb_anchor and n == 10:
                    osb10 = x + p.measure(text, fs)[0] / 2 + p.px(6)

        c, cs = S * 0.033, 24  # corner inset (clear of the 20 px alert frame) and text size
        if self.hw.mfd is None and not self.args.snapshot:
            p.text(sym, "NO MFD", (c, S - c), size=cs, anchor="bottomleft", color="warn")
        elif self.tel.source != "TLM":      # live telemetry is the normal case: only show when it isn't
            p.text(sym, self.tel.source, (c, S - c), size=cs, anchor="bottomleft", color="dim")
        if self.clock_style == "24h":
            clock = time.strftime("%H:%M")
        else:
            clock = time.strftime("%I:%M %p").lstrip("0")
        # the clock is the widest corner item: if it doesn't fit next to an OSB 10 label it leaves
        # off AM/PM, and then gets smaller if it has to
        clock_size = cs
        if osb10 is not None:
            room = S - c - p.px(4) - osb10 - p.px(4)
            if p.measure(clock, cs)[0] > room:
                clock = clock.split(" ")[0]
            while clock_size > 16 and p.measure(clock, clock_size)[0] > room:
                clock_size -= 2
        p.text(sym, clock, (S - c, c), size=clock_size, anchor="topright", color="dim")

    @property
    def popup_showing(self):
        return self.popup is not None and self.t < self.popup[2] and not self.page.prompting

    @staticmethod
    def popup_rect(S):
        left, top, right, bottom = (round(S * v) for v in POPUP_AREA)
        return pygame.Rect(left, top, right - left, bottom - top)

    def _draw_popup(self, sym, S):
        """Brightness, lights, contrast and short messages, on a solid panel. It's drawn on its own and added
        after the page's glow and dimming, so nothing shows through it and no part of it gets dimmed."""
        menu = self.page.menu
        if menu is None and not self.popup_showing:
            return
        if self.t < self.signal_lost_until or (self.fx.static and self.fx.showing) or \
                (menu is None and getattr(self.page, "warning_up", False)):
            return                 # nothing covers SIGNAL LOST or the big EJECT warning
        if menu is None and self.popup[0] == "link":
            self.fx.draw_banner(sym, S, *self.popup[1])       # sitting down, in the style you've chosen (effects.py)
            return
        p, area = self.paint, self.popup_rect(S)
        panel = pygame.Surface(area.size, 0, 32)
        border = panel.get_rect().inflate(-2 * p.px(5), -2 * p.px(5))      # leaves a black gap around it
        p.tile(panel, border, w=3)
        inside = border.inflate(-2 * p.px(18), -2 * p.px(11))
        kind, text, _ = self.popup if menu is None else ("menu", None, None)
        size = 30
        if kind == "menu":
            self._draw_menu(panel, inside, *menu)
        elif kind == "text":
            size = 34
            while size > 16 and (p.measure(text, size)[0] > inside.w or p.measure(text, size)[1] > inside.h):
                size -= 1
            p.text(panel, text, (inside.centerx, inside.centery - p.cap_shift(p.px(size))), size=size)
        else:
            if kind == "brt":
                label, level = "BRT", self.brt
            elif kind == "lights":
                label, level = "LIGHTS", self.lights / 100
            else:  # "cont"
                label, level = "CONT", self.glow / GLOW_MAX
            value = "OFF" if kind == "lights" and not self.lights else f"{round(level * 100)}%"
            bar = pygame.Rect(inside.x, 0, inside.w, p.px(22))
            bar.bottom = inside.bottom
            y = (inside.top + bar.top - p.px(6)) // 2 - p.cap_shift(p.px(size))
            p.text(panel, label, (inside.left, y), size=size, anchor="midleft")
            p.text(panel, value, (inside.right, y), size=size, anchor="midright")
            p.rect(panel, bar, w=2)
            fill = bar.inflate(-2 * p.px(4), -2 * p.px(4))
            fill.w = round(fill.w * max(0.0, min(1.0, level)))
            if fill.w:
                p.rect(panel, fill, w=0)
        apply_glow(panel, self.glow)
        sym.blit(panel, area)

    def _draw_menu(self, panel, inside, title, options, selected, left):
        """A row of choices on the popup panel, the selected one filled in, over a bar that runs down to
        when it's used."""
        p = self.paint
        fill, thin = ("fg", "fg") if self.alerting else ("prompt_fill", "prompt")
        bar = pygame.Rect(inside.x, 0, inside.w, p.px(6))
        bar.bottom = inside.bottom + p.px(3)
        top = inside.top - p.px(3)
        box_h = bar.top - p.px(8) - top
        box_w, gap = p.px(48), p.px(8)
        y = top + box_h // 2
        x = inside.right - len(options) * box_w - (len(options) - 1) * gap
        size = 28
        while size > 14 and p.measure(title, size)[0] > x - inside.left - p.px(12):
            size -= 1
        p.text(panel, title, (inside.left, y - p.cap_shift(p.px(size))), size=size, anchor="midleft")
        for i, option in enumerate(options):
            box = pygame.Rect(x + i * (box_w + gap), top, box_w, box_h)
            p.tile(panel, box, w=0 if i == selected else 2, color=fill if i == selected else "dim")
            p.text(panel, option, (box.centerx, box.centery - p.cap_shift(p.px(30))), size=30,
                   color=(0, 0, 0) if i == selected else "dim")
        bar.w = round(bar.w * max(0.0, min(1.0, left)))
        if bar.w:
            p.rect(panel, bar, w=0, color=thin)

    def _draw_mark(self, sym, ex, ey, side, black, color):
        """Upright mark beside a button: "this is a button". It's taller, brighter and a bit wider for
        green buttons than for black ones (on foot they're equally dim, so height tells them apart). A sideways line reads as part of the label ("-" became "- -")."""
        p = self.paint
        w, h = (p.px(4), p.px(BLACK_MARK_PX)) if black else (p.px(5), p.px(MARK_PX))
        if side == "L":        # the side marks sit on the group lines, mirrored left and right
            left = round(ex) + p.px(EDGE_LINE_PX) - 1 - w // 2
        elif side == "R":
            left = round(ex) - p.px(EDGE_LINE_PX) - (w - 1 - w // 2)
        else:
            left = round(ex) - w // 2
        if side == "T":
            top = round(ey) + p.px(2)
        elif side == "B":
            top = round(ey) - p.px(2) - h
        else:
            top = round(ey) - h // 2
        pygame.draw.rect(sym, color, (left, top, w, h))

    def _alert_look(self):
        """The alert that's up, in the style you've chosen (see alerts.py): (its color, how bright the whole frame is
        from 0 to 1, the parts of the frame that are brighter). None when there's no alert. HIT is red and sudden, a
        missile is orange and keeps going, and a missile warning always wins. Just the edge of the screen, never a
        flash of the whole display. None during SIGNAL LOST: you've ejected, so they're not yours any more."""
        if self.t < self.signal_lost_until or self.fx.alerts_hidden:
            return None
        if self.misl_alert:
            return (self.paint.color("missile"), *alerts.missile_look(self.alert_styles["missile"], self.t))
        if self.t < self.hit_until:
            return (self.paint.color("alert"), *alerts.hit_look(self.alert_styles["hit"], self.t - self.hit_at, self.t))
        return None

    def _alert_color(self):
        """Colour of the whole alert frame right now, or None when there's no alert. Black between flashes, so the
        button ticks underneath don't flash as well."""
        look = self._alert_look()
        if look is None:
            return None
        (r, g, b), k, _ = look
        return (r, g, b) if k >= 1 else (int(r * k), int(g * k), int(b * k))

    def _draw_alert_frame(self, sym, S, color):
        """Solid band whose inner edge breaks up into dimmer and dimmer lines, on black. Then the parts of it that
        are brighter than the rest: the segments of a missile warning that move, or HIT's corners."""
        self._ring(sym, S, 0, FRAME_PX, (0, 0, 0))
        for offset, width, level in FRAME_BANDS:
            self._ring(sym, S, offset, width, tuple(int(c * level) for c in color[:3]))
        look = self._alert_look()
        if look is None or not look[2]:
            return
        for offset, width, band in FRAME_BANDS:
            o, w = round(offset * S / BASE), max(1, round(width * S / BASE))
            length = S - 2 * o
            for start, end, level in look[2]:
                rgb = tuple(int(c * band * level) for c in look[0][:3])
                for side, a, b in alerts.pieces(start, end):
                    a, b = round(a * length), round(b * length)
                    if b > a:
                        pygame.draw.rect(sym, rgb, ((o + a, o, b - a, w), (S - o - w, o + a, w, b - a),
                                                    (S - o - b, S - o - w, b - a, w), (o, S - o - b, w, b - a))[side])

    def _clear_frame_gaps(self, sym, S):
        """The glow bleeds into the gaps between the lines; make them black again."""
        for (offset, width, _), (following, _, _) in zip(FRAME_BANDS, FRAME_BANDS[1:]):
            self._ring(sym, S, offset + width, following - offset - width, (0, 0, 0))

    @staticmethod
    def _ring(sym, S, offset, width, color):
        o, w = round(offset * S / BASE), max(1, round(width * S / BASE))
        pygame.draw.rect(sym, color, (o, o, S - 2 * o, S - 2 * o), w)

    def _draw_hidden(self, panel, vx, vy, S):
        pw, ph = self.panel_size
        col = (22, 22, 22)
        if vy > 0:
            pygame.draw.rect(panel, col, (0, 0, pw, vy))
            self.hint_paint.text(panel, "HIDDEN BEHIND THE MFD BEZEL\n(WINDOW PREVIEW ONLY)", (pw / 2, vy / 2), size=18)
        if vy + S < ph:
            pygame.draw.rect(panel, col, (0, vy + S, pw, ph - vy - S))
        if vx > 0:
            pygame.draw.rect(panel, col, (0, vy, vx, S))
        if vx + S < pw:
            pygame.draw.rect(panel, col, (vx + S, vy, pw - vx - S, S))

    # ---- tools ----------------------------------------------------------------
    def snapshot(self, out_dir):
        out = Path(out_dir)
        out.mkdir(parents=True, exist_ok=True)
        for name in ("MENU", "HSI", "SYS", "SHIP", "TEST", "CAL", "MAP"):
            self.brt, self.popup = 1.0, None
            self.goto(name, remember=False)
            for _ in range(5):
                self.update(0.3)
            if name == "HSI":
                self.popup_brt()
            self.render()
            path = out / f"{name.lower()}.png"
            pygame.image.save(self.panel, str(path))
            print(path)

    def shutdown(self):
        self.keys.close()     # never leave a key down in the game
        if self.mirror is not None:
            self.mirror.close()
        if self._dirty_at is not None:
            self.save_state()
        if self.game_watch is not None:
            self.game_watch.close()
        if self.mfd_lights is not None:
            self.mfd_lights.close(percent_to_level(self.lights) if self.restore_on_exit else None)
        if self.mfd_screen is not None:
            if self.restore_on_exit:
                if not self.mfd_screen.close(on=True, backlight=self.backlight):
                    log.warning("couldn't confirm the MFD screen is on - if it's dark, push the BRT knob or restart the MFD app")
            else:
                self.mfd_screen.close(timeout=1.0)
        if self.tray is not None:
            self.tray.close()
        self.sounds.close()
        pygame.quit()


# ---------------------------------------------------------------------------
def list_devices():
    print("Monitors:")
    for m in winmon.list_monitors():
        print("  ", m)
    pygame.joystick.init()
    print("Game controllers:")
    for i in range(pygame.joystick.get_count()):
        j = pygame.joystick.Joystick(i)
        vid, pid = vidpid(j)
        print(f"   {j.get_name()!r}  {vid:04X}:{pid:04X}  buttons={j.get_numbuttons()} axes={j.get_numaxes()}")
    if pygame.joystick.get_count() == 0:
        print("   (none)")


def setup_logging(verbose, logfile):
    DATA.mkdir(parents=True, exist_ok=True)
    handlers = [logging.FileHandler(DATA / logfile, mode="w", encoding="utf-8")] if logfile else []
    if sys.stderr is not None:
        handlers.append(logging.StreamHandler())
    logging.basicConfig(level=logging.DEBUG if verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s", handlers=handlers)


ALREADY_RUNNING_TEXT = ("SC MFD is already running. Its icon is in the tray by the clock, and may be hidden under the "
                        "^ arrow.\n\nTo start it again, right-click the icon and choose Restart the MFD app.")


def _say_already_running():
    """A message box, so starting it a second time doesn't look like nothing happened."""
    try:
        ctypes.windll.user32.MessageBoxW(None, ALREADY_RUNNING_TEXT, "SC MFD", 0x40 | 0x10000)   # information, in front
    except (AttributeError, OSError):
        pass


def close_running(wait_s=10.0):
    """Ask the MFD app that's running to close, as Exit in its tray menu would, and wait for it. If it doesn't, it's
    made to. Only ever an MFD app: Windows may have given its number to another program since. True if one was closed."""
    try:
        pid = int(PID_PATH.read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return False
    if pid == os.getpid() or not _is_mfd_app(pid):
        return False
    hidden = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    subprocess.run(["taskkill", "/pid", str(pid)], capture_output=True, creationflags=hidden, timeout=30)
    if not _ended(pid, wait_s):
        subprocess.run(["taskkill", "/pid", str(pid), "/f"], capture_output=True, creationflags=hidden, timeout=30)
        _ended(pid, 3.0)
    return True


def _is_mfd_app(pid):
    try:
        done = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command",
                               f"(Get-CimInstance Win32_Process -Filter 'ProcessId={int(pid)}').CommandLine"],
                              capture_output=True, text=True, errors="replace", timeout=30,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired):
        return False
    line = done.stdout.lower()
    mine = "scmfd" in line or (FROZEN and os.path.basename(sys.executable).lower() in line)
    return mine and "scmfd.editor" not in line and "--editor" not in line


def _ended(pid, secs):
    """Wait for a program to end. True once it has, or if it already had."""
    k32 = ctypes.windll.kernel32
    handle = k32.OpenProcess(0x00100000, False, int(pid))      # SYNCHRONIZE
    if not handle:
        return True
    try:
        return k32.WaitForSingleObject(handle, int(secs * 1000)) == 0
    finally:
        k32.CloseHandle(handle)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="scmfd", description="Star Citizen display for the WINCTRL CarrierAce MFD")
    ap.add_argument("--window", action="store_true", help="run in a normal window on the main monitor (testing)")
    ap.add_argument("--map", action="store_true", help="start with the button-mapping wizard")
    ap.add_argument("--list", action="store_true", help="list monitors and game controllers, then exit")
    ap.add_argument("--snapshot", metavar="DIR", help="render each page to a PNG in DIR, then exit")
    ap.add_argument("--background", action="store_true",
                    help="start in the tray, with the screen off until it's needed (used to start with Windows)")
    ap.add_argument("-v", "--verbose", action="store_true", help="log every button press")
    ap.add_argument("--replace", action="store_true", help="close the MFD app that's running first (a restart)")
    args = ap.parse_args(argv)

    winmon.set_dpi_aware()
    if args.list:
        list_devices()
        return
    # Before touching the log: it belongs to the MFD app that's running, if there is one. This lock is the same one
    # earlier versions use, so two versions can never react to the same button.
    if args.replace and not args.snapshot:
        close_running()
    if not args.snapshot and not winmon.single_instance("SCMFD_single_instance"):
        print("An MFD app is already running. Close it first (Exit in its tray menu).")
        if sys.stderr is None and not (args.background or args.replace):
            _say_already_running()      # started by hand from Explorer, where nothing printed can be seen
        sys.exit(ALREADY_RUNNING)
    fullscreen = not (args.window or args.snapshot)
    setup_logging(args.verbose, "scmfd.log" if fullscreen else None if args.snapshot else "scmfd-window.log")
    log.info("SC MFD %s starting (pygame-ce %s)", __version__, pygame.version.ver)
    if args.snapshot:
        os.environ["SDL_VIDEODRIVER"] = "dummy"
    elif fullscreen:
        PID_PATH.write_text(str(os.getpid()))

    app = None
    try:
        store = panels.Store()
        cfg = panels.load_settings(store, write=not args.snapshot)
        app = App(args, cfg=cfg, store=None if args.snapshot else store)
        app.start()
        if args.snapshot:
            app.snapshot(args.snapshot)
        else:
            app.run()
    except Exception:
        log.exception("crashed")
        raise
    finally:
        if app is not None:
            app.shutdown()
        if fullscreen:
            PID_PATH.unlink(missing_ok=True)
        log.info("stopped")
