"""Icon by the Windows clock (the system tray), with a right-click menu.

It runs on its own thread. The app gives it the menu with show(), and collects what you chose with
poll(), so nothing here touches the rest of the app. notify() shows a Windows notification; clicking it opens the
editor. It also passes on three things from Windows:
"resume" (the PC woke up), "exit" (Windows asked the app to close, such as for a restart) and "session-end" (Windows is
shutting down or you're signing out).
"""
import ctypes
import logging
import queue
import sys
import threading
from dataclasses import dataclass

IS_WIN = sys.platform == "win32"
if IS_WIN:
    from ctypes import wintypes

log = logging.getLogger("scmfd.tray")

WM_DESTROY, WM_CLOSE, WM_QUERYENDSESSION, WM_ENDSESSION = 0x02, 0x10, 0x11, 0x16
WM_TIMER, WM_LBUTTONUP, WM_RBUTTONUP, WM_POWERBROADCAST = 0x113, 0x202, 0x205, 0x218
WM_DISPLAYCHANGE = 0x7E
WM_APP_TRAY, WM_APP_UPDATE, WM_APP_QUIT, WM_APP_NOTIFY = 0x8001, 0x8002, 0x8003, 0x8004
NIN_BALLOONUSERCLICK = 0x405            # the notification was clicked
RESUMED = (0x07, 0x12)                  # PBT_APMRESUMESUSPEND, PBT_APMRESUMEAUTOMATIC
NIM_ADD, NIM_MODIFY, NIM_DELETE = 0, 1, 2
NIF_MESSAGE, NIF_ICON, NIF_TIP, NIF_INFO = 1, 2, 4, 0x10
NIIF_INFO = 1
MF_GRAYED, MF_CHECKED, MF_POPUP, MF_SEPARATOR = 0x1, 0x8, 0x10, 0x800
RETRY_MS = 3000                         # at sign-in the taskbar may not be ready yet


@dataclass(frozen=True)
class Item:
    text: str
    command: str = ""        # what poll() returns when it's chosen
    checked: bool = False
    enabled: bool = True
    default: bool = False    # shown in bold
    items: tuple = ()        # a submenu


SEPARATOR = Item("")


def icon_pixels(size, lit):
    """A little MFD: frame, side buttons and a screen (green when lit, dark grey when off).
    Returns size x size pixels as BGRA bytes, top row first."""
    frame = (70, 82, 74, 255)
    glass = (34, 150, 62, 255) if lit else (28, 32, 30, 255)
    edge = (90, 255, 120, 255) if lit else (120, 128, 122, 255)
    unit = size / 16
    out = bytearray()
    for y in range(size):
        for x in range(size):
            u, v = (x + 0.5) / unit, (y + 0.5) / unit       # position on a 16 x 16 grid
            if not (1 <= u <= 15 and 1 <= v <= 15) or min(u - 1, 15 - u) + min(v - 1, 15 - v) < 1.5:
                r, g, b, a = 0, 0, 0, 0                     # outside, with the corners cut off
            elif 4 <= u <= 12 and 4 <= v <= 12:
                border = min(u - 4, 12 - u, v - 4, 12 - v) < 1
                r, g, b, a = edge if border else glass
            elif (u < 4 or u > 12) and (4 <= v < 6 or 7 <= v < 9 or 10 <= v < 12) and (1.8 <= u <= 3.2 or 12.8 <= u <= 14.2):
                r, g, b, a = edge
            else:
                r, g, b, a = frame
            out += bytes((b, g, r, a))
    return bytes(out)


class Tray:
    def __init__(self, title="SC MFD"):
        self._title = title
        self._commands = queue.Queue()
        self._lock = threading.Lock()
        self._state = (title, (), True)         # tooltip, menu, icon lit?
        self._thread = None
        self._hwnd = None
        self._ready = threading.Event()
        self._added = False
        self._icons = {}
        self._handled_end = threading.Event()   # set once the app has dealt with "session-end"
        self.notices = []                       # (title, text) of each notification asked for, newest last
        self._shown = 0                         # how many of them have been dealt with

    # ---- used by the app's main thread ----------------------------------------
    def start(self):
        if not IS_WIN or self._thread is not None:
            return
        self._thread = threading.Thread(target=self._run, name="tray", daemon=True)
        self._thread.start()
        self._ready.wait(5)

    def show(self, tip, items, lit):
        """Set the tooltip, the menu (a tuple of Items) and whether the icon is lit."""
        new = (tip[:127], tuple(items), bool(lit))
        with self._lock:
            if new == self._state:
                return
            redraw = new[0] != self._state[0] or new[2] != self._state[2]
            self._state = new
        if redraw and self._hwnd:
            self._u.PostMessageW(self._hwnd, WM_APP_UPDATE, 0, 0)

    def notify(self, title, text):
        """A Windows notification from the tray icon. Clicking it opens the editor. If the icon isn't there yet, it's
        shown once it is."""
        with self._lock:
            self.notices.append((title[:63], text[:255]))
        if self._hwnd:
            self._u.PostMessageW(self._hwnd, WM_APP_NOTIFY, 0, 0)

    def poll(self):
        """The commands chosen since the last call."""
        out = []
        try:
            while True:
                out.append(self._commands.get_nowait())
        except queue.Empty:
            return out

    def close(self, timeout=2.0):
        self._handled_end.set()
        if self._thread is None:
            return
        if self._hwnd:
            self._u.PostMessageW(self._hwnd, WM_APP_QUIT, 0, 0)
        self._thread.join(timeout)

    # ---- the tray's own thread --------------------------------------------------
    def _run(self):
        try:
            self._load()
            self._create_window()
            self._update_icon(add=True)
        except Exception:
            log.exception("the tray icon couldn't start")
            self._ready.set()
            return
        self._ready.set()
        msg = wintypes.MSG()
        while self._u.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            self._u.TranslateMessage(ctypes.byref(msg))
            self._u.DispatchMessageW(ctypes.byref(msg))
        self._hwnd = None
        for icon in self._icons.values():
            self._u.DestroyIcon(icon)

    def _load(self):
        LRESULT, HMENU, HICON = ctypes.c_ssize_t, wintypes.HMENU, wintypes.HICON
        HWND, UINT, WPARAM, LPARAM = wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM
        self._WNDPROC = ctypes.WINFUNCTYPE(LRESULT, HWND, UINT, WPARAM, LPARAM)

        class WindowClass(ctypes.Structure):
            _fields_ = [("style", UINT), ("proc", self._WNDPROC), ("clsExtra", ctypes.c_int),
                        ("wndExtra", ctypes.c_int), ("instance", wintypes.HINSTANCE), ("icon", HICON),
                        ("cursor", wintypes.HANDLE), ("background", wintypes.HANDLE),
                        ("menuName", wintypes.LPCWSTR), ("className", wintypes.LPCWSTR)]

        class NotifyIcon(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.DWORD), ("hwnd", HWND), ("id", UINT), ("flags", UINT),
                        ("message", UINT), ("icon", HICON), ("tip", wintypes.WCHAR * 128),
                        ("state", wintypes.DWORD), ("stateMask", wintypes.DWORD), ("info", wintypes.WCHAR * 256),
                        ("version", UINT), ("infoTitle", wintypes.WCHAR * 64), ("infoFlags", wintypes.DWORD),
                        ("guid", ctypes.c_ubyte * 16), ("balloonIcon", HICON)]

        self._WindowClass, self._NotifyIcon = WindowClass, NotifyIcon
        u = self._u = ctypes.WinDLL("user32", use_last_error=True)
        k = self._k = ctypes.WinDLL("kernel32", use_last_error=True)
        s = self._s = ctypes.WinDLL("shell32", use_last_error=True)
        k.GetModuleHandleW.restype, k.GetModuleHandleW.argtypes = wintypes.HMODULE, [wintypes.LPCWSTR]
        u.RegisterClassW.argtypes = [ctypes.POINTER(WindowClass)]
        u.CreateWindowExW.restype = HWND
        u.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
                                      ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                      HWND, HMENU, wintypes.HINSTANCE, ctypes.c_void_p]
        u.DefWindowProcW.restype, u.DefWindowProcW.argtypes = LRESULT, [HWND, UINT, WPARAM, LPARAM]
        u.PostMessageW.argtypes = [HWND, UINT, WPARAM, LPARAM]
        u.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), HWND, UINT, UINT]
        u.DispatchMessageW.restype, u.DispatchMessageW.argtypes = LRESULT, [ctypes.POINTER(wintypes.MSG)]
        u.TranslateMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]
        u.DestroyWindow.argtypes = [HWND]
        u.SetTimer.argtypes = [HWND, ctypes.c_size_t, UINT, ctypes.c_void_p]
        u.KillTimer.argtypes = [HWND, ctypes.c_size_t]
        u.RegisterWindowMessageW.argtypes = [wintypes.LPCWSTR]
        u.SetForegroundWindow.argtypes = [HWND]
        u.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
        u.CreatePopupMenu.restype = HMENU
        u.AppendMenuW.argtypes = [HMENU, UINT, ctypes.c_size_t, wintypes.LPCWSTR]
        u.SetMenuDefaultItem.argtypes = [HMENU, UINT, UINT]
        u.TrackPopupMenu.argtypes = [HMENU, UINT, ctypes.c_int, ctypes.c_int, ctypes.c_int, HWND, ctypes.c_void_p]
        u.DestroyMenu.argtypes = [HMENU]
        u.CreateIcon.restype = HICON
        u.CreateIcon.argtypes = [wintypes.HINSTANCE, ctypes.c_int, ctypes.c_int, ctypes.c_ubyte, ctypes.c_ubyte,
                                 ctypes.c_char_p, ctypes.c_char_p]
        u.DestroyIcon.argtypes = [HICON]
        s.Shell_NotifyIconW.argtypes = [wintypes.DWORD, ctypes.POINTER(NotifyIcon)]

    def _create_window(self):
        """A hidden window. It has to be an ordinary one: message-only windows don't hear about the
        taskbar restarting, the PC waking up or Windows shutting down."""
        self._instance = self._k.GetModuleHandleW(None)
        self._proc = self._WNDPROC(self._on_message)        # kept, or Python would free it
        cls = self._WindowClass()
        cls.proc, cls.instance, cls.className = self._proc, self._instance, "SCMFDTray"
        if not self._u.RegisterClassW(ctypes.byref(cls)):
            raise ctypes.WinError(ctypes.get_last_error())
        self._taskbar_created = self._u.RegisterWindowMessageW("TaskbarCreated")
        self._hwnd = self._u.CreateWindowExW(0, "SCMFDTray", self._title, 0, 0, 0, 0, 0, None, None,
                                             self._instance, None)
        if not self._hwnd:
            raise ctypes.WinError(ctypes.get_last_error())

    def _icon(self, lit):
        if lit not in self._icons:
            size = self._u.GetSystemMetrics(49) or 16       # SM_CXSMICON
            mask = bytes((size + 15) // 16 * 2 * size)      # all zeros: the pixels' own transparency is used
            self._icons[lit] = self._u.CreateIcon(self._instance, size, size, 1, 32, mask, icon_pixels(size, lit))
        return self._icons[lit]

    def _update_icon(self, add=False):
        with self._lock:
            tip, _, lit = self._state
        data = self._NotifyIcon()
        data.cbSize = ctypes.sizeof(self._NotifyIcon)
        data.hwnd, data.id = self._hwnd, 1
        data.flags, data.message = NIF_MESSAGE | NIF_ICON | NIF_TIP, WM_APP_TRAY
        data.icon, data.tip = self._icon(lit), tip
        if add or not self._added:
            self._added = bool(self._s.Shell_NotifyIconW(NIM_ADD, ctypes.byref(data)))
            if self._added:
                self._u.KillTimer(self._hwnd, 1)
                log.info("tray icon ready")
                self._show_notices()
            else:
                self._u.SetTimer(self._hwnd, 1, RETRY_MS, None)
        else:
            self._s.Shell_NotifyIconW(NIM_MODIFY, ctypes.byref(data))

    def _show_notices(self):
        """The newest notification that hasn't been shown yet: older ones would only be covered by it."""
        with self._lock:
            waiting, self._shown = self.notices[self._shown:], len(self.notices)
        if not waiting:
            return
        title, text = waiting[-1]
        data = self._NotifyIcon()
        data.cbSize = ctypes.sizeof(self._NotifyIcon)
        data.hwnd, data.id, data.flags = self._hwnd, 1, NIF_INFO
        data.info, data.infoTitle, data.infoFlags = text, title, NIIF_INFO
        if not self._s.Shell_NotifyIconW(NIM_MODIFY, ctypes.byref(data)):
            log.warning("the notification couldn't be shown: %s", title)

    def _on_message(self, hwnd, msg, wparam, lparam):
        try:
            handled = self._handle(hwnd, msg, wparam, lparam)
            if handled is not None:
                return handled
        except Exception:
            log.exception("tray icon error")
        return self._u.DefWindowProcW(hwnd, msg, wparam, lparam)

    def _handle(self, hwnd, msg, wparam, lparam):
        if msg == WM_APP_TRAY:
            if lparam & 0xFFFF in (WM_RBUTTONUP, WM_LBUTTONUP):
                self._open_menu()
            elif lparam & 0xFFFF == NIN_BALLOONUSERCLICK:
                self._commands.put("editor")
            return 0
        if msg == WM_APP_NOTIFY:
            if self._added:
                self._show_notices()
            return 0
        if msg == WM_APP_UPDATE:
            self._update_icon()
            return 0
        if msg == WM_TIMER:
            if not self._added:
                self._update_icon(add=True)
            return 0
        if msg == self._taskbar_created:        # Explorer restarted, so the icon has to be added again
            self._added = False
            self._update_icon(add=True)
            return 0
        if msg == WM_POWERBROADCAST:
            if wparam in RESUMED:
                self._commands.put("resume")
            return 1
        if msg == WM_DISPLAYCHANGE:
            self._commands.put("display-change")
            return 0
        if msg == WM_CLOSE:                     # a restart asks nicely first
            self._commands.put("exit")
            return 0
        if msg == WM_QUERYENDSESSION:
            return 1
        if msg == WM_ENDSESSION:
            if wparam:
                self._commands.put("session-end")
                self._handled_end.wait(3)       # Windows may stop the app as soon as this returns
            return 0
        if msg == WM_APP_QUIT:
            self._u.DestroyWindow(hwnd)
            return 0
        if msg == WM_DESTROY:
            data = self._NotifyIcon()
            data.cbSize, data.hwnd, data.id = ctypes.sizeof(self._NotifyIcon), hwnd, 1
            self._s.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(data))
            self._u.PostQuitMessage(0)
            return 0
        return None

    def _build_menu(self, items, commands):
        menu = self._u.CreatePopupMenu()
        for item in items:
            if item == SEPARATOR:
                self._u.AppendMenuW(menu, MF_SEPARATOR, 0, None)
                continue
            text = item.text.replace("&", "&&")
            flags = (MF_CHECKED if item.checked else 0) | (0 if item.enabled else MF_GRAYED)
            if item.items:
                self._u.AppendMenuW(menu, flags | MF_POPUP, self._build_menu(item.items, commands), text)
                continue
            commands.append(item.command)
            self._u.AppendMenuW(menu, flags, len(commands), text)
            if item.default:
                self._u.SetMenuDefaultItem(menu, len(commands), 0)
        return menu

    def _open_menu(self):
        with self._lock:
            items = self._state[1]
        commands = []
        menu = self._build_menu(items, commands)
        point = wintypes.POINT()
        self._u.GetCursorPos(ctypes.byref(point))
        self._u.SetForegroundWindow(self._hwnd)         # otherwise the menu won't close when you click away
        # bottom-aligned, right button works too, and the choice is returned instead of sent as a message
        chosen = self._u.TrackPopupMenu(menu, 0x20 | 0x02 | 0x80 | 0x100, point.x, point.y, 0, self._hwnd, None)
        self._u.PostMessageW(self._hwnd, 0, 0, 0)
        self._u.DestroyMenu(menu)
        if 0 < chosen <= len(commands) and commands[chosen - 1]:
            self._commands.put(commands[chosen - 1])
