"""Starts the whole MFD app for real, the way Windows does: its own main(), start(), run() and shutdown(), with the
real game watcher, Game.log reader, telemetry client, tray icon and worker threads. One case also starts the real
editor as a separate program, and uses Show on MFD. Only the last step is faked: screen and light commands, and keys.
Everything is saved in a temporary folder, and the internet isn't used."""
import http.client
import json
import logging
import os
import pathlib
import subprocess
import sys
import tempfile
import threading
import time
import types

APP = pathlib.Path(__file__).resolve().parent.parent
CASES = {"background": (["--background"], True), "background, no screen": (["--background"], False),
         "by hand": ([], True), "by hand, no screen": ([], False), "show on mfd": (["--background"], True),
         "new setup": ([], True)}
if "--case" not in sys.argv:            # each start gets its own process, as it does for real
    for name in CASES:
        done = subprocess.run([sys.executable, __file__, "--case", name], timeout=90)
        if done.returncode != 0:
            sys.exit(f"FAILED: {name}")
    print("ALL OK")
    sys.exit(0)
CASE = sys.argv[sys.argv.index("--case") + 1]
options, connected = CASES[CASE]
os.environ["SDL_VIDEODRIVER"] = "dummy"
sys.path.insert(0, str(APP))
import pygame  # noqa: E402

import scmfd.app as A  # noqa: E402
from scmfd import config, gamelog, hangar, keys, lights as L, mirror as M, panel as P, power as W, release, screen as S, tray as T, winmon  # noqa: E402
from scmfd.mirror import Mirror  # noqa: E402

folder = pathlib.Path(tempfile.mkdtemp(prefix="scmfd start ")) / "my-setup"
problems = []
handler = logging.Handler()
handler.emit = lambda r: problems.append(r.getMessage()) if r.levelno >= logging.ERROR else None
logging.getLogger("scmfd").addHandler(handler)
threading.excepthook = lambda args: problems.append(f"{args.thread.name}: {args.exc_value!r}")


# ---- the fakes
def never(*a, **k):
    problems.append("tried to send a real key")
    raise RuntimeError("no keys")


keys._key_event = never
commands, writes = [], []


class FakeDdc:
    v = {S.POWER: S.OFF, S.BACKLIGHT: 4}       # as after a PC restart: it says it's off

    def __init__(self, setting="auto"):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *a):
        pass

    def get(self, code):
        return FakeDdc.v[code], 9

    def set(self, code, value):
        commands.append((code, value))
        FakeDdc.v[code] = value
        return True


S.Ddc, S.Screen.SETTLE_S = FakeDdc, 0.01
T.Tray._show_notices = lambda self: None         # notifications are written down, but never pop up on this PC
A.NO_SCREEN_NOTICE_S = 0.5
A.Lights = lambda device: L.Lights(device, write=lambda data: writes.append(data) or True)
winmon.style_window = winmon.set_foreground = lambda *a, **k: None
winmon.single_instance = lambda name: name == "SCMFD_single_instance"       # so it works while an MFD app is running
mfd = winmon.Monitor("\\\\.\\TEST", 0, 1440, 768, 1024, False, 1)
A.find_screen = lambda setting: mfd if connected else None
winmon.list_monitors = lambda: [winmon.Monitor("\\\\.\\MAIN", 0, 0, 3440, 1440, True, 2)] + ([mfd] if connected else [])


def offline(url):
    raise OSError("the internet isn't used in this test")


hangar._fetch = offline
release.fetch = lambda url=None: offline(url)            # (checking for a newer version of the app)
from scmfd import ships as ship_list  # noqa: E402

ship_list.fetch = lambda url=None: offline(url)          # (the ship list looks for a newer one when the app starts)
# everything is saved in the temporary folder
A.DATA, A.PID_PATH = folder, folder / "scmfd.pid"
config.CONFIG_PATH, config.STATE_PATH = folder / "config.json", folder / "state.json"
hangar.CACHE_PATH, A.panels.Store.__init__.__defaults__ = folder / "hangar_cache.json", (folder,)
Mirror.__init__.__defaults__ = (folder,)
from scmfd import scschema  # noqa: E402

scschema.CACHE_PATH = folder / "telemetry_schema.json"
real_files = {f: f.read_bytes() for f in (APP / "my-setup").rglob("*") if f.is_file()} if (APP / "my-setup").exists() else {}

panel = P.starter()
panel["buttons"]["11"]["keys"] = "n"
panel["buttons"]["15"]["keys"] = "ralt+d"
if CASE != "new setup":
    P._write(folder / "original" / "ship.json", P.clean(panel))
apps, sent = [], []


class App(A.App):
    """The real app, but it never uses real buttons or sends real keys."""
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        apps.append(self)
        self.keys.close()
        self.keys = types.SimpleNamespace(send=sent.append, hold=lambda *a, **k: sent.append("hold"), release=lambda: None,
                                          close=lambda: None)
        self.hw.process, self.hw.poll = (lambda ev: []), (lambda: [])


A.App = App
results = {}


def wait(check, secs=8.0):
    end = time.monotonic() + secs
    while time.monotonic() < end:
        if check():
            return True
        time.sleep(0.05)
    return False


def look_after(secs=3.0):
    """While the app runs: check it, then close it."""
    try:
        assert wait(lambda: apps and apps[0].page is not None), "it starts"
        app = apps[0]
        if CASE == "show on mfd":
            show_on_mfd(app)
        else:
            time.sleep(secs)
        assert app.page is app.pages["SHIP"] and app.panel_id == "ship" and app.profile == 1, "it starts on your panel"
        results["pid"] = (folder / "scmfd.pid").read_text()
        results["threads"] = {t.name for t in threading.enumerate() if t.is_alive()}
        results["on"], results["ready"] = app.power.on, bool(app._game_ready())
        results["tray"] = bool(app.tray._hwnd and app.tray._thread.is_alive())
        results["notices"], results["status"] = list(app.tray.notices), app._status()
        results["commands"], results["writes"] = list(commands), list(writes)
        results["dimmed"] = app.fx.dim_k          # the game isn't the window in front (1), or it is (0)
        results["ok"] = True
    except BaseException as e:
        results["error"] = e
    finally:
        if apps:
            apps[0].quit()


def show_on_mfd(app):
    editor = subprocess.Popen([sys.executable, "-m", "scmfd.editor", "--no-browser", "--folder", str(folder)], cwd=APP,
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                              env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"), creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        assert wait((folder / "editor.json").exists, 15), "the editor starts"
        address = json.loads((folder / "editor.json").read_text())

        def ask(method, path, body=None):
            c = http.client.HTTPConnection("127.0.0.1", address["port"], timeout=10)
            c.request(method, path, body=None if body is None else json.dumps(body),
                      headers={"X-Editor-Key": address["key"], "Content-Type": "application/json"})
            r = c.getresponse()
            data = r.read()
            c.close()
            return r, json.loads(data) if path != "/api/frame?after=-1" else data

        def press(act):
            for down in (True, False):
                app.on_input(("button", app.hw.buttons_for(act)[0], down))
                time.sleep(0.1)

        state = lambda: json.loads(ask("GET", "/api/frame?after=-1")[0].getheader("X-Status"))      # noqa: E731
        assert wait(lambda: state()["mfd"] == "ready"), state()["mfd"]
        assert not app.mirroring and not app.power.on
        assert ask("POST", "/api/mfd/show", {"on": True})[1] == {"mfd": "showing"}
        assert wait(lambda: app.mirroring and app.power.on), "it turns on and shows the preview"
        assert wait(lambda: (S.POWER, S.ON) in commands), "the MFD's screen turns on"
        assert wait(lambda: not app.crt.active, 12), "after the startup animation"
        x, y, size = app.viewport()
        time.sleep(1)
        picture = app.mirror.picture()
        shown = pygame.image.tobytes(app.panel.subsurface((x, y, size, size)), "RGB")
        want = pygame.image.tobytes(pygame.image.frombuffer(picture[2], (picture[1],) * 2, "RGBA"), "RGB")
        assert shown == want, "the MFD shows exactly the editor's preview"
        press("osb15")
        assert wait(lambda: state()["picked"][1] == "15"), "a button on the MFD is chosen in the editor"
        ask("POST", "/api/mode", {"mode": "try"})
        press("osb15")
        assert wait(lambda: state()["sent_count"] == 1) and state()["sent"][0]["keys"] == "Right Alt + D"
        assert not sent, "and nothing is sent to the game"
        draft = ask("GET", "/api/state")[1]
        draft["panel"]["buttons"]["11"]["label"] = "WHEELS"
        reply = ask("POST", "/api/panel", {"rev": draft["rev"], "panel": draft["panel"]})[1]
        time.sleep(1)
        assert app.pages["SHIP"].binds[11][0] == "GEAR", "unsaved changes never reach the app's own panel"
        ask("POST", "/api/save", {"rev": reply["rev"]})
        assert wait(lambda: app.pages["SHIP"].binds[11][0] == "WHEELS"), "saved ones do"
        assert app.mirroring

        # the switch, with the real app and the real editor as two separate programs
        changes = lambda: ask("GET", "/api/changes")[1]      # noqa: E731
        app.cfg["controls"]["buttons"].update({"47": "profile_1", "46": "profile_2", "45": "profile_3"})
        press("profile_2")
        assert wait(lambda: changes()["id"] == "panel-2") and app.profile == 2, "the MFD's switch chooses the panel in the editor"
        press("profile_1")
        assert wait(lambda: changes()["id"] == "ship") and app.profile == 1
        ask("POST", "/api/mfd/show", {"on": False})
        assert wait(lambda: not app.mirroring) and app.page.name == "SHIP" and app.panel_id == "ship"
        press("osb18")
        assert app.page.name == "MENU"
        app.on_input(("button", app.hw.buttons_for("osb2")[0], True))
        time.sleep(1.5)
        app.on_input(("button", app.hw.buttons_for("osb2")[0], False))
        assert app.panel_id == "panel-2" and app.page.name == "SHIP", "holding it in MENU puts it on 1"
        assert wait(lambda: changes()["switch"]["1"] == ["panel-2"]), "and the editor sees it"
        assert ask("POST", "/api/switch", {"position": "1", "was": ["ship"], "ids": ["panel-3"]})[0].status == 409, "never undone by mistake"
        assert ask("POST", "/api/switch", {"position": "1", "was": ["panel-2"], "ids": ["ship"], "open": "ship"})[0].status == 200
        assert wait(lambda: app.panel_id == "ship" and app.page.name == "SHIP"), "swapped back in the editor, and the MFD follows"
        assert app.pages["SHIP"].binds[11][0] == "WHEELS" and not sent
        assert ask("POST", "/api/mfd/show", {"on": True})[1] == {"mfd": "showing"}
        assert wait(lambda: app.mirroring)
        results["swapped"] = True
        editor.kill()                          # as if it had crashed
        assert wait(lambda: not app.mirroring), "the MFD goes back to normal"
        time.sleep(0.5)
        assert app.power.on and app.page.name in app.pages
        results["showed"] = True
    finally:
        editor.kill()
        editor.wait()


if CASE == "show on mfd":
    A.GameWatch = lambda: W.GameWatch(check=lambda: False, started=lambda: None)      # as if the game isn't running
    M.LOOK_S = 0.2
threading.Thread(target=look_after, name="test", daemon=True).start()
A.main(options)                  # the real thing, until look_after closes it
if "error" in results:
    raise results["error"]
assert results.get("ok"), results
app = apps[0]
assert type(app.gamelog) is gamelog.GameLog and app.hardware and not app.window_mode, "never a window on the main monitor"
assert {"game watch", "gamelog", "telemetry", "MFD screen", "mirror", "mirror buttons"} <= results["threads"], results["threads"]
assert results["tray"] and results["pid"] == str(os.getpid()) and not (folder / "scmfd.pid").exists()
expect_on = results["ready"] or CASE in ("by hand", "by hand, no screen", "new setup", "show on mfd")
assert results["on"] == expect_on, (CASE, results["ready"])
power = [v for c, v in results["commands"] if c == S.POWER]
if CASE == "show on mfd":
    assert results["showed"] and results["swapped"] and power[0] == S.OFF and S.ON in power
else:
    # (if Star Citizen really is running and still loading, the MFD starts off and turns on when its menu is up)
    allowed = {S.ON, S.OFF} if results["ready"] else {S.ON if expect_on else S.OFF}
    assert power and power[-1] == (S.ON if expect_on else S.OFF) and set(power) <= allowed, (power, "always sent, even if it says so already")
    # your usual level, or its lowest step while the game isn't the window in front (one of the effects)
    level = L.percent_to_level(min(app.lights, A.LIGHT_STEP) if results["dimmed"] == 1 else app.lights)
    assert results["dimmed"] in (0, 1) and results["writes"][-1] == L.report(level if expect_on else 0), results["dimmed"]
assert (app.mon is mfd) == connected
if CASE == "by hand, no screen":       # it waits in the tray, and says why
    assert results["notices"] == [A.NO_SCREEN_NOTICE] and results["status"] == "Waiting for the MFD's screen", results
else:
    assert not results["notices"] and (results["status"] == "Waiting for the MFD's screen") == (not connected), results
assert FakeDdc.v[S.POWER] == S.ON, "closing leaves the screen on"
assert not app.tray._thread.is_alive() and not sent
assert not problems, problems
saved = json.loads((folder / "config.json").read_text(encoding="utf-8"))
assert "buttons" not in saved["sc_keys"] and "colors" not in saved
assert json.loads((folder / "switch.json").read_text())["positions"] == {"1": ["ship"], "2": ["panel-2"], "3": ["panel-3"]}
assert sorted(f.name for f in (folder / "panels").iterdir()) == ["panel-2.json", "panel-3.json", "ship.json"]
assert "stopped" in (folder / "scmfd.log").read_text(encoding="utf-8")
if CASE == "new setup":       # the example panel, keys and all
    assert not app.pages["SHIP"].unset and app.pages["SHIP"].binds[15][2] == "DOORS" and app.pages["SHIP"].binds[15][3]
else:
    assert app.pages["SHIP"].binds[15][3] == "ralt+d"
assert {f: f.read_bytes() for f in real_files} == real_files, "your own setup isn't touched"
print(f"started, ran and closed cleanly: {CASE}, screen {'connected' if connected else 'missing'}, MFD {'on' if expect_on else 'off'}")
sys.stdout.flush()
os._exit(0)            # the log and telemetry threads never stop by themselves
