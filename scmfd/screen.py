"""The MFD screen's own power and backlight, using the monitor commands (DDC/CI) it supports.

Only the 768x1024 MFD screen is ever controlled, never the main monitor. Tested on 2026-11-30: "off"
makes the screen completely dark, Windows still treats it as connected, and "on" wakes it again.

From a command line (used by screen-on.bat / screen-off.bat):  python -m scmfd.screen on|off|status
"""
import ctypes
import logging
import sys
import time

from . import winmon
from .latest import Latest

IS_WIN = sys.platform == "win32"
if IS_WIN:
    from ctypes import wintypes

log = logging.getLogger("scmfd.screen")

POWER, BACKLIGHT = 0xD6, 0x10     # monitor command codes (VCP)
# Off is 4, the standby kind that can be woken by a command. Never use 5: it works like the monitor's
# own power button, so waking it could mean unplugging its USB cable.
ON, OFF = 1, 4


class ScreenError(Exception):
    """The MFD screen isn't there, or doesn't answer."""


def find_screen(setting="auto"):
    """The MFD screen, or None. Anything that isn't a small second screen is refused."""
    mon = winmon.pick_monitor(winmon.list_monitors(), setting)
    return mon if mon is not None and winmon.is_mfd_size(mon) else None


class Ddc:
    """Connection to the MFD screen. Open it fresh each time (with Ddc() as d): a handle kept from
    before the screen was unplugged, or the PC slept, stops working."""

    def __init__(self, setting="auto"):
        self._setting = setting
        self._monitors = None

    def __enter__(self):
        if not IS_WIN:
            raise ScreenError("only works on Windows")

        class PhysicalMonitor(ctypes.Structure):
            _fields_ = [("handle", wintypes.HANDLE), ("description", wintypes.WCHAR * 128)]

        mon = find_screen(self._setting)
        if mon is None:
            raise ScreenError("the MFD screen isn't connected")
        d = self._dll = ctypes.WinDLL("dxva2", use_last_error=True)
        ptr = ctypes.POINTER
        d.GetNumberOfPhysicalMonitorsFromHMONITOR.argtypes = [wintypes.HMONITOR, ptr(wintypes.DWORD)]
        d.GetPhysicalMonitorsFromHMONITOR.argtypes = [wintypes.HMONITOR, wintypes.DWORD, ctypes.c_void_p]
        d.DestroyPhysicalMonitors.argtypes = [wintypes.DWORD, ctypes.c_void_p]
        d.GetVCPFeatureAndVCPFeatureReply.argtypes = [wintypes.HANDLE, ctypes.c_ubyte, ctypes.c_void_p,
                                                      ptr(wintypes.DWORD), ptr(wintypes.DWORD)]
        d.SetVCPFeature.argtypes = [wintypes.HANDLE, ctypes.c_ubyte, wintypes.DWORD]
        count = wintypes.DWORD()
        if not d.GetNumberOfPhysicalMonitorsFromHMONITOR(mon.handle, ctypes.byref(count)) or count.value != 1:
            raise ScreenError(f"expected one monitor behind the MFD screen, found {count.value}")
        monitors = (PhysicalMonitor * 1)()
        if not d.GetPhysicalMonitorsFromHMONITOR(mon.handle, 1, monitors):
            raise ScreenError(f"can't open the MFD screen (error 0x{ctypes.get_last_error() & 0xFFFFFFFF:08X})")
        self._monitors = monitors
        return self

    def __exit__(self, *exc):
        if self._monitors is not None:
            self._dll.DestroyPhysicalMonitors(1, self._monitors)
            self._monitors = None

    def get(self, code):
        """(current, highest) value, or None if the screen doesn't answer."""
        cur, top = wintypes.DWORD(), wintypes.DWORD()
        ok = self._dll.GetVCPFeatureAndVCPFeatureReply(self._monitors[0].handle, code, None,
                                                       ctypes.byref(cur), ctypes.byref(top))
        return (cur.value, top.value) if ok else None

    def set(self, code, value):
        return bool(self._dll.SetVCPFeature(self._monitors[0].handle, code, value))


class Screen:
    """Turns the MFD screen on and off and sets its backlight, on a worker thread (each command
    takes up to a second)."""
    SETTLE_S = 0.5       # give the screen a moment before asking what it did

    def __init__(self, setting="auto", connect=None):
        self._connect = connect or (lambda: Ddc(setting))
        self.on = None              # what the screen last reported, None = not known yet
        self.backlight = None       # its backlight level, and the highest it accepts
        self.backlight_max = None
        self._refreshes = 0
        self._sent = None           # (power setting, refresh count) last sent and confirmed
        self._worker = Latest("MFD screen", self._apply)

    def set(self, on, backlight=None):
        """backlight: None leaves it as it is."""
        self._worker.set((bool(on), backlight))

    @property
    def lit(self):
        """It says it's on, and nothing is still being sent. (Just after a quick off and on, it's last
        known to be on, but it's really about to go dark for a moment.)"""
        return self.on is True and self._worker.settled

    def refresh(self):
        """Send the settings again, even if the screen says nothing has changed."""
        self._refreshes += 1
        self._worker.refresh()

    def close(self, on=None, backlight=None, timeout=4.0):
        """on=True: wake the screen before stopping, so it's never left dark with nothing to wake it."""
        if on is None:
            return self._worker.close(timeout=timeout)
        return self._worker.close((bool(on), backlight), timeout)

    def _apply(self, want):
        on, backlight = want
        target = ON if on else OFF
        wanted = (target, self._refreshes)
        try:
            with self._connect() as screen:
                if self._sent != wanted:
                    # Send it whatever the screen says. After the PC restarts, it can still say it's off
                    # (its old setting) while its backlight is on. Seen on 2026-11-30: sending off again
                    # turned the backlight off.
                    said = screen.get(POWER)
                    if said is None:
                        return False
                    self._sent = None
                    if not screen.set(POWER, target):
                        return False
                    time.sleep(self.SETTLE_S)
                    now = screen.get(POWER)
                    if now is None or now[0] != target:
                        return False
                    self._sent = wanted
                    if self.on != on:
                        log.info("MFD screen turned %s%s", "on" if on else "off",
                                 " (it already said it was)" if said[0] == target else "")
                self.on = on
                if not on:
                    return True
                level = screen.get(BACKLIGHT)
                if level is not None and backlight is not None and backlight != level[0]:
                    if not screen.set(BACKLIGHT, max(0, min(level[1], backlight))):
                        return False
                    time.sleep(self.SETTLE_S)
                    level = screen.get(BACKLIGHT)
                if level is not None:
                    self.backlight, self.backlight_max = level
                return True
        except ScreenError:
            return False


def main(argv=None):
    from .config import load_config, load_state
    from .lights import Lights, percent_to_level

    args = sys.argv[1:] if argv is None else argv
    what = args[0].lower() if args else "status"
    if what not in ("on", "off", "status"):
        print("use: on, off or status")
        return 2
    winmon.set_dpi_aware()
    cfg = load_config(write_back=False)
    setting = cfg["display"]["monitor"]
    if what == "status":
        try:
            with Ddc(setting) as d:
                power, level = d.get(POWER), d.get(BACKLIGHT)
            print("screen:", "not answering" if power is None else "on" if power[0] == ON else "off")
            print("backlight:", "not answering" if level is None else f"{level[0]} of {level[1]}")
            return 0
        except ScreenError as e:
            print("screen:", e)
            return 1
    on = what == "on"
    lights = Lights(cfg["device"])
    lights_ok = lights.close(percent_to_level(load_state().get("lights", 50)) if on else 0, timeout=3)
    screen_ok = False
    for attempt in range(6):
        screen_ok = Screen(setting).close(on, timeout=6)
        if screen_ok:
            break
        time.sleep(1.5)
    print(f"screen {what}:", "done" if screen_ok else "no answer - unplug the screen's USB cable and plug it back in")
    print(f"button lights {what}:", "done" if lights_ok else "the MFD's controls aren't connected")
    return 0 if screen_ok else 1


if __name__ == "__main__":
    sys.exit(main())
