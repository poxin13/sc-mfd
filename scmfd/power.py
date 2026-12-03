"""When the MFD (screen and button lights) should be on.

Automatic: on from Star Citizen's menu until it closes, then off straight away (the usual way) or a few minutes
later. While it isn't running, or is still loading, any MFD button turns the MFD on for a few minutes.
By hand (knob push or tray menu): takes priority until Star Citizen next starts or closes.
"""
import logging
import math
import threading
import time

from . import gamelog

log = logging.getLogger("scmfd.power")
MENU_WAIT_S = 120.0    # the menu normally appears about 30-35 s after launch: don't wait longer than this
LOG_EARLY_S = 2.0      # this run's log can't start before the game does (with a little room for error)


def reached_menu(now, started_at, seen_at, game_log):
    """Has this run of Star Citizen reached its menu? Returns why it counts as reached, or None.
    started_at: when the game started (None = Windows wouldn't say). seen_at: when we first saw it.
    Times are in epoch seconds. game_log: what Game.log says."""
    if game_log.menu_at is not None:
        # For about 7 seconds after launch, Game.log is still the last session's, with its menu line
        if started_at is None:
            this_run = not game_log.quit
        else:
            this_run = (game_log.started_at or 0.0) >= started_at - LOG_EARLY_S
        if this_run:
            return "its menu is up"
    if now - (started_at or seen_at or now) >= MENU_WAIT_S:
        return f"it has been running for {MENU_WAIT_S:.0f} s or more"
    return None


class PowerRules:
    """Just the rules: no hardware and no clock of its own. Times are in seconds."""

    def __init__(self, auto=True, off_after_min=5, wake_min=5, now=0.0, awake=True, down_on_close=False):
        self.auto = bool(auto)
        self.down_on_close = bool(down_on_close)    # off the moment Star Citizen closes, instead of minutes later
        self.off_after_min = off_after_min    # ...or stay on this long after it closes
        self.wake_min = wake_min              # stay on this long after a button press
        self.game = None                      # is Star Citizen running? None = not known yet
        self.manual = None if self.auto else True     # set by hand: True = on, False = off, None = automatic
        self.until = now + wake_min * 60 if awake else now    # automatic: stay on until then
        self.showing = False                  # is it showing the editor's preview?
        self.on = awake or not self.auto

    def update(self, now, game):
        """game: is Star Citizen running? None = can't tell, so nothing changes. Returns on/off."""
        if game is not None and game != self.game:
            closed = self.game is True
            self.game = game
            if self.auto:
                if game:
                    self.manual = None
                elif closed:
                    # if you'd already switched it off, closing the game doesn't switch it back on
                    stays = self.on and not self.down_on_close
                    self.until = now + self.off_after_min * 60 if stays else now
                    self.manual = None
        self.on = self._decide(now)
        return self.on

    def show(self, showing, now):
        """It's on while it shows the editor's preview, and for a few minutes after."""
        if self.showing and not showing and self.manual is None:
            self.until = max(self.until, now + self.wake_min * 60)
        self.showing = bool(showing)
        self.on = self._decide(now)

    def button(self, now):
        """Any MFD button except the knob push. True = it turned the MFD on, so that press should
        do nothing else (you couldn't see what it would do)."""
        if not self.auto or self.game or self.manual is not None:
            return False
        woke = not self.on
        self.until = max(self.until, now + self.wake_min * 60)
        self.on = True
        return woke

    def toggle(self, now):
        self.set(not self.on, now)

    def set(self, on, now):
        """Switch it by hand."""
        if self.auto and not self.game and not on:
            self.manual, self.until = None, now     # off and waiting: any button turns it on again
        elif self.auto and self.game and on:
            self.manual = None                      # on anyway while the game runs
        else:
            self.manual = bool(on)
        self.on = bool(on)

    def set_auto(self, auto, now):
        self.auto = bool(auto)
        if self.auto:
            self.manual = None
            self.until = now + self.wake_min * 60 if self.on else now
        else:
            self.manual = self.on                   # stays as it is until you change it
        self.on = self._decide(now)

    def set_times(self, now, off_after_min=None, wake_min=None):
        """Change how long it stays on. A countdown that's already running starts again with the new time."""
        if off_after_min is not None:
            self.off_after_min = off_after_min
        if wake_min is not None:
            self.wake_min = wake_min
        if self.auto and not self.game and self.manual is None and self.on:
            self.until = now + (off_after_min or wake_min) * 60

    def _decide(self, now):
        if self.showing:
            return True
        if self.manual is not None:
            return self.manual
        return bool(self.game) or now < self.until

    def describe(self, now):
        """Short explanation for the tray icon."""
        if self.on:
            if self.showing:
                return "On: showing the editor's preview"
            if self.manual:
                return "On until you turn it off"
            if self.game:
                return "On: Star Citizen is running"
            minutes = max(1, math.ceil((self.until - now) / 60))
            return f"On: turns off in {minutes} min"
        if self.manual is False:
            return "Off: push the knob to turn it on"
        return "Off: press any MFD button to turn it on"


class GameWatch(threading.Thread):
    """Checks every couple of seconds whether Star Citizen is running."""
    EVERY_S = 2.0
    MISSES = 2          # it only counts as closed after this many checks in a row

    def __init__(self, check=gamelog.sc_running, started=gamelog.sc_started_at):
        super().__init__(name="game watch", daemon=True)
        # (don't call this one _started: Thread already uses that name, and the thread couldn't start)
        self._check, self._find_start = check, started
        self.session = 0            # goes up each time the game is launched
        self.started_at = None      # when it was launched (epoch seconds), None = Windows won't say
        self.seen_at = None         # when it was first seen running
        self._missed = 0
        self._stop_event = threading.Event()
        self.running = None

    def poll(self):
        try:
            found = self._check()
            started = self._find_start() if found else None
        except Exception:
            log.exception("checking for Star Citizen failed")
            found = started = None
        if found is None:
            return                      # couldn't check: keep the last answer
        if found:
            self._missed = 0
            restarted = started and self.started_at and started != self.started_at
            if not self.running or restarted:
                self.started_at, self.seen_at = None, time.time()
                self.session += 1
            self.started_at = started or self.started_at
            self.running = True
        else:
            self._missed += 1
            if self.running is None or self._missed >= self.MISSES:
                self.running = False

    def run(self):
        while not self._stop_event.wait(self.EVERY_S):
            self.poll()

    def close(self):
        self._stop_event.set()
