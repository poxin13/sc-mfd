"""Which controller and which screen count as the MFD's. Uses stand-ins: no real controllers or monitors."""
import os
import pathlib
import sys
import types

os.environ["SDL_VIDEODRIVER"] = "dummy"
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import pygame  # noqa: E402

from scmfd import config, hw  # noqa: E402


class Joy:
    """Stands in for a game controller."""
    def __init__(self, name, vid, pid, iid):
        self.name, self.vid, self.pid, self.iid = name, vid, pid, iid

    def get_guid(self):          # as SDL writes it: the IDs' low bytes first
        v, p = f"{self.vid:04x}", f"{self.pid:04x}"
        return "03000000" + v[2:] + v[:2] + "0000" + p[2:] + p[:2] + "000000000000"

    def get_name(self):
        return self.name

    def get_instance_id(self):
        return self.iid

    def get_numbuttons(self):
        return 50

    def get_numaxes(self):
        return 0


OTHER = Joy("F16 MFD 1", 0x044F, 0xB351, 10)                   # another maker's MFD
OTHER_2 = Joy("F16 MFD 2", 0x044F, 0xB352, 11)
OURS = Joy("WINCTRL CarrierAce MFD 1.0", 0x4098, 0xBEE0, 20)
STICK = Joy("VKB Gladiator", 0x231D, 0x0200, 30)
assert hw.vidpid(OURS) == (0x4098, 0xBEE0) and hw.vidpid(OTHER) == (0x044F, 0xB351)


def plug_in(manager, *joys):
    """Windows lists these controllers, in this order. Returns what the app is told."""
    told = []
    for joy in joys:
        pygame.joystick.Joystick = lambda index, joy=joy: joy
        told += manager.process(types.SimpleNamespace(type=pygame.JOYDEVICEADDED, device_index=0))
    return told


def unplug(manager, joy):
    return manager.process(types.SimpleNamespace(type=pygame.JOYDEVICEREMOVED, instance_id=joy.iid))


def settle(manager):
    """Long enough for the switches that are already on to count as state, not presses."""
    if manager._settle_until is not None:
        manager._settle_until = 0.0
    return manager.poll()


def press(manager, joy, button=0):
    return manager.process(types.SimpleNamespace(type=pygame.JOYBUTTONDOWN, instance_id=joy.iid, button=button))


def new():
    return hw.InputManager(config._merge(config.DEFAULTS, {}))


# ---- the MFD's buttons
m = new()
assert plug_in(m, OTHER, STICK, OURS) == [] and m.mfd is OURS, "the CarrierAce itself, even when another MFD is listed first"
assert settle(m) == [("connected",)]
assert press(m, OTHER) == [] and press(m, STICK) == [], "another controller's buttons never count as the MFD's"
assert press(m, OURS) == [("button", 0, True)] and m.button_action(0) == "osb1"

m = new()
assert plug_in(m, OURS, OTHER) == [] and m.mfd is OURS and settle(m) == [("connected",)], "and when it's listed first"
assert press(m, OTHER) == [] and press(m, OURS, 2) == [("button", 2, True)]

m = new()
plug_in(m, OTHER)
assert m.mfd is OTHER and settle(m) == [("connected",)], "a controller that's only named like one is used, if that's all there is"
assert plug_in(m, OURS) == [("disconnected",)] and m.mfd is OURS, "until the CarrierAce is plugged in: then it takes over"
assert press(m, OURS) == [], "its switches that are already on aren't presses"
assert settle(m) == [("connected",)] and press(m, OTHER) == [] and press(m, OURS) == [("button", 0, True)]

m = new()
plug_in(m, OTHER)
assert plug_in(m, OURS) == [] and m.mfd is OURS and settle(m) == [("connected",)], "taking over before the first was announced: one connection"

m = new()
plug_in(m, OTHER, OTHER_2)
assert m.mfd is OTHER, "of two that are only named like one, the first stays"
assert settle(m) == [("connected",)] and plug_in(m, STICK) == [] and m.mfd is OTHER

m = new()
plug_in(m, OTHER, OURS, OTHER_2)
settle(m)
assert unplug(m, STICK) == [] and unplug(m, OTHER) == [] and m.mfd is OURS, "unplugging another controller changes nothing"
assert unplug(m, OURS) == [("disconnected",)] and m.mfd is OTHER_2, "unplugged: the next best one"
assert settle(m) == [("connected",)]
plug_in(m, OTHER)
assert m.mfd is OTHER_2
assert plug_in(m, OURS) == [("disconnected",)] and m.mfd is OURS, "and it takes over again when it's back"

m = new()
plug_in(m, STICK)
assert m.mfd is None and settle(m) == [] and press(m, STICK) == [], "a joystick is never the MFD"
print("the MFD's buttons: the CarrierAce itself whenever it's connected, whatever else is named like an MFD")

# ---- the MFD's screen
from scmfd import winmon  # noqa: E402

MAIN = winmon.Monitor("\\\\.\\DISPLAY1", 0, 0, 3440, 1440, True)
SECOND = winmon.Monitor("\\\\.\\DISPLAY2", 3440, 0, 2560, 1440, False)
SMALL = winmon.Monitor("\\\\.\\DISPLAY3", -1280, 0, 1280, 720, False)
SCREEN = winmon.Monitor("\\\\.\\DISPLAY5", 0, 1440, 768, 1024, False)
SIDEWAYS = winmon.Monitor("\\\\.\\DISPLAY5", 0, 1440, 1024, 768, False)
assert winmon.pick_monitor([MAIN, SECOND, SCREEN, SMALL]) is SCREEN and winmon.pick_monitor([SCREEN, MAIN], "auto") is SCREEN
assert winmon.pick_monitor([MAIN, SIDEWAYS]) is SIDEWAYS, "turned on its side, it's still the MFD's"
assert winmon.pick_monitor([MAIN]) is None and winmon.pick_monitor([]) is None
assert winmon.pick_monitor([MAIN, SECOND]) is None, "another monitor of yours is never taken for the MFD's screen"
assert winmon.pick_monitor([MAIN, SECOND, SMALL]) is None, "not even the smallest one"
assert winmon.pick_monitor([winmon.Monitor("\\\\.\\DISPLAY1", 0, 0, 768, 1024, True)]) is None, "nor the main monitor, whatever its size"
assert winmon.pick_monitor([MAIN, SECOND, SCREEN], "\\\\.\\display2") is SECOND, "one you name in config.json is used as it is"
assert winmon.pick_monitor([MAIN, SECOND], "\\\\.\\DISPLAY9") is None and winmon.pick_monitor([MAIN, SECOND], 1) is SECOND
print("the MFD's screen: only a 768 x 1024 screen that isn't your main monitor, unless you name another one")
