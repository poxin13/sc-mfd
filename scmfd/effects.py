"""Short effects that make the MFD feel like part of the ship. Each can be switched off in Settings (cfg["effects"]):

- dim: while the game isn't the window in front, the button labels and lights dim, and come back when it is.
- link: when you sit down in a seat, DATA LINK and the ship's name appear and the buttons come in, in the style you've
  chosen in Settings (LINK_STYLES below). When you get up, the buttons flicker as the link drops.
- ship_power: the ship's power going off collapses the picture like an old CRT, and coming back on warms it up again.
- death: dying breaks the picture into static. Then it stays dim until you respawn, which warms it up again.

None of them ever delays or eats a press: any button ends them and still does its job. Alerts still show over them,
except once you're dead, when they aren't yours. They only follow what the game reports (its telemetry, and Game.log's
death line), never a guess, and scmfd.log says what they saw."""
import logging
import math
import random
import time

import pygame

from . import layout
from .render import apply_glow

log = logging.getLogger("scmfd.effects")

NAMES = ("dim", "link", "ship_power", "death")
DIM_S = 0.3                 # how fast the labels and lights dim when the game goes behind another window, and come back
LINK_UP_S = 0.8             # the scan line runs from the top of the screen to the bottom in this long
LINK_FLICKER = 0.08         # a label flickers while the line is this close past it (part of the screen's height)
LINK_DARK = 1.75            # how dark a label is before the line reaches it (0 = as usual, 1 = dim, 2 = black)
LINK_BANNER_S = 2.4         # DATA LINK and the ship's name, where popups go
LINK_TYPE_S = 0.45          # the ship's name types itself out in this long
LINK_DOWN_S = 0.45          # the buttons flicker for this long as the link drops
DEAD_STATIC_S = 5.0         # static after you die, as long as SIGNAL LOST after an eject
DEAD_MAX_S = 300.0          # in case the game never says you've respawned
NEWS_S = 15.0               # Game.log's death line only counts this soon after it was written
STEPS_HZ = 20               # the button lights change at most this often (each change is a USB command)
ROLES = ("PILOT", "GUNNER", "CREW")

# Sitting down, in the style chosen in Settings (cfg["effects"]["link_style"]). The first is what a new setup has.
LINK_STYLES = {
    "plate": "Name plate: the ship's name opens large, then moves up into its place",
    "scan": "Scan line: the buttons appear behind a line running down the screen",
    "handshake": "Handshake: three lines report in, each bringing in a side of the buttons",
    "tune": "Tune in: the picture rolls and tears, then locks",
    "decode": "Decode: every label unscrambles, one after another around the screen",
}
LINK_DEFAULT = "plate"
LINK_UP = {"plate": 2.45, "scan": LINK_UP_S, "handshake": 1.5, "tune": 0.95, "decode": 1.3}     # the buttons and picture
LINK_BANNER = {"plate": 2.45, "scan": LINK_BANNER_S, "handshake": 3.2, "tune": 2.8, "decode": 2.8}     # the ship's name
LINK_COVERS = ("plate", "handshake")     # these cover the middle of your panel, so a press takes the name away too
MIDDLE = (0.13, 0.081, 0.74, 0.749)     # what's inside the buttons, as parts of the square: left, top, width, height
PLATE_Y, PLATE_SIZE = 0.48, 44          # the name plate: how far down it opens, and how big the name is at most
PLATE_LAND = (1.7, 0.5)                 # when the name starts moving up into the Ship name widget's place, and for how long
PLATE_BLOOM = (0.45, 0.55, 0.22)        # the buttons come in from the name outward: first one, how much later the furthest, each one's fade
# the handshake's lines: what it says, what it reports, when, and which buttons come in with it. They're about the
# link itself, never about the ship's systems, because nothing here knows how those are.
HANDSHAKE = (("CARRIER", "OK", 0.0, "left"), ("SYNC", "OK", 0.45, "right"), ("DATA LINK", "UP", 0.9, "rows"))
HANDSHAKE_REPORT_S, HANDSHAKE_NAME = 0.4, (1.45, 0.4)       # a line reports this long after it starts; the name: when, how long
DECODE_ROUND_S, DECODE_EACH_S, DECODE_NAME = 0.9, 0.4, (0.25, 0.9)
GLYPHS = "ABCDEFGHJKLMNPRSTUVXYZ0123456789#%<>/"


def scramble(text, part, seed, tick):
    """text with everything after `part` of the way through it (0-1) swapped for other characters, which change with
    tick. Spaces and line breaks stay, so it keeps its shape."""
    if part >= 1:
        return text
    out = []
    for j, ch in enumerate(text):
        settled = ch in " \n" or part > (j + 1) / len(text)
        out.append(ch if settled else GLYPHS[((seed * 131 + j * 31 + tick * 7919) * 2654435761 >> 7) % len(GLYPHS)])
    return "".join(out)


def _side(x, y):
    """Which of the handshake's lines a button comes in with, from where its label is (0-1)."""
    return "rows" if y < 0.13 or y > 0.87 else "left" if x < 0.5 else "right"


def _clamp(p):
    return max(0.0, min(1.0, p))


def _smooth(p):
    p = _clamp(p)
    return p * p * (3 - 2 * p)


DIM_LEVEL, DARK_LEVEL = 0.42, 0.06    # how bright a label is, after its glow, when dimmed (k = 1) and dark (k = 2)


def level(k):
    """How bright a label is at k (0 = as usual, 1 = dimmed, 2 = dark), as a part of its usual brightness. It's used
    after the glow, because the glow brings a darker color most of the way back."""
    k = max(0.0, min(2.0, k))
    if k <= 1:
        return 1 - (1 - DIM_LEVEL) * k
    return DIM_LEVEL + (DARK_LEVEL - DIM_LEVEL) * (k - 1)


class Effects:
    def __init__(self, app, live=True):
        self.app = app
        # Off for snapshots and the saved-record checks, whose ship data is made up one picture at a time. On in the
        # MFD app and the editor's preview.
        self.live = live
        self.quiet = False      # nothing shows while this is set (the editor's pictures of each style)
        self.reset()

    def reset(self):
        """Forget everything: what's playing, and what the game said last."""
        self.dim_k = 0.0        # how far the labels and lights have dimmed because the game isn't in front, 0-1
        self.link = None        # ("up" or "down", when it started)
        self.link_look = LINK_DEFAULT       # the style it's playing in
        self.dead = None        # when you died, while you're dead
        self._events_since, self._events_done = time.time(), set()
        gl = getattr(self.app, "gamelog", None)
        self._deaths_done = {when for when, text, *_ in self._log_lines(gl)} if gl is not None else set()

    def on(self, name):
        return bool((self.app.cfg.get("effects") or {}).get(name, True))

    @property
    def link_style(self):
        """The style you've chosen for sitting down."""
        style = (self.app.cfg.get("effects") or {}).get("link_style")
        return style if isinstance(style, str) and style in LINK_STYLES else LINK_DEFAULT

    @property
    def showing(self):
        """Effects only show on your panel, never on MENU and the other pages, or while the editor's preview is on the MFD."""
        app = self.app
        return self.live and not self.quiet and not app.mirroring and app.page is not None and app.page.name == "SHIP"

    @property
    def moving(self):
        """Something is moving, so the picture needs drawing often."""
        return self.showing and (self.link is not None or 0 < self.dim_k < 1 or self.static)

    @property
    def static(self):
        """Static instead of the page, just after you die."""
        return self.dead is not None and self.app.t - self.dead < DEAD_STATIC_S

    @property
    def alerts_hidden(self):
        """You're dead, so the ship's HIT and missile alerts aren't yours."""
        return self.dead is not None

    # ---- following the game --------------------------------------------------------------
    def update(self, dt, changes=()):
        """changes: what the game says has changed, from scmfd/situation.py."""
        if not self.live:
            return
        app = self.app
        target = 1.0 if self.on("dim") and self._paused() else 0.0
        step = min(dt, 0.1) / DIM_S
        self.dim_k = min(target, self.dim_k + step) if target > self.dim_k else max(target, self.dim_k - step)
        for change in changes:
            self._follow(*change)
        self._follow_events()
        if self.link is not None and app.t - self.link[1] > (LINK_UP[self.link_look] if self.link[0] == "up" else LINK_DOWN_S):
            self.link = None
        if self.dead is not None and app.t - self.dead > DEAD_MAX_S:
            log.info("effect: the game never said you'd respawned, so the picture is back")
            self.dead = None

    def _paused(self):
        return bool(getattr(self.app.page, "paused", False))

    def _follow(self, kind, *what):
        """Sitting down, getting up, and the ship's power."""
        app = self.app
        ejecting = app._eject_watch is not None or app.t < app.signal_lost_until
        if kind == "sit":
            ship, role = what
            if self.dead is not None:
                log.info("effect: you're seated in %s, so you're not dead any more", ship)
                self.dead = None
            if not ejecting:
                self._link_up(ship, role)
        elif kind == "stand":
            if not ejecting and self.dead is None:
                self._link_down(what[0])
        elif kind == "power":
            self._ship_power(*what)

    @staticmethod
    def _log_lines(gl):
        return list(getattr(gl.state(), "events", None) or [])

    def _follow_events(self):
        """The game's events (telemetry), and Game.log's line for when you die."""
        game, gl = self.app.game_tlm, self.app.gamelog
        events = list(game.events) if game is not None else []
        self._events_done &= set(events)
        for when, name in events:
            if when >= self._events_since and (when, name) not in self._events_done:
                self._events_done.add((when, name))
                self.event(name, "telemetry")
        if gl is None:
            return
        for when, text, *_ in self._log_lines(gl):
            if str(text).startswith("YOU DIED") and when not in self._deaths_done:
                self._deaths_done.add(when)
                if time.time() - when < NEWS_S:
                    self.event("ACTOR_DEAD", "Game.log")

    def event(self, name, source="telemetry"):
        """Something the game says happened to you."""
        if not self.live:
            return
        log.info("game event: %s (from %s)", name, source)
        if name == "ACTOR_DEAD":
            self._die(source)
        elif name in ("ACTOR_RESPAWN", "ACTOR_SPAWN"):
            self._respawn(name)

    # ---- starting each one -------------------------------------------------------------
    def _link_up(self, ship, role):
        if not self.on("link") or not self.showing:
            return
        app = self.app
        role = role if role in ROLES else None
        self.link, self.link_look = ("up", app.t), self.link_style
        app.popup = ("link", (f"DATA LINK · {role}" if role else "DATA LINK", ship, app.t), app.t + LINK_BANNER[self.link_look])
        log.info("effect: data link with %s%s (%s)", ship, f" ({role})" if role else "", self.link_look)

    def demo(self):
        """Play sitting down now, for the Settings tab: with the ship you're in, or a made-up name."""
        tel = self.app.tel
        seated = bool(getattr(tel, "live", False) and tel.ship)
        self._link_up(tel.ship if seated else "YOUR SHIP'S NAME", getattr(tel, "crew_role", None) if seated else "PILOT")

    def _link_down(self, ship):
        if not self.on("link") or not self.showing:
            return
        app = self.app
        self.link = ("down", app.t)
        if app.popup is not None and app.popup[0] == "link":
            app.popup = None
        log.info("effect: the data link with %s dropped", ship)

    def _ship_power(self, on, ship):
        if not self.on("ship_power") or not self.showing:
            return
        app = self.app
        self.link = None
        if on:
            app.crt_off.stop()
            app.crt.start(0.0)
            log.info("effect: %s's power came on, so the picture warms up", ship)
        else:
            app.crt.stop()
            app.crt_off.start()
            log.info("effect: %s's power went off, so the picture collapses", ship)

    def _die(self, source):
        if self.dead is not None or not self.on("death"):
            return
        app = self.app
        self.dead, self.link = app.t, None
        app.crt.stop()
        app.crt_off.stop()
        if app.popup is not None and app.popup[0] == "link":
            app.popup = None
        log.info("effect: you died (%s): static, then dim until you respawn", source)

    def _respawn(self, name):
        if self.dead is None:
            return
        app = self.app
        self.dead = None
        log.info("effect: you respawned (%s), so the picture warms up", name)
        if self.showing:
            app.crt_off.stop()
            app.crt.start(0.0)

    def skip(self):
        """A button was pressed: whatever's playing ends, and the press still does its job."""
        if self.link is not None:
            self.link = None
        popup = self.app.popup
        if self.link_look in LINK_COVERS and popup is not None and popup[0] == "link":
            self.app.popup = None       # it's over the middle of your panel, so it goes as well
        if self.dead is not None:
            log.info("effect: a button brought the picture back")
            self.dead = None

    # ---- how things look -----------------------------------------------------------------
    def label_k(self, n, y, x=0.5):
        """How dim one label is: 0 = as usual, 1 = its dim color, 2 = black. n: the button. y, x: how far down and
        across the screen it is (0-1)."""
        if not self.showing:
            return 0.0
        app = self.app
        k = max(self.dim_k, 1.0 if self.dead is not None else 0.0)
        if self.link is None:
            return k
        kind, at = self.link
        since = app.t - at
        if kind == "up":
            return max(k, self._coming_in(self.link_look, since, x, y))
        # down: each label flickers on its own, less and less often
        rng = random.Random(f"{int(app.t * 24)} {n}")
        if rng.random() < 0.7 * (1 - since / LINK_DOWN_S):
            return max(k, rng.choice((1.0, 1.6, 2.0)))
        return k

    def _coming_in(self, style, since, x, y):
        """How dim a label is while the buttons come in, in each style."""
        flicker = 0.0 if int(self.app.t * 30) % 2 else 1.2
        if style == "scan":
            line = self._line_y(since)
            return LINK_DARK if line < y else flicker if line - y < LINK_FLICKER else 0.0
        if style == "plate":            # from the name outward
            first, spread, fade = PLATE_BLOOM
            far = math.hypot(x - 0.5, y - PLATE_Y) / 0.7
            return LINK_DARK * (1 - _clamp((since - first - far * spread) / fade))
        if style == "handshake":        # a side at a time, as each line reports
            lit = {side: at + HANDSHAKE_REPORT_S for _, _, at, side in HANDSHAKE}[_side(x, y)]
            return LINK_DARK if since < lit else flicker if since - lit < 0.18 else 0.0
        if style == "decode":           # dark, then scrambled and a little dim, then itself
            part = self._decode_part(x, y, since)
            return LINK_DARK if part < 0 else 0.5 if part < 1 else 0.0
        return 0.0                      # tune in: the whole picture, not each label

    @staticmethod
    def _decode_part(x, y, since):
        """How far through unscrambling a label is (below 0: not started, 1 or more: done). They start one after another,
        clockwise from the top left corner."""
        around = ((math.atan2(y - 0.5, x - 0.5) + 0.75 * math.pi) % (2 * math.pi)) / (2 * math.pi)
        return (since - DECODE_ROUND_S * around) / DECODE_EACH_S

    def label_text(self, n, x, y, text):
        """A label's words right now: scrambled while the decode style is still working on them."""
        if not self.showing or self.link is None or self.link[0] != "up" or self.link_look != "decode":
            return text
        part = self._decode_part(x, y, self.app.t - self.link[1])
        return text if part >= 1 else scramble(text, part, sum(map(ord, str(n))), int(self.app.t * 22))

    @staticmethod
    def _line_y(since):
        """Where the link's scan line is, as part of the screen's height: from just above the top to just below."""
        return -0.05 + 1.1 * _smooth(since / LINK_UP_S)

    def light_level(self, usual, low):
        """The button lights' level, from your usual one and the lowest step."""
        if not self.showing:
            return usual
        app = self.app
        k = max(self.dim_k, 1.0 if self.dead is not None else 0.0)
        k = math.floor(k * 4) / 4          # in a few steps, so the lights aren't told something new every frame
        level = round(usual + (low - usual) * k)
        if self.link is not None:
            kind, at = self.link
            since = math.floor((app.t - at) * STEPS_HZ) / STEPS_HZ
            if kind == "up":
                level = round(low + (level - low) * _smooth(since / LINK_UP_S))
            elif random.Random(int(app.t * 12)).random() < 0.5:
                level = low
        return max(0, min(255, level))

    def draw_over(self, sym, S):
        """What sitting down does to the page itself, drawn on it before its glow and before any alert's border: the
        scan line, the picture tuning in, or the middle of the panel waiting for the name plate."""
        if not self.showing or self.link is None or self.link[0] != "up":
            return
        app, p, since = self.app, self.app.paint, self.app.t - self.link[1]
        fg = p.color("fg")
        if self.link_look == "scan":
            y = round(self._line_y(since) * S)
            sym.fill(tuple(round(c * 0.10) for c in fg), (0, y - p.px(18), S, p.px(18)), special_flags=pygame.BLEND_RGB_ADD)
            sym.fill(tuple(round(c * 0.55) for c in fg), (0, y - p.px(2), S, p.px(2)), special_flags=pygame.BLEND_RGB_ADD)
        elif self.link_look == "plate":
            back = _smooth((since - 2.0) / 0.4)          # the widgets come back as the name arrives among them
            if back < 1:
                app.soften(pygame.Rect(*(round(S * v) for v in MIDDLE)), back)
        elif self.link_look == "tune":
            self._tune(sym, S, since)

    def _tune(self, sym, S, since):
        """The picture rolls, tears and hisses, less and less, like an old set finding its signal."""
        p, t = self.app.paint, self.app.t
        left = 1 - _clamp(since / LINK_UP["tune"])
        picture = sym.copy()
        sym.fill((0, 0, 0))
        band, roll, tear = max(2, p.px(10)), round(left * left * S * 1.6) % S, p.px(60) * left * left
        for y in range(0, S, band):
            wild = random.Random(f"{int(t * 12)} {y // (band * 6)}").random() < 0.6
            dx = round((random.Random(f"{int(t * 40)} {y}").random() - 0.5) * 2 * tear * (1.0 if wild else 0.2))
            sym.blit(picture, (dx, y), (0, (y + S - roll) % S, S, band))
        rng, dim = random.Random(int(t * 30)), p.color("dim")
        hiss = tuple(round(c * 0.5 * left) for c in dim)
        for _ in range(round(220 * left)):
            sym.fill(hiss, (rng.randrange(S), rng.randrange(S), rng.randrange(p.px(6), p.px(48)), p.px(3)))
        sweep = tuple(round(c * 0.10 * left) for c in p.color("fg"))
        sym.fill(sweep, (0, round(since * 0.8 * S) % S, S, p.px(50)), special_flags=pygame.BLEND_RGB_ADD)

    # ---- DATA LINK and the ship's name ---------------------------------------------------
    def draw_banner(self, sym, S, title, ship, at):
        """DATA LINK (and your seat) and the ship's name, in the style it's playing in. It's drawn after the page's
        glow and dimming, like a popup."""
        style, since = self.link_look, self.app.t - at
        if style == "plate":
            self._plate(sym, S, title, ship, since)
        elif style == "handshake":
            self._handshake(sym, S, title, ship, since)
        elif style != "tune" or since >= LINK_UP["tune"]:       # (tune in: once the picture has locked)
            self._box(sym, S, title, ship, since - (LINK_UP["tune"] + 0.05 if style == "tune" else 0.0), style)

    def _box(self, sym, S, title, ship, since, style):
        """Where popups go: DATA LINK over the ship's name, which types itself out, or unscrambles."""
        app, p = self.app, self.app.paint
        area = app.popup_rect(S)
        panel = pygame.Surface(area.size, 0, 32)
        border = panel.get_rect().inflate(-2 * p.px(5), -2 * p.px(5))      # leaves a black gap around it
        p.tile(panel, border, w=3)
        inside = border.inflate(-2 * p.px(18), -2 * p.px(11))
        small, size = 18, 32
        while size > 16 and p.measure(ship, size)[0] > inside.w:
            size -= 1
        p.text(panel, title, (inside.centerx, inside.top + p.px(7) - p.cap_shift(p.px(small))), size=small, color="dim")
        left = inside.centerx - p.measure(ship, size)[0] / 2       # where the whole name starts, so it doesn't move
        y = inside.bottom - p.px(15) - p.cap_shift(p.px(size))
        if style == "decode":
            start, lasts = DECODE_NAME
            p.text(panel, scramble(ship, (since - start) / lasts, 99, int(app.t * 22)), (left, y), size=size, anchor="midleft")
        else:
            self._typed(panel, ship, _clamp(since / LINK_TYPE_S), left, y, inside.bottom - p.px(15), size)
        apply_glow(panel, app.glow)
        sym.blit(panel, area)

    def _typed(self, panel, text, part, left, y, middle, size):
        """Text typing itself out from `left`, with a block where the next letter goes."""
        p = self.app.paint
        shown = text[:math.ceil(len(text) * part)]
        if shown:
            p.text(panel, shown, (left, y), size=size, anchor="midleft")
        if part < 1:
            w, h = p.px(size * 0.5), p.px(size * 0.62)
            x = left + (p.measure(shown, size)[0] if shown else 0) + p.px(3)
            pygame.draw.rect(panel, p.color("fg"), (round(x), round(middle - h / 2), w, h))

    def _ship_spot(self, S):
        """Where your panel's Ship name widget draws the name: (how far down its middle is in pixels, its size). None
        if your panel hasn't got one."""
        page = self.app.pages.get("SHIP")
        try:
            for area, items in page.widgets.items():
                for item, (top, bottom) in zip(items, layout.arrange(area, items)):
                    if item["type"] == "ship":
                        first = area == "middle" and top == layout.AREAS["middle"].start
                        top = S * 0.26 + self.app.paint.px(12) if first else S * top
                        return (top + S * bottom) / 2, 28 * layout.SIZES[item.get("size", "normal")]
        except (AttributeError, KeyError, TypeError, layout.LayoutError):
            pass
        return None

    def _plate(self, sym, S, title, ship, since):
        """The ship's name opens large between two brackets in the middle of the screen, then moves up into the Ship
        name widget's place as the rest of the panel comes back. Without that widget, it fades where it is."""
        app, p = self.app, self.app.paint
        land, spot, name = _smooth((since - PLATE_LAND[0]) / PLATE_LAND[1]), self._ship_spot(S), ship[:24]
        big = PLATE_SIZE
        while big > 20 and p.measure(name, big)[0] > S * 0.6:
            big -= 1
        size = round(big + (min(spot[1], big) - big) * land) if spot else big
        y = S * PLATE_Y + ((spot[0] - S * PLATE_Y) * land if spot else 0.0)
        fade = 1 - land                                         # the brackets, the line and DATA LINK
        gone = _smooth((since - 2.15) / 0.3) if spot else land      # the name: the widget's own takes over from it
        w, h = p.measure(name, size)
        height = p.px(150)
        cy = height // 2 - p.px(18)
        layer = pygame.Surface((S, height), 0, 32)

        def shade(color, k):
            return tuple(round(c * _clamp(k)) for c in p.color(color)[:3])

        shown = _smooth((since - 0.08) / 0.45)                  # it opens from its middle
        layer.set_clip(pygame.Rect(round(S / 2 - shown * (w / 2 + 4)), 0, round(shown * (w + 8)), height))
        p.text(layer, name, (S / 2, cy), size=size, color=shade("fg", 1 - gone))
        layer.set_clip(None)
        if fade > 0:
            gap = (w / 2 + p.px(22)) * _smooth(since / 0.3)
            for mark, side in (("[", -1), ("]", 1)):
                p.text(layer, mark, (S / 2 + side * gap, cy), size=size + 8, color=shade("fg", fade))
            bar, under = round(w * _smooth((since - 0.3) / 0.4)), cy + round(h * 0.85)
            if bar:
                pygame.draw.rect(layer, shade("fg", 0.9 * fade), (round(S / 2 - bar / 2), under, bar, p.px(3)))
            p.text(layer, title, (S / 2, under + p.px(26)), size=18, color=shade("dim", _clamp((since - 0.6) / 0.2) * fade))
        apply_glow(layer, app.glow)
        sym.blit(layer, (0, round(y) - cy), special_flags=pygame.BLEND_RGB_ADD)

    def _handshake(self, sym, S, title, ship, since):
        """A short link-up in the middle of the screen: three lines report in, then the ship's name types in."""
        app, p = self.app, self.app.paint
        area = pygame.Rect(0, 0, round(S * 0.68), p.px(240))
        area.center = (S // 2, round(S * 0.485))
        panel = pygame.Surface(area.size, 0, 32)
        border = panel.get_rect().inflate(-2 * p.px(5), -2 * p.px(5))
        p.tile(panel, border, w=3)
        inside = border.inflate(-2 * p.px(24), -2 * p.px(20))
        size, row = 22, p.px(38)
        dots_at = inside.left + max(p.measure(text, size)[0] for text, _, _, _ in HANDSHAKE) + p.px(14)
        for n, (text, report, at, _) in enumerate(HANDSHAKE):
            going = since - at
            if going < 0:
                continue
            y = inside.top + p.px(12) + n * row - p.cap_shift(p.px(size))
            p.text(panel, text[:math.ceil(len(text) * _clamp(going / 0.12))], (inside.left, y), size=size, anchor="midleft")
            room = inside.right - p.measure(report, size)[0] - p.px(14) - dots_at
            dots = "." * int(room / max(1, p.measure(".", size)[0]) * _clamp((going - 0.12) / (HANDSHAKE_REPORT_S - 0.14)))
            if dots:
                p.text(panel, dots, (dots_at, y), size=size, anchor="midleft", color="dim")
            if going >= HANDSHAKE_REPORT_S:
                p.text(panel, report, (inside.right, y), size=size, anchor="midright")
        start, lasts = HANDSHAKE_NAME
        if since >= start:
            big = 30
            while big > 16 and p.measure(ship, big)[0] > inside.w:
                big -= 1
            middle = inside.bottom - p.px(40)
            left = inside.centerx - p.measure(ship, big)[0] / 2
            self._typed(panel, ship, _clamp((since - start) / lasts), left, middle - p.cap_shift(p.px(big)), middle, big)
            p.text(panel, title, (inside.centerx, inside.bottom - p.px(6) - p.cap_shift(p.px(16))), size=16, color="dim")
        apply_glow(panel, app.glow)
        closing = 1 - _clamp((since - (LINK_BANNER["handshake"] - 0.2)) / 0.2)
        if closing < 1:
            m = round(255 * closing)
            panel.fill((m, m, m), special_flags=pygame.BLEND_MULT)
        sym.blit(panel, area)
