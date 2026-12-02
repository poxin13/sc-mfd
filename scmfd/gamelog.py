"""Read Star Citizen's Game.log for status until real telemetry exists.

The game writes Game.log next to its Bin64 folder. This follows the file on a worker
thread and keeps a small picture of what is going on: server, last location,
armistice / monitored-space / jurisdiction, and a feed of notable events.

It deliberately does NOT track your ship. The log only names a ship when you leave
its seat ("releasing control token"), and its quantum-arrival lines include other
people's ships. Only the telemetry stream knows which ship you are in.

It only ever reads a text file, never touches the game. The file is opened, read and
closed again on every poll, so the game can still rename it into logbackups when it
starts. CIG changes the log between patches; unknown lines are simply ignored."""
import ctypes
import logging
import os
import re
import sys
import threading
import time
from collections import deque
from datetime import datetime

log = logging.getLogger("scmfd.gamelog")
IS_WIN = sys.platform == "win32"

POLL_S = 0.5
LOCATE_S = 5.0
MAX_READ = 64 * 1024 * 1024

MAKERS = {
    "AEGS": "AEGIS", "ANVL": "ANVIL", "ARGO": "ARGO", "BANU": "BANU", "CNOU": "C.O.", "CRUS": "CRUSADER",
    "DRAK": "DRAKE", "ESPR": "ESPERIA", "GAMA": "GATAC", "GRIN": "GREYCAT", "KRIG": "KRUGER", "MISC": "MISC",
    "MRAI": "MIRAI", "ORIG": "ORIGIN", "RSI": "RSI", "TMBL": "TUMBRIL", "VNCL": "VANDUUL", "XIAN": "AOPOA",
    "XNAA": "AOPOA",
}
PLANETS = {"Stanton1": "HURSTON", "Stanton2": "CRUSADER", "Stanton3": "ARCCORP", "Stanton4": "MICROTECH",
           "Pyro1": "PYRO I", "Pyro2": "MONOX", "Pyro3": "BLOOM", "Pyro4": "PYRO IV", "Pyro5": "PYRO V",
           "Pyro6": "TERMINUS"}
# Authorities that are each only in one system. UEE and UNGOVERNED can be in any of them.
LOCAL = {"CRUSADER INDUSTRIES": "STANTON", "ARCCORP": "STANTON", "HURSTON DYNAMICS": "STANTON",
         "MICROTECH": "STANTON", "KLESCHER REHABILITATION": "STANTON", "ROUGH & READY": "PYRO",
         "PEOPLE'S ALLIANCE": "NYX"}
REGIONS = [("use", "US EAST"), ("usw", "US WEST"), ("euw", "EU WEST"), ("euc", "EU CENTRAL"),
           ("eun", "EU NORTH"), ("apse", "AUSTRALIA"), ("apne", "ASIA"), ("aps", "ASIA")]

RE_TIME = re.compile(r"^<(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?)Z>")
RE_SHARD = re.compile(r"<Join PU>.*?shard\[([^\]]+)\]")
RE_CHAR = re.compile(r"<AccountLoginCharacterStatus_Character>.*?\bname (\S+) - state STATE_CURRENT")
RE_PLAYER_LOC = re.compile(r"<RequestLocationInventory> Player\[([^\]]+)\] requested inventory for Location\[([^\]]+)\]")
RE_NOTE = re.compile(r'Added notification "([^"]*)"')
RE_DEATH = re.compile(r"<Actor Death> CActor::Kill: '([^']+)' \[\d+\] in zone '([^']*)' killed by '([^']+)' \[\d+\]"
                      r"(?: using '([^']*)')?.*?damage type '([^']*)'")
# "Loading screen for Frontend_Main : SC_Frontend closed after 2.31 seconds": the main menu is up. It was in
# all 40 launches checked (4.10.3), always after login. Entering the game says "for pu" instead.
MENU_LINE = "Loading screen for Frontend_Main"
# HUD notifications that are noise on a small screen
SKIP_NOTE = re.compile(r"^(Quantum Travel Calibration|Dock With|Submit |Undock From|You have joined|"
                       r"Entered Monitored|Exited Monitored|Entering Armistice|Leaving Armistice|"
                       r"Entered .* Jurisdiction|Left .* Jurisdiction)", re.I)


def pretty_ship(raw):
    """'RSI_Meteor_Collector_Military_123456' -> 'RSI METEOR COLLECTOR MILITARY'"""
    parts = re.sub(r"_\d+$", "", raw).split("_")
    if parts and parts[0] in MAKERS:
        parts[0] = MAKERS[parts[0]]
    return " ".join(parts).upper()


def pretty_location(raw):
    """'Stanton3_Area18' -> 'AREA18 · ARCCORP', 'RR_JP_StantonPyro' -> 'PYRO GATEWAY'"""
    m = re.match(r"RR_JP_([A-Z][a-z]+)([A-Z][a-z]+)$", raw)
    if m:  # jump-point station: named after the system it leads to
        return f"{m.group(2).upper()} GATEWAY"
    m = re.match(r"RR_P(\d)_L(\d)$", raw)
    if m:  # Pyro rest stop at a planet's Lagrange point
        return f"{PLANETS.get('Pyro' + m.group(1), 'PYRO ' + m.group(1))} L{m.group(2)} REST STOP"
    parts = raw.split("_")
    if parts[0] in PLANETS and len(parts) > 1:
        # keep the readable words ("Area18", "NewBabbage", "Outpost"), drop internal codes
        words = [p for p in parts[1:] if p[:1].isupper()] or parts[1:2]
        place = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", " ".join(words)).upper()
        return f"{place} \u00b7 {PLANETS[parts[0]]}"
    return " ".join(parts).upper()


def system_of(raw):
    """'RR_JP_PyroStanton' -> 'PYRO' (the gateway on the Pyro side), or None if the name doesn't say."""
    m = re.search(r"(?:^|_)(Stanton|Pyro|Nyx)", raw)
    if m:
        return m.group(1).upper()
    if re.match(r"RR_P\d_", raw):
        return "PYRO"
    if re.match(r"RR_(CRU|HUR|ARC|MIC)_", raw) or raw == "GrimHEX":
        return "STANTON"
    return None


def region_of(shard):
    """'pub_use1b_123_080' -> 'US EAST'"""
    code = (shard.split("_") + ["", ""])[1].lower()
    for prefix, name in REGIONS:
        if code.startswith(prefix):
            return name
    return code.upper() or "?"


def _npc(name):
    return "NPC" if re.search(r"(NPC|PU_|_\d{6,})", name) else name.upper()


class GameLogState:
    def __init__(self):
        self.player = None
        self.shard = None
        self.region = None
        self.joined_at = None       # epoch seconds
        self.location = None
        self.armistice = None       # None = unknown
        self.monitored = None
        self.jurisdiction = None    # the one to show: see update_jurisdiction()
        self.reported = None        # the one the game last reported, which can be wrong
        self.system = None          # STANTON, PYRO or NYX
        self.travelled = False      # changed system since joining the server
        self.at_gateway = False     # at a jump point station, where UEE is right in any system
        self.border = False         # UEE came straight after UNGOVERNED, so it's a real border
        self.quit = False           # SystemQuit seen: the game closed
        self.started_at = None      # time of the log's first line (epoch seconds)
        self.menu_at = None         # when the main menu first appeared (its loading screen closed)
        self.events = deque(maxlen=12)  # (epoch, text, color)
        self.refuelled_at = None    # when Landing Services last finished refuelling (epoch seconds)

    def joined(self):
        """Joined a server: nothing is known about where you are yet."""
        self.armistice = self.monitored = self.jurisdiction = self.reported = self.system = None
        self.travelled = self.at_gateway = self.border = False

    def in_system(self, system):
        if system and system != self.system:
            self.travelled = self.travelled or self.system is not None
            self.system = system

    def at_place(self, raw):
        """The game named the place you're at."""
        self.in_system(system_of(raw))
        self.at_gateway = raw.startswith("RR_JP_")
        if not self.at_gateway:
            self.border = False
        self.update_jurisdiction()

    def left_monitored(self):
        """Leaving a gateway, this usually comes about 30 s after the border (1 s before it at most)."""
        self.at_gateway = self.border = False
        self.update_jurisdiction()

    def entered_jurisdiction(self, name):
        if name == "UEE":
            self.border = self.reported == "UNGOVERNED" or (self.reported == "UEE" and self.border)
        else:
            self.at_gateway = self.border = False
            self.in_system(LOCAL.get(name))
        self.reported = name
        self.update_jurisdiction()

    def update_jurisdiction(self):
        """After you jump to another system, the game can keep reporting the wrong one in open space: UEE in
        Pyro and Nyx, or UNGOVERNED in Stanton (checked in 348 logs). Its own HUD notifications say so too.
        Gateways really are UEE, so UEE stays while you're at one, or if it came straight after UNGOVERNED:
        with the fault, it comes straight after a local authority instead. Other names are never changed."""
        name = self.reported
        if name == "UEE" and self.system in ("PYRO", "NYX") and not (self.at_gateway or self.border):
            name = "UNGOVERNED"
        elif name == "UNGOVERNED" and self.system == "STANTON" and self.travelled:
            name = "UEE"
        self.jurisdiction = name

    def snapshot(self):
        s = GameLogState()
        s.__dict__.update({k: v for k, v in self.__dict__.items() if k != "events"})
        s.events = list(self.events)
        return s


class GameLog:
    def __init__(self, path=""):
        self.configured = path or ""
        self.path = None
        self.running = False        # StarCitizen.exe is running
        self.error = None
        self._lock = threading.Lock()
        self._state = GameLogState()
        self._pos = 0
        self._ctime = None
        self._partial = b""
        self._next_locate = 0.0
        self._wanted = None         # a file chosen in the editor, until the reader picks it up

    # ---- public ---------------------------------------------------------------
    def use(self, path):
        """Read this file from now on ("" = find it by itself). The reader changes over at its next look."""
        self._wanted = path or ""

    def start(self):
        threading.Thread(target=self._run, name="gamelog", daemon=True).start()

    def state(self):
        with self._lock:
            return self._state.snapshot()

    # ---- reading --------------------------------------------------------------
    def _run(self):
        while True:
            try:
                self.poll()
            except Exception as e:  # keep going whatever happens
                self.error = str(e)
                log.exception("Game.log reader")
            time.sleep(POLL_S)

    def poll(self):
        now = time.time()
        wanted, self._wanted = self._wanted, None
        if wanted is not None:
            self.configured, self._next_locate = wanted, 0.0
            if not wanted:
                self.path = None          # find it again
        if now >= self._next_locate:
            self._next_locate = now + LOCATE_S
            exe = running_sc_exe()
            self.running = exe is not None
            path = self.configured or (os.path.join(os.path.dirname(os.path.dirname(exe)), "Game.log") if exe else None)
            if not path and not self.path:
                path = _find_installed_log()  # game not running: show the last session's log
            if path and path != self.path and os.path.exists(path):
                log.info("reading %s", path)
                self.path = path
                self._reset()
        if not self.path:
            return
        try:
            st = os.stat(self.path)
        except OSError:
            return  # being rotated right now; try again next poll
        if st.st_size < self._pos or (self._ctime is not None and st.st_ctime != self._ctime):
            log.info("Game.log was replaced (game restarted) - starting over")
            self._reset()
        self._ctime = st.st_ctime
        if st.st_size == self._pos:
            return
        with open(self.path, "rb") as f:  # opened and closed every poll on purpose
            f.seek(self._pos)
            data = f.read(min(st.st_size - self._pos, MAX_READ))
        self._pos += len(data)
        data = self._partial + data
        lines = data.split(b"\n")
        self._partial = lines.pop()
        with self._lock:
            for raw in lines:
                self.feed(raw.decode("utf-8", errors="replace").rstrip("\r"))

    def _reset(self):
        self._pos, self._partial, self._ctime = 0, b"", None
        with self._lock:
            self._state = GameLogState()

    # ---- parsing --------------------------------------------------------------
    def feed(self, line):
        """Parse one log line into the state (caller holds the lock)."""
        s = self._state
        if "<" not in line:
            return
        m = RE_TIME.match(line)
        when = _epoch(m.group(1)) if m else time.time()
        if m and s.started_at is None:
            s.started_at = when

        if MENU_LINE in line and " closed" in line:
            s.menu_at = s.menu_at or when
            return
        if "Added notification" in line:
            m = RE_NOTE.search(line)
            if m:
                self._note(when, m.group(1).split(":")[0].strip())
            return
        m = RE_SHARD.search(line)
        if m:
            s.shard, s.region, s.joined_at = m.group(1), region_of(m.group(1)), when
            s.joined()
            s.quit = False
            s.events.append((when, f"JOINED {s.region} SERVER", "fg"))
            return
        m = RE_PLAYER_LOC.search(line)
        if m:
            s.player = s.player or m.group(1)
            s.location = pretty_location(m.group(2))
            s.at_place(m.group(2))
            return
        m = RE_CHAR.search(line)
        if m:
            s.player = m.group(1)
            return
        m = RE_DEATH.search(line)
        if m:
            victim, _zone, killer = m.group(1), m.group(2), m.group(3)
            if s.player and victim == s.player:
                who = "SELF" if killer == victim else _npc(killer)
                s.events.append((when, f"YOU DIED - {who}", "alert"))
            elif s.player and killer == s.player:
                s.events.append((when, f"KILL - {_npc(victim)}", "warn"))
            return
        if "<SystemQuit>" in line:
            s.quit = True
            s.events.append((when, "GAME CLOSED", "dim"))

    def _note(self, when, text):
        s = self._state
        t = text.lower()
        if t == "refuel request complete":      # Landing Services (only the title is ever read, never what follows it)
            s.refuelled_at = when
        if t.startswith("entering armistice"):
            s.armistice = True
        elif t.startswith("leaving armistice"):
            s.armistice = False
        elif t.startswith("entered monitored"):
            s.monitored = True
        elif t.startswith("exited monitored"):
            s.monitored = False
            s.left_monitored()
        elif t.startswith("entered") and t.endswith("jurisdiction"):
            s.entered_jurisdiction(text[len("entered"):-len("jurisdiction")].strip().upper())
        if text and not SKIP_NOTE.match(text):
            short = text.upper().replace("REQUEST COMPLETED", "READY").replace("REQUEST ", "")
            s.events.append((when, short, "fg"))


def _epoch(stamp):
    try:
        return datetime.fromisoformat(stamp + "+00:00").timestamp()
    except ValueError:
        return time.time()


# ---- find the game ----------------------------------------------------------------
def _find_installed_log():
    """Game.log in the usual install folders (newest if several), or None."""
    found = []
    for drive in "CDEFGHIJ":
        for sub in (r"Program Files\Roberts Space Industries\StarCitizen", r"Roberts Space Industries\StarCitizen",
                    "StarCitizen", r"Games\StarCitizen"):
            p = os.path.join(f"{drive}:\\", sub, "LIVE", "Game.log")
            if os.path.exists(p):
                found.append(p)
    return max(found, key=os.path.getmtime) if found else None



def _sc_process_ids():
    """Process IDs of every running StarCitizen.exe, or None if Windows couldn't list the processes."""
    from ctypes import wintypes

    class PROCESSENTRY32W(ctypes.Structure):
        _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("th32ProcessID", wintypes.DWORD),
                    ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wintypes.DWORD),
                    ("cntThreads", wintypes.DWORD), ("th32ParentProcessID", wintypes.DWORD),
                    ("pcPriClassBase", wintypes.LONG), ("dwFlags", wintypes.DWORD),
                    ("szExeFile", wintypes.WCHAR * 260)]

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    k32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    k32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
    k32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    snap = k32.CreateToolhelp32Snapshot(0x2, 0)  # TH32CS_SNAPPROCESS
    if not snap or snap == wintypes.HANDLE(-1).value:
        return None
    try:
        entry = PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(PROCESSENTRY32W)
        if not k32.Process32FirstW(snap, ctypes.byref(entry)):
            return None
        ids = []
        while True:
            if entry.szExeFile.lower() == "starcitizen.exe":
                ids.append(entry.th32ProcessID)
            if not k32.Process32NextW(snap, ctypes.byref(entry)):
                return ids
    finally:
        k32.CloseHandle(snap)


def sc_running():
    """Is Star Citizen running? None = couldn't check. Only looks at process names."""
    if not IS_WIN:
        return None
    ids = _sc_process_ids()
    return None if ids is None else bool(ids)


def sc_started_at():
    """When Star Citizen started (epoch seconds), or None if it isn't running or Windows won't say."""
    if not IS_WIN:
        return None
    from ctypes import wintypes

    filetime = ctypes.POINTER(wintypes.FILETIME)
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.OpenProcess.restype = wintypes.HANDLE
    k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k32.GetProcessTimes.argtypes = [wintypes.HANDLE, filetime, filetime, filetime, filetime]
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    found = []
    for pid in _sc_process_ids() or ():
        h = k32.OpenProcess(0x1000, False, pid)  # QUERY_LIMITED_INFORMATION
        if h:
            try:
                created, ended, kernel, user = (wintypes.FILETIME() for _ in range(4))
                if k32.GetProcessTimes(h, *(ctypes.byref(x) for x in (created, ended, kernel, user))):
                    ticks = (created.dwHighDateTime << 32) + created.dwLowDateTime
                    found.append(ticks / 1e7 - 11644473600)     # 100 ns ticks since 1601 -> epoch seconds
            finally:
                k32.CloseHandle(h)
    return min(found, default=None)      # the oldest, in case it starts a helper with the same name


def running_sc_exe():
    """Full path of a running StarCitizen.exe, or None."""
    if not IS_WIN:
        return None
    from ctypes import wintypes

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.OpenProcess.restype = wintypes.HANDLE
    k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                               ctypes.POINTER(wintypes.DWORD)]
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    for pid in _sc_process_ids() or ():
        h = k32.OpenProcess(0x1000, False, pid)  # QUERY_LIMITED_INFORMATION
        if h:
            try:
                buf = ctypes.create_unicode_buffer(1024)
                n = wintypes.DWORD(1024)
                if k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)):
                    return buf.value
            finally:
                k32.CloseHandle(h)
    return None
