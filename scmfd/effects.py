"""Short effects that make the MFD feel like part of the ship. Each can be switched off in Settings (cfg["effects"]):

- dim: while the game isn't the window in front, the button labels and lights dim, and come back when it is.
- link: when you sit down in a seat, the buttons come in from the top behind a scan line, with DATA LINK and the ship's
  name where popups go. When you get up, they flicker as the link drops.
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


def _smooth(p):
    p = max(0.0, min(1.0, p))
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
        self.dead = None        # when you died, while you're dead
        self._seat = self._power = None
        self._events_since, self._events_done = time.time(), set()
        gl = getattr(self.app, "gamelog", None)
        self._deaths_done = {when for when, text, *_ in self._log_lines(gl)} if gl is not None else set()

    def on(self, name):
        return bool((self.app.cfg.get("effects") or {}).get(name, True))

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
    def update(self, dt):
        if not self.live:
            return
        app = self.app
        target = 1.0 if self.on("dim") and self._paused() else 0.0
        step = min(dt, 0.1) / DIM_S
        self.dim_k = min(target, self.dim_k + step) if target > self.dim_k else max(target, self.dim_k - step)
        self._follow_seat(app.tel)
        self._follow_events()
        if self.link is not None and app.t - self.link[1] > (LINK_UP_S if self.link[0] == "up" else LINK_DOWN_S):
            self.link = None
        if self.dead is not None and app.t - self.dead > DEAD_MAX_S:
            log.info("effect: the game never said you'd respawned, so the picture is back")
            self.dead = None

    def _paused(self):
        return bool(getattr(self.app.page, "paused", False))

    def _follow_seat(self, tel):
        """Sitting down, getting up, and the ship's power, from the game's telemetry."""
        seat = (tel.ship, tel.locomotion) if tel.live else None
        power = tel.power.get("PWR") if seat is not None and tel.ship and tel.locomotion == "SEATED" else None
        was, was_power = self._seat, self._power
        self._seat, self._power = seat, power
        if was is None or seat is None or was[1] is None:
            return          # it's only just started saying: that's not a change
        app = self.app
        seated, was_seated = seat[1] == "SEATED" and bool(seat[0]), was[1] == "SEATED" and bool(was[0])
        ejecting = app._eject_watch is not None or app.t < app.signal_lost_until
        if seated and (not was_seated or seat[0] != was[0]):
            if self.dead is not None:
                log.info("effect: you're seated in %s, so you're not dead any more", seat[0])
                self.dead = None
            if not ejecting:
                self._link_up(seat[0], tel.crew_role)
        elif was_seated and not seated and seat[1] is not None:
            if not ejecting and self.dead is None:
                self._link_down(was[0])
        elif seated and seat[0] == was[0] and None not in (power, was_power) and power != was_power:
            self._ship_power(power, seat[0])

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
        self.link = ("up", app.t)
        app.popup = ("link", (f"DATA LINK · {role}" if role else "DATA LINK", ship, app.t), app.t + LINK_BANNER_S)
        log.info("effect: data link with %s%s", ship, f" ({role})" if role else "")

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
        if self.dead is not None:
            log.info("effect: a button brought the picture back")
            self.dead = None

    # ---- how things look -----------------------------------------------------------------
    def label_k(self, n, y):
        """How dim one label is: 0 = as usual, 1 = its dim color, 2 = black. n: the button, y: how far down the screen
        it is (0-1)."""
        if not self.showing:
            return 0.0
        app = self.app
        k = max(self.dim_k, 1.0 if self.dead is not None else 0.0)
        if self.link is None:
            return k
        kind, at = self.link
        since = app.t - at
        if kind == "up":
            line = self._line_y(since)
            if line < y:
                return max(k, LINK_DARK)
            if line - y < LINK_FLICKER:
                return max(k, 0.0 if int(app.t * 30) % 2 else 1.2)
            return k
        # down: each label flickers on its own, less and less often
        rng = random.Random(f"{int(app.t * 24)} {n}")
        if rng.random() < 0.7 * (1 - since / LINK_DOWN_S):
            return max(k, rng.choice((1.0, 1.6, 2.0)))
        return k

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
        """The link's scan line, drawn on the page before its glow."""
        if not self.showing or self.link is None or self.link[0] != "up":
            return
        p = self.app.paint
        y = round(self._line_y(self.app.t - self.link[1]) * S)
        fg = p.color("fg")
        sym.fill(tuple(round(c * 0.10) for c in fg), (0, y - p.px(18), S, p.px(18)), special_flags=pygame.BLEND_RGB_ADD)
        sym.fill(tuple(round(c * 0.55) for c in fg), (0, y - p.px(2), S, p.px(2)), special_flags=pygame.BLEND_RGB_ADD)
