"""Your panels on the MFD: which ones each switch position has, and which one is showing.

Your library can have more panels than the switch. Each position has one or more of them, and SYM moves between them.
You can change what's on each position at any time: in the editor, or in the MFD's MENU. Both save it in switch.json,
and both notice when the other one changes it, or when a panel is saved, added or deleted."""
import copy
import logging
import time

from . import situation as situations
from .panel import FIRST, POSITIONS

log = logging.getLogger("scmfd.book")
AUTO = ("auto",)       # auto.json, among the files to look at for changes (panels are strings, switch.json is None)
CONTROLS = ("controls",)       # ...and controls.json


def panel_popup(position, name, place):
    """What to say when a panel appears. place: which one it is on this position, or None if it was just opened."""
    if place is None:
        return name
    return f"{position} · {name}" + (f"\n{place[0]} OF {place[1]}" if place[1] > 1 else "")


class Book:
    EVERY_S = 0.5          # how often to look for changes

    def __init__(self, store, current=None):
        """current: the panel each position was showing last time, as {"1": id, ...}."""
        self.store = store
        self.panels = {}       # id -> panel, in order
        self.switch = {}       # position -> its panels
        self.auto = {}         # position -> {situation key: panel}: what it shows by itself (see situation.py)
        self.controls = {}     # control -> what it does instead of its usual job (DAY/NGT, SYM, CONT and GAIN)
        self.visiting = None   # a panel you opened that isn't on this position, until you move the switch or use SYM
        self.current = {}
        self._seen, self._next = {}, 0.0
        self.refresh()
        current = current if isinstance(current, dict) else {}
        for position in POSITIONS:
            if current.get(position) in self.switch[position]:
                self.current[position] = current[position]

    # ---- keeping up with the files --------------------------------------------
    def _stamps(self):
        """What to compare to notice changes: file -> when it changed, its size, and which file on the disk it is.
        The last one matters: Windows gives two saves a few milliseconds apart the same time, and their sizes can be
        the same too (panel-2 swapped for panel-5). But every save replaces the file with a new one, so that differs."""
        out = {}
        for name, path in [(pid, self.store.file(pid)) for pid in self.store.ids()] + \
                [(None, self.store.switch_path), (AUTO, self.store.auto_path), (CONTROLS, self.store.controls_path)]:
            try:
                st = path.stat()
                out[name] = (st.st_mtime_ns, st.st_size, st.st_ino)
            except OSError:
                pass
        return out

    def poll(self, now=None):
        """Look for changes now and then. True if anything changed."""
        now = time.monotonic() if now is None else now
        if now < self._next:
            return False
        self._next = now + self.EVERY_S
        return self._stamps() != self._seen and self.refresh()

    def refresh(self):
        """Read whatever has changed. True if anything's different. A panel that can't be read keeps the version
        that's already here."""
        before = self.panels, self.switch, self.auto, self.controls
        stamps, seen, found = self._stamps(), dict(self._seen), {}
        for pid in stamps:
            if pid is None or pid in (AUTO, CONTROLS):
                continue
            panel = self.panels.get(pid)
            if panel is None or stamps[pid] != seen.get(pid):
                try:
                    panel = self.store.read(self.store.file(pid))
                except OSError as e:
                    log.warning("panel %s is busy, so it'll be read again: %s", pid, e)
                    stamps[pid] = None              # anything else counts as a change, so it's tried again
                except ValueError as e:
                    if panel is None:
                        panel, message = self.store.load(pid)
                        log.warning("%s", message)
                    else:
                        log.warning("panel %s can't be read, so the MFD keeps the one it has: %s", pid, e)
            if panel is not None:
                found[pid] = panel
        self.panels = found or before[0] or {FIRST: self.store.original()}      # there's always at least one
        try:
            self._use_switch(self.store.switch(self.panels))
        except OSError as e:
            log.warning("switch.json is busy, so it'll be read again: %s", e)
            stamps[None] = None
            self._use_switch(self.store.tidy_switch({"positions": self.switch}, self.panels))
        try:
            self.auto = self.store.auto(self.panels)
        except OSError as e:
            log.warning("auto.json is busy, so it'll be read again: %s", e)
            stamps[AUTO] = None
            self.auto = self.store.tidy_auto({"positions": self.auto}, self.panels)
        try:
            self.controls = self.store.controls()
        except OSError as e:
            log.warning("controls.json is busy, so it'll be read again: %s", e)
            stamps[CONTROLS] = None
        self._seen = stamps
        return (self.panels, self.switch, self.auto, self.controls) != before

    def _use_switch(self, switch):
        for position in POSITIONS:
            old, new = self.switch.get(position, []), switch[position]
            current = self.current.get(position)
            if current not in new:
                # if it was swapped for another panel, show the one that took its place
                at = old.index(current) if current in old else 0
                self.current[position] = new[min(at, len(new) - 1)]
        self.switch = switch
        if self.visiting not in self.panels:
            self.visiting = None

    # ---- which panel is showing --------------------------------------------------
    def at(self, position):
        """The panel to show."""
        return self.visiting or self.current[position]

    def go(self, position):
        """The switch moved here."""
        self.visiting = None
        return self.current[position]

    def step(self, position, by):
        """SYM: the next or previous panel on this position. After opening one from elsewhere, it goes back first."""
        if self.visiting is None:
            ids = self.switch[position]
            self.current[position] = ids[(ids.index(self.current[position]) + by) % len(ids)]
        self.visiting = None
        return self.current[position]

    def open(self, position, pid):
        """A button or MENU opened this panel."""
        if pid in self.switch[position]:
            self.current[position], self.visiting = pid, None
        else:
            self.visiting = pid

    def put_here(self, position, pid):
        """Put a panel on this position, in place of the one it's showing now. Saved straight away. That panel stays
        in your library. If it's already on this position, this just shows it."""
        self.refresh()             # start from the newest version, in case the editor just changed it
        switch = copy.deepcopy(self.switch)
        ids = switch[position]
        if pid not in ids:
            ids[ids.index(self.current[position])] = pid
            self.store.save_switch(switch, self.panels)
        self.switch, self.current[position], self.visiting = switch, pid, None

    def best(self, position, now):
        """The panel this position shows by itself for what you're doing (a situation.Now), or None if it has none for
        that. The most particular situation that fits wins. Only panels that are on the position count."""
        best = None
        for key, pid in self.auto.get(position, {}).items():
            score = situations.fits(key, now)
            if score is not None and pid in self.switch[position] and (best is None or score > best[0]):
                best = (score, pid)
        return best and best[1]

    def choose(self, position, pid):
        """Show this panel on this position: it changed by itself."""
        self.current[position], self.visiting = pid, None

    def place(self, position):
        """(which one this is, how many there are) on this position, or None for one you opened from elsewhere."""
        if self.visiting is not None:
            return None
        ids = self.switch[position]
        return ids.index(self.current[position]) + 1, len(ids)
