"""Windows helpers: DPI awareness, monitor enumeration, window styling, and whether Windows has stopped the MFD's
screen."""
import ctypes
import sys
from dataclasses import dataclass

IS_WIN = sys.platform == "win32"
if IS_WIN:
    from ctypes import wintypes

GWL_EXSTYLE = -20
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_APPWINDOW = 0x00040000
WS_EX_NOACTIVATE = 0x08000000
SW_HIDE = 0
SW_SHOWNOACTIVATE = 4
SWP_NOACTIVATE = 0x0010
SWP_FRAMECHANGED = 0x0020
SWP_SHOWWINDOW = 0x0040
ERROR_ALREADY_EXISTS = 183

_mutex = None


@dataclass
class Monitor:
    device: str
    x: int
    y: int
    w: int
    h: int
    primary: bool
    handle: int = 0      # Windows' own handle (HMONITOR), only valid for a moment

    def __str__(self):
        tag = " (primary)" if self.primary else ""
        return f"{self.device} {self.w}x{self.h} at {self.x},{self.y}{tag}"


def set_dpi_aware():
    """Use physical pixels so monitor coordinates and window sizes match exactly."""
    if not IS_WIN:
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)  # per-monitor aware
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def list_monitors():
    if not IS_WIN:
        return []

    class MONITORINFOEXW(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("rcMonitor", wintypes.RECT),
            ("rcWork", wintypes.RECT),
            ("dwFlags", wintypes.DWORD),
            ("szDevice", wintypes.WCHAR * 32),
        ]

    user32 = ctypes.windll.user32
    mons = []
    proto = ctypes.WINFUNCTYPE(
        wintypes.BOOL, wintypes.HMONITOR, wintypes.HDC, ctypes.POINTER(wintypes.RECT), wintypes.LPARAM
    )

    def _cb(hmon, _hdc, _rect, _lparam):
        info = MONITORINFOEXW()
        info.cbSize = ctypes.sizeof(MONITORINFOEXW)
        if user32.GetMonitorInfoW(hmon, ctypes.byref(info)):
            r = info.rcMonitor
            mons.append(Monitor(info.szDevice, r.left, r.top, r.right - r.left, r.bottom - r.top, bool(info.dwFlags & 1),
                                hmon or 0))
        return True

    callback = proto(_cb)
    user32.EnumDisplayMonitors(None, None, callback, 0)
    return mons


# The MFD's screen, as Device Manager lists it: a DisplayLink display ("WINWING USB 3.0 Display1")
DISPLAYLINK_VID = "VID_17E9"
SCREEN_NAME = "WINWING"
DISPLAY_CLASS = (0x4D36E968, 0xE325, 0x11CE, (0xBF, 0xC1, 0x08, 0x00, 0x2B, 0xE1, 0x03, 0x18))   # Display adapters
DN_HAS_PROBLEM = 0x400


def display_devices():
    """[(device instance ID, name, Windows' problem code or 0), ...] for each display adapter Windows has, working or
    not. Empty if Windows won't say."""
    if not IS_WIN:
        return []
    try:
        return _display_devices()
    except (OSError, AttributeError, ValueError):
        return []


def _display_devices():
    class GUID(ctypes.Structure):
        _fields_ = [("d1", wintypes.DWORD), ("d2", wintypes.WORD), ("d3", wintypes.WORD), ("d4", ctypes.c_ubyte * 8)]

    class DevInfo(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("cls", GUID), ("devinst", wintypes.DWORD), ("reserved", ctypes.c_void_p)]

    setup, cfg = ctypes.WinDLL("setupapi"), ctypes.WinDLL("cfgmgr32")
    setup.SetupDiGetClassDevsW.restype = ctypes.c_void_p
    setup.SetupDiGetClassDevsW.argtypes = [ctypes.POINTER(GUID), wintypes.LPCWSTR, wintypes.HWND, wintypes.DWORD]
    setup.SetupDiEnumDeviceInfo.argtypes = [ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(DevInfo)]
    setup.SetupDiGetDeviceInstanceIdW.argtypes = [ctypes.c_void_p, ctypes.POINTER(DevInfo), wintypes.LPWSTR,
                                                  wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
    setup.SetupDiGetDeviceRegistryPropertyW.argtypes = [ctypes.c_void_p, ctypes.POINTER(DevInfo), wintypes.DWORD,
                                                        ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p, wintypes.DWORD,
                                                        ctypes.POINTER(wintypes.DWORD)]
    setup.SetupDiDestroyDeviceInfoList.argtypes = [ctypes.c_void_p]
    cfg.CM_Get_DevNode_Status.argtypes = [ctypes.POINTER(wintypes.ULONG), ctypes.POINTER(wintypes.ULONG), wintypes.DWORD,
                                          wintypes.ULONG]
    d1, d2, d3, d4 = DISPLAY_CLASS
    cls = GUID(d1, d2, d3, (ctypes.c_ubyte * 8)(*d4))
    handle = setup.SetupDiGetClassDevsW(ctypes.byref(cls), None, None, 0x2)      # DIGCF_PRESENT: plugged in
    if handle in (None, ctypes.c_void_p(-1).value):
        return []
    out = []
    try:
        i = 0
        while True:
            info = DevInfo()
            info.size = ctypes.sizeof(DevInfo)
            if not setup.SetupDiEnumDeviceInfo(handle, i, ctypes.byref(info)):
                break
            i += 1
            ident = ctypes.create_unicode_buffer(512)
            if not setup.SetupDiGetDeviceInstanceIdW(handle, ctypes.byref(info), ident, 512, None):
                continue
            name = ""
            for prop in (12, 0):                    # its friendly name, or else its description
                text = ctypes.create_unicode_buffer(256)
                if setup.SetupDiGetDeviceRegistryPropertyW(handle, ctypes.byref(info), prop, None, text,
                                                           ctypes.sizeof(text), None):
                    name = text.value
                    break
            status, problem = wintypes.ULONG(), wintypes.ULONG()
            if cfg.CM_Get_DevNode_Status(ctypes.byref(status), ctypes.byref(problem), info.devinst, 0) != 0:
                continue
            out.append((ident.value, name, (problem.value or -1) if status.value & DN_HAS_PROBLEM else 0))
    finally:
        setup.SetupDiDestroyDeviceInfoList(handle)
    return out


def screen_problem(devices=None):
    """Has Windows stopped the MFD's screen? Its problem code if so (10 is "This device cannot start", which is what a
    crashed DisplayLink driver leaves), or None if it's working, unplugged, or Windows won't say."""
    for ident, name, problem in display_devices() if devices is None else devices:
        if DISPLAYLINK_VID in ident.upper() and SCREEN_NAME in name.upper() and problem:
            return problem
    return None


def is_mfd_size(m):
    """True for a screen that can be the MFD's: its exact size, and never the main monitor."""
    return (m.w, m.h) in ((768, 1024), (1024, 768)) and not m.primary


def pick_monitor(mons, setting="auto"):
    """Choose the MFD screen, or None if it isn't there. "auto" only ever means a screen of the MFD's own size: any other
    monitor of yours is left alone, however small it is. A monitor named in config.json is used as it is."""
    if isinstance(setting, int):
        return mons[setting] if 0 <= setting < len(mons) else None
    setting = str(setting or "auto")
    if setting.lower() != "auto":
        for m in mons:
            if m.device.lower() == setting.lower():
                return m
        return None
    return next((m for m in mons if is_mfd_size(m)), None)


def foreground_window():
    if not IS_WIN:
        return None
    user32 = ctypes.windll.user32
    user32.GetForegroundWindow.restype = wintypes.HWND
    return user32.GetForegroundWindow()


def set_foreground(hwnd):
    if IS_WIN and hwnd:
        user32 = ctypes.windll.user32
        user32.SetForegroundWindow.argtypes = [wintypes.HWND]
        user32.SetForegroundWindow(hwnd)


def style_window(hwnd, mon, topmost=True, no_activate=True):
    """Pin the borderless window onto the monitor; optionally never take focus."""
    if not IS_WIN:
        return
    u = ctypes.WinDLL("user32", use_last_error=True)
    u.GetWindowLongPtrW.restype = ctypes.c_ssize_t
    u.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
    u.SetWindowLongPtrW.restype = ctypes.c_ssize_t
    u.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
    u.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    u.SetWindowPos.argtypes = [
        wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT,
    ]
    h = wintypes.HWND(hwnd)
    if no_activate:
        ex = u.GetWindowLongPtrW(h, GWL_EXSTYLE)
        ex = (ex | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW) & ~WS_EX_APPWINDOW
        u.ShowWindow(h, SW_HIDE)  # style change only applies to the taskbar after a re-show
        u.SetWindowLongPtrW(h, GWL_EXSTYLE, ex)
        u.ShowWindow(h, SW_SHOWNOACTIVATE)
    after = wintypes.HWND(-1 if topmost else -2)  # HWND_TOPMOST / HWND_NOTOPMOST
    u.SetWindowPos(h, after, mon.x, mon.y, mon.w, mon.h, SWP_NOACTIVATE | SWP_SHOWWINDOW | SWP_FRAMECHANGED)


def single_instance(name):
    """False if another fullscreen instance is already running."""
    global _mutex
    if not IS_WIN:
        return True
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateMutexW.restype = wintypes.HANDLE
    k32.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
    _mutex = k32.CreateMutexW(None, False, f"Local\\{name}")
    return ctypes.get_last_error() != ERROR_ALREADY_EXISTS
