"""The MFD app's side of the editor's Settings tab: it uses the settings chosen there, checking each one, and tells the
editor what they are, with what it can check about your setup. With stand-ins for the editor link, the MFD, Windows'
settings and Task Scheduler: nothing real is changed, no keys are sent, and the real Game.log isn't read."""
import copy
import os
import pathlib
import sys
import tempfile
import threading
import time
import types

os.environ["SDL_VIDEODRIVER"] = "dummy"
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import scmfd.app as A  # noqa: E402
from scmfd import checks, config, gamelog as G, keys as K, pages, panel as P  # noqa: E402


def never(*args, **kwargs):
    raise SystemExit("FAILED: tried to send a real key")


K._key_event = K.KeySender.__init__ = never
saved = []
A.save_config = lambda cfg: saved.append(copy.deepcopy(cfg))
A.save_state = pages.save_config = lambda *a: None
windows = {"telemetry": False, "startup": False}
real_checks = (checks.telemetry_enabled, checks.turn_on_telemetry)     # (tested on their own at the end)
changed = []
A.checks.telemetry_enabled = lambda: windows["telemetry"]
A.checks.turn_on_telemetry = lambda: changed.append("telemetry") or windows.__setitem__("telemetry", True) or True
A.startup.is_on = lambda: windows["startup"]
A.startup.turn_on = lambda: changed.append("startup on") or windows.__setitem__("startup", True) or True
A.startup.turn_off = lambda: changed.append("startup off") or windows.__setitem__("startup", False) or True


class FakeGameLog:
    made = []

    def __init__(self, path=""):
        self.configured, self.path, self.running, self.used, self.started = path, None, False, [], 0
        FakeGameLog.made.append(self)

    def use(self, path):
        self.used.append(path)

    def start(self):
        self.started += 1

    def state(self):
        return G.GameLogState().snapshot()


A.GameLog = FakeGameLog


class FakeMirror:
    """Stands in for the link to the editor."""
    def __init__(self):
        self.wanted, self.sent, self.connected, self.found = [], [], True, 1

    def commands(self):
        out, self.wanted = self.wanted, []
        return out

    def settings(self, state):
        self.sent.append(copy.deepcopy(state))


cfg = config._merge(config.DEFAULTS, {"gamelog": {"enabled": False}, "telemetry": {"enabled": False},
                                      "hangar": {"enabled": False}})
P.apply(P.starter(), cfg)
app = A.App(types.SimpleNamespace(snapshot="x", window=False, map=False, list=False, verbose=False), cfg=cfg,
            keys=types.SimpleNamespace(send=lambda k: None, hold=lambda *a, **k: None, release=lambda: None, close=lambda **k: None))
app.start()
now = [1000.0]
app.clock = lambda: now[0]
mirror = app.mirror = FakeMirror()


def ask(*commands, secs=0.6):
    """Choose things in the Settings tab, and give the app time to use them and say so."""
    mirror.wanted += commands
    now[0] += secs
    app._update_settings()


def wait(check, secs=3.0):
    end = time.monotonic() + secs
    while time.monotonic() < end:
        if check():
            return True
        time.sleep(0.02)
    return False


# ================================================================ what it tells the editor
ask()
assert len(mirror.sent) == 1
tab = mirror.sent[-1]
assert tab["auto"] is False and tab["off_after"] == 1 and tab["wake"] == 1, "(without the MFD, it doesn't follow the game)"
assert tab["flash"] == 50 and tab["flash_choices"] == [0, 25, 50, 75, 100] and tab["lights"] == 50
assert tab["sound"] == "off" and tab["volume"] == 50 and tab["animation"] is True and tab["startup"] is False, \
    "(a snapshot never makes sounds)"
assert cfg["sounds"]["style"] == "tick", "though the setting is still the avionics tick"
assert tab["backlight"] is None and tab["backlight_levels"] == [], "no screen"
assert tab["gamelog"] == {"chosen": "", "reading": "", "problem": ""}
assert tab["telemetry"] == {"windows": False, "note": "", "live": False, "status": "OFF"}
assert tab["mfd"] == {"controls": False, "screen": False, "screen_stopped": False, "mapped": True, "calibrated": True}, "mapped and calibrated already"
ask()
ask()
assert len(mirror.sent) == 1, "only when something has changed..."
now[0] += A.SETTINGS_RESEND_S
app._update_settings()
assert len(mirror.sent) == 2, "...or every few seconds anyway"
mirror.found = 2
ask()
assert len(mirror.sent) == 3, "and straight away to an editor that has just opened"
mirror.connected = False
ask("flash:75")
assert app.alert_flash == 75 and len(mirror.sent) == 3, "it still uses what was chosen, but there's nobody to tell"
mirror.connected = True
ask()
assert mirror.sent[-1]["flash"] == 75
print("it tells the editor its settings when they change, every few seconds, and when an editor opens")

# ================================================================ using what's chosen
saved.clear()
ask("auto:on", "off_after:15", "wake:10", "lights:75", "flash:100", "animation:off", "sound:chirp", "sound-volume:25")
tab = mirror.sent[-1]
assert (tab["auto"], tab["off_after"], tab["wake"], tab["lights"], tab["flash"], tab["animation"], tab["sound"], tab["volume"]) == \
    (True, 15, 10, 75, 100, False, "chirp", 25), tab
assert app.power.auto and app.power.off_after_min == 15 and app.power.wake_min == 10 and app.lights == 75
last = saved[-1]
assert last["power"]["off_after_min"] == 15 and last["power"]["wake_min"] == 10 and last["alert_lights"]["flash"] == 100
assert last["startup_animation"]["enabled"] is False and last["sounds"] == {"style": "chirp", "volume": 25}, "and saved"
ask("auto:off", "animation:on")
assert not app.power.auto and app.cfg["startup_animation"]["enabled"] is True
ask("off_after:1440", "wake:1")
assert (app.power.off_after_min, app.power.wake_min) == (1440, 1)
assert 1440 in mirror.sent[-1]["off_after_choices"] and 1 in mirror.sent[-1]["wake_choices"]
ask("startup:on")
assert wait(lambda: windows["startup"]) and changed == ["startup on"]
ask()
assert wait(lambda: (ask() or True) and mirror.sent[-1]["startup"] is True)
ask("startup:off")
assert wait(lambda: not windows["startup"]) and changed == ["startup on", "startup off"]
app.mfd_screen = types.SimpleNamespace(backlight=4, backlight_max=9)
ask("backlight:7")
assert app.backlight == 7 and mirror.sent[-1]["backlight"] == 7 and len(mirror.sent[-1]["backlight_levels"]) == 9
print("the Settings tab's choices are used and saved: power, lights, flash, animation, sounds, Start with Windows, backlight")

# ---- the corner clock: 12 or 24 hours
assert config.DEFAULTS["display"]["clock"] == "12h" and app.settings_state()["clock"] == "12h", "12-hour unless you choose 24"
assert [c[0] for c in app.settings_state()["clocks"]] == ["12h", "24h"]
assert A.editor_may_ask("clock:24h") and A.editor_may_ask("clock:12h")
app.on_tray("clock:24h")
assert saved[-1]["display"]["clock"] == "24h" and app.clock_style == "24h" and app.settings_state()["clock"] == "24h"
count = len(saved)
for junk in ("clock:", "clock:24", "clock:12H", "clock:utc", "clock"):
    app.on_tray(junk)
assert len(saved) == count and app.clock_style == "24h", "anything else changes nothing"
app.on_tray("clock:12h")
assert saved[-1]["display"]["clock"] == "12h" and app.clock_style == "12h"
app.cfg["display"]["clock"] = "nonsense"
assert app.clock_style == "12h", "and a config.json with something else in it is 12-hour"
app.cfg["display"]["clock"] = "12h"
assert P.backup_commands({"clock": "24h"}) == ["clock:24h"] and "clock" in P.BACKUP_SETTINGS
print("the clock: 12-hour or 24-hour, chosen in the Settings tab, saved, and kept in a backup")

# ---- the ship list: you choose whether it's used, and whether the app looks for a newer one
ships = app.settings_state()["ships"]
assert ships["use"] is True and ships["update"] is True and ships["count"] >= 100 and ships["made"], ships
assert not app.ship_list.network and app.ship_list._thread is None, "here, as in any preview, it never uses the internet"
assert app.ship_list.find("ANVL_Arrow_200000439556") is not None
for command in ("ships:off", "ships-update:off", "ships:on", "ships-update:on"):
    assert A.editor_may_ask(command), command
app.on_tray("ships:off")
assert saved[-1]["ships"] == {"enabled": False, "update": True} and app.settings_state()["ships"]["use"] is False
assert app.ship_list.find("ANVL_Arrow_200000439556") is None, "switched off: every ship is simply unknown, and named as before"
app.on_tray("ships-update:off")
assert saved[-1]["ships"] == {"enabled": False, "update": False} and app.settings_state()["ships"]["update"] is False
for junk in ("ships:", "ships:maybe", "ships-update:1"):
    app.on_tray(junk)
assert app.cfg["ships"] == {"enabled": False, "update": False}
app.on_tray("ships:on")
app.on_tray("ships-update:on")
assert app.cfg["ships"] == {"enabled": True, "update": True} and app.ship_list.find("ANVL_Arrow_200000439556") is not None
print("the ship list: used or not, and kept up to date or not, as you choose")

# ---- the exec hangar's timings: downloaded from exec.xyxyll.com, or not, as you choose
assert app.settings_state()["hangar"] is None, "(no hangar widget data here: it's switched off for this test)"
app.hangar = A.HangarStatus(network=False)
hangar_tab = app.settings_state()["hangar"]
assert hangar_tab["update"] is True and hangar_tab["patch"] and set(hangar_tab) == {"update", "patch", "updated", "checked", "problem"}
assert A.editor_may_ask("hangar-update:off") and A.editor_may_ask("hangar-update:on")
app.on_tray("hangar-update:off")
assert saved[-1]["hangar"]["update"] is False and app.settings_state()["hangar"]["update"] is False
count = len(saved)
for junk in ("hangar-update:", "hangar-update:maybe", "hangar-update:1", "hangar-update:ON"):
    app.on_tray(junk)
assert len(saved) == count and app.cfg["hangar"]["update"] is False, "anything else changes nothing"
app.on_tray("hangar-update:on")
assert saved[-1]["hangar"]["update"] is True and not app.hangar.network and not app.hangar._running, \
    "saved, but here, as in any preview, nothing is downloaded"
app.hangar = None
assert config.DEFAULTS["hangar"]["update"] is True
print("the exec hangar: its timings are downloaded or not, as you choose")

# ================================================================ odd ones never change anything, or stop the app
before = mirror.sent[-1]
junk = ["auto:maybe", "auto:ON", "off_after:0", "off_after:1441", "off_after:abc", "off_after:", "off_after:-5", "off_after:5.5",
        "off_after:99999999999999999999", "wake:0", "wake:x", "lights:101", "lights:-1", "lights:", "flash:30", "flash:",
        "backlight:0", "backlight:10", "backlight:", "animation:maybe", "sound:../../x", "sound-volume:30", "startup:yes",
        "exit", "restart", "toggle", "editor", "session-end", "alert-test:both", "nope:1", "", ":", "flash"]
ask(*junk)
time.sleep(0.3)
assert app.running and mirror.sent[-1] == before and changed == ["startup on", "startup off"], "nothing changed"
assert app.page is not None and not app.crt.active
print(f"{len(junk)} odd ones: nothing changes, nothing stops the app, and exit, restart and the screen can't be reached")

# ================================================================ Game.log
with tempfile.TemporaryDirectory() as tmp:
    tmp = pathlib.Path(tmp)
    live = tmp / "Star Citizen" / "LIVE"
    live.mkdir(parents=True)
    (live / "Game.log").write_text("made up", encoding="utf-8")
    (tmp / "notes.txt").write_text("x", encoding="utf-8")
    assert app.gamelog is None
    for bad in (str(tmp / "nope" / "Game.log"), "Game.log", str(tmp / "notes.txt"), str(tmp), "relative\\LIVE"):
        ask(f"gamelog:{bad}")
        assert mirror.sent[-1]["gamelog"]["problem"] and app.gamelog is None and app.cfg["gamelog"]["path"] == "", bad
    ask(f"gamelog:{live}")
    made = FakeGameLog.made[-1]
    assert app.gamelog is made and made.configured == str(live / "Game.log") and made.started == 1, "a folder with it in"
    assert app.cfg["gamelog"] == dict(app.cfg["gamelog"], path=str(live / "Game.log"), enabled=True)
    assert saved[-1]["gamelog"]["path"] == str(live / "Game.log") and mirror.sent[-1]["gamelog"]["problem"] == ""
    assert mirror.sent[-1]["gamelog"]["chosen"] == str(live / "Game.log")
    ask(f'gamelog: "{live / "Game.log"}" ')
    assert made.used == [str(live / "Game.log")] and len(FakeGameLog.made) == 1, "quotes and spaces don't matter"
    made.path = str(live / "Game.log")
    ask()
    assert mirror.sent[-1]["gamelog"]["reading"] == str(live / "Game.log")
    ask("gamelog:")
    assert made.used[-1] == "" and app.cfg["gamelog"]["path"] == "" and mirror.sent[-1]["gamelog"]["chosen"] == "", "find it by itself"
print("Game.log: a file or a folder with it in, never something that isn't there, and back to finding it by itself")

# the reader changes files itself, at its next look, and never reads the real Game.log here
G.running_sc_exe, G._find_installed_log = (lambda: None), (lambda: None)
with tempfile.TemporaryDirectory() as tmp:
    one, two = pathlib.Path(tmp) / "one.log", pathlib.Path(tmp) / "Game.log"
    one.write_text("", encoding="utf-8")
    two.write_text("", encoding="utf-8")
    reader = G.GameLog(str(one))
    reader.poll()
    assert reader.path == str(one)
    reader.use(str(two))
    assert reader.path == str(one), "not until its next look"
    reader.poll()
    assert reader.path == str(two)
    reader.use("")
    reader.poll()
    assert reader.path is None and reader.configured == "", "finding it by itself: nothing here"
print("the Game.log reader changes files at its next look")

# ================================================================ telemetry
ask()
assert mirror.sent[-1]["telemetry"]["windows"] is False
ask("telemetry-on")
assert wait(lambda: changed[-1:] == ["telemetry"])
assert wait(lambda: (ask() or True) and mirror.sent[-1]["telemetry"]["windows"] is True)
assert "Restart the RSI Launcher" in mirror.sent[-1]["telemetry"]["note"]
A.checks.turn_on_telemetry = lambda: False
windows["telemetry"] = False
ask("telemetry-on")
assert wait(lambda: (ask() or True) and "didn't allow" in mirror.sent[-1]["telemetry"]["note"])
app.game_tlm, app.tel.live = types.SimpleNamespace(status="LIVE"), True
ask()
assert mirror.sent[-1]["telemetry"]["status"] == "LIVE" and mirror.sent[-1]["telemetry"]["live"] is True
print("telemetry: whether it's switched on in Windows, switching it on, and whether ship data is arriving")


# ---- checks.py, with a stand-in for Windows' registry
class FakeKey:
    def __init__(self, store):
        self.store = store

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class FakeReg:
    HKEY_CURRENT_USER, HKEY_LOCAL_MACHINE, KEY_SET_VALUE, REG_SZ = "HKCU", "HKLM", 2, 1

    def __init__(self):
        self.keys = {("HKCU", checks.USER_KEY): {}, ("HKLM", checks.SYSTEM_KEY): {}}
        self.written = []

    def OpenKey(self, root, key, *_):
        if (root, key) not in self.keys:
            raise FileNotFoundError(key)
        return FakeKey(self.keys[(root, key)])

    def QueryValueEx(self, k, name):
        if name not in k.store:
            raise FileNotFoundError(name)
        return k.store[name], 1

    def SetValueEx(self, k, name, _, kind, value):
        assert kind == self.REG_SZ
        self.written.append((name, value))
        k.store[name] = value


checks.telemetry_enabled, checks.turn_on_telemetry = real_checks
reg = FakeReg()
told = []
checks._reg, checks._broadcast = (lambda: reg), (lambda: told.append(1))
user, system = reg.keys[("HKCU", checks.USER_KEY)], reg.keys[("HKLM", checks.SYSTEM_KEY)]
assert checks.telemetry_enabled() is False, "neither"
system["GRPC_CLIENT_SERVER_ENABLED"] = "true"
assert checks.telemetry_enabled() is True, "the PC's"
user["GRPC_CLIENT_SERVER_ENABLED"] = "false"
assert checks.telemetry_enabled() is False, "yours wins"
user["GRPC_CLIENT_SERVER_ENABLED"] = " TRUE "
assert checks.telemetry_enabled() is True
del user["GRPC_CLIENT_SERVER_ENABLED"], system["GRPC_CLIENT_SERVER_ENABLED"]
assert checks.turn_on_telemetry() is True and reg.written == [("GRPC_CLIENT_SERVER_ENABLED", "true")] and told == [1]
assert checks.telemetry_enabled() is True and "GRPC_CLIENT_SERVER_ENABLED" not in system, "only for you, never the whole PC"
reg.keys.pop(("HKCU", checks.USER_KEY))
assert checks.turn_on_telemetry() is False, "it says when it couldn't"
checks._broadcast = lambda: (_ for _ in ()).throw(OSError("busy"))
reg.keys[("HKCU", checks.USER_KEY)] = {}
assert checks.turn_on_telemetry() is True, "it's switched on even if other programs can't be told yet"
print("checks: telemetry in Windows, yours winning over the PC's, and switching it on only for you")
print("ALL OK")
