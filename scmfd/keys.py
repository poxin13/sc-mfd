"""Send key presses to the game as hardware scan codes (Windows SendInput).

Star Citizen reads raw keyboard input, so keys are sent by scan code rather than
virtual-key code, and each key is held briefly so the game sees it. A combo such
as "ralt+l" presses the keys in order, holds, then releases them in reverse.
Sending runs on a worker thread so the display never stalls."""
import ctypes
import logging
import os
import queue
import sys
import threading
import time

log = logging.getLogger("scmfd.keys")
IS_WIN = sys.platform == "win32"

# Set-1 scan codes. (code, extended) - extended keys carry the E0 prefix.
_E = True
SCAN = {
    "esc": (0x01, False), "1": (0x02, False), "2": (0x03, False), "3": (0x04, False),
    "4": (0x05, False), "5": (0x06, False), "6": (0x07, False), "7": (0x08, False),
    "8": (0x09, False), "9": (0x0A, False), "0": (0x0B, False), "minus": (0x0C, False),
    "equals": (0x0D, False), "backspace": (0x0E, False), "tab": (0x0F, False),
    "q": (0x10, False), "w": (0x11, False), "e": (0x12, False), "r": (0x13, False),
    "t": (0x14, False), "y": (0x15, False), "u": (0x16, False), "i": (0x17, False),
    "o": (0x18, False), "p": (0x19, False), "lbracket": (0x1A, False), "rbracket": (0x1B, False),
    "enter": (0x1C, False), "lctrl": (0x1D, False), "a": (0x1E, False), "s": (0x1F, False),
    "d": (0x20, False), "f": (0x21, False), "g": (0x22, False), "h": (0x23, False),
    "j": (0x24, False), "k": (0x25, False), "l": (0x26, False), "semicolon": (0x27, False),
    "apostrophe": (0x28, False), "grave": (0x29, False), "lshift": (0x2A, False),
    "backslash": (0x2B, False), "z": (0x2C, False), "x": (0x2D, False), "c": (0x2E, False),
    "v": (0x2F, False), "b": (0x30, False), "n": (0x31, False), "m": (0x32, False),
    "comma": (0x33, False), "period": (0x34, False), "slash": (0x35, False),
    "rshift": (0x36, False), "np_multiply": (0x37, False), "lalt": (0x38, False),
    "space": (0x39, False), "capslock": (0x3A, False),
    "f1": (0x3B, False), "f2": (0x3C, False), "f3": (0x3D, False), "f4": (0x3E, False),
    "f5": (0x3F, False), "f6": (0x40, False), "f7": (0x41, False), "f8": (0x42, False),
    "f9": (0x43, False), "f10": (0x44, False), "f11": (0x57, False), "f12": (0x58, False),
    "np7": (0x47, False), "np8": (0x48, False), "np9": (0x49, False), "np_minus": (0x4A, False),
    "np4": (0x4B, False), "np5": (0x4C, False), "np6": (0x4D, False), "np_plus": (0x4E, False),
    "np1": (0x4F, False), "np2": (0x50, False), "np3": (0x51, False), "np0": (0x52, False),
    "np_period": (0x53, False),
    "ralt": (0x38, _E), "rctrl": (0x1D, _E), "np_enter": (0x1C, _E), "np_divide": (0x35, _E),
    "insert": (0x52, _E), "delete": (0x53, _E), "home": (0x47, _E), "end": (0x4F, _E),
    "pageup": (0x49, _E), "pagedown": (0x51, _E), "up": (0x48, _E), "down": (0x50, _E),
    "left": (0x4B, _E), "right": (0x4D, _E),
}
ALIASES = {
    ".": "period", ",": "comma", "/": "slash", ";": "semicolon", "'": "apostrophe",
    "-": "minus", "=": "equals", "[": "lbracket", "]": "rbracket", "\\": "backslash",
    "`": "grave", "alt": "lalt", "ctrl": "lctrl", "shift": "lshift", "return": "enter",
    "escape": "esc", "del": "delete", "ins": "insert", "pgup": "pageup", "pgdn": "pagedown",
    "altgr": "ralt",
}


def parse(combo):
    """"ralt+l" -> [(0x38, True), (0x26, False)]. Raises ValueError for unknown keys."""
    keys = []
    for part in str(combo).lower().replace(" ", "").split("+"):
        if not part:
            raise ValueError(f"empty key in {combo!r}")
        name = ALIASES.get(part, part)
        if name not in SCAN:
            raise ValueError(f"unknown key {part!r} in {combo!r}")
        keys.append(SCAN[name])
    return keys


def pretty(combo):
    """"ralt+l" -> "RALT+L" for display."""
    return "+".join(ALIASES.get(p, p) for p in str(combo).lower().replace(" ", "").split("+")).upper()


# ---- Windows SendInput ---------------------------------------------------------
if IS_WIN:
    from ctypes import wintypes

    INPUT_KEYBOARD = 1
    KEYEVENTF_EXTENDEDKEY = 0x0001
    KEYEVENTF_KEYUP = 0x0002
    KEYEVENTF_SCANCODE = 0x0008

    class KEYBDINPUT(ctypes.Structure):
        _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                    ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]

    class MOUSEINPUT(ctypes.Structure):
        _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                    ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]

    class HARDWAREINPUT(ctypes.Structure):
        _fields_ = [("uMsg", wintypes.DWORD), ("wParamL", wintypes.WORD), ("wParamH", wintypes.WORD)]

    class _U(ctypes.Union):
        _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]

    class INPUT(ctypes.Structure):
        _fields_ = [("type", wintypes.DWORD), ("u", _U)]

    _user32 = ctypes.WinDLL("user32", use_last_error=True)
    _user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
    _user32.SendInput.restype = wintypes.UINT
    _user32.GetForegroundWindow.restype = wintypes.HWND
    _user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _kernel32.OpenProcess.restype = wintypes.HANDLE
    _kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    _kernel32.QueryFullProcessImageNameW.argtypes = [
        wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
    _kernel32.CloseHandle.argtypes = [wintypes.HANDLE]


def _key_event(scan, extended, up):
    flags = KEYEVENTF_SCANCODE | (KEYEVENTF_EXTENDEDKEY if extended else 0) | (KEYEVENTF_KEYUP if up else 0)
    inp = INPUT(type=INPUT_KEYBOARD)
    inp.u.ki = KEYBDINPUT(wVk=0, wScan=scan, dwFlags=flags, time=0, dwExtraInfo=0)
    sent = _user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))
    if sent != 1:
        log.warning("SendInput was blocked (error %d). Is the game running as administrator?",
                    ctypes.get_last_error())
    return sent == 1


def foreground_exe():
    """File name of the program owning the active window, lower case ('' if unknown)."""
    if not IS_WIN:
        return ""
    hwnd = _user32.GetForegroundWindow()
    if not hwnd:
        return ""
    pid = wintypes.DWORD()
    _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    h = _kernel32.OpenProcess(0x1000, False, pid.value)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(1024)
        size = wintypes.DWORD(len(buf))
        if _kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
            return os.path.basename(buf.value).lower()
        return ""
    finally:
        _kernel32.CloseHandle(h)


class KeySender:
    """Queues combos and plays them on a worker thread.

    At most one combo is ever held down, and anything new lets go of it first. Otherwise a held
    Left Alt would turn the next key into a different command (N = gear, Left Alt+N = ATC)."""

    def __init__(self, hold_ms=60, gap_ms=25, max_hold_s=2.0):
        self.tap = hold_ms / 1000
        self.gap = gap_ms / 1000
        self.max_hold = max_hold_s
        self._q = queue.Queue()
        self._thread = None
        self._held = None     # set this event to let go of the combo being held

    def send(self, keys):
        """Tap a combo (output of parse()). Returns immediately."""
        self.release()
        self._put(keys, None, None)

    def hold(self, keys, ok=None):
        """Hold a combo down until release(), for max_hold_s at most. ok() is checked while it's
        held, and the combo is let go as soon as that returns False."""
        self.release()
        self._held = threading.Event()
        self._put(keys, self._held, ok)

    def release(self):
        """Let go of whatever is being held."""
        if self._held is not None:
            self._held.set()
            self._held = None

    def close(self, timeout=1.5):
        """Before the app exits: drop anything still waiting and make sure no key stays down."""
        self.release()
        if self._thread is None:
            return
        try:
            while True:
                self._q.get_nowait()
        except queue.Empty:
            pass
        self._q.put(None)
        self._thread.join(timeout)

    def _put(self, keys, end, ok):
        if not IS_WIN:
            return
        if self._thread is None:
            self._thread = threading.Thread(target=self._run, name="keys", daemon=True)
            self._thread.start()
        self._q.put((list(keys), end, ok))

    def _run(self):
        while True:
            job = self._q.get()
            if job is None:
                return
            try:
                self._play(*job)
            except Exception:
                log.exception("sending keys failed")

    def _play(self, keys, end, ok):
        down = []
        try:
            for scan, ext in keys:          # modifiers first, main key last
                down.append((scan, ext))
                _key_event(scan, ext, up=False)
                time.sleep(self.gap)
            time.sleep(self.tap)
            if end is not None:
                stop = time.monotonic() + self.max_hold
                while time.monotonic() < stop and not end.wait(0.05):
                    if ok is not None and not ok():
                        break
        finally:
            for scan, ext in reversed(down):   # always let go, whatever happened above
                try:
                    _key_event(scan, ext, up=True)
                except Exception:
                    log.exception("releasing a key failed")
                time.sleep(self.gap)
