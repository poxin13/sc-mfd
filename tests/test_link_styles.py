"""How sitting down looks: the five styles, what each does to the buttons and the picture, that every one ends on your
panel as it always is, and choosing one in the Settings tab. It uses the editor's preview, which is the real app code
with a made-up ship: nothing is sent, saved or shown on a real MFD."""
import copy
import os
import pathlib
import sys

os.environ["SDL_VIDEODRIVER"] = "dummy"
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import pygame  # noqa: E402

import scmfd.app as A  # noqa: E402
from scmfd import config, effects as FX, keys as K, panel as P  # noqa: E402
from scmfd.preview import NORMAL_LIGHTS, Preview  # noqa: E402


def never(*args, **kwargs):
    raise SystemExit("FAILED: tried to send a real key")


K._key_event = K.KeySender.__init__ = never

# ---- the styles
assert list(FX.LINK_STYLES) == ["plate", "scan", "handshake", "tune", "decode"]
assert FX.LINK_DEFAULT == "plate" == config.DEFAULTS["effects"]["link_style"], "what a new setup starts with"
assert set(FX.LINK_UP) == set(FX.LINK_BANNER) == set(FX.LINK_STYLES) and all(FX.LINK_BANNER[s] >= FX.LINK_UP[s] for s in FX.LINK_STYLES)
assert max(FX.LINK_BANNER.values()) <= 3.5, "none of them goes on for long"
words = [text for text, _, _, _ in FX.HANDSHAKE]
assert words == ["CARRIER", "SYNC", "DATA LINK"], "the handshake's lines are about the link, never the ship's systems"
print("styles: name plate (the usual one), scan line, handshake, tune in and decode")

# ---- scrambling a label
assert FX.scramble("GEAR", 1.0, 1, 1) == "GEAR" and FX.scramble("GEAR", 5.0, 1, 1) == "GEAR"
mixed = FX.scramble("PORT\nLOCK", 0.0, 4, 9)
assert mixed != "PORT\nLOCK" and len(mixed) == 9 and mixed[4] == "\n" and all(c in FX.GLYPHS for c in mixed.replace("\n", "")), mixed
assert FX.scramble("TRT 1-3", -1.0, 2, 3)[3] == " ", "spaces and line breaks stay, so it keeps its shape"
assert FX.scramble("EJECT", 0.5, 7, 3)[:2] == "EJ" and FX.scramble("EJECT", 0.5, 7, 3) == FX.scramble("EJECT", 0.5, 7, 3), "it settles from the left"
assert len({FX.scramble("EJECT", 0.0, 7, tick) for tick in range(12)}) > 6, "and keeps changing until then"
print("scrambling: the same shape, settling from the left, and always the real words in the end")

# ================================================================ each style, in the editor's preview
panel = P.example()
pv = Preview(copy.deepcopy(panel))
app = pv.app
saved = []
A.save_config = lambda cfg: saved.append(copy.deepcopy(cfg["effects"]))
RED = app.paint.color("alert")


def picture():
    app.render()
    x, y, size = app.viewport()
    return pygame.image.tobytes(app.panel.subsurface(pygame.Rect(x, y, size, size)), "RGB"), size


def middle_waits():
    """How dimmed the middle of the panel is by the name plate, after a picture: [] when it isn't. (Other things on
    a panel dim small parts of it too, such as the exec hangar's OFFLINE.)"""
    size = app.viewport()[2]
    middle = pygame.Rect(*(round(size * v) for v in FX.MIDDLE))
    return [level for rect, level in app.soft_areas if rect == middle]


def sit(style):
    """Sit down in this style. Returns when it began."""
    pv.use_link(style)
    assert app.fx.link_style == style and pv.show("seat")
    waited = 0.0
    while app.fx.link is None or app.fx.link[0] != "up":
        pv.tick(0.05)
        waited += 0.05
        assert waited < 4, (style, "it never sat down")
    assert app.fx.link_look == style and app.popup[0] == "link" and app.popup[1][:2] == ("DATA LINK · PILOT", "RSI ZEUS CL")
    assert abs(app.popup[2] - (app.fx.link[1] + FX.LINK_BANNER[style])) < 1e-6, style
    return app.fx.link[1]


def run_to(began, moment):
    while app.t - began < moment - 1e-6:
        pv.tick(0.05)


def k(x, y):
    return app.fx.label_k(1, y, x)


LEFT, RIGHT, TOP, BOTTOM, CORNER = (0.04, 0.5), (0.96, 0.5), (0.5, 0.04), (0.5, 0.96), (0.04, 0.04)
for style in FX.LINK_STYLES:
    began = sit(style)
    run_to(began, 0.3)
    early = picture()[0]
    assert app.fx.moving, style
    # HIT still shows over it, in every style: the border is drawn after anything the effect does to the picture
    pv.ship.annun = dict(NORMAL_LIGHTS, HIT="MAJOR_ON")
    pv.tick(0.05)
    look = app._alert_look()
    assert look is not None and look[0] == RED, (style, "HIT shows over it")
    shot, size = picture()
    edge = shot[(3 * size + size // 2) * 3:(3 * size + size // 2) * 3 + 3]
    assert edge[0] > 100 and edge[1] < 110, (style, "and its border isn't torn or hidden", tuple(edge))
    pv.ship.annun = dict(NORMAL_LIGHTS)
    run_to(began, FX.LINK_BANNER[style] + 0.4)
    assert app.fx.link is None and not app.popup_showing, (style, "it ends by itself")
    assert all(k(*at) == 0 for at in (LEFT, RIGHT, TOP, BOTTOM, CORNER)), (style, "every button is as it always is")
    assert app.fx.label_text(11, 0.96, 0.3, "GEAR") == "GEAR" and app.fx.label_text("i9", 0.96, 0.4, "PORT\nLOCK") == "PORT\nLOCK"
    settled = picture()[0]
    assert not middle_waits(), (style, "and the middle isn't still dimmed")
    assert settled != early, (style, "it did something")
    assert not app.fx.moving, (style, "and nothing is still moving")
print("every style: plays, lets HIT show over it, and ends on your panel exactly as it always is")

# ---- name plate: the buttons come in from the name outward, and the middle waits for the name
began = sit("plate")
assert app.fx._ship_spot(756) is not None, "the example panel has a Ship name widget for the name to move up into"
run_to(began, 0.3)
assert k(*LEFT) == k(*CORNER) == FX.LINK_DARK, "dark at first"
run_to(began, 0.85)
assert k(*LEFT) < k(*CORNER), "the ones nearest the name first, the corners last"
picture()
assert middle_waits() == [0.0], "the middle of the panel waits for the name"
run_to(began, 1.3)
assert k(*CORNER) == 0
run_to(began, 2.2)
picture()
assert len(middle_waits()) == 1 and 0 < middle_waits()[0] < 1, "and comes back as the name arrives in its place"
app.fx.skip()
assert app.fx.link is None and app.popup is None, "a press ends it and takes the name plate away: it's over your panel"
picture()
assert not middle_waits()

# a panel without a Ship name widget: the name fades where it is
bare = copy.deepcopy(panel)
bare["widgets"]["top"] = [w for w in bare["widgets"]["top"] if w["type"] != "ship"]
other = Preview(P.clean(bare))
other.use_link("plate")
other.show("seat")
played = False
for _ in range(90):                     # (on foot for a moment, then sitting down, all the way through)
    other.tick(0.05)
    other.app.render()
    played = played or (other.app.fx.link is not None and other.app.fx.link_look == "plate")
assert played and other.app.fx._ship_spot(756) is None and other.app.fx.link is None and not other.app.popup_showing
print("name plate: the buttons bloom from the name, the middle waits for it, and it works without a Ship name widget")

# ---- handshake: a side of the buttons with each line
began = sit("handshake")
run_to(began, 0.3)
assert k(*LEFT) == k(*RIGHT) == k(*TOP) == FX.LINK_DARK
run_to(began, 0.7)
assert k(*LEFT) < FX.LINK_DARK == k(*RIGHT) == k(*TOP), "CARRIER: the left side"
run_to(began, 1.15)
assert k(*RIGHT) < FX.LINK_DARK == k(*TOP) == k(*BOTTOM) and k(*LEFT) == 0, "SYNC: the right side"
run_to(began, 1.6)
assert k(*TOP) == k(*BOTTOM) == k(*CORNER) == 0, "DATA LINK: the top and bottom rows"
assert app.popup_showing and app.popup[0] == "link", "the ship's name is still typing in"
app.fx.skip()
assert app.popup is None, "a press takes it away too"
print("handshake: left, right, then the rows, as each line reports")

# ---- decode: around the screen, clockwise from the top left
began = sit("decode")
run_to(began, 0.1)
assert app.fx.label_text(6, 0.1, 0.04, "FLT RDY") != "FLT RDY" and k(0.1, 0.04) == 0.5, "the first one is unscrambling"
assert k(*LEFT) == FX.LINK_DARK, "the last ones haven't started"
scrambled = app.fx.label_text(11, 0.96, 0.3, "GEAR")
assert len(scrambled) == 4
run_to(began, 0.7)
assert app.fx.label_text(6, 0.1, 0.04, "FLT RDY") == "FLT RDY" and k(0.1, 0.04) == 0, "and is itself again"
assert app.fx.label_text(16, 0.9, 0.96, "REPAIR") != "REPAIR" or k(0.9, 0.96) > 0
run_to(began, FX.LINK_UP["decode"] + 0.1)
assert all(app.fx.label_text(n, x, y, "DOORS") == "DOORS" for n, (x, y) in enumerate((LEFT, RIGHT, TOP, BOTTOM, CORNER)))
app.fx.skip()
assert app.popup is not None and app.popup[0] == "link", "a press ends it, and the small box stays as it does for the scan line"
print("decode: each label unscrambles in turn, and is always the real words afterwards")

# ---- tune in: the whole picture, not each label
began = sit("tune")
run_to(began, 0.3)
assert all(k(*at) == 0 for at in (LEFT, RIGHT, TOP, CORNER)), "the labels aren't dimmed one by one"
a = picture()[0]
pv.tick(0.05)
assert picture()[0] != a, "the picture is moving"
run_to(began, FX.LINK_UP["tune"] + 0.2)
assert app.fx.link is None and app.popup_showing, "locked, and then the ship's name"
print("tune in: the picture rolls and tears, then locks")

# ---- switched off: none of them plays
app.cfg["effects"]["link"] = False
pv.use_link("plate")
pv.show("seat")
for _ in range(60):
    pv.tick(0.05)
    assert app.fx.link is None and (app.popup is None or app.popup[0] != "link")
app.cfg["effects"]["link"] = True
print("switched off in Settings: nothing plays, whichever style is chosen")

# ================================================================ choosing one
A.save_config = lambda cfg: saved.append(copy.deepcopy(cfg["effects"]))       # (each new preview puts its own stand-in back)
state = app.settings_state()
assert state["link_styles"] == [list(x) for x in FX.LINK_STYLES.items()] and state["link_style"] == "plate"
assert state["effects"] == {"dim": True, "link": True, "ship_power": True, "death": True}, "the on/off switches are as they were"
for style in FX.LINK_STYLES:
    assert A.editor_may_ask(f"link-style:{style}")
    pv.show("flying")
    for _ in range(10):
        pv.tick(0.05)
    app.on_tray(f"link-style:{style}")
    assert saved[-1]["link_style"] == style and app.settings_state()["link_style"] == style
    assert app.fx.link is not None and app.fx.link_look == style and app.popup[1][1] == "RSI ZEUS CL", (style, "choosing it shows it")
    app.fx.skip()
    app.popup = None
count = len(saved)
for junk in ("link-style:", "link-style:blink", "link-style:PLATE", "link-style:../x", "link-style"):
    app.on_tray(junk)
assert len(saved) == count and app.settings_state()["link_style"] == "decode", "anything that isn't a style changes nothing"
assert A.editor_may_ask("link-demo")
app.on_tray("link-demo")
assert app.fx.link is not None and app.fx.link_look == "decode"
app.fx.skip()
pv.ship.ship, pv.ship.locomotion = None, "ON_FOOT"          # not in a ship: a made-up name, so there's still something to see
app.popup = None
app.on_tray("link-demo")
assert app.popup is not None and app.popup[1][1] == "YOUR SHIP'S NAME"
for junk in (None, 5, "nonsense", ["plate"], {"style": "tune"}):
    pv.use_link(junk)
assert app.fx.link_style == "decode", "the preview ignores anything that isn't a style"
app.cfg["effects"]["link_style"] = "nonsense"
assert app.fx.link_style == "plate", "and so does the app, if config.json has something else in it"
assert P.backup_commands({"link_style": "tune"}) == ["link-style:tune"] and P.backup_commands({"link_style": "../x"}) == []
assert "link_style" in P.BACKUP_SETTINGS
print("the Settings tab: each choice is saved and shown at once, a demo plays it again, and backups keep it")
