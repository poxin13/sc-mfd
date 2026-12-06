"""Show on MFD: the MFD shows the editor's live preview.

The app only gets pictures from the editor, never a panel, so unsaved changes can't affect the code that sends keys.
While the preview is on the MFD, the MFD's buttons are passed to the editor and the app sends nothing to the game.

The app decides whether the preview can be shown. If the editor closes, stops answering or sends something that
isn't a picture, the MFD goes straight back to its own page.

The editor's Settings tab uses the same connection. The app sends what its settings are, and the editor sends the ones
you choose, as the same commands the tray menu uses. The app checks each one again before using it."""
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
# what the Settings tab can change: tray-menu commands, such as "flash:50" or "auto:off"
COMMANDS = frozenset({"auto", "power-down", "off_after", "wake", "backlight", "lights", "flash", "alert-test", "animation",
                      "play-animation", "sound", "sound-volume", "sound-test", "startup", "gamelog", "telemetry-on",
                      "signal-lost", "effect", "auto-panels", "ships", "ships-update", "update-check", "check-update", "hangar-update", "alert-hit", "alert-missile", "link-style", "link-demo", "clock"})
MAX_COMMANDS, MAX_COMMAND = 20, 600     # at once, and letters in each


def usable(command):
    """Is this something the Settings tab may ask for?"""
    return isinstance(command, str) and len(command) <= MAX_COMMAND and command.isprintable() and \
        command.partition(":")[0] in COMMANDS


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
        self._commands = queue.Queue()  # settings chosen in the editor
        self.found = 0                 # goes up each time an editor is found, so the app tells it its settings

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

    def position(self, n):
        self._out.put(("/api/mfd/position", {"position": str(n)}))

    def step(self, by):
        self._out.put(("/api/mfd/step", {"by": by}))

    def view(self, glow, brightness):
        self._out.put(("/api/view", {"glow": glow, "brightness": brightness}))

    @property
    def connected(self):
        return self._address is not None

    def commands(self):
        """Settings chosen in the editor since last time, in order."""
        out = []
        while True:
            try:
                out.append(self._commands.get_nowait())
            except queue.Empty:
                return out

    def settings(self, state):
        """Tell the editor what the settings are now."""
        self._out.put(("/api/mfd/settings", state))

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
                    self.found += 1
                    log.info("found the editor")
                self._take(reply.getheader("X-Commands"))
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

    def _take(self, header):
        if not header:
            return
        try:
            wanted = json.loads(header)
        except ValueError:
            wanted = None
        if not isinstance(wanted, list) or len(wanted) > MAX_COMMANDS or not all(usable(c) for c in wanted):
            log.warning("the editor sent settings that can't be used")
            return
        for command in wanted:
            self._commands.put(command)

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

