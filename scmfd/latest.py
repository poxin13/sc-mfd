"""Runs slow device commands on a worker thread, always using the newest value."""
import logging
import threading
import time

log = logging.getLogger("scmfd.latest")
_NOTHING = object()


class Latest:
    """Calls apply(value) on its own thread whenever the value changes. Older values that haven't been
    sent yet are skipped, and a failed one is retried until it works (the device may be unplugged or
    still starting up). apply() returns True once the device has accepted the value."""

    def __init__(self, name, apply, retry=(1, 2, 5, 10, 30)):
        self.name = name
        self._apply = apply
        self._retry = retry          # seconds to wait after each failure in a row
        self._cond = threading.Condition()
        self._want = _NOTHING
        self._round = 0              # goes up on refresh(), so the same value is sent again
        self._done = None            # (value, round) the device has accepted, None = not known
        self._stop = False
        self._thread = None

    def set(self, value):
        with self._cond:
            if self._stop or (self._want is not _NOTHING and self._want == value):
                return
            self._want = value
            self._start()
            self._cond.notify_all()

    @property
    def settled(self):
        """True once the device has accepted the newest value."""
        with self._cond:
            return self._settled()

    def refresh(self):
        """Send the current value again: the device may have forgotten it (replugged, PC woke up)."""
        with self._cond:
            self._round += 1
            self._cond.notify_all()

    def close(self, value=_NOTHING, timeout=4.0):
        """Send one last value (if given), then stop. Returns True if the device accepted everything."""
        with self._cond:
            if value is not _NOTHING:
                self._want = value
                self._start()
            self._stop = True
            self._cond.notify_all()
            thread = self._thread
        if thread is not None:
            thread.join(timeout)
        with self._cond:
            return self._settled()

    def _start(self):
        if self._thread is None:
            self._thread = threading.Thread(target=self._run, name=self.name, daemon=True)
            self._thread.start()

    def _settled(self):
        return self._want is _NOTHING or self._done == (self._want, self._round)

    def _run(self):
        fails = last_tries = 0
        while True:
            with self._cond:
                self._cond.wait_for(lambda: self._stop or not self._settled())
                if self._settled():
                    return           # only stops once there's nothing left to send
                job = (self._want, self._round)
                # Until it's confirmed, the device could be in either state, and the same goes if it fails.
                # Otherwise, switching back to the last value now would look like there's nothing to do.
                self._done = None
            try:
                ok = self._apply(job[0])
            except Exception:
                log.exception("%s: command failed", self.name)
                ok = False
            if ok:
                if fails:
                    log.info("%s: responding again", self.name)
                fails = 0
                with self._cond:
                    self._done = job
                continue
            fails += 1
            if fails == 1:
                log.warning("%s: no response, will keep trying", self.name)
            with self._cond:
                stopping = self._stop
                if not stopping:
                    delay = self._retry[min(fails, len(self._retry)) - 1]
                    self._cond.wait_for(lambda: self._stop or (self._want, self._round) != job, timeout=delay)
            if stopping:
                last_tries += 1
                if last_tries >= 3:
                    return
                time.sleep(0.3)
