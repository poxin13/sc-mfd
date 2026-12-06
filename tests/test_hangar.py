"""The exec hangar's timings: downloaded from exec.xyxyll.com now and then, or not at all once that's switched off in
Settings, when the widget keeps using the last timings it has. A stand-in for the site: the internet isn't used."""
import pathlib
import sys
import tempfile
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from scmfd import hangar as H  # noqa: E402

APP_JS = """/** @version 9.9.9 */
const CYCLE_DRIFT_MS = 300;
const DESIGN_ONLINE_MIN  = 65;
const DESIGN_OFFLINE_MIN = 120;
const INITIAL_OPEN_TIME = new Date('2026-12-01T10:00:00.000-04:00');
"""
PAGE = "<p>Updated <b>December 1, 2026</b> for Star Citizen Patch 4.10.4-LIVE</p>"
asked = []


def site(url):
    asked.append(url)
    return APP_JS if url == H.APP_JS_URL else PAGE


def wait(check, secs=3.0):
    end = time.monotonic() + secs
    while time.monotonic() < end:
        if check():
            return True
        time.sleep(0.02)
    return False


tmp = tempfile.TemporaryDirectory()
H.CACHE_PATH = pathlib.Path(tmp.name) / "hangar_cache.json"
H._fetch = site

# switched off from the start: nothing is ever asked for, and the built-in timings are used
h = H.HangarStatus(refresh_hours=6, network=False)
h.start()
time.sleep(0.3)
assert not asked and not h._running and not H.CACHE_PATH.exists()
assert h.status() == {"patch": H.BUILTIN["patch"], "updated": H.BUILTIN["updated"], "checked": False, "problem": False}
before = h.state(now=1_800_000_000)
print("switched off: nothing is downloaded, and the timings it has are used")

# switched on: it looks straight away
h.choose(True)
assert wait(lambda: h.status()["checked"]) and asked == [H.APP_JS_URL, H.PAGE_URL]
assert h.status() == {"patch": "4.10.4-LIVE", "updated": "December 1, 2026", "checked": True, "problem": False}
assert h.params["initial_open"] == "2026-12-01T10:00:00.000-04:00" and wait(H.CACHE_PATH.exists)
assert h.state(now=1_800_000_000) != before, "the new timings are used"

# switched off again: it stops asking, even when it would have looked again
h.choose(False)
h._wake.set()
time.sleep(0.3)
assert len(asked) == 2 and h.status()["checked"]
print("switched on: it looks straight away, and stops when it's switched off again")

# on again: it looks straight away, without a second thread
h.choose(True)
assert wait(lambda: len(asked) == 4)
assert sum(1 for t in __import__("threading").enumerate() if t.name == "hangar") == 1

# a download that fails keeps the timings it had, and says so
h.choose(False)


def broken(url):
    asked.append(url)
    raise OSError("no internet")


H._fetch = broken
h.refresh()
assert h.status() == {"patch": "4.10.4-LIVE", "updated": "December 1, 2026", "checked": True, "problem": True}

# a new start uses the cached timings without downloading anything
H._fetch = site
again = H.HangarStatus(network=False)
assert again.status()["patch"] == "4.10.4-LIVE" and again.state(now=1_800_000_000) == h.state(now=1_800_000_000)
print("a failed download keeps the timings it had, and the last good ones are kept for next time")
print("ALL OK")
