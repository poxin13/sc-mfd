"""Show on MFD: the MFD shows the editor's live preview.

The app only gets pictures from the editor, never a panel, so unsaved changes can't affect the code that sends keys.
While the preview is on the MFD, the MFD's buttons are passed to the editor and the app sends nothing to the game.

The app decides whether the preview can be shown. If the editor closes, stops answering or sends something that
isn't a picture, the MFD goes straight back to its own page."""
import http.client
import json
import logging
import queue
import threading
import time
import zlib
from urllib.parse import urlencode

from .config import DATA

log = logging.getLogger("scmfd.mirror")
LOOK_S = 1.0           # how often to look for the editor
ANSWER_S = 4.0         # the editor always answers sooner than this (it waits 1 s at most)
MAX_SIZE = 2048        # largest picture to accept, in pixels


class Mirror:
    """Gets pictures from the editor in the background. The app's main thread uses everything else."""

    def __init__(self, folder=DATA):
        self.where = folder / "editor.json"
        self.blocked = "starting"      # why the MFD can't show the preview right now, or "" if it can
        self._showing = False
        self._picture = None           # (number, size, pixels)
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._out = queue.Queue()
        self._address = None           # (port, key) of the editor that's answering

    # ---- used by the app's main thread ------------------------------------------
    def start(self):
        for work, name in ((self._receive, "mirror"), (self._send, "mirror buttons")):
            threading.Thread(target=work, name=name, daemon=True).start()

    @property
    def showing(self):
        return self._showing and not self.blocked

    def picture(self):
        """The newest picture, as (number, size, RGBA pixels), or None."""
        with self._lock:
            return self._picture if self.showing else None

    def button(self, key, down):
        self._out.put(("/api/mfd/button", {"button": key, "down": down}))

    def view(self, glow, brightness):
        self._out.put(("/api/view", {"glow": glow, "brightness": brightness}))

    def stop_showing(self):
        """Turned off on the MFD itself."""
        self._off()
        self._out.put(("/api/mfd/show", {"on": False}))

    def close(self):
        self._stop.set()
        self._off()
        self._out.put(None)

    # ---- background -------------------------------------------------------------
    def _off(self):
        with self._lock:
            self._showing, self._picture = False, None

    def _find(self):
        try:
            data = json.loads(self.where.read_text(encoding="utf-8"))
            port, key = int(data["port"]), str(data["key"])
            return (port, key) if 0 < port < 65536 and key.isascii() and key.isprintable() else None
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def _receive(self):
        while not self._stop.is_set():
            address = self._find()
            if address is not None:
                try:
                    self._follow(address)
                except (OSError, http.client.HTTPException, ValueError, zlib.error, MemoryError) as e:
                    if self._address is not None:
                        log.info("the editor stopped answering (%s)", type(e).__name__)
                except Exception:
                    log.exception("Show on MFD had a problem")
            self._address = None
            self._off()
            self._stop.wait(LOOK_S)

    def _follow(self, address):
        """Stay connected to one editor until it stops answering. Anything unexpected raises an error."""
        port, key = address
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=ANSWER_S)
        try:
            have = -1
            while not self._stop.is_set():
                query = urlencode({"blocked": self.blocked, "have": have})
                connection.request("GET", f"/api/mfd/picture?{query}", headers={"X-Editor-Key": key, "X-From": "mfd"})
                reply = connection.getresponse()
                show = reply.getheader("X-Show")
                if reply.status != 200 or show not in ("0", "1"):
                    raise ValueError("that isn't the editor")
                if self._address is None:
                    self._address = address
                    log.info("found the editor")
                if show == "0":
                    reply.read(1024)
                    have = -1
                    self._off()
                    continue
                size, number = int(reply.getheader("X-Size", "")), int(reply.getheader("X-Frame", ""))
                if not 0 < size <= MAX_SIZE:
                    raise ValueError("that isn't a picture")
                body = reply.read(size * size * 4 + 1024)
                if not reply.isclosed():
                    raise ValueError("that's too big to be a picture")
                with self._lock:
                    current = self._picture
                if body:
                    unzip = zlib.decompressobj(31)
                    pixels = unzip.decompress(body, size * size * 4 + 1)
                    if len(pixels) != size * size * 4:
                        raise ValueError("that isn't a picture")
                    with self._lock:
                        self._picture, self._showing = (number, size, pixels), True
                    have = number
                elif current is None or current[0] != number:
                    have = -1             # it thinks we have this picture, so ask for it again
        finally:
            connection.close()

    def _send(self):
        """Pass on buttons, the knob and CONT, in order."""
        while True:
            job = self._out.get()
            if job is None:
                return
            address = self._address or self._find()
            if address is None:
                continue
            port, key = address
            connection = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
            try:
                connection.request("POST", job[0], body=json.dumps(job[1]),
                                   headers={"X-Editor-Key": key, "X-From": "mfd", "Content-Type": "application/json"})
                connection.getresponse().read(65536)
            except (OSError, http.client.HTTPException):
                pass              # the editor has closed, so there's nobody to tell
            finally:
                connection.close()


class PanelFile:
    """Notices when the saved panel changes, so saving in the editor updates the MFD straight away."""
    EVERY_S = 0.5

    def __init__(self, store):
        self.store = store
        self._seen = self._stamp()
        self._next = 0.0

    def _stamp(self):
        try:
            st = self.store.path.stat()
            return st.st_mtime_ns, st.st_size
        except OSError:
            return None

    def poll(self, now=None):
        """The new panel if it has changed, or None. An unreadable one is never used."""
        now = time.monotonic() if now is None else now
        if now < self._next:
            return None
        self._next = now + self.EVERY_S
        stamp = self._stamp()
        if stamp is None or stamp == self._seen:
            return None
        self._seen = stamp
        try:
            return self.store.read(self.store.path)
        except (OSError, ValueError) as e:
            log.warning("the saved panel can't be read, so the MFD keeps the one it has: %s", e)
            return None
