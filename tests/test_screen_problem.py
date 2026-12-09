"""When Windows stops the MFD's screen (DisplayLink's driver crashed), the app notices and says what brings it back: once
in a notification, and in the tray icon's line and the Setup list until the screen is back. With stand-ins for the
screen, the lights, the tray icon and Windows' answer: no keys are sent."""
import os
import pathlib
import sys
import types

os.environ["SDL_VIDEODRIVER"] = "dummy"
APP = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(APP))
import scmfd.app as A  # noqa: E402
from scmfd import config, keys, pages, panel as P, winmon  # noqa: E402
from scmfd.power import PowerRules  # noqa: E402


def never(*args, **kwargs):
    raise SystemExit("FAILED: tried to send a real key")


keys._key_event = keys.KeySender.__init__ = never

# ================================================================ which device is the MFD's screen
SCREEN = r"USB\VID_17E9&PID_FF00&MI_00\A&1B14178&1&0000"
DOCK = r"USB\VID_17E9&PID_4301&MI_00\7&2A1&0&0000"
GPU = r"PCI\VEN_10DE&DEV_2684&SUBSYS_16F410DE&REV_A1\4&D0BDF66&0&0009"
assert winmon.screen_problem([(SCREEN, "WINWING USB 3.0 Display1", 10)]) == 10, "stopped: Windows' code for it"
assert winmon.screen_problem([(SCREEN, "WINWING USB 3.0 Display1", 0)]) is None, "working"
assert winmon.screen_problem([]) is None, "not plugged in, or Windows won't say"
assert winmon.screen_problem([(DOCK, "DisplayLink USB Device", 10), (GPU, "NVIDIA GeForce RTX 4090", 43)]) is None, \
    "another DisplayLink display, or the graphics card, isn't the MFD's screen"
assert winmon.screen_problem([(GPU, "NVIDIA GeForce RTX 4090", 0), (SCREEN, "winwing usb 3.0 display1", -1)]) == -1
devices = winmon.display_devices()          # this PC's own, as Device Manager lists them (none on a server)
assert isinstance(devices, list) and all(isinstance(i, str) and isinstance(n, str) and isinstance(p, int) for i, n, p in devices)
print(f"which device: only the WINWING DisplayLink screen counts ({len(devices)} display adapters on this PC)")


# ================================================================ the MFD app
class Device:
    lit, backlight, backlight_max = True, None, 9

    def set(self, *a):
        pass

    def refresh(self):
        pass


class Tray:
    def __init__(self):
        self.notices, self.tips = [], []

    def notify(self, title, text):
        self.notices.append((title, text))

    def show(self, tip, items, lit):
        self.tips.append(tip)

    poll = staticmethod(lambda: [])
    close = staticmethod(lambda: None)


A.save_config = pages.save_config = lambda cfg: None
A.save_state = lambda state: None
pages.keys.foreground_exe = lambda: "starcitizen.exe"
cfg = config._merge(config.DEFAULTS, {"gamelog": {"enabled": False}, "telemetry": {"enabled": False}, "hangar": {"enabled": False}})
P.apply(P.starter(), cfg)
app = A.App(types.SimpleNamespace(snapshot="x", window=False, map=False, list=False, verbose=False, editor=True), cfg=cfg,
            keys=types.SimpleNamespace(send=never, hold=never, release=lambda: None, close=lambda **k: None))
app.start()
now = [1000.0]
app.clock = lambda: now[0]
app.check_monitor = lambda: None
app.hardware, app.mon = True, None
app.game_watch = types.SimpleNamespace(running=False, session=0, started_at=None, seen_at=None)
app.mfd_screen, app.mfd_lights, app.mirror, app.tray = Device(), Device(), None, Tray()
app.power = PowerRules(auto=True, now=now[0], awake=True)
said = {"problem": None}
winmon.screen_problem = lambda devices=None: said["problem"]


def step(secs):
    for _ in range(max(1, round(secs / 0.05))):
        now[0] += 0.05
        app.update(0.05)


step(4)
assert not app.tray.notices and app._status() == "Waiting for the MFD's screen", "missing, with no problem: just waiting"
assert app._setup_state()["mfd"]["screen"] is False and app._setup_state()["mfd"]["screen_stopped"] is False

said["problem"] = 10                         # DisplayLink's driver crashed
step(4)
assert app.tray.notices == [A.SCREEN_STOPPED_NOTICE], app.tray.notices
assert app._status() == A.SCREEN_STOPPED_STATUS and len("SC MFD - " + A.SCREEN_STOPPED_STATUS) <= 127
assert app._setup_state()["mfd"]["screen_stopped"] is True
step(30)
assert len(app.tray.notices) == 1, "said once, not every few seconds"
title, text = A.SCREEN_STOPPED_NOTICE
assert len(title) <= 63 and len(text) <= 255 and "unplug" in text.lower() and "restart the pc" in text.lower()

said["problem"] = 0 or None                  # unplugged and plugged back in: Windows starts it again
app.mon = winmon.Monitor("\\\\.\\TEST", 0, 1440, 768, 1024, False, 1)
step(4)
assert app._screen_problem is None and app._status() != A.SCREEN_STOPPED_STATUS
assert app._setup_state()["mfd"] == {**app._setup_state()["mfd"], "screen": True, "screen_stopped": False}

asked = []
winmon.screen_problem = lambda devices=None: asked.append(1) or 10
step(10)
assert not asked and app._screen_problem is None, "while the screen is there, Windows isn't asked"

app.mon = None                               # it stops again later: said again
step(4)
assert len(app.tray.notices) == 2 and app._screen_problem == 10

# started by hand without the screen, and the driver has already failed: this says more than "isn't connected"
app.tray.notices.clear()
app._screen_problem, app._no_screen_notice_at = None, app.t + A.NO_SCREEN_NOTICE_S
step(A.NO_SCREEN_NOTICE_S + 1)
assert app.tray.notices == [A.SCREEN_STOPPED_NOTICE], app.tray.notices

# a preview window has no MFD: Windows is never asked
app.hardware, app._screen_problem = False, None
asked.clear()
step(10)
assert not asked and app._screen_problem is None
print("the MFD app: a stopped screen is said once, shown in the tray and the Setup list, and cleared once it's back")
print("ALL OK")
