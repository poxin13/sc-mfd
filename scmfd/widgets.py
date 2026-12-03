"""Draws the widgets in the middle of the screen. layout.py works out where they go.

Ship widgets are only shown while you're in a ship, because the game only sends their data then."""
import math

import pygame

from . import hangar, layout, pages
from .pages import (SysPage, caps_text, caution_style, draw_hangar_lights, fit_rows, hangar_closing, row_height,
                    soft_text, status_tile, temp_color, word_row)


class Spot:
    """Where one widget goes, in pixels. k makes it smaller or larger (p.scale already includes it)."""

    def __init__(self, page, s, gl, item, area, top, bottom):
        self.page, self.s, self.gl, self.item = page, s, gl, item
        self.p, self.tel = page.p, page.app.tel
        self.S = s.get_width()
        self.widest = self.S * layout.AREAS[area].width      # the most room there is, for things that shrink to fit
        self.k = layout.SIZES[item.get("size", "normal")]
        self.u = self.S * self.k                     # the square's size, for this widget
        self.top, self.bottom = self._pixels(area, top), self._pixels(area, bottom)
        self.x, self.y = self.S / 2, (self.top + self.bottom) / 2

    def _pixels(self, area, y):
        if area == "middle" and y == layout.AREAS["middle"].start:
            return self.S * 0.26 + self.p.px(12)         # just below the divider
        return self.S * y

    @property
    def in_ship(self):
        return bool(self.tel.live and self.tel.ship)


def draw_area(page, s, gl, name):
    """Draw every widget in one area."""
    items = page.widgets[name]
    p = page.p
    for item, (top, bottom) in zip(items, layout.arrange(name, items)):
        scale = p.scale
        try:
            spot = Spot(page, s, gl, item, name, top, bottom)
            p.scale = scale * spot.k
            DRAW[item["type"]](spot)
        finally:
            p.scale = scale


def fitting(spot, text, size):
    """(text, size) that fits in the widget's box: smaller if it has to be, and cut off if that isn't enough."""
    room = spot.S * layout.size_of(spot.item)[1]
    while size > 12 and spot.p.measure(text, size)[0] > room:
        size -= 1
    while len(text) > 1 and spot.p.measure(text, size)[0] > room:
        text = text[:-1]
    return text, size


# ---- ship ---------------------------------------------------------------------
def draw_ship(spot):
    # the ship comes from telemetry only (Game.log can't tell which one is yours)
    if spot.in_ship:
        name, size = fitting(spot, spot.tel.ship[:24], 28)
        spot.p.text(spot.s, name, (spot.x, spot.y), size=size, color="info")


def draw_warnings(spot):
    """Only what needs attention, big: lit caution lights, anything powered off, and low hydrogen."""
    page, s, p, tel = spot.page, spot.s, spot.p, spot.tel
    S, top, end = spot.S, spot.top, spot.bottom
    full_top, full = S * 0.26 + p.px(12), S * 0.535 - (S * 0.26 + p.px(12))

    def at(y):
        """A height designed for the whole middle area, when the warnings may only have part of it."""
        return top + (S * y - full_top) * ((end - top) / full)

    if not spot.in_ship:
        if not tel.live:
            game = page.app.game_tlm
            p.text(s, f"NO TELEMETRY\n{game.status if game is not None else 'OFF'}", (spot.x, at(0.36)), size=24, color="dim")
        return
    lit = [(n, caution_style(tel.annun.get(n), n)) for row in page.ANNUN_ROWS for n in row]
    lit = [x for x in lit if x[1] in page.LIT]
    # GRAV is left out: small ships have no gravity generator, so it always reads off
    off = [k for k, v in tel.power.items() if v is False and k != "GRAV"]
    if "EMIT" in off:   # shield generator + emitters are one thing to you: show them as SHLD
        off.remove("EMIT")
        if "SHLD" not in off:
            off.append("SHLD")
    if tel.nav and "SHLD" in off:
        off.remove("SHLD")           # the game turns the shields off in NAV mode, so nothing's wrong
    if tel.quantum or tel.gunner:
        # You don't use thrusters in a jump, and the game can report them as faulty until you arrive.
        # A real problem shows up again then. In a gunner's seat, they're the pilot's job.
        lit = [x for x in lit if x[0] != "THR"]
        off = [k for k in off if k != "THR"]
    cautions = [lit[i:i + 5] for i in range(0, len(lit), 5)]
    if tel.power.get("PWR") is False:
        # the whole ship is switched off on purpose: one calm line, not a red list of everything
        y = draw_rows(spot, cautions, [], [], keep=p.px(38))
        p.text(s, "POWERED DOWN", (spot.x, y + p.px(20) if lit else at(0.37)), size=30, color="dim")
        return
    assists = assist_warnings(spot)
    doors = door_warnings(spot)
    fuel = [("H-FUEL LOW", page.fuel_warning)] if getattr(page, "fuel_warning", None) and not tel.gunner else []
    # decoupled is a normal way to fly, not a fault: a green status that doesn't
    # stop the page saying SYSTEMS NORMAL
    status = [("DECOUPLED", "status")] if tel.power.get("THR") and tel.ifcs.get("CPLD") is False and not tel.gunner else []
    if not lit and not off and not assists and not fuel and not doors:
        p.text(s, "SYSTEMS NORMAL", (spot.x, at(0.37)), size=24, color="dim")
        if status:
            word_row(page, s, status, max(at(0.445), at(0.37) + p.px(36)), size=30)
        return
    # wrap the powered-off list, 4 per line, so a long one never runs into the side button labels
    faults = [[(" ".join(off[i:i + 4]) + (" OFF" if i + 4 >= len(off) else ""), "fault")]
              for i in range(0, len(off), 4)]
    draw_rows(spot, cautions, faults, fuel + doors + status + assists)


def draw_rows(spot, cautions, faults, others, keep=0):
    """Stack the warnings, using the first layout that fits. Returns the y just below them. If not even the tightest
    one fits, it shows as many rows as it can, the most important first, and how many more warnings there are.
    keep = room to leave below them."""
    page, s, p = spot.page, spot.s, spot.p
    top, end = spot.top, spot.bottom - keep
    few = len(cautions) == 1 and len(cautions[0]) <= 3
    for big, small, gap in ((page.FEW_CAUTIONS,) if few else ()) + page.ROW_LAYOUTS:
        rows = [(r, big) for r in cautions]
        rows += [(r, small) for r in faults + fit_rows(page, others, small, spot.S * 0.68)]
        heights = [row_height(page, r, size) for r, size in rows]
        if top + sum(heights) + p.px(gap) * (len(rows) - 1) <= end:
            break
    else:
        more_h, hidden = p.measure("H", 20)[1], 0
        while rows and top + sum(heights) + p.px(gap) * (len(rows) - 1) + (p.px(gap) + more_h if hidden else 0) > end:
            row, _ = rows.pop()
            heights.pop()
            # a row of systems that are off is one word each, plus OFF at the end
            hidden += sum(len(t.split()) - t.endswith(" OFF") if style == "fault" else 1 for t, style in row)
        if hidden:
            rows.append(([(f"+{hidden} MORE", "alert")], 20))
            heights.append(more_h)
    y = top
    for (row, size), h in zip(rows, heights):
        word_row(page, s, row, y + h / 2, size=size)
        y += h + p.px(gap)
    return y


def door_warnings(spot):
    """A door that's open (a caution), or doors that are unlocked (softer): one line, and only what the game says.
    Not in a gunner's seat, where they're the pilot's job, and not if this widget has them switched off."""
    tel = spot.tel
    if spot.item.get("doors") is False or tel.gunner:
        return []
    if getattr(tel, "doors_open", None) is True:
        return [("DOORS OPEN", "minor")]
    if getattr(tel, "doors_locked", None) is False:
        return [("DOORS UNLOCKED", "soft_warn")]
    return []


def assist_warnings(spot):
    """Flight assists that differ from your usual settings (amber). Only once the thrusters are on, not while
    the game is flying the ship itself (a quantum jump, or docking), when it changes them, and not in a gunner's
    seat, where they're the pilot's."""
    tel = spot.tel
    if not tel.power.get("THR") or not tel.ifcs or tel.quantum or tel.taken_over or tel.gunner:
        return []
    out = []
    usual = spot.item.get("assists") or spot.page.app.cfg.get("ship_page", {}).get("assist_defaults", {})
    for name, want in usual.items():
        cur = tel.ifcs.get(name)
        if cur is not None and bool(cur) != bool(want):
            out.append((f"{name} {'ON' if cur else 'OFF'}", "minor"))
    return out


def draw_cautions(spot):
    if spot.in_ship:
        for r, row in enumerate(SysPage.ANNUN_ROWS):
            word_row(spot.page, spot.s, [(n, caution_style(spot.tel.annun.get(n), n)) for n in row],
                     spot.top + spot.u * (0.0265 + 0.057 * r), size=22, width=0.62 * spot.k)


def draw_power(spot):
    if spot.in_ship:
        power = spot.tel.power
        for r, row in enumerate(SysPage.POWER_ROWS):
            items = [(n, "on" if power.get(n) else "alert" if power.get(n) is False else "off") for n in row]
            word_row(spot.page, spot.s, items, spot.top + spot.u * (0.024 + 0.052 * r), size=20, width=0.62 * spot.k)


def draw_modes(spot):
    if spot.in_ship:
        word_row(spot.page, spot.s, [(n, "on" if spot.tel.ifcs.get(n) else "off") for n in SysPage.IFCS_ROW],
                 spot.y, size=20, width=0.62 * spot.k)


def number(v, most=1e6):
    """None for anything that can't be shown. The game can send impossible numbers when it has no reading."""
    return v if isinstance(v, (int, float)) and math.isfinite(v) and abs(v) < most else None


def draw_flight(spot):
    if not spot.in_ship:
        return
    tel, words = spot.tel, []
    for part in layout.parts_of(spot.item):
        v = tel.speed if part == "speed" else tel.vsi if part == "vsi" else tel.g[0] if tel.g else None
        v = number(v, 99.9 if part == "g" else 99999)       # (anything longer wouldn't fit)
        if part == "speed":
            words.append("SPD " + ("--" if v is None else f"{v:.0f}"))
        elif part == "vsi":
            words.append("V/S " + ("--" if v is None else f"{round(v):+d}" if round(v) else "0"))
        else:
            words.append("--" if v is None else f"{v:.1f}")
            words[-1] += " G"
    word_row(spot.page, spot.s, [(w, "plain") for w in words], spot.y, size=22, width=0.56 * spot.k)


def draw_heading(spot):
    """Your heading in a box, over a scale that moves as you turn."""
    heading = number(spot.tel.heading)
    if not spot.in_ship or heading is None:
        return
    p, s, u, x = spot.p, spot.s, spot.u, spot.x
    half, each = u * 0.26, u * 0.26 / 45         # 45 degrees each way
    line = round(spot.top + u * 0.050)
    clip = s.get_clip()
    s.set_clip(pygame.Rect(round(x - u * 0.28), round(spot.top), round(u * 0.56), math.ceil(spot.bottom - spot.top)).clip(clip))
    for d in range(math.ceil((heading - 45) / 5) * 5, math.floor((heading + 45) / 5) * 5 + 1, 5):
        tx = x + (d - heading) * each
        p.line(s, (tx, line), (tx, line + u * (0.016 if d % 10 == 0 else 0.009)), color="info" if d % 10 == 0 else "dim")
        if d % 30 == 0:
            text = {0: "N", 90: "E", 180: "S", 270: "W"}.get(d % 360, f"{d % 360 // 10:02d}")
            p.text(s, text, (tx, line + u * 0.032), size=18, color="info")
    s.set_clip(clip)
    p.line(s, (x - half, line), (x + half, line), color="dim", w=1)
    p.lines(s, [(x - u * 0.009, line - u * 0.008), (x, line), (x + u * 0.009, line - u * 0.008)], w=3)
    p.text(s, f"{round(heading) % 360:03d}", (x, spot.top + u * 0.0185 - p.cap_shift(p.px(24))), size=24, box=True)


def draw_bar(spot, y, name, value):
    """A name, a bar and a percentage. It turns amber when low, and red when very low."""
    p, s, u, x = spot.p, spot.s, spot.u, spot.x
    shift = p.cap_shift(p.px(20))
    p.text(s, name, (x - u * 0.29, y - shift), size=20, anchor="midleft", color="info")
    bar = pygame.Rect(0, 0, round(u * 0.28), round(u * 0.026))
    bar.midleft = (round(x - u * 0.14), round(y))
    p.rect(s, bar, color="dim", w=2)
    value = number(value)
    if value is None:
        p.text(s, "--", (x + u * 0.29, y - shift), size=20, anchor="midright", color="dim")
        return
    value = max(0.0, min(1.0, value))
    color = "fg" if value > 0.3 else "warn" if value > 0.15 else "alert"
    fill = bar.inflate(-2 * p.px(4), -2 * p.px(4))
    fill.w = round(fill.w * value)
    if fill.w > 0:
        p.rect(s, fill, color=color, w=0)
    p.text(s, f"{round(value * 100)}%", (x + u * 0.29, y - shift), size=20, anchor="midright", color=color)


def draw_fuel(spot):
    if spot.in_ship:
        draw_bar(spot, spot.y, "HYDROGEN", spot.tel.h2)


def draw_boost(spot):
    if spot.in_ship:
        draw_bar(spot, spot.y, "BOOST", spot.tel.boost[1] if spot.tel.boost else None)


# ---- you ------------------------------------------------------------------------
def draw_vitals(spot):
    if spot.tel.live:
        for r, part in enumerate(layout.parts_of(spot.item)):
            draw_bar(spot, spot.top + spot.u * 0.046 * (r + 0.5), part.upper(),
                     spot.tel.health if part == "health" else spot.tel.oxygen)


# ---- place ------------------------------------------------------------------------
def log_ok(spot):
    return spot.gl is not None and spot.page.app.gamelog.path is not None


def game_on(spot):
    """Star Citizen is running and hasn't closed. Otherwise Game.log is the last session's, and where you were then
    isn't shown: it would look like where you are now."""
    return log_ok(spot) and bool(spot.page.app.gamelog.running) and not spot.gl.quit


def draw_place(spot):
    """Who's in charge here (from Game.log), and the LANDED tile (from telemetry)."""
    page, s, p, tel, gl, S = spot.page, spot.s, spot.p, spot.tel, spot.gl, spot.S
    size, pad = 22, p.px(14)       # status tiles: text size, and how much wider than the text
    if not log_ok(spot):
        place, color = "GAME.LOG NOT FOUND", "dim"
    elif game_on(spot) and gl.jurisdiction:
        lawless = any(word in gl.jurisdiction for word in ("UNGOVERNED", "LAWLESS"))
        place, color = gl.jurisdiction[:26], "warn" if lawless else "info"
    else:
        place, color = "", "info"      # unknown, or the game isn't running: leave it empty
    landed = tel.live and tel.landed
    landed_w = p.measure("LANDED", size)[0] + pad
    extra = landed_w + (p.px(16) if place else 0) if landed else 0
    place_size = 26
    while place_size > 16 and p.measure(place, place_size)[0] + extra > spot.widest:
        place_size -= 1            # a very long name gets smaller instead of being cut off
    place_w = p.measure(place, place_size)[0]
    x, y = (S - place_w - extra) / 2, spot.y
    if place:
        caps_text(page, s, place, (x, y), place_size, color, "midleft")
    if landed:
        status_tile(page, s, "LANDED", "info", x + place_w + extra - landed_w / 2, y, landed_w, p.px(34), size)


def draw_status(spot):
    """What applies here: zones (from Game.log), and air and temperature (from telemetry). Everything has a fixed
    spot. Only what's on gets a tile: dim means "off", and a spot is left empty when the app can't tell."""
    page, s, p, tel, gl, S = spot.page, spot.s, spot.p, spot.tel, spot.gl, spot.S
    size, pad, gap = 22, p.px(14), p.px(8)
    show = layout.parts_of(spot.item)
    spots = {}                     # part -> (text, color, on)
    if game_on(spot):              # (not the last session's)
        spots["armistice"] = ("ARMISTICE", "info", gl.armistice)
        spots["monitored"] = ("MONITORED", "info", gl.monitored)
    if tel.live and tel.breathable is not None:
        spots["air"] = ("BREATHABLE", "info", True) if tel.breathable else ("NO AIR", "alert", True)
    w = p.measure("BREATHABLE", size)[0] + pad
    temp_w = p.measure("-100°C", size)[0] + p.px(4)
    tiles = [part for part in show if part != "temperature"]
    total = len(tiles) * w + (temp_w if "temperature" in show else 0) + (len(show) - 1) * gap
    x, y = (S - total) / 2, spot.y
    for part in tiles:
        if part in spots:
            text, color, on = spots[part]
            if on:
                status_tile(page, s, text, color, x + w / 2, y, w, p.px(34), size)
            else:
                caps_text(page, s, text, (x + w / 2, y), size, "dim")
        x += w + gap
    # the game can send impossible numbers when it has no reading (it does for altitude): leave those out
    if "temperature" in show and tel.live and tel.ext_temp is not None and abs(tel.ext_temp) < 1000:
        temp = round(tel.ext_temp)
        caps_text(page, s, f"{temp}°C", (x + temp_w / 2, y), size, temp_color(p, temp))


# ---- timers and notes ----------------------------------------------------------------
def draw_exec_hangar(spot):
    hg = spot.page.app.hangar
    if hg is None:
        return
    st = hg.state()
    minutes = spot.item.get("minutes")
    closing = hangar_closing(spot.page, st) if minutes is None else hangar.closing_soon(st, minutes)
    lights = spot.item.get("lights", True)
    times = hangar_times(spot, hg, st, closing)
    word_row(spot.page, spot.s, [("EXEC HANGAR", "off"),
                                 ("ONLINE", "plain") if st["online"] else ("OFFLINE", "soft_alert"),
                                 (hangar.format_countdown(st["remaining_s"]), "soft_warn" if closing else "off")],
             spot.top + spot.u * 0.022 if lights or times else spot.y, size=24, width=0.62 * spot.k)
    if times:
        hangar_line(spot, st["lights"] if lights else None, times)
    elif lights:
        draw_hangar_lights(spot.page, spot.s, st["lights"], spot.top + spot.u * 0.055, spot.u * 0.05, spot.u * 0.02,
                           spot.u * 0.014)


def hangar_times(spot, hg, st, closing):
    """The words for the hangar's second line: [(text, how it's drawn), ...], or [] for none. The times are this PC's
    clock, 12 or 24 hours as the corner clock is. They're as quiet as the rest of the widget: dim words, and times no
    brighter than the countdown, amber only when the countdown is."""
    choice = spot.item.get("times", "window")
    if choice == "none" or st.get("next_change") is None:
        return []
    style = spot.page.app.clock_style
    open_s, shut_s = hg.lengths()
    change = st["next_change"]
    if st["online"]:
        parts = [("CLOSES", "label"), (hangar.clock(change, style), "amber" if closing else "time")]
        if choice == "window":
            parts += [("NEXT", "label"), (hangar.clock(change + shut_s, style), "time")]
        return parts
    if choice == "window":
        return [("OPEN", "label"), (hangar.window(change, change + open_s, style), "time")]
    return [("OPENS", "label"), (hangar.clock(change, style), "time")]


HANGAR_LOOKS = {"label": ("dim", 1.0), "time": ("info", 0.72), "amber": ("warn", 0.85)}      # color, and how much of its brightness


def hangar_line(spot, lights, parts):
    """The hangar's second line: its five lights (if they're on), then the clock times, centred together. The lights
    are a little narrower than when they have the line to themselves, and the words shrink if they have to."""
    page, s, p, u = spot.page, spot.s, spot.p, spot.u
    h, space, room = u * 0.02, p.px(10), spot.S * layout.KINDS["hangar"].width * spot.k

    def fit(w, gap, after, smallest):
        lights_w = (5 * w + 4 * gap + after) if lights else 0
        for size in range(20, smallest - 1, -1):
            text_w = sum(p.measure(text, size)[0] for text, _ in parts) + space * (len(parts) - 1)
            if lights_w + text_w <= room or size == smallest:
                return lights_w + text_w <= room, (w, gap, lights_w, size, text_w)

    # the lights give up some width before the words get small
    fits, best = fit(u * 0.038, u * 0.012, u * 0.03, 18)
    if not fits:
        fits, best = fit(u * 0.029, u * 0.009, u * 0.022, 14)
    w, gap, lights_w, size, text_w = best
    x = spot.x - (lights_w + text_w) / 2
    top = spot.top + u * 0.055
    if lights:
        for i, light in enumerate(lights):
            r = pygame.Rect(round(x + i * (w + gap)), round(top), round(w), round(h))
            if light == "green":
                p.tile(s, r, color="fg", cut=4)
            else:
                p.tile(s, r, color="alert" if light == "red" else "dim", w=2, cut=4)
            if light in ("green", "red"):
                page.app.soften(r.inflate(p.px(8), p.px(8)), pages.SOFT_LIGHT)
        x += lights_w
    y = top + h / 2 - p.cap_shift(p.px(size))
    for text, look in parts:
        color, level = HANGAR_LOOKS[look]
        r = p.text(s, text, (x, y), size=size, color=color, anchor="midleft")
        if level < 1:
            page.app.soften(r, level)
        x += p.measure(text, size)[0] + space


def draw_server(spot):
    gl, log = spot.gl, spot.page.app.gamelog
    if not log_ok(spot):
        return
    show = spot.item.get("show", "both")
    if not game_on(spot):
        server = "GAME NOT RUNNING"      # not the last session's server
    elif gl.joined_at:
        # (pages' clock, so tests can stop every clock on the page)
        parts = [gl.region, hangar.format_countdown(pages.time.time() - gl.joined_at)]
        server = " · ".join(parts if show == "both" else parts[:1] if show == "region" else parts[1:])
    else:
        server = "NOT ON A SERVER"
    server, size = fitting(spot, server, 20)
    spot.p.text(spot.s, server, (spot.x, spot.y), size=size, color="dim")


def draw_stopwatch(spot):
    watch, p = spot.page.app.stopwatch, spot.p
    p.text(spot.s, hangar.format_countdown(watch.seconds), (spot.x, spot.y - p.cap_shift(p.px(34))), size=34,
           color="fg" if watch.running else "info" if watch.seconds >= 1 else "dim")


def draw_note(spot):
    text = spot.item.get("text", "")
    if text:
        lines = text.count("\n")
        shift = spot.p.cap_shift(spot.p.px(24)) if not lines else 0
        spot.p.text(spot.s, text, (spot.x, spot.y - shift), size=24, color=spot.item.get("color", "info"))


DRAW = {"ship": draw_ship, "warnings": draw_warnings, "cautions": draw_cautions, "power": draw_power, "modes": draw_modes,
        "flight": draw_flight, "heading": draw_heading, "fuel": draw_fuel, "boost": draw_boost, "place": draw_place,
        "status": draw_status, "vitals": draw_vitals, "hangar": draw_exec_hangar, "server": draw_server,
        "stopwatch": draw_stopwatch, "note": draw_note}
assert DRAW.keys() == layout.KINDS.keys()
assert soft_text        # (word_row uses it for the hangar's softer colors)
