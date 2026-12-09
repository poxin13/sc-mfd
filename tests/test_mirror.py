"""Show on MFD: the MFD app and the editor together, broken editors, and what the MFD app does while it's on.
Uses temporary folders, and stand-ins for the MFD's screen, lights, tray icon and key sender."""
import copy
import http.server
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import threading
import time
import types
import zlib

os.environ["SDL_VIDEODRIVER"] = "dummy"
APP = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(APP))
import pygame  # noqa: E402

import scmfd.app as A  # noqa: E402
import scmfd.editor as E  # noqa: E402
from scmfd import config, keys, mirror as M, pages, panel as P  # noqa: E402
from scmfd.power import PowerRules  # noqa: E402


def never(*args, **kwargs):
    raise SystemExit("FAILED: tried to send a real key")


keys._key_event = keys.KeySender.__init__ = never
M.LOOK_S = 0.1
REAL_SAVE = config.save_config       # the preview replaces it, because the editor must never save settings


def wait(check, secs=6.0):
    end = time.monotonic() + secs
    while not check():
        if time.monotonic() > end:
            return False
        time.sleep(0.02)
    return True


def full_panel():
    panel = P.starter()
    for n, b in enumerate(panel["buttons"].values()):
        if "choices" in b:
            b["choices"] = ["f1", "f2", "f3"]
        elif not b.get("in_game"):
            b["keys"] = f"ralt+{'abcdefghijklmnopqrstuvwxyz'[n]}"
    return P.clean(panel)


# ================================================================ power rules
p = PowerRules(auto=True, off_after_min=5, wake_min=5, now=0.0, awake=False)
p.update(0, False)
assert not p.on
p.show(True, 10)
assert p.on and p.update(10_000, False) and p.describe(10_000) == "On: showing the editor's preview"
p.show(False, 10_000)
assert p.on and p.update(10_000 + 299, False) and not p.update(10_000 + 301, False), "stays on for a few minutes after"
for auto in (True, False):
    for start in (True, False):
        p = PowerRules(auto=auto, now=0.0, awake=False)
        p.update(0, False)
        p.set(start, 0)
        p.show(True, 1)
        assert p.on
        p.show(False, 2)
        assert p.on == (True if auto and not start else start), (auto, start)
p = PowerRules(auto=True, now=0.0, awake=False)
p.update(0, True)
p.show(True, 1)
p.show(False, 2)
assert p.update(9999, True), "still on while the game runs"
print("power: on while the preview is showing, then back to normal")

# ================================================================ the MFD app and the editor together
tmp = tempfile.TemporaryDirectory()
folder = pathlib.Path(tmp.name) / "my setup"
P._write(folder / "original" / "ship.json", full_panel())
E.WAIT_S = 0.5
editor = E.Editor(E.Session(P.Store(folder), *E.read_settings(folder)))
results = {}


def together():
    preview = editor.session.preview
    import scmfd.app as app_module
    app_module.time = types.SimpleNamespace(strftime=lambda f: "3:00 PM", monotonic=time.monotonic, time=time.time)
    preview.app.gamelog.now.joined_at = None          # so a picture only changes if something really does

    def page():
        with editor.news:
            editor.page_at = time.monotonic()

    mirror = M.Mirror(folder)
    mirror.blocked = ""
    mirror.start()
    time.sleep(0.5)
    assert not mirror.showing and mirror.picture() is None and editor.mfd() == "closed", "no editor.json yet"
    assert editor.set_show(True) == {"mfd": "closed"} and not editor.show, "can't turn on without the MFD app"
    (folder / "editor.json").write_text(json.dumps({"port": editor.port, "key": editor.key}), encoding="utf-8")
    assert wait(lambda: editor.mfd() == "ready")
    time.sleep(1.5)
    assert not mirror.showing and mirror.picture() is None and editor.mfd() == "ready", "off until you turn it on"
    mirror.button("11", True)
    mirror.button("11", False)
    time.sleep(0.5)
    assert editor.session.picked == [0, ""], "its buttons do nothing in the editor while it's off"

    # the Settings tab: the app says what its settings are, and the ones chosen on the page reach it straight away
    assert editor.app() == {"mfd": "ready", "settings": None}, "nothing yet"
    mirror.settings({"flash": 50, "note": "Ünïcode \u2713"})
    assert wait(lambda: editor.app()["settings"] == {"flash": 50, "note": "Ünïcode \u2713"})
    got = []
    sent = time.monotonic()
    assert editor.to_app_command({"command": "gamelog:D:\\Spiele\\Ünï Game\\LIVE\\Game.log"})
    assert editor.to_app_command({"command": "flash:75"})
    assert wait(lambda: got.extend(mirror.commands()) or len(got) >= 2)
    took = time.monotonic() - sent
    assert got == ["gamelog:D:\\Spiele\\Ünï Game\\LIVE\\Game.log", "flash:75"] and took < 0.5, ("in order, straight away", got, took)
    for junk in ({"command": "exit"}, {"command": "restart"}, {"command": "toggle"}, {"command": "editor"}, {"command": 5},
                 {}, {"command": "flash:" + "9" * 700}, {"command": "flash:5\n"}, {"command": ["flash:50"]}):
        try:
            editor.to_app_command(junk)
            raise AssertionError(("it took", junk))
        except ValueError:
            pass
    for n in range(30):
        editor.to_app_command({"command": f"lights:{n}"})
    assert wait(lambda: got.extend(mirror.commands()) or len(got) >= 2 + M.MAX_COMMANDS)
    time.sleep(0.5)
    got.extend(mirror.commands())
    assert len(got) == 2 + M.MAX_COMMANDS, ("a page can't flood the MFD app", len(got))
    assert mirror.found == 1
    for header in ('["exit"]', '["flash:50", 5]', "not json", '{"flash": 50}', '["flash:50"]' * 1):
        mirror._take(header)
    assert mirror.commands() == ["flash:50"], "the app only takes settings, whatever the editor sends"

    page()
    assert editor.set_show(True) == {"mfd": "showing"}
    assert wait(lambda: mirror.showing and mirror.picture() is not None), "it shows up"
    time.sleep(1.5)
    number, size, pixels = mirror.picture()
    assert pixels == preview.frame and size == preview.area().w and number == preview.frame_no, "exactly the preview's pixels"
    times = []
    for text in ("ONE", "TWO", "THREE", "FOUR", "FIVE"):
        new = copy.deepcopy(editor.session.draft)
        new["buttons"]["11"]["label"] = text
        before, started = mirror.picture()[0], time.monotonic()
        editor.call(editor.session.change, {"rev": editor.session.rev, "panel": new})
        assert wait(lambda: mirror.picture()[0] != before), "a change shows on the MFD"
        times.append(time.monotonic() - started)
    assert sum(times) / len(times) < 0.25, times
    results["ms"] = sum(times) / len(times) * 1000
    page()
    editor.call(preview.show, "gear")
    seen, end = set(), time.monotonic() + 5
    while time.monotonic() < end:
        page()
        seen.add(mirror.picture()[0])
        time.sleep(0.01)
    assert len(seen) > 12, f"GEAR's blinking shows on the MFD too ({len(seen)} pictures)"

    # its buttons go to the editor
    mirror.button("i9", True)
    mirror.button("i9", False)
    mirror.button("18", True)
    assert wait(lambda: editor.session.picked == [2, "18"]), editor.session.picked
    assert not preview.sent and not preview.down
    editor.call(preview.show, "flying")
    editor.call(editor.session.set_mode, {"mode": "try"})
    mirror.button("15", True)
    assert wait(lambda: preview.down == {} or "15" in preview.down) and wait(lambda: len(preview.sent) == 1)
    mirror.button("15", False)
    assert wait(lambda: not preview.down) and preview.sent[0]["name"] == "DOORS" and editor.session.picked == [2, "18"]
    for junk in (("99", True), ("x", True), ("", True)):
        mirror.button(*junk)
    mirror.view(0.4, 0.5)
    assert wait(lambda: (preview.app.glow, preview.app.brt) == (0.4, 0.5)), "its knob and CONT work"
    mirror.button("1", True)
    assert wait(lambda: "1" in preview.down)

    # it stops straight away when it can't be shown, and doesn't come back by itself
    mirror.blocked = "game"
    assert not mirror.showing and mirror.picture() is None, "instantly, without waiting for the editor"
    assert wait(lambda: not editor.show and editor.mfd() == "game") and wait(lambda: not preview.down), "nothing stays pressed"
    assert editor.set_show(True) == {"mfd": "game"} and not editor.show
    mirror.blocked = ""
    assert wait(lambda: editor.mfd() == "ready")
    time.sleep(1.5)
    assert not mirror.showing, "it never turns itself back on"
    for why, shown in (("setup", "setup"), ("screen", "screen"), ("<script>", "setup")):
        mirror.blocked = why
        assert wait(lambda: editor.mfd() == shown), (why, editor.mfd())
    mirror.blocked = ""
    assert wait(lambda: editor.mfd() == "ready")

    # turned off on the page, on the MFD, or because the page has closed
    page()
    editor.set_show(True)
    assert wait(lambda: mirror.showing)
    editor.set_show(False)
    assert wait(lambda: not mirror.showing, 1.0), "turned off on the page"
    page()
    editor.set_show(True)
    assert wait(lambda: mirror.showing)
    mirror.stop_showing()
    assert not mirror.showing and wait(lambda: not editor.show), "turned off on the MFD"
    page()
    editor.set_show(True)
    assert wait(lambda: mirror.showing)
    real, E.PAGE_GONE_S = E.PAGE_GONE_S, 1.0
    assert wait(lambda: not mirror.showing), "the page has closed"
    assert not editor.show
    E.PAGE_GONE_S = real

    # the MFD app closes
    page()
    editor.set_show(True)
    assert wait(lambda: mirror.showing)
    real, E.MFD_GONE_S = E.MFD_GONE_S, 1.5
    mirror.close()
    assert wait(lambda: editor.mfd() == "closed" and not editor.show), "the MFD app has closed"
    assert editor.app() == {"mfd": "closed", "settings": None}, "its settings can't be changed now"
    assert editor.to_app_command({"command": "flash:50"}) is False and editor.take_commands() == []
    E.MFD_GONE_S = real

    # the editor closes
    mirror = results["mirror"] = M.Mirror(folder)
    mirror.blocked = ""
    mirror.start()
    assert wait(lambda: editor.mfd() == "ready")
    page()
    editor.set_show(True)
    assert wait(lambda: mirror.showing)
    results["ok"] = True


def in_background():
    try:
        together()
    except BaseException as e:
        results["error"] = e
    finally:
        editor.stop()


threading.Thread(target=in_background, daemon=True).start()
editor.run()
if "error" in results:
    raise results["error"]
assert results.get("ok")
assert wait(lambda: not results["mirror"].showing, M.ANSWER_S + 1), "the editor has closed"
assert results["mirror"].picture() is None
results["mirror"].close()
print(f"the MFD app and the editor: the same pixels, and changes show on the MFD in {results['ms']:.0f} ms")
print("it turns off when the game starts, the page or either app closes, or you turn it off, and never turns itself on")

# ================================================================ broken editors
good = b"\x01\x02\x03\xff" * 16


def gz(data):
    c = zlib.compressobj(1, zlib.DEFLATED, 31)
    return c.compress(data) + c.flush()


class Fake(http.server.BaseHTTPRequestHandler):
    reply = (200, {"X-Show": "1", "X-Size": "4", "X-Frame": "1"}, gz(good))
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def do_GET(self):
        if self.reply == "hang":
            time.sleep(3)
            return
        status, headers, body = self.reply
        self.send_response(status)
        for k, v in headers.items():
            self.send_header(k, v)
        if "Content-Length" not in headers:
            self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class FakeServer(http.server.ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, *a):
        pass


fake = FakeServer(("127.0.0.1", 0), Fake)
threading.Thread(target=fake.serve_forever, daemon=True).start()
where = folder / "editor.json"
where.write_text(json.dumps({"port": fake.server_address[1], "key": "k"}), encoding="utf-8")
M.ANSWER_S = 1.0
mirror = M.Mirror(folder)
mirror.blocked = ""
mirror.start()
OK = {"X-Show": "1", "X-Size": "4", "X-Frame": "1"}
broken = {
    "wrong status": (500, OK, gz(good)), "somewhere else": (302, dict(OK, Location="http://example.com/"), b""),
    "not the editor": (200, {}, gz(good)), "strange answer": (200, dict(OK, **{"X-Show": "yes"}), gz(good)),
    "no size": (200, {"X-Show": "1", "X-Frame": "1"}, gz(good)), "size isn't a number": (200, dict(OK, **{"X-Size": "big"}), gz(good)),
    "no pixels wide": (200, dict(OK, **{"X-Size": "0"}), gz(good)), "negative": (200, dict(OK, **{"X-Size": "-4"}), gz(good)),
    "huge": (200, dict(OK, **{"X-Size": "100000"}), gz(good)), "too few pixels": (200, OK, gz(good[:-4])),
    "too many pixels": (200, OK, gz(good + b"1234")), "a zip bomb": (200, OK, gz(b"\0" * 50_000_000)),
    "not zipped": (200, OK, good), "cut short": (200, OK, gz(good)[:-12]), "far too big": (200, OK, b"x" * 5000),
    "a real picture, but too big": (200, dict(OK, **{"X-Size": "2049"}), gz(b"\1" * (2049 * 2049 * 4))),
    "never arrives": (200, dict(OK, **{"Content-Length": "900"}), b"x"), "no answer": "hang",
    "says we already have it": (200, OK, b""),
}
for name, reply in broken.items():
    Fake.reply = (200, OK, gz(good))
    assert wait(lambda: mirror.showing), f"works again before: {name}"
    assert mirror.picture() == (1, 4, good)
    Fake.reply = reply
    if name == "says we already have it":
        time.sleep(0.5)
        assert mirror.showing and mirror.picture() == (1, 4, good)       # it really does have it
        continue
    assert wait(lambda: not mirror.showing, 4), name
    time.sleep(0.5)
    assert not mirror.showing and mirror.picture() is None, name
Fake.reply = (200, OK, gz(good))
assert wait(lambda: mirror.showing)
fake.shutdown()
fake.server_close()
Fake.reply = "hang"       # its open connection would keep answering, unlike a program that has really closed
for junk in ("{", "[]", '{"port": 0, "key": "k"}', '{"port": 99999, "key": "k"}', '{"port": "x", "key": "k"}', '{"key": "k"}',
             '{"port": 80, "key": "a\\r\\nX: 1"}', '{"port": 80, "key": "é"}'):
    where.write_text(junk, encoding="utf-8")
    assert mirror._find() is None, junk
where.unlink()
assert wait(lambda: not mirror.showing)
mirror.close()
print(f"broken editors: {len(broken) - 1} kinds of bad answer, and none is ever shown")


# ================================================================ the MFD app while it's showing
class Device:
    lit, backlight, backlight_max = True, None, 9

    def __init__(self):
        self.calls = []

    def set(self, *a):
        self.calls.append(a)

    def refresh(self):
        pass


class FakeMirror:
    showing = False
    blocked = "starting"

    connected, found = False, 0          # (the Settings tab: no editor here)

    def commands(self):
        return []

    def settings(self, state):
        pass

    def __init__(self):
        self.calls, self.shot = [], None

    def picture(self):
        return self.shot

    def button(self, *a):
        self.calls.append(("button",) + a)

    def position(self, n):
        self.calls.append(("position", n))

    def step(self, by):
        self.calls.append(("step", by))

    def view(self, *a):
        self.calls.append(("view",) + a)

    def stop_showing(self):
        self.showing = False
        self.calls.append(("stop",))


class Keys:
    def __init__(self):
        self.calls = []

    def send(self, k):
        self.calls.append("send")

    def hold(self, k, ok=None):
        self.calls.append("hold")

    def release(self):
        self.calls.append("release")

    def close(self, timeout=0):
        pass


saved = []
A.save_config = pages.save_config = lambda cfg: saved.append("config")
A.save_state = lambda state: None
pages.keys.foreground_exe = lambda: "starcitizen.exe"          # even if the game is the active window
A.time = types.SimpleNamespace(strftime=lambda f: "3:00 PM", monotonic=time.monotonic, time=time.time)
store = P.Store(folder)
store.save(full_panel())
cfg = config._merge(config.DEFAULTS, {"gamelog": {"enabled": False}, "telemetry": {"enabled": False}, "hangar": {"enabled": False},
                                      "controls": {"mapped": True, "buttons": {
                                          **{str(n): f"osb{n}" for n in range(1, 21)},
                                          **{str(20 + n): f"inner{n}" for n in range(1, 17)},
                                          **{str(40 + n): a for n, a in enumerate(
                                              ("brt_up", "brt_down", "brt_push", "cont_up", "cont_down", "mode_day", "mode_ngt",
                                               "profile_1", "profile_2", "profile_3", "sym_up", "gain_up"))}}}})
P.apply(store.load()[0], cfg)
app = A.App(types.SimpleNamespace(snapshot="x", window=False, map=False, list=False, verbose=False, editor=True), cfg=cfg,
            keys=Keys(), store=store)
app.start()
now = [1000.0]
app.clock = lambda: now[0]
app.show_hidden_area = False
app.check_monitor = lambda: None
app.hardware, app.mon = True, object()
app.game_watch = types.SimpleNamespace(running=False, session=0, started_at=None, seen_at=None)
app.mfd_screen, app.mfd_lights, app.mirror = Device(), Device(), FakeMirror()
app.tray = types.SimpleNamespace(poll=lambda: [], show=lambda *a: None, close=lambda: None)
app.power = PowerRules(auto=True, now=now[0], awake=False)
app.cfg["startup_animation"]["enabled"] = False
app.goto("SHIP", remember=False)
tel = app.tel
tel.update = lambda dt: None
S = app.viewport()[2]
picture = pygame.Surface((S, S))
picture.fill((10, 20, 30))
pygame.draw.rect(picture, (200, 100, 50), (100, 100, 300, 200))
pixels = pygame.image.tobytes(picture, "RGBA")


def step(secs=0.1):
    for _ in range(max(1, round(secs / 0.05))):
        now[0] += 0.05
        app.update(0.05)


def button(act, down=True):
    app.on_input(("button", app.hw.buttons_for(act)[0], down))


def shown():
    app.render()
    return pygame.image.tobytes(app.panel.subsurface(pygame.Rect(app.viewport()[:2], (S, S))), "RGBA")


def show(on):
    app.mirror.shot = (app.mirror.shot[0] + 1 if app.mirror.shot else 1, S, pixels) if on else None
    app.mirror.showing = on
    step()


step()
assert not app.power.on and app.mirror.blocked == "" and not app.mirroring
button("osb11")                                       # only wakes it
button("osb11", False)
step(2)
assert app.power.on and not app.keys.calls
normal, first_view = shown(), (app.brt, app.glow)
button("osb11")
button("osb11", False)
assert app.keys.calls == ["send"], "normal buttons send keys"
step(3)
app.keys.calls.clear()

# it starts while a pip button is held and a prompt is up: the key is let go, and the prompt is gone
button("osb1")
step(0.8)
assert app.keys.calls == ["send", "hold"]
show(True)
assert app.mirroring and app.keys.calls == ["send", "hold", "release"] and app.page.hold is None
button("osb1", False)
app.keys.calls.clear()
app.mirror.calls.clear()
assert shown() == pixels, "the MFD shows exactly the editor's picture"
now[0] += 3600
step()
assert app.power.on and app.mfd_screen.calls[-1][0] is True, "it stays on"

every = [f"osb{n}" for n in range(1, 21)] + [f"inner{n}" for n in range(1, 17)]
for act in every:
    for _ in range(3):
        button(act)
        step(0.3)
        button(act, False)
        step(0.1)
    button(act)
    step(1.2)
    button(act, False)
    step(1.5)
assert app.keys.calls == [], "no key is ever sent"
wanted = [("button", act[3:] if act.startswith("osb") else f"i{act[5:]}", down) for act in every for _ in range(4) for down in (True, False)]
assert [c for c in app.mirror.calls if c[0] == "button"] == wanted, "every button goes to the editor, in order"
assert app.page.name == "SHIP" and app.page.armed[0] is None and app.page.choosing is None and shown() == pixels
print(f"while it's showing: {len(wanted)} presses and releases, and no key is ever sent")

app.mirror.calls.clear()
button("brt_down")
button("brt_down", False)
step()
assert app.mirror.calls[-1] == ("view", app.glow, app.brt) and app.brt < 1 and shown() != pixels, "the knob works, with its popup"
popup = app.popup_rect(S)
image = pygame.image.frombuffer(shown(), (S, S), "RGBA")
image.fill((0, 0, 0), popup)
want = picture.copy()
want.fill((0, 0, 0), popup)
assert pygame.image.tobytes(image, "RGB") == pygame.image.tobytes(want, "RGB"), "the popup only covers its own spot"
button("cont_down")
button("cont_down", False)
step()
assert app.mirror.calls[-1] == ("view", app.glow, app.brt)
lights = app.lights
button("mode_day")
button("mode_day", False)
assert app.lights != lights
step(3)
for act in ("profile_2", "profile_1", "sym_up", "gain_up"):
    button(act)
    button(act, False)
step(3)
assert shown() == pixels and not app.keys.calls
small = pygame.transform.smoothscale(picture, (200, 200))
app.mirror.shot = (99, 200, pygame.image.tobytes(small, "RGBA"))
assert len(shown()) == len(pixels), "a different size is made to fit"
app.hit_until = app.t + 5
show(True)
assert shown() == pixels, "alerts can't be drawn over it (the game isn't running)"
app.hit_until = -1.0
print("the knob, CONT, lights and profile switch still work")

# and back to normal
app.goto("SHIP", remember=False)
show(False)
app.brt, app.glow = first_view
app.popup = None
app.osb_flash = app.inner_flash = (0, -1.0)
step(3)
app.popup = None
assert not app.mirroring and shown() == normal, "exactly the page it showed before"
button("osb11")
button("osb11", False)
assert app.keys.calls == ["send"], "and buttons work again"
assert app.power.on
now[0] += 301
step()
assert not app.power.on, "then it turns off as usual"

# the game starts
button("osb11")
button("osb11", False)
step(3)
show(True)
assert app.mirroring
app.mirror.calls.clear()


class Strict(FakeMirror):
    """Like the real one: never showing while it's blocked."""
    on = True

    @property
    def showing(self):
        return self.on and not self.blocked

    def stop_showing(self):
        self.on = False
        self.calls.append(("stop",))


app.mirror = Strict()
app.mirror.blocked, app.mirror.shot = "", (500, S, pixels)
step()
assert app.mirroring
for running in (True, None):
    app.game_watch.running = running
    app.update(0.01)
    assert not app.mirroring and app.mirror.blocked == "game", running
    app.game_watch.running = False
    step()
    assert app.mirroring
app._mon_missing = True
app.update(0.01)
assert not app.mirroring and app.mirror.blocked == "screen"
app._mon_missing = False
step()
assert app.mirroring

# the knob push and the tray menu turn off the MFD, and the preview with it
for how in ("knob", "tray"):
    app.mirror.on = True
    app.power.set(True, now[0])
    step()
    assert app.mirroring and app.power.on
    if how == "knob":
        button("brt_push")
        button("brt_push", False)
    else:
        app.on_tray("toggle")
    step()
    assert not app.mirroring and not app.power.on and ("stop",) in app.mirror.calls, how
    app.mirror.calls.clear()
print("it stops the moment the game starts, the screen is unplugged, or you turn the MFD off")

# not while you're setting up the MFD
app.mirror.on = False
app.power.set(True, now[0])
app.goto("CAL", remember=False)
step()
assert app.mirror.blocked == ""
app.press_osb(12)
step()
assert app.page.dirty and app.mirror.blocked == "setup"
app.mirror.on = True
step()
assert not app.mirroring and app.page.dirty, "calibration that isn't saved is never lost"
app.mirror.on = False
app.page.dirty = False
app.goto("MAP", remember=False)
step()
assert app.mirror.blocked == "setup"
app.goto("SHIP", remember=False)
step()

# ---- saving in the editor updates the MFD
changed = copy.deepcopy(store.load()[0])
changed["buttons"]["11"].update(label="WHEELS", keys="f9", color=[90, 160, 255])
changed["style"]["plus_minus"], changed["colors"] = "chevrons", P.THEMES["Teal"]
time.sleep(0.05)
store.save(P.clean(changed))
time.sleep(app.book.EVERY_S + 0.1)
step()
assert app.page.binds[11][0] == "WHEELS" and app.style["plus_minus"] == "chevrons" and app.paint.colors["fg"] == (95, 225, 240)
assert app.popup[1] == "PANEL UPDATED"
for junk in ("{", "[]", '{"format": 1, "buttons": {"18": {}}}'):
    store.path.write_text(junk, encoding="utf-8")
    time.sleep(app.book.EVERY_S + 0.1)
    step()
    assert app.page.binds[11][0] == "WHEELS", "a panel that can't be read is never used"
store.path.unlink()
time.sleep(app.book.EVERY_S + 0.1)
step()
assert app.panel_id in ("panel-2", "panel-3") and 11 not in app.page.binds, "a missing panel counts as deleted"
store.save(full_panel())
time.sleep(app.book.EVERY_S + 0.1)
step()
assert app.page.binds[11][0] == "GEAR"
print("saving in the editor updates the MFD, and a panel that can't be read is never used")

# ---- the tray menu
started, real_popen = [], subprocess.Popen
A.subprocess.Popen = lambda command, **k: started.append((command, k))
texts = [i.text for i in app.tray_menu()]
assert texts == [app._status(), "", "Open the editor (panels and settings)", "", f"Turn screen and button lights {'off' if app.power.on else 'on'}", "",
                 f"Check for updates (version {A.__version__})", "Restart the MFD app", "Exit"], ("only what you'd do now: settings are in the editor", texts)
app.on_tray("editor")
assert started[-1][0][1:] == ["-m", "scmfd.editor"] and started[-1][1]["cwd"] == str(APP)
# as SC-MFD.exe, a program it starts unpacks its own files: it mustn't use the app's, which go when the app closes
assert started[-1][1]["env"]["PYINSTALLER_RESET_ENVIRONMENT"] == "1" and started[-1][1]["env"]["PATH"] == os.environ["PATH"]
app.on_tray("restart")
assert started[-1][0][1:] == ["-m", "scmfd", "--replace"] and started[-1][1]["env"]["PYINSTALLER_RESET_ENVIRONMENT"] == "1"
started.pop()
app.on_tray("go-back")
assert len(started) == 1 and not any("original" in t.lower() or "go back" in t.lower() for t in texts), "no going back"
on, changed = [False], []
A.startup.is_on = lambda: on[0]
A.startup.turn_on = lambda: changed.append("on") or on.__setitem__(0, True) or True
A.startup.turn_off = lambda: changed.append("off") or on.__setitem__(0, False) or True
A.checks.telemetry_enabled = lambda: None
app._check_startup()
assert app.settings_state()["startup"] is False
app.on_tray("startup:on")
assert wait(lambda: changed == ["on"]) and wait(lambda: app.settings_state()["startup"] is True), "Start with Windows: on"
app.on_tray("startup:on")
time.sleep(0.3)
assert changed == ["on"], "it's already on"
app.on_tray("startup:off")
assert wait(lambda: changed == ["on", "off"]) and wait(lambda: not app._starts_with_windows), "and off again"
app.on_tray("startup")
assert wait(lambda: changed == ["on", "off", "on"]), "nothing after the : switches it over"
for junk in ("startup:yes", "startup:1", "startup:ON"):
    app.on_tray(junk)
time.sleep(0.3)
assert changed == ["on", "off", "on"]
A.subprocess.Popen = real_popen
pygame.quit()
print("tray menu: only open the editor, the screen, restart and exit. Start with Windows switches on and off")

# ================================================================ settings
with tempfile.TemporaryDirectory() as t:
    t = pathlib.Path(t)
    config.CONFIG_PATH, config.STATE_PATH = t / "config.json", t / "state.json"
    real_save = P.save_config = config.save_config = REAL_SAVE
    store = P.Store(t)
    old = {"display": {"glow": 0.4}, "colors": {"fg": [1, 2, 3]}, "ship_page": {"groups": [["1", "2"]], "assist_defaults": {"ESP": False}},
           "sc_keys": {"hold_ms": 99, "buttons": {"11": {"label": "GEAR", "keys": "n", "name": "LANDING GEAR", "state": "gear"}}}}
    (t / "config.json").write_text(json.dumps(old), encoding="utf-8")
    P.load_settings(store, write=False)
    assert json.loads((t / "config.json").read_text()) == old and len(list(t.iterdir())) == 1, "just looking changes nothing"
    cfg = P.load_settings(store)
    assert cfg["sc_keys"]["buttons"]["11"]["keys"] == "n" and cfg["colors"]["fg"] == [1, 2, 3] and cfg["display"]["glow"] == 0.4
    assert store.original()["buttons"]["11"]["preset"] == "gear", "old buttons become the panel, so they're never lost"
    now_saved = json.loads((t / "config.json").read_text(encoding="utf-8"))
    assert "buttons" not in now_saved["sc_keys"] and "colors" not in now_saved and "style" not in now_saved
    assert "groups" not in now_saved["ship_page"] and now_saved["ship_page"]["assist_defaults"]["ESP"] is False
    assert now_saved["sc_keys"]["hold_ms"] == 99 and now_saved["display"]["glow"] == 0.4
    real_save(cfg)
    assert json.loads((t / "config.json").read_text(encoding="utf-8")) == now_saved, "the panel is never saved in config.json"
    assert cfg["sc_keys"]["buttons"], "saving doesn't change what's in use"
    assert P.load_settings(store)["sc_keys"]["buttons"] == cfg["sc_keys"]["buttons"], "the same next time"
    # old buttons that can't be converted are left alone
    for f in list(t.rglob("*.json")):
        f.unlink()
    old["sc_keys"]["buttons"]["11"]["keys"] = "not a key"
    (t / "config.json").write_text(json.dumps(old), encoding="utf-8")
    cfg = P.load_settings(store)
    assert json.loads((t / "config.json").read_text()) == old and cfg["sc_keys"]["buttons"]["11"]["keys"] == "not a key"
print("settings: the panel and the settings each have their own file, and old buttons are never lost")

# ================================================================ only one MFD app at a time
CODE = """
import sys, pathlib
sys.path.insert(0, {app!r})
from scmfd import app, config, winmon
app.DATA = pathlib.Path({data!r})
app.PID_PATH = app.DATA / "scmfd.pid"
winmon.single_instance = lambda name: print("lock:", name) or False
app._say_already_running = lambda: print("box")
app.App = lambda *a, **k: sys.exit("FAILED: it started anyway")
app.main({args!r})
"""
with tempfile.TemporaryDirectory() as t:
    (pathlib.Path(t) / "scmfd.log").write_text("the log of the one that's running")
    (pathlib.Path(t) / "scmfd.pid").write_text("123")
    for args in ([], ["--background"], ["--window"], ["--map"]):
        r = subprocess.run([sys.executable, "-c", CODE.format(app=str(APP), data=t, args=args)], capture_output=True, text=True,
                           timeout=60, creationflags=subprocess.CREATE_NO_WINDOW)
        assert r.returncode == A.ALREADY_RUNNING == 3 and "lock: SCMFD_single_instance" in r.stdout, (args, r.stdout, r.stderr)
        assert "box" not in r.stdout, "(with somewhere to print, there's no message box)"
        assert {f.name: f.read_text() for f in pathlib.Path(t).iterdir()} == {
            "scmfd.log": "the log of the one that's running", "scmfd.pid": "123"}, args
print("only one MFD app runs at a time, even in a window, and the other one's log is safe")
tmp.cleanup()
print("ALL OK")
