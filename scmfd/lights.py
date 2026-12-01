"""Brightness of the MFD's button lights (one green backlight shared by every button).

WinWing doesn't document this. The command is 14 bytes: 02, the part ID (low byte first), 00 00 03 49,
the light's number, its level (0-255), then zeros. The part ID (0xBE0D) and light 0 come from SimAppPro's
own files for this MFD, and it was confirmed on the real MFD on 2026-11-30. The level can't be read back.
SimAppPro's "Panel backlighting" setting does the same thing, so it can override this while it's open.
"""
import ctypes
import logging
import sys

from .latest import Latest

IS_WIN = sys.platform == "win32"
if IS_WIN:
    from ctypes import wintypes

log = logging.getLogger("scmfd.lights")

VID, PID = 0x4098, 0xBEE0      # WINCTRL CarrierAce MFD: the only device this command is sent to
PART, LIGHT = 0xBE0D, 0


def percent_to_level(percent):
    try:
        return round(255 * max(0, min(100, int(percent))) / 100)
    except (TypeError, ValueError):
        return round(255 * 0.5)


def report(level):
    """The 14-byte command for a brightness level (0-255)."""
    if not 0 <= level <= 255:
        raise ValueError(f"light level must be 0-255, not {level}")
    return bytes([0x02, PART & 0xFF, PART >> 8, 0, 0, 0x03, 0x49, LIGHT, level, 0, 0, 0, 0, 0])


def _device_paths():
    """Windows device paths of every connected MFD (normally one)."""
    class Guid(ctypes.Structure):
        _fields_ = [("a", wintypes.DWORD), ("b", wintypes.WORD), ("c", wintypes.WORD), ("d", ctypes.c_ubyte * 8)]

    class Interface(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("guid", Guid), ("flags", wintypes.DWORD), ("reserved", ctypes.c_void_p)]

    setup = ctypes.WinDLL("setupapi", use_last_error=True)
    hid = ctypes.WinDLL("hid", use_last_error=True)
    ptr = ctypes.POINTER
    setup.SetupDiGetClassDevsW.restype = ctypes.c_void_p
    setup.SetupDiGetClassDevsW.argtypes = [ptr(Guid), wintypes.LPCWSTR, wintypes.HWND, wintypes.DWORD]
    setup.SetupDiEnumDeviceInterfaces.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ptr(Guid), wintypes.DWORD,
                                                  ptr(Interface)]
    setup.SetupDiGetDeviceInterfaceDetailW.argtypes = [ctypes.c_void_p, ptr(Interface), ctypes.c_void_p,
                                                       wintypes.DWORD, ptr(wintypes.DWORD), ctypes.c_void_p]
    setup.SetupDiDestroyDeviceInfoList.argtypes = [ctypes.c_void_p]
    guid = Guid()
    hid.HidD_GetHidGuid(ctypes.byref(guid))
    devices = setup.SetupDiGetClassDevsW(ctypes.byref(guid), None, None, 0x12)   # present, with an interface
    if devices in (None, ctypes.c_void_p(-1).value):
        return []
    paths, i = [], 0
    try:
        while True:
            iface = Interface()
            iface.cbSize = ctypes.sizeof(Interface)
            if not setup.SetupDiEnumDeviceInterfaces(devices, None, ctypes.byref(guid), i, ctypes.byref(iface)):
                return paths
            i += 1
            size = wintypes.DWORD()
            setup.SetupDiGetDeviceInterfaceDetailW(devices, ctypes.byref(iface), None, 0, ctypes.byref(size), None)
            if size.value < 8:
                continue
            buf = ctypes.create_string_buffer(size.value)
            # the structure's declared size: 8 on 64-bit Windows, 6 on 32-bit
            ctypes.cast(buf, ptr(wintypes.DWORD))[0] = 8 if ctypes.sizeof(ctypes.c_void_p) == 8 else 6
            if setup.SetupDiGetDeviceInterfaceDetailW(devices, ctypes.byref(iface), buf, size, None, None):
                path = ctypes.wstring_at(ctypes.addressof(buf) + 4)
                if f"vid_{VID:04x}&pid_{PID:04x}" in path.lower():
                    paths.append(path)
    finally:
        setup.SetupDiDestroyDeviceInfoList(devices)


def _write(data):
    """Send one command to the MFD. False if it isn't connected or didn't accept it."""
    if not IS_WIN:
        return False
    paths = _device_paths()
    if len(paths) != 1:
        return False
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateFileW.restype = ctypes.c_void_p
    k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                                wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p]
    k32.WriteFile.argtypes = [ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD),
                              ctypes.c_void_p]
    k32.CloseHandle.argtypes = [ctypes.c_void_p]
    handle = k32.CreateFileW(paths[0], 0x40000000, 3, None, 3, 0, None)     # write only, shared
    if handle in (None, ctypes.c_void_p(-1).value):
        return False
    try:
        written = wintypes.DWORD()
        return bool(k32.WriteFile(handle, data, len(data), ctypes.byref(written), None)) and written.value == len(data)
    finally:
        k32.CloseHandle(handle)


class Lights:
    """Sets the button lights on a worker thread. Does nothing for any other controller."""

    def __init__(self, device, write=_write):
        try:
            self.supported = (int(str(device.get("vid")), 16), int(str(device.get("pid")), 16)) == (VID, PID)
        except ValueError:
            self.supported = False
        self._worker = Latest("button lights", lambda level: write(report(level)))

    def set(self, level):
        if self.supported:
            self._worker.set(level)

    def refresh(self):
        self._worker.refresh()

    def close(self, level=None, timeout=2.0):
        """level: what to leave the lights at."""
        if level is None or not self.supported:
            return self._worker.close(timeout=timeout) and self.supported
        return self._worker.close(level, timeout)
