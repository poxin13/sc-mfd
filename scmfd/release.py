"""Is there a newer version of the app than this one?

The MFD app asks GitHub for this project's latest release when it starts and once a day, unless you've switched that
off, and whenever you ask from the tray menu or the editor's Settings tab. It's one small request, the same for
everyone, so nothing about you or your setup is sent. It only ever says that there's a newer one: nothing is downloaded
or installed, and the page it opens is always this project's own releases page (PAGE), never an address from the reply.
The editor never asks GitHub anything."""
import json
import logging
import re
import threading
import time
import urllib.error
import urllib.request

from . import __version__

log = logging.getLogger("scmfd.release")
URL = "https://api.github.com/repos/poxin13/sc-mfd/releases/latest"
PAGE = "https://github.com/poxin13/sc-mfd/releases/latest"
USER_AGENT = "scmfd-release/1.0"
MAX_BYTES = 256 * 1024
CHECK_EVERY_S = 24 * 3600              # how often to look by itself
VERSION = re.compile(r"v?(\d{1,4}(?:\.\d{1,4}){0,3})")


def _text(version):
    """ "v1.2.0" -> "1.2.0", or None if it isn't a version."""
    found = VERSION.fullmatch(version.strip(" ")) if isinstance(version, str) else None
    return found.group(1) if found else None


def numbers(version):
    """ "v1.2.0" -> (1, 2), to compare with: 1.2 and 1.2.0 are the same version. None if it isn't a version."""
    text = _text(version)
    if text is None:
        return None
    parts = [int(part) for part in text.split(".")]
    while len(parts) > 1 and parts[-1] == 0:
        parts.pop()
    return tuple(parts)


def newer(found, have=__version__):
    """The version found, such as "1.0.1", if it's newer than the one you have. Otherwise None."""
    theirs, ours = numbers(found), numbers(have)
    return _text(found) if theirs is not None and ours is not None and theirs > ours else None


def read(body):
    """The latest release's name (such as "v1.0.1") from GitHub's reply, or a ValueError."""
    data = json.loads(body)
    if not isinstance(data, dict) or numbers(data.get("tag_name")) is None:
        raise ValueError("the reply doesn't name a version")
    if data.get("draft") is True or data.get("prerelease") is True:
        raise ValueError("that isn't a finished release")
    return data["tag_name"]


def fetch(url=URL):
    """The latest release's name, or None if the project has no releases yet. Raises OSError or ValueError."""
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/vnd.github+json"})
    try:
        with urllib.request.urlopen(req, timeout=20) as reply:
            body = reply.read(MAX_BYTES + 1)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise
    if len(body) > MAX_BYTES:
        raise ValueError("the reply is too big to be about a release")
    return read(body.decode("utf-8"))


class Releases:
    """Whether there's a newer version, for the MFD app: looked up in the background, and never in the way."""

    def __init__(self, network=True, get=None, check=True, have=__version__):
        """network: may it use the internet at all (never in tests, previews or the editor). check: you want it to
        look by itself, when the app starts and once a day."""
        self.network, self._get, self.check, self.have = network, get, bool(check), have
        self.newer = None           # a newer version than this one, such as "1.0.1"
        self.error = None           # why the last look didn't work
        self.checked = None         # when it last got an answer (time.time())
        self.checking = False
        self._asked = False
        self._wake = threading.Event()
        self._thread = None

    def choose(self, check):
        """Switch looking by itself on or off. Switching it on looks straight away, if it hasn't yet."""
        self.check = bool(check)
        self._wake.set()

    def check_now(self):
        """You asked, so look now, whether or not it looks by itself."""
        if not self.network:
            return
        self._asked = self.checking = True
        self._wake.set()
        self.start()

    def start(self):
        if self.network and self._thread is None:
            self._thread = threading.Thread(target=self._loop, name="release", daemon=True)
            self._thread.start()

    def _loop(self):
        looked = None
        while True:
            due = self.check and (looked is None or time.monotonic() - looked >= CHECK_EVERY_S)
            if self._asked or due:
                self._asked, looked = False, time.monotonic()
                self.refresh()
            self._wake.wait(600)
            self._wake.clear()

    def refresh(self):
        """Look for a newer version. A problem never matters: it just isn't known this time."""
        self.checking = True
        try:
            found = (self._get or fetch)()
            self.newer = newer(found, self.have) if found else None
            self.error, self.checked = None, time.time()
            log.info("latest release: %s (this is %s)%s", found or "none yet", self.have, ", which is newer" if self.newer else "")
        except Exception as e:
            self.error = str(e)
            log.info("couldn't look for a newer version this time: %s", e)
        finally:
            self.checking = False
