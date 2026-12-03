"""MFD pages. Each page draws into the visible square and declares its OSB labels.

labels() returns {osb_number: label}; a label is "TEXT", ("TEXT", boxed) or
("TEXT", boxed, color). OSB 18 shows MENU automatically unless the page uses it."""
import copy
import logging
import math
import time
from collections import deque

import pygame

from . import __version__, hangar, keys, layout, styles
from .config import DEFAULTS, save_config
from .hw import vidpid
from .render import BASE, EDGE_LINE_PX, inner_edge_point, osb_edge_point

log = logging.getLogger("scmfd.pages")

# MENU's button (see app.press_osb). While a missile warning is up, on the pages where it would open MENU, it's MISL CLR
# instead and clears the warning. It's never one of a panel's own buttons, so a late press can't set off a game
# button, and a game button can't clear a warning.
MENU_OSB = 18


def norm_label(lab):
    if isinstance(lab, str):
        return lab, False, "fg"
    return lab[0], (lab[1] if len(lab) > 1 else False), (lab[2] if len(lab) > 2 else "fg")


class Page:
    name = "?"
    menu_button = True   # frame puts MENU on OSB 18
    raw_input = False    # receives raw MFD events via on_raw()
    exclusive = False    # raw events only, no normal button actions
    force_on = False     # draw even when the display is switched OFF
    osb_ticks = True     # upright mark at the screen edge beside each button label
    transient = False    # never remembered as a profile's page
    prompting = False      # waiting for another press ("PRESS AGAIN" or a menu): popups must not cover it
    menu = None            # menu to show on the popup panel: (title, options, selected, time left 0-1)

    def __init__(self, app):
        self.app = app

    @property
    def p(self):
        return self.app.paint

    def labels(self):
        return {}

    def on_osb(self, n):
        pass

    def inner_labels(self):
        """Labels for the 16 inner buttons in the gaps between the green ones."""
        return {}

    def on_inner(self, i):
        pass

    def on_release(self):
        """A button around the screen was let go."""

    def symbol_style(self, bid):
        """How to draw a "+" or "-" button."""
        return self.app.style["plus_minus"]

    def slider_parts(self, S):
        """Button -> "end" or "middle", for buttons drawn as a slider."""
        return {}

    def on_enter(self):
        pass

    def on_leave(self):
        pass

    def on_raw(self, e):
        pass

    def update(self, dt):
        pass

    def draw(self, s):
        pass


def draw_title(page, s, text):
    S = s.get_width()
    page.p.text(s, text, (S / 2, S * 0.135), size=26)


# ---------------------------------------------------------------------------
def wrap_name(text, width=8):
    """A panel's name on up to two lines, so it fits beside a button."""
    if len(text) <= width:
        return text
    at = text.rfind(" ", 0, width + 1)
    return text[:at] + "\n" + text[at + 1:][:width] if at > 0 else text[:width] + "\n" + text[width:][:width]


MONTHS = ("JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC")


def day_text(day):
    """A date from a file as the MFD shows it: 2026-12-02 -> 2 DEC 2026. Nothing if it isn't one."""
    try:
        year, month, date = (int(part) for part in day.split("-"))
        return f"{date} {MONTHS[month - 1]} {year}" if 1 <= month <= 12 and 1 <= date <= 31 else ""
    except (AttributeError, ValueError):
        return ""


GAME_LETTERS = 22        # as much of a ship's name as fits MENU's GAME row


def game_text(running, tel, status):
    """(words, color) for MENU's GAME row. running: is Star Citizen running (None = Windows can't say). status: how the
    link to the game's telemetry is, in its own words (see sctelemetry.py)."""
    if tel.live:
        return (tel.ship or ("ON FOOT" if tel.on_foot else "RUNNING"))[:GAME_LETTERS], "fg"
    if running is False or (running is None and status == "WAITING FOR GAME"):
        return "NOT RUNNING", "dim"
    if status in ("TELEMETRY OFF IN GAME", "CAN'T READ GAME FILES", "OFF") or status.startswith("ERROR"):
        return "NO SHIP DATA", "warn"       # the Settings tab's Setup list says why
    return "WAITING FOR DATA", "fg"         # normal in the game's menus


class MenuPage(Page):
    """Press a panel to open it, or keep it down to put it on the switch position you're on. Everything here is about
    the MFD itself: your panels, and the pages for checking and setting it up. (HSIPage and SysPage below are still in
    the app, but MENU doesn't list them.)"""
    name = "MENU"
    ITEMS = {3: "SHIP", 11: "TEST", 12: "CAL", 13: "MAP", 14: "EDITOR"}
    BOOK_ITEMS = {11: "TEST", 12: "CAL", 13: "MAP", 14: "EDITOR"}     # with your panels on the left and top
    SETUP_EVERY_S = 3.0
    SLOTS, MORE = tuple(range(1, 11)), 10
    HOLD_S = 0.8

    def on_enter(self):
        self.exit_armed_until = -1.0
        self.pressed = None        # [button, panel, when it was pressed]
        self.screen = 0            # which part of a long list is showing
        self.setup, self.setup_at = self.app.setup_left(), self.app.t      # what's left on the editor's Setup list

    def on_leave(self):
        self.pressed = None

    def slots(self):
        """(button -> panel, how many screens it takes to show them all)"""
        ids = list(self.app.book.panels)
        if len(ids) <= len(self.SLOTS):
            return dict(zip(self.SLOTS, ids)), 1
        each = len(self.SLOTS) - 1
        screens = -(-len(ids) // each)
        first = (self.screen % screens) * each
        return dict(zip(self.SLOTS, ids[first:first + each])), screens

    def labels(self):
        app = self.app
        # a lit label is the panel that's showing, or MENU itself. Nothing else is ever lit, so nothing looks stuck
        out = dict(self.ITEMS if app.book is None else self.BOOK_ITEMS)
        if app.book is not None:
            slots, screens = self.slots()
            for n, pid in slots.items():
                down = self.pressed is not None and self.pressed[0] == n
                out[n] = (wrap_name(app.book.panels[pid]["name"]), down != (pid == app.panel_id))      # flips while it's down
            if screens > 1:
                out[self.MORE] = f"MORE\n{self.screen % screens + 1}/{screens}"
        out[15] = ("EXIT\nCNFM", True, "warn") if app.t < self.exit_armed_until else "EXIT"
        out[18] = ("MENU", True)
        return out

    def on_osb(self, n):
        app = self.app
        items = self.ITEMS if app.book is None else self.BOOK_ITEMS
        if app.book is not None:
            slots, screens = self.slots()
            if n in slots:
                self.pressed = [n, slots[n], app.t]       # update() sees whether it's a press or a hold
                app.osb_flash = (0, -1.0)
                return
            if n == self.MORE and screens > 1:
                self.screen, self.pressed = (self.screen + 1) % screens, None
                return
        self.pressed = None
        if items.get(n) == "EDITOR":
            app.open_editor()             # on the PC, in your browser. MENU stays up
        elif n in items:
            app.goto(items[n])
        elif n == 15:
            if app.t < self.exit_armed_until:
                app.quit()
            else:
                self.exit_armed_until = app.t + 3.0
                app.sound_result = "armed"
        elif n == 18 and app.book is not None:
            app.goto("SHIP")              # always back to your panel, whichever page you opened last
        elif n == 18 and app.prev_page:
            app.goto(app.prev_page)

    def update(self, dt):
        if self.app.t - self.setup_at >= self.SETUP_EVERY_S:
            self.setup, self.setup_at = self.app.setup_left(), self.app.t
        if self.pressed is None:
            return
        n, pid, since = self.pressed
        if f"osb{n}" not in self.app.held:
            self.pressed = None
            self.app.open_panel(pid)
        elif self.app.t - since >= self.HOLD_S:
            self.pressed = None
            self.app.put_here(pid)

    def draw(self, s):
        p, app = self.p, self.app
        S = s.get_width()
        p.text(s, "STAR CITIZEN MFD", (S / 2, S * 0.165), size=26)
        p.text(s, f"V{__version__}", (S / 2, S * 0.208), size=18, color="dim")
        # each row: what it is, what it says, its color, and sometimes a smaller line under it (and that line's color)
        if app.book is None:
            switch = [("PROFILE", f"{app.profile} {app.profile_cfg(app.profile)['name']}", "fg")]
        else:          # what's on each switch position, with the one you're on brighter
            switch = []
            for position, ids in app.book.switch.items():
                more = f" +{len(ids) - 1}" if len(ids) > 1 else ""
                switch.append((position, app.book.panels[app.book.current[position]]["name"] + more,
                               "fg" if position == str(app.profile) else "dim"))
            p.text(s, f"PRESS TO OPEN\nHOLD TO PUT ON {app.profile}", (S / 2, S * 0.81), size=20, color="dim")
        watch, link = app.game_watch, app.game_tlm
        about = [
            ("GAME", *game_text(watch.running if watch is not None else None, app.tel, link.status if link is not None else "OFF")),
            ("MFD", *(("CONNECTED", "fg") if app.hw.mfd else ("NOT FOUND", "warn"))),
            ("DISPLAY", f"{round(app.brt * 100)}%", "fg"),
            ("LIGHTS", f"{app.lights}%" if app.lights else "OFF", "fg"),
        ]
        ships = app.ship_list
        if ships.use:          # when the list of ships it's using was made (see ships.py), and whether it's kept up to date
            made = day_text(ships.ships.made)
            note = ("UPDATES OFF", "dim") if not ships.update else ("UPDATE CHECK FAILED", "warn") if ships.error else ()
            about.append(("SHIP LIST", made or "NOT FOUND", "fg" if made else "warn", *note))
        if self.setup:         # the same list as the editor's Settings tab, while there's something on it
            more = f"  +{len(self.setup) - 1} MORE" if len(self.setup) > 1 else ""
            about.append(("SETUP", f"{len(self.setup)} TO DO", "warn", self.setup[0].upper() + more, "dim"))
        if app.releases.newer:
            about.append(("UPDATE", f"V{app.releases.newer} AVAILABLE", "warn", "GET IT FROM THE TRAY MENU ON YOUR PC", "dim"))
        y, gap = S * 0.275, S * 0.042
        for rows in (switch, about):
            for key, value, color, *note in rows:
                here = app.book is not None and key == str(app.profile)
                p.text(s, key, (S * 0.28, y), size=20, anchor="midleft", color="fg" if here else "dim")
                p.text(s, value, (S * 0.72, y), size=20, anchor="midright", color=color)
                y += gap
                if note:
                    p.text(s, note[0], (S * 0.72, y - gap * 0.3), size=15, anchor="midright", color=note[1])
                    y += gap * 0.55
            y += gap * 0.45          # a little room between the switch and the MFD itself


# ---------------------------------------------------------------------------
class HSIPage(Page):
    """Horizontal situation display, Hornet style (simulated data for now)."""
    name = "HSI"
    SCALES = (5, 10, 20, 40, 80)

    def __init__(self, app):
        super().__init__(app)
        self.scale_i = 3

    def labels(self):
        return {2: f"SCL\n{self.SCALES[self.scale_i]}"}

    def on_osb(self, n):
        if n == 2:
            self.scale_i = (self.scale_i + 1) % len(self.SCALES)

    def draw(self, s):
        p, t = self.p, self.app.tel
        S = s.get_width()
        cx, cy, R = S / 2, S * 0.54, S * 0.315
        hdg = t.heading or 0.0

        def polar(deg, r):
            a = math.radians(deg - hdg)
            return cx + r * math.sin(a), cy - r * math.cos(a)

        # compass rose
        for d in range(0, 360, 5):
            ln = S * (0.028 if d % 10 == 0 else 0.014)
            p.line(s, polar(d, R), polar(d, R - ln), w=2)
        for d in range(0, 360, 30):
            lab = {0: "N", 90: "E", 180: "S", 270: "W"}.get(d, str(d // 10))
            p.text(s, lab, polar(d, R - S * 0.062), size=24)

        # lubber line and heading box
        p.line(s, (cx, cy - R - S * 0.012), (cx, cy - R + S * 0.03), w=3)
        p.text(s, f"{round(hdg) % 360:03d}", (cx, cy - R - S * 0.02), size=28, anchor="midbottom", box=True)

        # waypoint bearing pointer (head + tail) - the game doesn't send waypoints yet
        b = t.wp_bearing
        if b is not None:
            p.arrow(s, polar(b, R * 0.45), polar(b, R - S * 0.075), S * 0.03, w=3)
            p.line(s, polar(b + 180, R * 0.45), polar(b + 180, R - S * 0.075), w=3)
            scale = self.SCALES[self.scale_i]
            if t.wp_range <= scale:
                p.circle(s, polar(b, R * 0.40 * t.wp_range / scale), S * 0.014, w=2)

        # ownship
        u = S * 0.03
        p.line(s, (cx, cy - u * 1.6), (cx, cy + u * 1.2), w=3)
        p.line(s, (cx - u * 1.5, cy - u * 0.1), (cx + u * 1.5, cy - u * 0.1), w=3)
        p.line(s, (cx - u * 0.6, cy + u * 1.1), (cx + u * 0.6, cy + u * 1.1), w=3)

        # data blocks
        speed = t.speed or 0.0
        left = f"GS {speed:3.0f}"
        if t.altitude is not None:
            left += f"\nALT {fmt_alt(t.altitude)}"
        p.text(s, left, (S * 0.15, S * 0.11), size=22, anchor="topleft")
        if t.wp_name is not None:
            ttg = int(t.wp_range * 1000 / max(1.0, speed))
            right = f"{t.wp_name}\n{round(b) % 360:03d}\u00b0 {t.wp_range:4.1f}KM\nTTG {ttg // 60:02d}:{ttg % 60:02d}"
        else:
            right = f"VSI {t.vsi:+.0f}" if t.vsi is not None else ""
            if t.g is not None:
                right += f"\nG {t.g[0]:.1f}"
        p.text(s, right, (S * 0.85, S * 0.11), size=22, anchor="topright")


# ---------------------------------------------------------------------------
class SysPage(Page):
    """Caution lights, power, flight assists, fuel and ship state (live with telemetry)."""
    name = "SYS"
    ANNUN_ROWS = (("PWR", "WPN", "THR", "SHLD", "COOL"), ("QTM", "RADR", "PROX", "HIT", "MISL"))
    POWER_ROWS = (("PWR", "THR", "WPN", "SHLD", "COOL"), ("RADR", "LIFE", "GRAV", "EMIT"))
    IFCS_ROW = ("CPLD", "ESP", "GSAFE", "LIMIT", "PROX")

    def draw(self, s):
        p, t = self.p, self.app.tel
        S = s.get_width()
        p.text(s, (t.ship or "NO SHIP")[:26], (S / 2, S * 0.09), size=24, color="fg" if t.ship else "dim")
        if t.live and t.ship is None:
            p.text(s, "NOT IN A SHIP", (S / 2, S * 0.42), size=28, color="dim")
            return
        for r, row in enumerate(self.ANNUN_ROWS):
            word_row(self, s, [(n, caution_style(t.annun.get(n), n)) for n in row], S * (0.165 + 0.058 * r), size=22)
        p.text(s, "POWER", (S / 2, S * 0.285), size=18, color="dim")
        for r, row in enumerate(self.POWER_ROWS):
            items = [(n, "on" if t.power.get(n) else ("alert" if t.power.get(n) is False else "off")) for n in row]
            word_row(self, s, items, S * (0.33 + 0.052 * r), size=20)
        p.text(s, "FLIGHT", (S / 2, S * 0.432), size=18, color="dim")
        word_row(self, s, [(n, "on" if t.ifcs.get(n) else "off") for n in self.IFCS_ROW], S * 0.477, size=20)
        for i, (name, v) in enumerate((("H2", t.h2), ("QT", t.qt), ("BST", t.boost[1] if t.boost else None))):
            self._bar(s, name, v, S * (0.55 + 0.058 * i))
        dep = ("DEPLOYED", "DEPLOYING")
        gear = "minor_flash" if t.transit_of("gear") else "on" if t.gear == "DEPLOYED" else "off"
        word_row(self, s, [("LANDED", "on" if t.landed else "off"), ("GEAR", gear),
                           ("VTOL", "on" if t.vtol in dep else "off"), ("LIGHTS", "on" if t.lights else "off")],
                 S * 0.74, size=20)

    def _bar(self, s, name, v, y):
        p = self.p
        S = s.get_width()
        p.text(s, name, (S * 0.21, y), size=22, anchor="midleft")
        bar = pygame.Rect(S * 0.32, y - S * 0.015, S * 0.34, S * 0.03)
        p.rect(s, bar, color="dim", w=2)
        if v is None:
            p.text(s, "--", (S * 0.79, y), size=22, anchor="midright", color="dim")
            return
        col = "fg" if v > 0.3 else "warn" if v > 0.15 else "alert"
        p.rect(s, pygame.Rect(bar.x + 4, bar.y + 4, (bar.w - 8) * v, bar.h - 8), color=col, w=0)
        p.text(s, f"{round(v * 100)}%", (S * 0.79, y), size=22, anchor="midright", color=col)

def fmt_alt(m):
    """Altitude for display: metres below 10 km, kilometres above."""
    if m is None:
        return "---"
    return f"{m / 1000:.1f}KM" if abs(m) >= 10000 else f"{m:.0f}M"


# ---------------------------------------------------------------------------
class TestPage(Page):
    """Live view of every MFD button and axis, for checking the mapping."""
    name = "TEST"
    raw_input = True

    def labels(self):
        return {2: "HIT\nTEST", 3: "MISL\nTEST"}

    def on_osb(self, n):
        if n == 2:
            self.app.preview_alert("hit")
        elif n == 3:
            self.app.preview_alert("misl")
    force_on = True  # stay readable even when the knob push blanks the display

    def __init__(self, app):
        super().__init__(app)
        self.events = deque(maxlen=5)
        self._axis_logged = {}

    def on_raw(self, e):
        hw = self.app.hw
        if e[0] == "button":
            act = hw.button_action(e[1]) or "-"
            self.events.appendleft(f"BTN {e[1] + 1:<3} {'DOWN' if e[2] else 'UP  '}  {act.upper()}")
        elif e[0] == "axis":
            a, v = e[1], e[2]
            if abs(v - self._axis_logged.get(a, 9.0)) > 0.15:
                self._axis_logged[a] = v
                m = hw.axis_mapping(a)
                self.events.appendleft(f"AXIS {a + 1:<2} {v:+.2f}  {m['action'].upper() if m else '-'}")

    def draw(self, s):
        p, hw = self.p, self.app.hw
        S = s.get_width()
        draw_title(self, s, "INPUT TEST")
        joy = hw.mfd
        if not joy:
            p.text(s, "MFD NOT CONNECTED\n\nPLUG IN THE MFD'S OWN USB\nCABLE (THE DISPLAY CABLE\nONLY CARRIES VIDEO)",
                   (S / 2, S * 0.42), size=22, color="warn")
            others = [j.get_name()[:30].upper() for j in hw.joys.values()]
            if others:
                p.text(s, "OTHER CONTROLLERS:\n" + "\n".join(others[:5]), (S / 2, S * 0.70), size=16, color="dim")
            return
        vid, pid = vidpid(joy)
        p.text(s, f"{joy.get_name()[:30].upper()}\nVID {vid:04X}  PID {pid:04X}", (S / 2, S * 0.205), size=16, color="dim")

        n = joy.get_numbuttons()
        cols = 16 if n > 64 else 8
        x0, x1, y0 = S * 0.15, S * 0.85, S * 0.26
        rows = max(1, math.ceil(n / cols))
        cw = (x1 - x0) / cols
        ch = min(S * 0.042, S * 0.30 / rows)
        for b in range(n):
            r, c = divmod(b, cols)
            cell = pygame.Rect(x0 + c * cw + 2, y0 + r * ch + 2, cw - 4, ch - 4)
            mapped = hw.button_action(b) is not None
            if joy.get_button(b):
                p.rect(s, cell, w=0)
                p.text(s, str(b + 1), cell.center, size=13 if cols == 16 else 15, color=(0, 0, 0))
            else:
                p.rect(s, cell, color="fg" if mapped else "dim", w=1)
                p.text(s, str(b + 1), cell.center, size=13 if cols == 16 else 15, color="fg" if mapped else "dim")

        y = y0 + rows * ch + S * 0.02
        for a in range(min(joy.get_numaxes(), 6)):
            col_x = S * 0.15 if a % 2 == 0 else S * 0.52
            yy = y + (a // 2) * S * 0.032
            v = joy.get_axis(a)
            m = hw.axis_mapping(a)
            p.text(s, f"A{a + 1}", (col_x, yy), size=15, anchor="midleft", color="fg" if m else "dim")
            bar = pygame.Rect(col_x + S * 0.05, yy - S * 0.008, S * 0.27, S * 0.016)
            p.rect(s, bar, color="dim", w=1)
            p.rect(s, pygame.Rect(bar.x + bar.w * (v + 1) / 2 - 2, bar.y - 2, 4, bar.h + 4), w=0)
        y += math.ceil(min(joy.get_numaxes(), 6) / 2) * S * 0.032 + S * 0.02
        for i, line in enumerate(self.events):
            p.text(s, line, (S * 0.15, y + i * S * 0.028), size=15, anchor="topleft",
                   color="fg" if i == 0 else "dim")


# ---------------------------------------------------------------------------
class CalPage(Page):
    """Line the drawing up with the bezel window and the physical buttons.

    The end buttons of the rows and columns each have a nudge pair right next to
    them, so the label being moved is the one being lined up. Everything between
    the ends (including the inner-button gaps) is spaced evenly."""
    name = "CAL"
    osb_ticks = False   # draws its own alignment ticks
    STEPS = (1, 4, 16)  # pixels (at 768 px)
    # osb -> (label, setting, which end, direction)
    NUDGE = {
        6: ("<", "row", 0, -1), 7: (">", "row", 0, +1),     # left end of top/bottom rows
        9: ("<", "row", 1, -1), 10: (">", "row", 1, +1),    # right end
        1: ("UP", "col", 0, -1), 2: ("DN", "col", 0, +1),   # top end of left/right columns
        4: ("UP", "col", 1, -1), 5: ("DN", "col", 1, +1),   # bottom end
    }
    # osb -> (label, dx, dy): move the whole picture
    PICTURE = {11: ("PIC\nUP", 0, -1), 12: ("PIC\nDN", 0, +1), 16: ("PIC>", +1, 0), 17: ("PIC<", -1, 0)}
    FIXED = {3: "RSET", 13: "SAVE", 14: "IN-", 15: "IN+", 19: "BIG", 20: "SMAL"}

    def on_enter(self):
        self.step = 4
        self.dirty = False
        self.saved = self._current()

    def _current(self):
        cfg = self.app.cfg
        return copy.deepcopy({"viewport": cfg["display"]["viewport"], "row": cfg["osb"]["row"],
                              "col": cfg["osb"]["col"], "inset": cfg["osb"]["inset"]})

    def on_leave(self):
        """Leaving without SAVE puts the last saved calibration back."""
        if self.dirty:
            cfg, saved = self.app.cfg, copy.deepcopy(self.saved)
            cfg["display"]["viewport"] = saved.pop("viewport")
            cfg["osb"].update(saved)
            self.dirty = False
            self.app.popup_text("CHANGES DISCARDED")

    def labels(self):
        out = {n: v[0] for n, v in self.NUDGE.items()}
        out.update({n: v[0] for n, v in self.PICTURE.items()})
        out.update(self.FIXED)
        out[8] = f"STEP {self.step}"
        if self.dirty:
            out[13] = ("SAVE", True, "warn")
            out[18] = ("CNCL", False, "warn")  # = MENU, but throws the changes away
        return out

    def on_osb(self, n):
        app, cfg = self.app, self.app.cfg
        osb = cfg["osb"]
        st = self.step
        if n == 18:
            app.goto("MENU")  # on_leave() discards the unsaved changes
            return
        if n == 8:
            self.step = self.STEPS[(self.STEPS.index(self.step) + 1) % len(self.STEPS)]
            return
        if n == 13:
            if save_config(cfg) is False:       # still unsaved, so you can try again, or leave to put the old one back
                app.popup_text("COULDN'T SAVE IT\nTRY AGAIN", 2.5)
                return
            self.dirty = False
            self.saved = self._current()
            app.popup_text("CALIBRATION SAVED")
            return
        if n in self.NUDGE:
            _, key, end, d = self.NUDGE[n]
            ends = [float(v) for v in app.osb_layout()[0 if key == "row" else 1]]
            ends[end] = round(min(0.98, max(0.02, ends[end] + d * st / BASE)), 4)
            if ends[1] - ends[0] < 0.2:
                return
            osb[key] = ends
        elif n in self.PICTURE:
            _, dx, dy = self.PICTURE[n]
            x, y, S = app.viewport()
            self._set_viewport(x + dx * st, y + dy * st, S)
        elif n in (19, 20):
            x, y, S = app.viewport()
            d = st if n == 19 else -st
            self._set_viewport(x - d // 2, y - d // 2, S + d)
        elif n == 14:
            osb["inset"] = max(0, osb["inset"] - st)
        elif n == 15:
            osb["inset"] = min(120, osb["inset"] + st)
        elif n == 3:
            cfg["display"]["viewport"] = None
            for key in ("row", "col", "inset"):
                osb[key] = list(DEFAULTS["osb"][key]) if key != "inset" else DEFAULTS["osb"][key]
        else:
            return
        self.dirty = True

    def _set_viewport(self, x, y, S):
        pw, ph = self.app.panel_size
        S = max(300, min(S, pw, ph))
        self.app.cfg["display"]["viewport"] = [max(0, min(x, pw - S)), max(0, min(y, ph - S)), S]

    def draw(self, s):
        p, app = self.p, self.app
        S = s.get_width()
        lay = app.osb_layout()
        p.rect(s, pygame.Rect(0, 0, S, S), w=3)
        c, L = S / 2, S * 0.04
        p.line(s, (c - L, c), (c + L, c))
        p.line(s, (c, c - L), (c, c + L))
        # long ticks = green buttons, short ticks = inner buttons in the gaps
        for points, tl in (([osb_edge_point(n, S, lay) for n in range(1, 21)], S * 0.035),
                           ([inner_edge_point(i, S, lay) for i in range(1, 17)], S * 0.015)):
            for x, y, side in points:
                end = {"L": (tl, y), "R": (S - tl, y), "T": (x, tl), "B": (x, S - tl)}[side]
                p.line(s, (x, y), end, w=3)
        draw_title(self, s, "CALIBRATION")
        steps = ("1 PIC: MOVE THE PICTURE UNTIL THE\n"
                 "  BORDER JUST TOUCHES THE BEZEL\n"
                 "2 TOP ROW < >: PUT EACH END LABEL\n"
                 "  NEXT TO ITS BUTTON\n"
                 "3 LEFT SIDE UP/DN: SAME FOR THE\n"
                 "  TOP AND BOTTOM ONES\n"
                 "4 CHECK ALL FOUR SIDES, THEN SAVE")
        p.text(s, steps, (S * 0.22, S * 0.21), size=15, anchor="topleft", color="dim")
        (r0, r1), (c0, c1) = lay
        x, y, size = app.viewport()
        info = (f"ROWS  {r0:.3f} - {r1:.3f}\nCOLS  {c0:.3f} - {c1:.3f}\n"
                f"VIEW  X {x}  Y {y}  SIZE {size}\nINSET {app.cfg['osb']['inset']}")
        p.text(s, info, (S / 2, S * 0.60), size=17, anchor="midtop")
        if self.dirty:
            p.text(s, "UNSAVED: SAVE TO KEEP, CNCL TO UNDO", (S / 2, S * 0.79), size=17, color="warn")


# ---------------------------------------------------------------------------
class ShipPage(Page):
    """Buttons that send key presses to Star Citizen, with ship status in the middle.
    The buttons come from "sc_keys" in config.json."""
    name = "SHIP"
    FG_CHECK_S = 0.5
    CONFIRM_S = 2.0      # second press of a "confirm" button must come within this
    CONFIRM_MIN_S = 0.2  # ...and not so fast that it could be one press bouncing
    RESET_AFTER_S = 1.0  # keep a stopwatch button down this long to reset it
    HOLD_AFTER_S = 0.5   # keep a "hold" button down this long and its keys are held down too
    ANNUN_ROWS = (("PWR", "WPN", "THR", "SHLD", "COOL"), ("RADR", "PROX", "HIT", "MISL"))  # QTM is on the HUD
    # H-FUEL LOW: amber at 20% or less, red at 10% or less. It goes away above 23%, so it can't flicker at 20%, and it
    # only shows once it's been low for 2 seconds.
    FUEL_LOW, FUEL_VERY_LOW, FUEL_CLEAR, FUEL_WAIT_S = 0.20, 0.10, 0.23, 2.0

    def __init__(self, app):
        super().__init__(app)
        self.history = deque(maxlen=8)   # (epoch, text, color) of keys sent
        self.note = ("", "fg", -1.0)     # big centre message, until
        self._next_fg = 0.0
        self.fg_ok = False
        self.armed = (None, -9.0)        # (button, when) of a "confirm" button's first press
        self.hold = None                 # [button, when pressed, keys held yet?] of a "hold" button
        self.choosing = None             # [button, choice (0 = first), seconds left] while its menu is up
        self.switched_on = {}            # button -> when it last switched its system on
        self.fuel_warning = None         # None, "minor" or "major": see _update_fuel()
        self._fuel_ship, self._fuel_seen, self._fuel_low_since = None, False, None
        self.action_down = None          # [stopwatch button, when it was pressed]
        self.load()

    def on_leave(self):
        self.armed = (None, -9.0)
        self.choosing = None
        self.action_down = None
        self._end_hold()

    def forget(self):
        """Before showing a different panel: let go of held keys, and cancel anything that belongs to this one."""
        self.on_leave()
        self.note, self.switched_on = ("", "fg", -1.0), {}

    def _is_armed(self, n):
        return self.armed[0] == n and self.app.t - self.armed[1] <= self.CONFIRM_S

    @staticmethod
    def button_id(key):
        """Config key -> button: "4" -> 4 (green), "i4" -> "i4" (black, in a gap). None if unusable (18 is MENU)."""
        key = str(key).strip().lower()
        black = key.startswith("i")
        try:
            n = int(key[1:] if black else key)
        except ValueError:
            return None
        if black:
            return f"i{n}" if 1 <= n <= 16 else None
        return n if 1 <= n <= 20 and n != MENU_OSB else None

    def load(self):
        self.binds = {}  # button -> (label, parsed keys or None, name, combo)
        self.states = {}  # button -> telemetry state key shown as boxed when on
        self.in_game = set()   # bound to the MFD button in Star Citizen itself: nothing to send
        self.confirm = {}      # button -> "always" needs a second press, "off" only to switch off
        self.ejects = set()    # EJECT buttons: SIGNAL LOST once one has been sent
        self.holds = {}        # button -> text to show once its keys are being held down
        self.hold_alone = set()    # ... the ones where holding is a different command, so nothing is tapped first
        self.on_foot = set()   # buttons that stay bright on foot and in EVA
        self.choices = {}      # button -> [(parsed keys, combo), ...] picked from a small menu
        self.unset = set()     # buttons that don't have a key yet
        self.opens = {}        # button -> the panel it opens
        self.actions = {}      # button -> what it does on the MFD itself, without sending anything ("stopwatch")
        self.normal = {}       # button -> its own color's name, if it has one
        self.symbols = {}      # button -> its own + / - style, if it has one
        colors = self.app.paint.colors
        for name in [c for c in colors if c.startswith("button ")]:
            del colors[name]
        try:
            self.choose_s = max(0.3, min(5.0, float(self.app.cfg["sc_keys"].get("choose_s", 1.0))))
        except (TypeError, ValueError):
            self.choose_s = 1.0
        for k, b in self.app.cfg["sc_keys"].get("buttons", {}).items():
            n = self.button_id(k)
            if n is None or not isinstance(b, dict):
                log.warning("SHIP page: ignoring button %r (18 is MENU)", k)
                continue
            combos = [str(b.get("keys", ""))]
            if isinstance(b.get("choices"), list) and b["choices"]:
                combos = [str(c) for c in b["choices"]]
                if b.get("confirm") or b.get("hold") or b.get("in_game"):
                    log.warning("SHIP page button %s: \"choices\" doesn't work with confirm, hold or in_game, "
                                "so only the first one is used", k)
                    combos = combos[:1]
            combo = combos[0]
            if b.get("confirm"):
                self.confirm[n] = "off" if b["confirm"] == "off" else "always"
            if b.get("preset") == "eject" or str(b.get("name", "")).strip().upper() == "EJECT":
                self.ejects.add(n)
            if b.get("on_foot"):
                self.on_foot.add(n)
            if b.get("hold"):
                self.holds[n] = str(b["hold"]).upper()
                if b.get("hold_alone"):
                    self.hold_alone.add(n)
            if self._is_color(b.get("color")):
                name = self.normal[n] = f"button {n}"
                colors[name] = tuple(b["color"])
                colors[f"{name}:dim"] = tuple(round(c * 0.55) for c in b["color"])
            if b.get("symbol") in styles.CHOICES["plus_minus"]:
                self.symbols[n] = b["symbol"]
            if b.get("action") == "stopwatch":
                self.actions[n] = "stopwatch"
                parsed = []
            elif isinstance(b.get("open"), str):
                self.opens[n] = b["open"]
                parsed = []
            elif b.get("in_game"):
                self.in_game.add(n)
                parsed = []
            elif not all(c.strip() for c in combos):
                self.unset.add(n)
                parsed = None
            else:
                try:
                    every = [keys.parse(c) for c in combos]
                    parsed = every[0]
                    if len(every) > 1:
                        self.choices[n] = list(zip(every, combos))
                except ValueError as e:
                    log.error("SHIP page button %s: %s", k, e)
                    parsed, combo = None, ", ".join(combos)
            label = str(b.get("label", "?"))
            state = b.get("state")
            if state is None:  # configs from before states existed: take the default's if it's the same key
                d = DEFAULTS["sc_keys"]["buttons"].get(k, {})
                state = d.get("state") if d.get("keys") == combo else None
            self.binds[n] = (label, parsed, str(b.get("name", label.replace("\n", " "))).upper(), combo)
            self.states[n] = state
        try:
            chosen = self.app.cfg.get("ship_page", {}).get("widgets")
            self.widgets = layout.default() if chosen is None else layout.clean(chosen)
        except layout.LayoutError as e:
            log.error("SHIP page: the widgets can't be used, so it has the usual ones: %s", e)
            self.widgets = layout.default()
        self.groups = []       # (first, last) buttons of each group, on any side
        for pair in self.app.cfg.get("ship_page", {}).get("groups", []):
            ids = [self.button_id(x) for x in pair] if isinstance(pair, list) else []
            if len(ids) == 2 and None not in ids:
                self.groups.append(tuple(ids))
            else:
                log.warning("SHIP page: ignoring group %r", pair)

    @staticmethod
    def _is_color(c):
        return isinstance(c, (list, tuple)) and len(c) == 3 and all(type(v) is int and 0 <= v <= 255 for v in c)

    def reload(self):
        """Use changed settings straight away, without losing a prompt or menu that still makes sense."""
        self._end_hold()
        self.action_down = None
        self.load()
        if self.armed[0] not in self.confirm:
            self.armed = (None, -9.0)
        if self.choosing is not None:
            if self.choosing[0] not in self.choices:
                self.choosing = None
            else:
                self.choosing[1] = min(self.choosing[1], len(self.choices[self.choosing[0]]) - 1)

    def symbol_style(self, bid):
        return self.symbols.get(bid) or self.app.style["plus_minus"]

    def slider_parts(self, S):
        return styles.slider_parts(self, S, self.app.osb_layout())

    @property
    def target(self):
        return str(self.app.cfg["sc_keys"].get("send_to", "") or "")

    def _game_active(self):
        tgt = self.target
        return not tgt or keys.foreground_exe() == tgt.lower()

    @property
    def paused(self):
        """The game isn't the window in front, so the buttons don't send anything: their labels and lights dim."""
        return bool(self.target) and not self.fg_ok

    def _needs_ship(self, n):
        """True for a ship button while the game says you're on foot or in EVA. It's only dimmed:
        its key is still sent."""
        tel = self.app.tel
        return (n not in self.on_foot and n not in self.actions and n not in self.opens and tel.live
                and tel.locomotion in ("ON_FOOT", "EVA"))

    def _looks(self):
        """Every button's (label, lit, color)."""
        tel = self.app.tel
        out = {}
        blink = (self.app.t * 3.0) % 1 < 0.55
        for n, (lab, parsed, _, _) in self.binds.items():
            key = self.states.get(n)
            if self._is_armed(n):              # waiting for the confirming press
                if self.confirm.get(n) == "off" and not self.app.alerting:
                    out[n] = (lab, True, "prompt_fill")
                else:       # EJECT is always red
                    out[n] = (lab, blink, "alert")
                continue
            if self.choosing is not None and self.choosing[0] == n:
                color = "fg" if self.app.alerting else "prompt_fill"
                out[n] = (lab.split("\n")[0] + f"\n{self.choosing[1] + 1}", True, color)   # its menu is up
                continue
            if self.hold is not None and self.hold[0] == n and self.hold[2]:
                out[n] = (lab, True, self.normal.get(n, "fg"))      # its keys are being held down
                continue
            if tel.live and key and tel.transit_of(key):
                out[n] = (lab, blink, "warn")      # gear / VTOL moving: blinking amber box
                continue
            caution = tel.caution_of(key) if tel.live and key else None
            if caution:
                out[n] = (lab, caution == "lit", "warn")   # a door open: an amber box. Doors unlocked: amber words
                continue
            on = (self.app.stopwatch.running if n in self.actions else
                  self.opens[n] == self.app.panel_id and bool(self.opens[n]) if n in self.opens else
                  bool(tel.live and key and tel.state_of(key)))
            color = self.normal.get(n, "fg")
            if n in self.unset:
                color = "dim"
            elif parsed is None:
                color = "alert"
            elif self._needs_ship(n) and not on:
                color = f"{color}:dim" if n in self.normal else "dim"
            elif n in self.ejects and self.no_eject_seat:
                color = "dim"          # a hint from the ship list: it still works, in case the list is wrong
            out[n] = (lab, on, color)
        return out

    @property
    def no_eject_seat(self):
        """The ship list says the ship you're in has no ejection seat. Only ever a hint: EJECT is dimmed and says so,
        and still sends its keys."""
        tel = self.app.tel
        return bool(tel.live and tel.ship and getattr(tel, "eject_seats", None) == 0)

    def labels(self):
        return {n: look for n, look in self._looks().items() if isinstance(n, int)}

    def inner_labels(self):
        return {int(n[1:]): look for n, look in self._looks().items() if isinstance(n, str)}

    def on_osb(self, n):
        self._press(n)

    def on_inner(self, i):
        self._press(f"i{i}")

    def _is_on(self, n):
        """Is this button's system on? None = can't tell. It counts as on just after being switched
        on, because telemetry takes a moment to catch up."""
        if self.app.t - self.switched_on.get(n, -99.0) < self.CONFIRM_S:
            return True
        tel, key = self.app.tel, self.states.get(n)
        return tel.state_of(key) if tel.live and key else None

    def _press(self, n):
        b = self.binds.get(n)
        if not b:
            return
        _, parsed, name, combo = b
        armed = self._is_armed(n)
        first_press = self.armed[1]
        self._end_hold()
        if self.choosing is not None and self.choosing[0] != n:
            self.choosing = None        # pressing any other button cancels the menu
        if not armed:
            self.armed = (None, -9.0)   # pressing any other button cancels an armed one
        self.action_down = None
        if n in self.actions:
            self._use_stopwatch(n)
            return
        if n in self.opens:          # nothing is sent, so this also works while the game isn't active
            self.armed, self.choosing = (None, -9.0), None
            self.app.open_panel(self.opens[n])
            return
        if n in self.in_game:
            return  # Star Citizen reads this MFD button directly; the label flash is enough
        if n in self.unset:
            self.app.sound_result = "refused"
            self._say(f"{name}\nNO KEY SET", "warn")
            return
        if parsed is None:
            self.app.sound_result = "refused"
            self._say(f"{name}\nUNKNOWN KEY {combo.upper()}", "alert")
            return
        if not self._game_active():
            self.app.sound_result = "refused"
            self._say("NOT SENT - GAME NOT ACTIVE", "warn")
            self.history.append((time.time(), f"NOT SENT: {name}", "warn"))
            self.armed = (None, -9.0)
            self.choosing = None
            return
        if n in self.choices:
            self._choose(n)
            return
        confirm = self.confirm.get(n)
        on = self._is_on(n) if confirm == "off" else None
        if armed and confirm == "off" and on is False:
            # something else switched it off since the first press; sending now would turn it back on
            self.armed = (None, -9.0)
            self.app.sound_result = "refused"
            self._say(f"{name} ALREADY OFF", "warn")
            return
        # "off" also asks when telemetry can't say whether it's on: better one press too many
        if confirm == "always" or (confirm == "off" and on is not False):
            if not armed:
                self.armed = (n, self.app.t)
                self.app.sound_result = "armed"
                self._say(f"{name}{' OFF' if on else ''}? PRESS AGAIN", "prompt" if confirm == "off" else "alert",
                          self.CONFIRM_S)
                return
            if self.app.t - first_press < self.CONFIRM_MIN_S:
                return  # one press bouncing, not a deliberate second press
            self.armed = (None, -9.0)
            self.app.sound_result = "confirm"      # the second press was accepted
            self.switched_on.pop(n, None)
        elif confirm == "off":
            self.switched_on[n] = self.app.t
        if n in self.hold_alone:
            # Holding it is a different command in the game (landing gear, or auto land). So nothing is sent yet:
            # a tap when you let go, or the keys held down once you've kept it down long enough.
            self.hold = [n, self.app.t, False]
            return
        self._send(parsed, combo, name)
        if confirm == "always" and n in self.ejects:
            self.app.eject_sent()             # SIGNAL LOST once the game says you've left the ship
        if n in self.holds:
            self.hold = [n, self.app.t, False]

    def _use_stopwatch(self, n):
        """Press to start or stop it, and keep it down to reset it. Nothing is ever sent, so this also works
        while the game isn't active."""
        self.toggle_stopwatch()
        self.action_down = [n, self.app.t]

    def toggle_stopwatch(self):
        """Start or stop the stopwatch, and say so."""
        watch = self.app.stopwatch
        self.armed, self.choosing = (None, -9.0), None
        watch.toggle()
        self._say("STOPWATCH STARTED" if watch.running else
                  f"STOPWATCH {hangar.format_countdown(watch.seconds)}", "fg")

    def send_own(self, combo, name):
        """Keys from one of the MFD's other controls (DAY/NGT, SYM, CONT or GAIN) that you've given keys to. The same
        rules as a button: only while the game is the active window, and whatever was waiting is cancelled first."""
        self._end_hold()
        self.armed, self.choosing, self.action_down = (None, -9.0), None, None
        if not combo:
            self._say(f"{name}\nNO KEY SET", "warn")
            return
        try:
            parsed = keys.parse(combo)
        except ValueError:
            self._say(f"{name}\nUNKNOWN KEY {combo.upper()}", "alert")
            return
        if not self._game_active():
            self._say("NOT SENT - GAME NOT ACTIVE", "warn")
            self.history.append((time.time(), f"NOT SENT: {name}", "warn"))
            return
        self._send(parsed, combo, name)

    def _update_stopwatch(self):
        n, since = self.action_down
        if not self._is_down(n):
            self.action_down = None
        elif self.app.t - since >= self.RESET_AFTER_S:
            self.app.stopwatch.reset()
            self._say("STOPWATCH RESET", "fg")
            self.action_down = None

    def _is_down(self, n):
        """Is this button still held down? (a mouse click in the preview window never counts as held)"""
        return (f"inner{n[1:]}" if isinstance(n, str) else f"osb{n}") in self.app.held

    def _send(self, parsed, combo, name):
        self.app.keys.send(parsed)
        log.info("sent %s (%s)", combo, name)
        self._say(name, "fg")
        self.history.append((time.time(), f"> {name}", "fg"))

    def _choose(self, n):
        """A "choices" button (turrets): the first press opens a menu with the first choice selected, and
        each press after that moves to the next one, then back to the first. Only the choice that's
        selected when the time runs out is sent."""
        if self.choosing is None:
            self.choosing = [n, 0, self.choose_s]
            self.note = ("", "fg", -1.0)
            self.app.popup = None
        else:
            self.choosing[1] = (self.choosing[1] + 1) % len(self.choices[n])
            self.choosing[2] = self.choose_s

    def _send_choice(self):
        n, i, _ = self.choosing
        self.choosing = None
        parsed, combo = self.choices[n][i]
        name = f"{self.binds[n][2]} {i + 1}"
        if self._game_active():
            self._send(parsed, combo, name)
            self._sound("confirm")          # your choice was sent
        else:       # you've switched to another window since opening the menu
            self._sound("refused")
            self._say("NOT SENT - GAME NOT ACTIVE", "warn")
            self.history.append((time.time(), f"NOT SENT: {name}", "warn"))

    @property
    def menu(self):
        if self.choosing is None:
            return None
        n, i, left = self.choosing
        return self.binds[n][2], [str(k + 1) for k in range(len(self.choices[n]))], i, left / self.choose_s

    def _update_hold(self):
        """A "hold" button taps its keys when pressed. Kept down, it then holds them too, which the
        game treats as a different command (one pip -> max or min). One where holding is a command of its own
        (hold_alone) isn't tapped first: it's tapped when you let go, if you let go before the keys are held.
        While the keys are held, its message stays up where popups go, and its label is lit."""
        n, since, holding = self.hold
        if not self._is_down(n):
            if not holding and n in self.hold_alone and self._game_active():
                _, parsed, name, combo = self.binds[n]
                self.hold = None
                self._send(parsed, combo, name)        # let go early: a tap after all
                return
            self._end_hold()
        elif holding:
            self.app.popup_text(self.holds[n], 0.3)    # for as long as you hold it
        elif not holding and self.app.t - since >= self.HOLD_AFTER_S:
            if not self._game_active():
                self._end_hold()
                return
            self.app.keys.hold(self.binds[n][1], ok=self._game_active)
            log.info("holding %s (%s)", self.binds[n][3], self.holds[n])
            self._say(self.holds[n], "fg")
            self.app.popup_text(self.holds[n], 0.3)
            self.hold[2] = True

    def on_release(self):
        if self.hold is not None:
            self._update_hold()          # straight away: if it was a tap, it's sent now and not a frame later

    def _end_hold(self):
        if self.hold is not None:
            if self.hold[2]:
                self.app.keys.release()
            self.hold = None

    def _sound(self, kind):
        """A button sound, if you've chosen them (see sounds.py)."""
        sounds = getattr(self.app, "sounds", None)
        if sounds is not None:
            sounds.play(kind)

    def _say(self, text, color, secs=1.5):
        self.note = (text, color, self.app.t + secs)
        self.app.popup = None      # they share a spot, so the newest message replaces the last one

    @property
    def warning_up(self):
        """Is the big warning up, for a button that always needs a second press, such as EJECT?"""
        n = self.armed[0]
        return self._is_armed(n) and self.confirm.get(n) == "always" and self.app.t < self.note[2]

    WARNING_SIZE = (0.62, 0.36)      # the big warning: width and height, as parts of the screen

    def draw_warning(self, s):
        """EJECT? PRESS AGAIN, big, with a warning sign, on a solid panel in the middle of the screen. It's a big deal in
        the game, so it covers the middle widgets until you press again or it times out."""
        p, S = self.p, s.get_width()
        red = p.color("alert")
        box = pygame.Rect(0, 0, round(S * self.WARNING_SIZE[0]), round(S * self.WARNING_SIZE[1]))
        box.center = (round(S / 2), round(S * 0.445))
        p.tile(s, box, (0, 0, 0), cut=10)
        p.tile(s, box, red, w=2, cut=10)
        # the warning sign: a red triangle with a "!"
        cx, top, h = S / 2, box.top + p.px(20), p.px(62)
        half = h * 0.6
        pygame.draw.polygon(s, red, [(cx, top), (cx + half, top + h), (cx - half, top + h)], p.px(4))
        bang = pygame.Rect(0, 0, p.px(6), round(h * 0.38))
        bang.midtop = (round(cx), round(top + h * 0.34))
        pygame.draw.rect(s, red, bang)
        dot = pygame.Rect(0, 0, p.px(6), p.px(6))
        dot.midtop = (round(cx), round(bang.bottom + p.px(5)))
        pygame.draw.rect(s, red, dot)
        word = pygame.Rect(0, 0, box.w - p.px(48), p.px(84))
        word.midtop = (box.centerx, top + h + p.px(16))
        text, size = self._warning_text(self.binds[self.armed[0]][2], word.w - p.px(32), word.h - p.px(10))
        p.tile(s, word, tuple(round(c * 0.2) for c in red), cut=6)
        p.tile(s, word, red, w=2, cut=6)
        lift = p.cap_shift(p.px(size)) if "\n" not in text else 0
        p.text(s, text, (word.centerx, word.centery - lift), size=size, color=red)
        again, size = "PRESS AGAIN", 26
        if self.armed[0] in self.ejects and self.no_eject_seat:
            again = "NO SEAT LISTED - PRESS AGAIN"
            while size > 16 and p.measure(again, size)[0] > box.w - p.px(40):
                size -= 1
        p.text(s, again, (box.centerx, box.bottom - p.px(30) - p.cap_shift(p.px(size))), size=size, color=red)
        # how long is left to press again, as a bar that shrinks
        left = max(0.0, min(1.0, (self.note[2] - self.app.t) / self.CONFIRM_S))
        bar = pygame.Rect(0, 0, round((box.w - p.px(48)) * left), p.px(4))
        bar.midbottom = (box.centerx, box.bottom - p.px(10))
        if bar.w > 0:
            pygame.draw.rect(s, red, bar)

    def _warning_text(self, name, room, tall):
        """(text, size) for the big warning: as big as fits, then on two lines, and cut short only if it has to be."""
        p, text = self.p, f"{name}?"
        size = 54
        while size > 30 and p.measure(text, size)[0] > room:
            size -= 2
        if p.measure(text, size)[0] > room and " " in text:
            words = text.split()
            cut = min(range(1, len(words)), key=lambda i: abs(len(" ".join(words[:i])) - len(" ".join(words[i:]))))
            text = " ".join(words[:cut]) + "\n" + " ".join(words[cut:])
            while size > 22 and (p.measure(text, size)[0] > room or p.measure(text, size)[1] > tall):
                size -= 2
        while p.measure(text, size)[0] > room and len(text.replace("\n", "")) > 2:
            lines = text.split("\n")
            longest = max(range(len(lines)), key=lambda i: p.measure(lines[i], size)[0])
            lines[longest] = lines[longest].rstrip("?")[:-1] + ("?" if lines[longest].endswith("?") else "")
            text = "\n".join(lines)
        return text, size

    @property
    def prompting(self):
        return self.choosing is not None or (self._is_armed(self.armed[0]) and self.app.t < self.note[2])

    def update(self, dt):
        if self.hold is not None:
            self._update_hold()
        if self.action_down is not None:
            self._update_stopwatch()
        if self.choosing is not None:
            self.choosing[2] -= min(dt, 0.1)     # a hiccup mustn't cut off a press that's on its way
            if self.choosing[2] <= 0:
                self._send_choice()
        if self.app.t >= self._next_fg:
            self._next_fg = self.app.t + self.FG_CHECK_S
            self.fg_ok = self._game_active()
        self._update_fuel()

    def _update_fuel(self):
        """H-FUEL LOW, from the game's own hydrogen reading. A ship that doesn't send one reads 0, so it only counts
        once this ship has sent a real reading. (Quantum fuel is left out: the game doesn't send a usable value.)
        The Warnings widget shows it."""
        tel = self.app.tel
        if tel.ship != self._fuel_ship:          # a different ship, or none
            self._fuel_ship, self._fuel_seen, self._fuel_low_since, self.fuel_warning = tel.ship, False, None, None
        h2 = tel.h2 if tel.live and tel.ship and isinstance(tel.h2, (int, float)) and math.isfinite(tel.h2) else None
        if h2 is not None and h2 > 0:
            self._fuel_seen = True
        if h2 is None or not self._fuel_seen or h2 > self.FUEL_CLEAR or (h2 > self.FUEL_LOW and not self.fuel_warning):
            self._fuel_low_since = None
            if h2 is None or h2 > self.FUEL_CLEAR or not self._fuel_seen:
                self.fuel_warning = None
            return
        if self._fuel_low_since is None:
            self._fuel_low_since = self.app.t
        if self.fuel_warning or self.app.t - self._fuel_low_since >= self.FUEL_WAIT_S:
            self.fuel_warning = "major" if h2 <= self.FUEL_VERY_LOW else "minor"

    GROUP_LEVEL = 0.7    # brightness of the group lines, compared with the dim color

    def _draw_groups(self, s):
        """Join the marks of buttons that belong together with a thin line near the screen edge, on any side.
        Label sizes don't matter there, so the lines always line up and match on every side.
        styles.py draws the other group styles."""
        if self.app.style["groups"] != "edge_line":
            styles.draw_groups(self, s, self.app.style["groups"])
            return
        S, lay = s.get_width(), self.app.osb_layout()
        for pair in self.groups:
            (x0, y0, side), (x1, y1, other) = (
                inner_edge_point(int(b[1:]), S, lay) if isinstance(b, str) else osb_edge_point(b, S, lay)
                for b in pair)
            if side == other and side in "LR":
                self.draw_edge_line(s, y0, y1, x0, side)
            elif side == other:
                self.draw_edge_line(s, x0, x1, y0, side)

    def draw_edge_line(self, s, a0, a1, c, side):
        """A line from a0 to a1 along a side, near the edge at c (x for the left and right, y for the top and bottom)."""
        p = self.p
        color = tuple(int(v * self.GROUP_LEVEL) for v in p.color("dim"))
        w, end = p.px(1), p.px(EDGE_LINE_PX)
        low, high = round(min(a0, a1)), round(max(a0, a1))
        near = round(c) + end - w if side in "LT" else round(c) - end
        if side in "LR":
            pygame.draw.rect(s, color, (near, low - 1, w, high - low + 2))
        else:
            pygame.draw.rect(s, color, (low - 1, near, high - low + 2, w))

    # The middle of the page is made of widgets (layout.py and widgets.py). A joystick in front of the MFD can
    # hide the bottom area, so by default it only has things you lean over to check (hangar, server).
    LIT = ("minor", "major", "minor_flash", "major_flash")

    def draw(self, s):
        from . import widgets            # (it uses this file)

        p, S = self.p, s.get_width()
        gl = self.app.gamelog.state() if self.app.gamelog is not None else None
        self._draw_groups(s)
        widgets.draw_area(self, s, gl, "top")
        if self.widgets["top"]:
            p.dotted(s, (S * 0.22, S * 0.26), (S * 0.78, S * 0.26))
        widgets.draw_area(self, s, gl, "middle")

        if not self.binds and not any(self.widgets.values()):
            p.text(s, self.app.cfg["ship_page"].get("name") or "PANEL", (S / 2, S * 0.40), size=34, color="dim")
            p.text(s, "EMPTY PANEL", (S / 2, S * 0.46), size=20, color="dim")
        elif self.target and not self.fg_ok:
            p.text(s, "BUTTONS PAUSED: GAME NOT ACTIVE", (S / 2, S * 0.555), size=22, color="warn", fill=True)
        text, color, until = self.note   # what a button just sent, or a PRESS AGAIN prompt
        if color == "prompt" and self.app.alerting:
            color = "alert"
        if self.warning_up:
            self.draw_warning(s)
        elif self.app.t < until and not self.app.popup_showing:
            p.text(s, text, (S / 2, S * 0.61), size=28, color=color, fill=True, box=True)
        if self.widgets["bottom"]:
            p.dotted(s, (S * 0.22, S * 0.655), (S * 0.78, S * 0.655))
        widgets.draw_area(self, s, gl, "bottom")

    # (size of cautions, size of everything else, gap between rows), from roomiest to tightest
    ROW_LAYOUTS = ((32, 30, 10), (30, 28, 6), (28, 26, 4), (24, 22, 3))
    FEW_CAUTIONS = (42, 30, 10)      # used first when there are only one to three cautions



def _clock(epoch):
    """Local time for feed lines, 12-hour like the corner clock."""
    return time.strftime("%I:%M", time.localtime(epoch)).lstrip("0").rjust(5)


URGENT = ("HIT", "MISL")  # hard to notice in game: always red and blinking when lit


def caution_style(state, name=""):
    """Caution light state -> word_row style: dim box = normal, amber = minor, red = major.
    HIT and MISL blink red whenever they're lit at all."""
    state = state or "UNSPECIFIED"
    if name in URGENT and (state.startswith("MAJOR") or state.startswith("MINOR")):
        return "major_flash"
    if state.startswith("MAJOR"):
        return "major_flash" if state.endswith("FLASHING") else "major"
    if state.startswith("MINOR"):
        return "minor_flash" if state.endswith("FLASHING") else "minor"
    return "nominal" if state == "NOMINAL" else "off"


def caps_text(page, s, text, pos, size, color="info", anchor="center"):
    """Text with its capitals centred on pos, rather than the whole line including letter tails."""
    p = page.p
    return p.text(s, text, (pos[0], pos[1] - p.cap_shift(p.px(size))), size=size, color=color, anchor=anchor)


WORD_PAD, WORD_GAP = 20, 12   # space each word takes beyond its text, and the least between two


def fit_rows(page, items, size, width):
    """Split word_row items into as many rows as it takes to keep each within width (pixels)."""
    p, rows, used = page.p, [], 0
    for item in items:
        w = p.measure(item[0], size)[0] + p.px(WORD_PAD)
        if rows and used + p.px(WORD_GAP) + w <= width:
            rows[-1].append(item)
            used += p.px(WORD_GAP) + w
        else:
            rows.append([item])
            used = w
    return rows


# Outside temperature (°C) and its color, blended in between: blue, light blue, green, amber, orange, red. The
# ends are the game's coldest and hottest places (Terminus and Pyro I). An undersuit is rated for -30 to 60.
TEMP_COLORS = ((-154, (110, 160, 255)), (-60, (90, 220, 255)), (0, "info"), (40, "info"), (90, "warn"),
               (225, (255, 120, 40)), (300, "alert"))


def temp_color(p, temp):
    """The color for an outside temperature, blended smoothly between TEMP_COLORS."""
    if temp <= TEMP_COLORS[0][0]:
        return p.color(TEMP_COLORS[0][1])
    for (low, a), (high, b) in zip(TEMP_COLORS, TEMP_COLORS[1:]):
        if temp <= high:
            k = (temp - low) / (high - low)
            return tuple(round(x + (y - x) * k) for x, y in zip(p.color(a), p.color(b)))
    return p.color(TEMP_COLORS[-1][1])


def status_tile(page, s, text, color, cx, y, w, h, size):
    """Dark tile for a status that applies (green) or something wrong (red). It's darker than a lit
    button, so the two don't look alike. Red gets a darker fill, so its text stands out more."""
    p = page.p
    r = pygame.Rect(round(cx - w / 2), 0, round(w), h)
    r.centery = round(y)
    fill = 0.18 if color == "alert" else 0.28
    p.tile(s, r, tuple(int(c * fill) for c in p.color(color)))
    p.tile(s, r, tuple(int(c * 0.85) for c in p.color(color)), w=1)
    caps_text(page, s, text, (cx, y), size, color)


def tile_height(page, size):
    return page.p.px(size + 9)


def row_height(page, items, size):
    """Height of a word_row, including its tiles or double borders."""
    text_h = page.p.measure("H", size)[1]
    return max(tile_height(page, size) if style in ("status", "fault") else text_h + 3 * page.p.px(4)
               for _, style in items)


def word_row(page, s, items, y, size=20, width=0.62):
    """Draw a row of words with their capitals centred on y. items: (text, style), where style is
    on (boxed, bright), off (dim), plain (bright, no box), nominal (dim box), alert (red text),
    soft_alert / soft_warn (softer red / amber text), status / fault (dark green / red tile), minor / major (filled
    amber / red with a double border) and *_flash (blinking)."""
    p = page.p
    S = s.get_width()
    pad = p.px(WORD_PAD)
    widths = [p.measure(t, size)[0] + pad for t, _ in items]
    n = len(items)
    gap = min(p.px(28), max(p.px(WORD_GAP), (S * width - sum(widths)) / max(1, n - 1))) if n > 1 else 0
    x = S / 2 - (sum(widths) + gap * (n - 1)) / 2
    blink = (page.app.t * 2.5) % 1 < 0.6
    for (text, style), w in zip(items, widths):
        pos = (x + w / 2, y - p.cap_shift(p.px(size)))
        if style in ("minor", "major", "minor_flash", "major_flash"):
            col = "warn" if style.startswith("minor") else "alert"
            lit = blink or not style.endswith("flash")
            p.text(s, text, pos, size=size, color=col, inverse=lit, box=not lit, double=True)
        elif style in ("status", "fault"):
            status_tile(page, s, text, "info" if style == "status" else "alert", x + w / 2, y, w,
                        tile_height(page, size), size)
        elif style == "on":
            p.text(s, text, pos, size=size, color="info", box=True)
        elif style == "nominal":
            p.text(s, text, pos, size=size, color="dim", box=True)
        elif style == "alert":
            p.text(s, text, pos, size=size, color="alert")
        elif style == "soft_alert":
            soft_text(page, s, text, pos, size)
        elif style == "soft_warn":
            soft_text(page, s, text, pos, size, "warn", SOFT_WARN)
        elif style == "plain":
            p.text(s, text, pos, size=size, color="info")
        else:
            p.text(s, text, pos, size=size, color="dim")
        x += w + gap


# exec hangar brightness, compared with the rest of the page
SOFT_TEXT, SOFT_LIGHT, SOFT_WARN = 0.7, 0.6, 0.85


def soft_text(page, s, text, pos, size, color="alert", level=SOFT_TEXT):
    """Text that's less bright than a real warning in the same color."""
    r = page.p.text(s, text, pos, size=size, color=color)
    page.app.soften(r, level)


def hangar_closing(page, st):
    return hangar.closing_soon(st, page.app.cfg["hangar"].get("closing_soon_min", 30))


def draw_hangar_lights(page, s, lights, y, w, h, gap):
    """The site's 5 lights: green is filled, red and empty are hollow. Red and green are less
    bright than warnings and lit buttons."""
    p = page.p
    x0 = s.get_width() / 2 - (5 * w + 4 * gap) / 2
    for i, light in enumerate(lights):
        r = pygame.Rect(x0 + i * (w + gap), y, w, h)
        if light == "green":
            p.tile(s, r, color="fg", cut=4)
        else:
            p.tile(s, r, color="alert" if light == "red" else "dim", w=2, cut=4)
        if light in ("green", "red"):
            page.app.soften(r.inflate(p.px(8), p.px(8)), SOFT_LIGHT)


