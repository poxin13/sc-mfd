"""A panel's style: how + and - buttons, the marks beside buttons, and the groups are drawn.

The first choice in each list is the default. Sizes are for a 768 px square, and scale with the screen."""
import pygame

from .render import EDGE_LINE_PX, inner_edge_point, osb_edge_point

CHOICES = {
    "plus_minus": {
        "hollow_arrows": "Hollow arrows",
        "arrows": "Solid arrows",
        "chevrons": "Chevrons",
        "plain": "+ and -",
        "boxed": "Boxed",
        "circled": "Circled",
        "soft_keys": "Soft keys",
        "bent_arrows": "Bent arrows",
        "words": "INC / DEC",
    },
    "marks": {
        "upright": "Upright",
        "lines": "Lines",
        "short_lines": "Short lines",
        "angled": "Angled lines",
        "dots": "Dots",
        "none": "None",
    },
    "black_marks": {       # upright marks only
        "12": "Shorter",
        "14": "A bit shorter",
        "10": "Much shorter",
        "18": "Same height",
        "short": "Small",
        "thin": "Thin",
        "hollow": "Hollow",
        "split": "Split",
        "big_small": "Big and small",
    },
    "groups": {
        "edge_line": "Line at the edge",
        "brackets": "Brackets",
        "dividers": "Dividers",
        "panels": "Faint panels",
        "links": "Links",
        "rocker": "Rocker outline",
        "slider": "Slider",
        "none": "None",
    },
}
# (width, height) of the green and black buttons' upright marks
MARK_SIZES = {"12": ((5, 18), (4, 12)), "14": ((5, 18), (4, 14)), "10": ((5, 18), (4, 10)), "18": ((5, 18), (4, 18)),
              "short": ((5, 18), (3, 8)), "thin": ((6, 18), (2, 18)), "hollow": ((5, 18), (7, 18)),
              "split": ((5, 18), (4, 18)), "big_small": ((6, 22), (3, 8))}
INWARD = {"L": (1, 0), "R": (-1, 0), "T": (0, 1), "B": (0, -1)}
SLIDER_SHIFT = 28      # how far the slider moves the labels between + and -


def clean(style):
    """Every style setting, using the default for anything missing or unknown."""
    style = style if isinstance(style, dict) else {}
    return {k: style[k] if isinstance(style.get(k), str) and style[k] in options else next(iter(options))
            for k, options in CHOICES.items()}


# ---- + and - ------------------------------------------------------------------
SYMBOL_HEIGHT = {"boxed": 30, "circled": 34, "soft_keys": 32}      # the others are 20


def _shade(color, k):
    return tuple(int(c * k) for c in color)


def _glyph(p, surf, ch, cx, cy, size, w, ink):
    size, w = p.px(size), p.px(w)
    pygame.draw.rect(surf, ink, (round(cx - size / 2), round(cy - w / 2), size, w))
    if ch == "+":
        pygame.draw.rect(surf, ink, (round(cx - w / 2), round(cy - size / 2), w, size))


def draw_symbol(p, surf, ch, r, color, inverse, style):
    """Draw + or - centred on r, in any style except hollow arrows (Painter.symbol draws those)."""
    cx, cy = r.center
    col = p.color(color)
    ink = (0, 0, 0) if inverse else col
    d = -1 if ch == "+" else 1
    if style in ("boxed", "soft_keys"):
        box = pygame.Rect(0, 0, p.px(38), p.px(SYMBOL_HEIGHT[style]))
        box.center = (cx, cy)
        if inverse:
            p.tile(surf, box, col)
        elif style == "boxed":
            p.tile(surf, box, p.dim_of(color), w=2)
        else:
            p.tile(surf, box, _shade(p.dim_of(color), 0.42))
        _glyph(p, surf, ch, cx, cy, 16 if style == "boxed" else 18, 4, ink)
        return
    if style == "circled":
        pygame.draw.circle(surf, col if inverse else (0, 0, 0), (cx, cy), p.px(17))
        if not inverse:
            pygame.draw.circle(surf, p.dim_of(color), (cx, cy), p.px(17), p.px(2))
        _glyph(p, surf, ch, cx, cy, 16, 4, ink)
        return
    if inverse:
        p.tile(surf, r.inflate(p.px(12), p.px(8)), col)
    if style == "chevrons":
        half, tall = p.px(13), p.px(6)
        for k in (0, 1):       # two strokes, so it's bold enough to see from a distance
            pygame.draw.lines(surf, ink, False, [(cx - half, cy - d * tall + k), (cx, cy + d * tall + k),
                                                 (cx + half, cy - d * tall + k)], p.px(4))
    elif style == "plain":
        _glyph(p, surf, ch, cx, cy, 22, 5, ink)
    else:                      # solid arrows, and bent arrows on the top and bottom rows
        half, tall = p.px(12), p.px(9)
        pygame.draw.polygon(surf, ink, [(cx, cy + d * tall), (cx - half, cy - d * tall), (cx + half, cy - d * tall)])


def draw_bent_arrow(p, surf, ch, ex, ey, side, inset, color, mark, inverse):
    """A line from the edge of the screen that turns the corner and becomes the arrow (side buttons only)."""
    d, inward = (-1 if ch == "+" else 1), INWARD[side][0]
    cx, y, w = round(ex + inward * (inset + p.px(10))), round(ey), p.px(3)
    ink = p.color(color)
    if inverse:
        box = pygame.Rect(0, 0, p.px(30), p.px(24))
        box.center = (cx, y + d * p.px(14))
        p.tile(surf, box, ink)
        ink = (0, 0, 0)
    else:
        left = min(round(ex), cx - 1)
        pygame.draw.rect(surf, mark, (left, y - w // 2, abs(round(ex) - cx) + 2, w))
        tip = y + d * p.px(11)
        pygame.draw.rect(surf, mark, (cx - w // 2, min(y, tip), w, abs(tip - y) + 1))
    pygame.draw.polygon(surf, ink, [(cx, y + d * p.px(21)), (cx - p.px(9), y + d * p.px(9)), (cx + p.px(9), y + d * p.px(9))])


# ---- marks --------------------------------------------------------------------
def _mark_rect(p, ex, ey, side, w, h):
    """Where an upright mark goes, the same as App._draw_mark."""
    if side == "L":
        left = round(ex) + p.px(EDGE_LINE_PX) - 1 - w // 2
    elif side == "R":
        left = round(ex) - p.px(EDGE_LINE_PX) - (w - 1 - w // 2)
    else:
        left = round(ex) - w // 2
    top = round(ey) + p.px(2) if side == "T" else round(ey) - p.px(2) - h if side == "B" else round(ey) - h // 2
    return pygame.Rect(left, top, w, h)


def draw_mark(p, surf, ex, ey, side, black, color, inset, text, style):
    """The mark beside a button, in any style except the default one (App._draw_mark draws that)."""
    kind, shape = style["marks"], style["black_marks"]
    dx, dy = INWARD[side]
    ex, ey = round(ex), round(ey)
    if kind == "none":
        return
    if kind == "dots":
        at = p.px(EDGE_LINE_PX)
        pygame.draw.circle(surf, color, (ex + dx * at, ey + dy * at), p.px(4 if black else 5))
        return
    if kind in ("lines", "short_lines", "angled"):
        length = p.px(EDGE_LINE_PX) if kind == "short_lines" else max(p.px(6), round(inset) - p.px(8))
        end = (ex + dx * length, ey + dy * length)
        if kind == "angled":
            length = p.px(14 if black else 24)
            slope = {"+": -1, "-": 1}.get(text, 0) * p.px(5 if black else 9) if dx else 0
            end = (ex + dx * length, ey + dy * length + slope)
        pygame.draw.line(surf, color, (ex, ey), end, p.px(3))
        return
    w, h = MARK_SIZES[shape][1 if black else 0]
    r = _mark_rect(p, ex, ey, side, p.px(w), p.px(h))
    if black and shape == "hollow":
        pygame.draw.rect(surf, (0, 0, 0), r)
        pygame.draw.rect(surf, color, r, p.px(1))
    elif black and shape == "split":
        part = p.px(6)
        pygame.draw.rect(surf, (0, 0, 0), r)
        pygame.draw.rect(surf, color, (r.left, r.top, r.w, part))
        pygame.draw.rect(surf, color, (r.left, r.bottom - part, r.w, part))
    else:
        pygame.draw.rect(surf, color, r)


# ---- groups -------------------------------------------------------------------
def edge_point(bid, S, lay):
    """(x, y, side) at the edge of the screen for a button such as 4 or "i4"."""
    return inner_edge_point(int(bid[1:]), S, lay) if isinstance(bid, str) else osb_edge_point(bid, S, lay)


def _along(point):
    """(where along its side, where across it) for an edge point: y and x on the left and right, x and y on the top and
    bottom rows."""
    x, y, side = point
    return (y, x) if side in "LR" else (x, y)


def members(page, S, lay):
    """Each group: (side, where its edge is, [(where along the side, button), ...] in order). Where along the side is
    y for the left and right sides, and x for the top and bottom rows."""
    for first, last in page.groups:
        a, b = edge_point(first, S, lay), edge_point(last, S, lay)
        if a[2] != b[2]:
            continue
        side = a[2]
        (a0, c), (a1, _) = _along(a), _along(b)
        low, high = min(a0, a1) - 1, max(a0, a1) + 1
        rows = sorted((_along(edge_point(n, S, lay))[0], str(n), n) for n in page.binds
                      if edge_point(n, S, lay)[2] == side and low <= _along(edge_point(n, S, lay))[0] <= high)
        rows = [(at, n) for at, _, n in rows]
        if rows:
            yield side, c, rows


def is_slider(page, rows):
    """A slider needs + or - at both ends."""
    return len(rows) > 1 and all(page.binds[b][0] in ("+", "-") for b in (rows[0][1], rows[-1][1]))


def slider_parts(page, S, lay):
    """Button -> "end" or "middle" for every button in a slider (only on the left and right sides)."""
    out = {}
    if page.app.style["groups"] == "slider":
        for side, _, rows in members(page, S, lay):
            if side in "LR" and is_slider(page, rows):
                out.update({b: "middle" for _, b in rows[1:-1]})
                out.update({rows[0][1]: "end", rows[-1][1]: "end"})
    return out


def draw_groups(page, surf, style):
    """Draw the groups in any style except a line at the edge (ShipPage draws that)."""
    if style == "none":
        return
    p, S, lay = page.p, surf.get_width(), page.app.osb_layout()
    osb = page.app.cfg["osb"]
    inset, size, dim = osb["inset"] * S / 768, osb["font_size"], p.color("dim")
    groups = list(members(page, S, lay))
    widest = {}        # side -> how far its labels in a group reach in from the edge, so everything on a side lines up
    for side, _, rows in groups:
        for _, b in rows:
            label = page.binds[b][0]
            if side in "LR":
                w = p.px(24) if label in ("+", "-") else p.measure(label, size)[0]
            else:
                w = p.measure(label, size)[1]
            widest[side] = max(widest.get(side, p.px(24)), w)
    cuts = {}
    half = abs(edge_point("i1", S, lay)[1] - edge_point(1, S, lay)[1]) / 2
    for side, x, rows in groups:
        if side in "TB":
            _draw_row_group(page, surf, style, side, x, rows, inset, size, widest[side], dim, S, lay, cuts)
            continue
        d, top, bottom = INWARD[side][0], rows[0][0], rows[-1][0]
        column = widest[side]
        if style == "brackets":
            bx, cap = x + d * (inset + column + p.px(14)), d * p.px(7)
            a, b = top - p.px(13), bottom + p.px(13)
            pygame.draw.lines(surf, _shade(dim, 0.7), False, [(bx - cap, a), (bx, a), (bx, b), (bx - cap, b)], p.px(1))
        elif style == "panels":
            r = pygame.Rect(0, 0, round(inset + column + p.px(14)) + 8, round(bottom - top + p.px(48)))
            r.centery = round((top + bottom) / 2)
            if d > 0:
                r.left = -8
            else:
                r.right = S + 8
            p.tile(surf, r, _shade(dim, 0.2), cut=8)
        elif style == "links":
            cx = x + d * (inset + p.px(11))
            for (a, _), (b, _) in zip(rows, rows[1:]):
                if b - a > p.px(42):
                    pygame.draw.line(surf, _shade(dim, 0.9), (cx, a + p.px(20)), (cx, b - p.px(20)), p.px(2))
        elif style == "rocker":
            near, far = p.px(19), round(inset + column + p.px(11))
            r = pygame.Rect(0, round(top - p.px(22)), far - near, round(bottom - top + p.px(44)))
            if d > 0:
                r.left = round(x) + near
            else:
                r.right = round(x) - near
            p.tile(surf, r, _shade(dim, 0.85), w=1, cut=8)
        elif style == "dividers":
            ys = [edge_point(b, S, lay)[1] for b in page.binds if edge_point(b, S, lay)[2] == side]
            here = cuts.setdefault((side, x), set())
            if max(ys) > bottom + 1:
                here.add(round(bottom + half))
            if min(ys) < top - 1:
                here.add(round(top - half))
        elif style == "slider":
            if is_slider(page, rows):
                cx, w = round(x + d * (inset + p.px(12))), p.px(2)
                a, b = round(top + p.px(18)), round(bottom - p.px(18))
                pygame.draw.rect(surf, _shade(dim, 0.9), (cx - w // 2, a, w, max(0, b - a)))
            else:
                page.draw_edge_line(surf, rows[0][0], rows[-1][0], x, side)
    for (side, x), ys in cuts.items():
        if side in "TB":
            _row_cuts(page, surf, side, x, ys, inset, widest[side])
            continue
        d = INWARD[side][0]
        last = -99
        for y in sorted(ys):
            if y - last > 4:       # the end of one group is often the start of the next
                a, b = x + d * p.px(6), x + d * (inset + widest[side] + p.px(6))
                p.dotted(surf, (min(a, b), y), (max(a, b), y))
            last = y


def _draw_row_group(page, surf, style, side, y, rows, inset, size, reach, dim, S, lay, cuts):
    """One group on the top or bottom row, where labels sit side by side: y is the edge, and rows are (x, button)."""
    p = page.p
    d = INWARD[side][1]

    def width(b):
        label = page.binds[b][0] if b in page.binds else "MENU"
        return p.px(24) if label in ("+", "-") else p.measure(label, size)[0]

    first, last = rows[0][0], rows[-1][0]
    left, right = first - width(rows[0][1]) / 2, last + width(rows[-1][1]) / 2
    if style == "brackets":
        by, cap = y + d * (inset + reach + p.px(14)), d * p.px(7)
        a, b = left - p.px(6), right + p.px(6)
        pygame.draw.lines(surf, _shade(dim, 0.7), False, [(a, by - cap), (a, by), (b, by), (b, by - cap)], p.px(1))
    elif style == "panels":
        r = pygame.Rect(round(left - p.px(12)), 0, round(right - left + p.px(24)), round(inset + reach + p.px(14)) + 8)
        if d > 0:
            r.top = -8
        else:
            r.bottom = S + 8
        p.tile(surf, r, _shade(dim, 0.2), cut=8)
    elif style == "links":
        cy = y + d * (inset + p.measure("H", size)[1] / 2)
        for (xa, a), (xb, b) in zip(rows, rows[1:]):
            start, stop = xa + width(a) / 2 + p.px(8), xb - width(b) / 2 - p.px(8)
            if stop - start > p.px(10):
                pygame.draw.line(surf, _shade(dim, 0.9), (start, cy), (stop, cy), p.px(2))
    elif style == "rocker":
        near, far = p.px(19), round(inset + reach + p.px(11))
        r = pygame.Rect(round(left - p.px(10)), 0, round(right - left + p.px(20)), far - near)
        if d > 0:
            r.top = round(y) + near
        else:
            r.bottom = round(y) - near
        p.tile(surf, r, _shade(dim, 0.85), w=1, cut=8)
    elif style == "dividers":
        # labels on a row are wide, so a divider goes in the middle of the space between two labels, if there is one
        others = [(edge_point(b, S, lay)[0], str(b), b) for b in page.binds if edge_point(b, S, lay)[2] == side]
        if side == "B":
            others.append((edge_point(18, S, lay)[0], "18", 18))          # MENU is always there
        others.sort()
        here = cuts.setdefault((side, y), set())
        after = [(x, b) for x, _, b in others if x > last + 1][:1]
        before = [(x, b) for x, _, b in others if x < first - 1][-1:]
        gaps = [(right, x - width(b) / 2) for x, b in after] + [(x + width(b) / 2, left) for x, b in before]
        here.update(round((a + b) / 2) for a, b in gaps if b - a > p.px(6))
    else:                  # the slider only fits up and down the sides, so a line at the edge
        page.draw_edge_line(surf, first, last, y, side)


def _row_cuts(page, surf, side, y, xs, inset, reach):
    """Dividers on the top or bottom row: dotted lines in from the edge, between groups and other buttons."""
    p = page.p
    d, dot = INWARD[side][1], p.px(3)
    a, b = y + d * p.px(6), y + d * (inset + reach + p.px(6))
    last = -99
    for x in sorted(xs):
        if x - last > 4:
            for at in range(round(min(a, b)), round(max(a, b)) - dot + 1, p.px(9)):
                pygame.draw.rect(surf, p.color("dim"), (round(x) - dot // 2, at, dot, dot))
        last = x
