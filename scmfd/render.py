"""Drawing helpers: text, shapes, OSB geometry and the phosphor glow."""
import math

import pygame

BASE = 768  # layout reference size; everything scales from a 768 px square


SYMBOL_PX = 24       # width of the arrows drawn for + and - button labels
EDGE_LINE_PX = 12    # from the screen edge to the group lines, with the side buttons' marks on them
MARK_PX, BLACK_MARK_PX = 18, 12   # height of the upright mark beside each green / black button


class Painter:
    def __init__(self, fonts, colors, scale=1.0):
        self.fonts = fonts
        self.colors = {k: tuple(v) for k, v in colors.items()}
        self.scale = scale
        self._fonts = {}
        self._texts = {}
        self._cap_shifts = {}

    def color(self, c):
        if isinstance(c, str):
            return self.colors.get(c, self.colors["fg"])
        return tuple(c)

    def dim_of(self, c):
        """The dimmer version of a color. Buttons with their own color have their own."""
        if c == "fg":
            return self.colors["dim"]
        own = self.colors.get(f"{c}:dim") if isinstance(c, str) else None
        return own or tuple(int(v * 0.55) for v in self.color(c))

    def is_normal(self, c):
        """True for a button's usual color: green, or its own color."""
        return c == "fg" or (isinstance(c, str) and f"{c}:dim" in self.colors)

    def px(self, v):
        return max(1, round(v * self.scale))

    def font(self, size_px):
        f = self._fonts.get(size_px)
        if f is None:
            f = pygame.font.SysFont(self.fonts, size_px, bold=True)
            self._fonts[size_px] = f
        return f

    def _img(self, line, size_px, col):
        key = (line, size_px, col)
        img = self._texts.get(key)
        if img is None:
            if len(self._texts) > 800:
                self._texts.clear()
            img = self.font(size_px).render(line, True, col)
            self._texts[key] = img
        return img

    def text(self, surf, s, pos, size=24, color="fg", anchor="center",
             box=False, inverse=False, fill=False, double=False):
        """Draw (multi-line) text. anchor is a pygame.Rect attribute name.
        box = outline it (Hornet "selected"), inverse = filled block, fill = black
        background behind it, double = the game's double border (with box or inverse;
        for cautions only, so they never look like a lit button). Boxes have cut
        corners. Returns the outer rect."""
        col = self.color(color)
        size_px = self.px(size)
        ink = (0, 0, 0) if inverse else col
        imgs = [self._img(line, size_px, ink) for line in str(s).split("\n")]
        lh = round(self.font(size_px).get_linesize() * 0.92)
        rect = pygame.Rect(0, 0, max(i.get_width() for i in imgs), lh * (len(imgs) - 1) + imgs[-1].get_height())
        setattr(rect, anchor, (round(pos[0]), round(pos[1])))
        pad = self.px(4)
        if double:
            outer = rect.inflate(pad * 6, pad * 3)
        elif box or inverse:
            outer = rect.inflate(pad * 3, pad)   # keeps the cut corners off the letters
        else:
            outer = rect.inflate(pad * 2, pad)
        if box or inverse:
            outer.move_ip(0, self.cap_shift(size_px))
        if inverse:
            self.tile(surf, outer, col)
        elif fill:
            pygame.draw.rect(surf, (0, 0, 0), outer.inflate(pad * 2, pad * 2))
        for k, img in enumerate(imgs):
            r = img.get_rect(top=rect.top + k * lh)
            if "left" in anchor:
                r.left = rect.left
            elif "right" in anchor:
                r.right = rect.right
            else:
                r.centerx = rect.centerx
            surf.blit(img, r)
        if box:
            self.tile(surf, outer, col, w=2)
        if double:
            self.tile(surf, outer.inflate(-pad * 2, -pad * 2), ink, w=2, cut=3)
        return outer

    def symbol(self, surf, ch, pos, color="fg", anchor="center", inverse=False, style="hollow_arrows"):
        """Button label "+" or "-". By default, a hollow arrow: up for more, down for less. styles.py has the others."""
        r = pygame.Rect(0, 0, self.px(SYMBOL_PX), self.px(20))
        setattr(r, anchor, (round(pos[0]), round(pos[1])))
        if style != "hollow_arrows":
            from . import styles
            extra = self.px(styles.SYMBOL_HEIGHT.get(style, 20)) - self.px(20)
            r.move_ip(0, extra // 2 if "top" in anchor else -(extra // 2) if "bottom" in anchor else 0)
            styles.draw_symbol(self, surf, ch, r, color, inverse, style)
            return r.inflate(self.px(14), extra + self.px(8))
        outer = r.inflate(self.px(12), self.px(8))
        if inverse:
            self.tile(surf, outer, color)
        ink = (0, 0, 0) if inverse else self.color(color)
        d, half, cx, cy = (-1 if ch == "+" else 1), self.px(SYMBOL_PX) // 2, r.centerx, r.centery
        pygame.draw.polygon(surf, ink, [(cx, cy + d * self.px(9)), (cx - half, cy - d * self.px(9)),
                                        (cx + half, cy - d * self.px(9))], self.px(3))
        return outer

    def cap_shift(self, size_px):
        """Pixels from the middle of a line to the middle of its capitals (negative = up). The text is
        all capitals and digits, so boxes centre on those, not on the room left for letter tails."""
        if size_px not in self._cap_shifts:
            img = self.font(size_px).render("H", True, (255, 255, 255))
            self._cap_shifts[size_px] = img.get_bounding_rect().centery - img.get_height() // 2
        return self._cap_shifts[size_px]

    def tile(self, surf, r, color="fg", w=0, cut=5):
        """Rectangle with its corners cut off, like the game's MFD tiles. w=0 fills it."""
        c = self.px(cut)
        x0, y0, x1, y1 = r.left, r.top, r.right - 1, r.bottom - 1
        pygame.draw.polygon(surf, self.color(color), [
            (x0 + c, y0), (x1 - c, y0), (x1, y0 + c), (x1, y1 - c),
            (x1 - c, y1), (x0 + c, y1), (x0, y1 - c), (x0, y0 + c)], self.px(w) if w else 0)

    def dotted(self, surf, a, b, color="dim"):
        """Horizontal dotted divider."""
        dot = self.px(3)
        for x in range(round(a[0]), round(b[0]) - dot + 1, self.px(9)):
            pygame.draw.rect(surf, self.color(color), (x, round(a[1]) - dot // 2, dot, dot))

    def measure(self, s, size=24):
        """(width, height) in pixels that text() would use for s, without padding."""
        f = self.font(self.px(size))
        lines = str(s).split("\n")
        lh = round(f.get_linesize() * 0.92)
        # the drawn height: the font's own get_height() and size() come out 4-7 px too small
        drawn = self._img("H", self.px(size), (255, 255, 255)).get_height()
        return max(f.size(line)[0] for line in lines), lh * (len(lines) - 1) + drawn

    def line(self, surf, a, b, color="fg", w=2):
        pygame.draw.line(surf, self.color(color), a, b, self.px(w))

    def lines(self, surf, pts, color="fg", w=2, closed=False):
        pygame.draw.lines(surf, self.color(color), closed, pts, self.px(w))

    def circle(self, surf, c, r, color="fg", w=2):
        pygame.draw.circle(surf, self.color(color), c, r, self.px(w) if w else 0)

    def rect(self, surf, r, color="fg", w=2):
        pygame.draw.rect(surf, self.color(color), r, self.px(w) if w else 0)

    def arrow(self, surf, tail, tip, head, color="fg", w=3):
        self.line(surf, tail, tip, color, w)
        ang = math.atan2(tip[1] - tail[1], tip[0] - tail[0])
        for da in (2.6, -2.6):
            self.line(surf, tip, (tip[0] + head * math.cos(ang + da), tip[1] + head * math.sin(ang + da)), color, w)

    def arc_band(self, surf, center, r_in, r_out, a0, a1, color="fg"):
        """Filled ring segment. Degrees, 0 = right, counter-clockwise on screen."""
        if a1 <= a0:
            return
        cx, cy = center
        n = max(2, int((a1 - a0) / 3) + 1)
        outer, inner = [], []
        for i in range(n + 1):
            a = math.radians(a0 + (a1 - a0) * i / n)
            ca, sa = math.cos(a), math.sin(a)
            outer.append((cx + r_out * ca, cy - r_out * sa))
            inner.append((cx + r_in * ca, cy - r_in * sa))
        pygame.draw.polygon(surf, self.color(color), outer + inner[::-1])


# ---- OSB geometry ------------------------------------------------------------
# Hornet DDI numbering: 1-5 left (top->bottom), 6-10 top (left->right),
# 11-15 right (top->bottom), 16-20 bottom (right->left). MENU is 18.
#
# lay = (row, col): row = [x of the leftmost, x of the rightmost] button of the top
# and bottom rows; col = [y of the top, y of the bottom] button of the side columns.
# Both are fractions of the square; the buttons in between are evenly spaced.

def _pos(k, ends, S):
    a, b = ends
    return S * (a + (b - a) * k / 4)


def osb_side(n):
    return "LTRB"[(n - 1) // 5]


def _edge_point(side, k, S, lay):
    """k = position along the side in button pitches (0-4), in numbering order."""
    row, col = lay
    if side == "L":
        return 0, _pos(k, col, S), side
    if side == "T":
        return _pos(k, row, S), 0, side
    if side == "R":
        return S, _pos(k, col, S), side
    return _pos(4 - k, row, S), S, side


def osb_edge_point(n, S, lay):
    """Point on the screen edge level with OSB n's centre, plus its side."""
    return _edge_point(osb_side(n), (n - 1) % 5, S, lay)


# Inner buttons sit in the gaps between green buttons, 4 per side, numbered like the
# OSBs: 1-4 left (top->bottom), 5-8 top (left->right), 9-12 right (top->bottom),
# 13-16 bottom (right->left). Inner 5 is between OSB 6 and 7, and so on.

def inner_edge_point(i, S, lay):
    return _edge_point("LTRB"[(i - 1) // 4], (i - 1) % 4 + 0.5, S, lay)


def inner_anchor(i, S, lay, inset):
    return _anchor(inner_edge_point(i, S, lay), inset)


def osb_anchor(n, S, lay, inset):
    """(x, y, rect-anchor) where OSB n's label goes."""
    return _anchor(osb_edge_point(n, S, lay), inset)


def _anchor(edge_point, inset):
    x, y, side = edge_point
    if side == "L":
        return x + inset, y, "midleft"
    if side == "T":
        return x, y + inset, "midtop"
    if side == "R":
        return x - inset, y, "midright"
    return x, y - inset, "midbottom"


def osb_hit(n, S, lay):
    """Clickable zone for OSB n (window preview mouse clicks)."""
    x, y, side = osb_edge_point(n, S, lay)
    ends = lay[0] if side in "TB" else lay[1]
    depth, half = S * 0.17, S * (ends[1] - ends[0]) / 8
    if side == "L":
        return pygame.Rect(0, y - half, depth, 2 * half)
    if side == "T":
        return pygame.Rect(x - half, 0, 2 * half, depth)
    if side == "R":
        return pygame.Rect(S - depth, y - half, depth, 2 * half)
    return pygame.Rect(x - half, S - depth, 2 * half, depth)


def apply_glow(surf, strength):
    """Cheap phosphor bloom: blurred copies added back on top."""
    if strength <= 0:
        return
    w, h = surf.get_size()
    # tight halo at 1/3 size plus a wide one at 1/10, combined at low resolution so
    # only one full-size downscale/upscale is needed per frame
    tight = pygame.transform.smoothscale(surf, (max(1, w // 3), max(1, h // 3)))
    wide = pygame.transform.smoothscale(tight, (max(1, w // 10), max(1, h // 10)))
    wide = pygame.transform.smoothscale(wide, tight.get_size())
    for layer, k in ((tight, 0.35), (wide, 0.30)):
        m = int(255 * min(1.0, k * strength))
        layer.fill((m, m, m), special_flags=pygame.BLEND_MULT)
    tight.blit(wide, (0, 0), special_flags=pygame.BLEND_ADD)
    surf.blit(pygame.transform.smoothscale(tight, (w, h)), (0, 0), special_flags=pygame.BLEND_ADD)
