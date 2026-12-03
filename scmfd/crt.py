"""Startup animation: the picture comes on like an old CRT.

A dot warms up in the middle, stretches into a glowing line, and the line opens into the page. The page
then settles: a small bounce while the glow and scan lines fade. app.py decides when to play it.
CrtCollapse plays it the other way, when the ship's power goes off. CrtPowerDown is that collapse without the picture
coming back, for the MFD turning itself off when Star Citizen closes.
"""
import math

import pygame

from .render import BASE

# how long each part takes, in seconds
DOT_S, LINE_S, OPEN_S, SETTLE_S = 0.35, 0.30, 0.45, 0.60
OPEN_AT = DOT_S + LINE_S
SETTLE_AT = OPEN_AT + OPEN_S
TOTAL_S = SETTLE_AT + SETTLE_S
SCREEN_WAIT_S = 5.0    # if the screen never says it's on, play anyway after this long
MAX_STEP_S = 0.05      # after a hiccup, carry on from here instead of skipping ahead

BEAM_REACH_PX = 70     # how far the beam's glow spreads (at 768 px, like the other sizes here)
DOT_SIZE = 1.6         # the dot, compared with the line's thickness
BOUNCE = 0.025         # how far the page overshoots as it settles (part of its height)
WASH = 0.14            # green glow over the whole page as it finishes opening: kept low, so it isn't a flash
SCAN_STEP_PX, SCAN_DARK = 4, 0.35      # scan line spacing, and how dark they start


def _smooth(p):
    p = max(0.0, min(1.0, p))
    return p * p * (3 - 2 * p)


def _dim(surf, level):
    m = max(0, min(255, round(255 * level)))
    surf.fill((m, m, m), special_flags=pygame.BLEND_RGB_MULT)


class CrtStartup:
    def __init__(self):
        self.stage = None      # None = not playing, "wait" = black until the screen is lit, or "play"
        self.t = 0.0           # seconds into the animation
        self._delay = self._waited = 0.0
        self._key = self._spot = self._strip = None

    @property
    def active(self):
        return self.stage is not None

    @property
    def shows_page(self):
        """The page is visible in this part of the animation, so it has to be drawn."""
        return self.stage == "play" and self.t >= OPEN_AT

    def start(self, delay=0.0):
        """delay: seconds to stay black after the screen says it's on, while it lights up."""
        self.stage, self.t = "wait", 0.0
        self._delay, self._waited = delay, 0.0

    def stop(self):
        self.stage = None

    def update(self, dt, screen_on=True):
        if self.stage == "wait":
            self._waited += dt
            if screen_on or self._waited >= SCREEN_WAIT_S:
                self._delay -= dt
                if self._delay <= 0:
                    self.stage = "play"
        elif self.stage == "play":
            self.t += min(dt, MAX_STEP_S)
            if self.t >= TOTAL_S:
                self.stage = None

    def draw(self, panel, area, page, color, level):
        """area: the visible square. page: the finished page at that size (None before shows_page).
        level: the display brightness, which the page already has."""
        if self.stage != "play":
            return                      # still waiting: leave it black
        size, k = area.width, area.width / BASE
        cx, cy = area.center
        self._make_beam(size, color)
        clip = panel.get_clip()
        panel.set_clip(area)
        if self.t < DOT_S:
            p = _smooth(self.t / DOT_S)
            self._draw_dot(panel, cx, cy, DOT_SIZE * (0.3 + 0.7 * p), level * p)
        elif self.t < OPEN_AT:
            p = _smooth((self.t - DOT_S) / LINE_S)
            self._draw_dot(panel, cx, cy, DOT_SIZE, level * (1 - p))
            self._draw_line(panel, cx, cy, p * size / 2, level * min(1.0, 4 * p))
        else:
            opened = _smooth((self.t - OPEN_AT) / OPEN_S)
            settled = max(0.0, (self.t - SETTLE_AT) / SETTLE_S)
            fade = (1 - settled) ** 2
            bounce = 1 + BOUNCE * math.sin(3 * math.pi * settled) * fade
            height = max(2, round(4 * k), round(size * opened * bounce))
            band = pygame.transform.smoothscale(page, (size, height))
            _dim(band, 0.4 + 0.6 * (self.t - OPEN_AT) / (OPEN_S + SETTLE_S))
            wash = (WASH + 0.5 * (1 - opened) ** 2) * fade * level
            band.fill([round(c * wash) for c in color[:3]], special_flags=pygame.BLEND_RGB_ADD)
            top = cy - height // 2
            panel.blit(band, (area.x, top))
            self._draw_scan_lines(panel, area, k, SCAN_DARK * fade)
            # the line splits in two, and the halves follow the edges of the page out
            for y in (top, top + height):
                self._draw_line(panel, cx, y, size / 2, level * 0.5 * (1 - opened))
        panel.set_clip(clip)

    # ---- the beam ---------------------------------------------------------------
    def _make_beam(self, size, color):
        """Glowing dot, and a one-pixel-wide slice of the line. Only remade if the size or color changes."""
        key = (size, tuple(color[:3]))
        if key == self._key:
            return
        self._key, k = key, size / BASE
        reach = max(2, round(BEAM_REACH_PX * k))

        def shade(d):
            hot = math.exp(-(d / (2.2 * k)) ** 2)      # nearly white in the middle
            glow = 0.55 * math.exp(-(d / (9 * k)) ** 2) + 0.18 * math.exp(-d / (22 * k))
            return [min(255, round(c * min(1.0, hot + glow) + (255 - c) * 0.75 * hot)) for c in color[:3]]

        self._spot = pygame.Surface((2 * reach + 1, 2 * reach + 1), 0, 32)
        self._strip = pygame.Surface((1, 2 * reach + 1), 0, 32)
        for d in range(reach, -1, -1):
            pygame.draw.circle(self._spot, shade(d), (reach, reach), d + 0.5)
            for y in (reach - d, reach + d):
                self._strip.set_at((0, y), shade(d))

    def _draw_dot(self, panel, cx, cy, scale, level):
        if level <= 0:
            return
        side = max(3, round(self._spot.get_width() * scale))
        dot = pygame.transform.smoothscale(self._spot, (side, side))
        _dim(dot, level)
        panel.blit(dot, (cx - side // 2, cy - side // 2), special_flags=pygame.BLEND_RGB_ADD)

    def _draw_line(self, panel, cx, cy, half, level):
        """A line with round ends, half px to each side of the middle."""
        if level <= 0:
            return
        half, reach = round(half), self._spot.get_width() // 2
        width, height = 2 * half + 1, 2 * reach + 1
        line = pygame.Surface((width + 2 * reach, height), 0, 32)
        line.blit(self._spot, (0, 0), (0, 0, reach, height))
        line.blit(pygame.transform.scale(self._strip, (width, height)), (reach, 0))
        line.blit(self._spot, (reach + width, 0), (reach + 1, 0, reach, height))
        _dim(line, level)
        panel.blit(line, (cx - half - reach, cy - reach), special_flags=pygame.BLEND_RGB_ADD)

    @staticmethod
    def _draw_scan_lines(panel, area, k, dark):
        if dark < 0.01:
            return
        m = round(255 * (1 - dark))
        step = max(2, round(SCAN_STEP_PX * k))
        for y in range(area.top, area.bottom, step):
            panel.fill((m, m, m), (area.x, y, area.width, step // 2), special_flags=pygame.BLEND_RGB_MULT)


# the ship's power going off: the picture squeezes into a line, the line into a dot, the dot fades, and after a moment
# of black the page fades back in (the MFD itself still works, so you can turn the power back on)
SQUEEZE_S, SHRINK_S, FADE_S, DARK_S, BACK_S = 0.22, 0.18, 0.30, 0.15, 0.35
SHRINK_AT = SQUEEZE_S
FADE_AT = SHRINK_AT + SHRINK_S
BACK_AT = FADE_AT + FADE_S + DARK_S
COLLAPSE_S = BACK_AT + BACK_S
POWER_DOWN_S = BACK_AT       # the MFD turning itself off: the same, and then it stays dark


class CrtCollapse(CrtStartup):
    """An old CRT switching off. Same beam as the startup animation, played the other way."""
    ends_at = COLLAPSE_S

    @property
    def shows_page(self):
        return self.stage == "play" and (self.t < SHRINK_AT or self.t >= BACK_AT)

    def start(self, delay=0.0):
        self.stage, self.t = "play", 0.0

    def update(self, dt, screen_on=True):
        if self.stage == "play":
            self.t += min(dt, MAX_STEP_S)
            if self.t >= self.ends_at:
                self.stage = None

    def draw(self, panel, area, page, color, level):
        if self.stage != "play":
            return
        size, k = area.width, area.width / BASE
        cx, cy = area.center
        self._make_beam(size, color)
        clip = panel.get_clip()
        panel.set_clip(area)
        if self.t < SHRINK_AT:
            p = _smooth(self.t / SQUEEZE_S)
            height = max(2, round(4 * k), round(size * (1 - p)))
            band = pygame.transform.smoothscale(page, (size, height))
            band.fill([round(c * WASH * 3 * p * level) for c in color[:3]], special_flags=pygame.BLEND_RGB_ADD)
            panel.blit(band, (area.x, cy - height // 2))
            self._draw_scan_lines(panel, area, k, SCAN_DARK * p)
            self._draw_line(panel, cx, cy, size / 2, level * p)
        elif self.t < FADE_AT:
            p = _smooth((self.t - SHRINK_AT) / SHRINK_S)
            self._draw_line(panel, cx, cy, (1 - p) * size / 2, level)
            self._draw_dot(panel, cx, cy, DOT_SIZE * p, level * p)
        elif self.t < BACK_AT - DARK_S:
            p = _smooth((self.t - FADE_AT) / FADE_S)
            self._draw_dot(panel, cx, cy, DOT_SIZE * (1 - 0.7 * p), level * (1 - p))
        elif self.t >= BACK_AT:
            back = page.copy()
            _dim(back, _smooth((self.t - BACK_AT) / BACK_S))
            panel.blit(back, area.topleft)
        panel.set_clip(clip)


class CrtPowerDown(CrtCollapse):
    """The MFD turning itself off as Star Citizen closes: the same collapse, but the picture doesn't come back."""
    ends_at = POWER_DOWN_S
