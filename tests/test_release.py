"""Looking for a newer version of the app: what counts as newer, GitHub's reply, and what the MFD app does with it
(the tray menu and the Settings tab). Nothing here uses the internet, opens a browser or starts a program."""
import copy
import json
import os
import pathlib
import sys
import types

os.environ["SDL_VIDEODRIVER"] = "dummy"
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import scmfd.app as A  # noqa: E402
from scmfd import __version__, config, keys as K, pages, panel as P, release as R  # noqa: E402


def no_internet(*args, **kwargs):
    raise SystemExit("FAILED: tried to use the internet")


R.urllib.request.urlopen = no_internet

# ---- which version is newer
assert R.numbers("v1.2.3") == (1, 2, 3) and R.numbers("1.2") == (1, 2) and R.numbers(" v10.0.1 ") == (10, 0, 1)
assert R.numbers("1.2.0") == R.numbers("1.2") == R.numbers("v1.2.0.0"), "1.2 and 1.2.0 are the same version"
for junk in ("", "v", "latest", "1.2-beta", "1..2", "1.2.3.4.5", "v1.2.3; rm", "12345.1", None, 5, ["1.0"], "1.0\n2.0"):
    assert R.numbers(junk) is None, junk
assert R.newer("v1.0.1", "1.0.0") == "1.0.1" and R.newer("2.0", "1.9.9") == "2.0" and R.newer("v1.10.0", "1.9.0") == "1.10.0"
for found, have in (("v1.0.0", "1.0.0"), ("1.0", "1.0.0"), ("v0.9.9", "1.0.0"), ("v1.0.0", "1.0.1"), ("nonsense", "1.0.0"), ("v2.0", "?")):
    assert R.newer(found, have) is None, (found, have)
assert R.newer("v99.0.0") == "99.0.0" and R.newer(f"v{__version__}") is None, "compared with this version, unless told otherwise"
print("versions: 1.10 is newer than 1.9, 1.2 is 1.2.0, and anything that isn't a version is never newer")

# ---- GitHub's reply
assert R.read(json.dumps({"tag_name": "v1.4.0", "html_url": "https://example.com/elsewhere", "draft": False})) == "v1.4.0"
for bad in ("", "{", "[]", "null", '"v1.4.0"', json.dumps({"tag_name": "nightly"}), json.dumps({"tag_name": 5}), json.dumps({"name": "v1.4.0"}),
            json.dumps({"tag_name": "v1.4.0", "draft": True}), json.dumps({"tag_name": "v1.4.0", "prerelease": True})):
    try:
        R.read(bad)
        raise AssertionError(bad)
    except ValueError:
        pass
assert R.PAGE == "https://github.com/poxin13/sc-mfd/releases/latest" and R.URL.startswith("https://api.github.com/repos/poxin13/sc-mfd/")
print("GitHub's reply: only a finished release with a version for a name counts, and no address in it is ever used")

# ---- keeping an eye out
replies = []


def get():
    reply = replies.pop(0)
    if isinstance(reply, Exception):
        raise reply
    return reply


quiet = R.Releases(network=False, get=get, have="1.0.0")
quiet.start()
quiet.check_now()
assert quiet._thread is None and quiet.newer is None and not quiet.checking, "without the internet (tests, previews), it never looks"

rel = R.Releases(get=get, have="1.0.0")
assert rel.check and rel.newer is None and rel.checked is None and rel.error is None
replies[:] = ["v1.0.0"]
rel.refresh()
assert rel.newer is None and rel.checked and rel.error is None, "this one is the newest"
replies[:] = ["v1.1.0"]
rel.refresh()
assert rel.newer == "1.1.0" and rel.error is None
replies[:] = [OSError("no internet")]
rel.refresh()
assert rel.newer == "1.1.0" and rel.error == "no internet", "a check that fails doesn't forget what it knew"
replies[:] = [ValueError("the reply doesn't name a version")]
rel.refresh()
assert rel.newer == "1.1.0" and rel.error
replies[:] = [None]                 # the project has no releases yet
rel.refresh()
assert rel.newer is None and rel.error is None, "no releases at all isn't a problem"
replies[:] = ["v0.9.0"]
rel.refresh()
assert rel.newer is None and not rel.checking
quiet.choose(False)
assert quiet.check is False
quiet.choose(True)
assert quiet.check is True and quiet._thread is None
print("looking: says when there's a newer one, and a failed look or no releases never matters")

# ---- in the MFD app: the tray menu and the Settings tab
K._key_event = K.KeySender.__init__ = lambda *a, **k: (_ for _ in ()).throw(SystemExit("FAILED: tried to send a real key"))
saved, opened, started = [], [], []
A.save_config = lambda cfg: saved.append(copy.deepcopy(cfg))
A.save_state = pages.save_config = lambda *a: None
A.checks.telemetry_enabled = lambda: None
A.webbrowser.open = opened.append
A.App._start_program = staticmethod(started.append)
cfg = config._merge(config.DEFAULTS, {"gamelog": {"enabled": False}, "telemetry": {"enabled": False}, "hangar": {"enabled": False}})
assert cfg["updates"] == {"check": True}, "it looks for a new version unless you switch that off"
P.apply(P.starter(), cfg)
app = A.App(types.SimpleNamespace(snapshot="x", window=False, map=False, list=False, verbose=False), cfg=cfg,
            keys=types.SimpleNamespace(send=lambda k: None, hold=lambda *a, **k: None, release=lambda: None, close=lambda **k: None))
app.start()
rel = app.releases
assert not rel.network and rel._thread is None and rel.check, "here, as in any preview, it never uses the internet"


def version_item():
    items = [i for i in app.tray_menu() if "ersion" in i.text or "pdate" in i.text]
    assert len(items) == 1, [i.text for i in app.tray_menu()]
    return items[0]


def state():
    return app.settings_state()["version"]


assert version_item() == A.Item(f"Check for updates (version {__version__})", "check-update")
assert state() == {"have": __version__, "newer": None, "check": True, "checking": False, "checked": False, "problem": False}, \
    "what the Settings tab is told. No address is in it: the editor has the releases page written in"
page = (pathlib.Path(A.__file__).parent / "web" / "editor.js").read_text(encoding="utf-8")
assert f'const RELEASES_PAGE = "{R.PAGE}";' in page, "and it's the same page"
looked = []
rel.check_now = lambda: looked.append(1)
app.on_tray("check-update")
assert looked == [1], "the tray menu and the Settings tab can both ask it to look now"
rel._get = get
replies[:] = [f"v{__version__}"]
rel.refresh()
assert version_item() == A.Item(f"Version {__version__} is up to date: check now", "check-update") and state()["checked"] is True
replies[:] = [OSError("offline")]
rel.refresh()
assert version_item() == A.Item("Update check failed: check now", "check-update") and state()["problem"] is True
rel.checking = True
assert version_item() == A.Item("Checking for updates…", enabled=False) and state()["checking"] is True
rel.checking = False
replies[:] = ["v99.1.0"]
rel.refresh()
assert version_item() == A.Item("Update available: version 99.1.0 (open the download page)", "download")
assert state()["newer"] == "99.1.0" and state()["problem"] is False
app.on_tray("download")
assert opened == [R.PAGE] and not started, "it opens this project's releases page in your browser. Nothing is downloaded or installed"
rel.newer = None
app.on_tray("download")
assert opened == [R.PAGE] * 2, "(and still that page if the menu was open while it changed)"

for command in ("update-check:on", "update-check:off", "check-update"):
    assert A.editor_may_ask(command), command
assert not A.editor_may_ask("download"), "the Settings tab has a link of its own"
app.on_tray("update-check:off")
assert saved[-1]["updates"] == {"check": False} and rel.check is False and state()["check"] is False
for junk in ("update-check:", "update-check:maybe", "update-check:1"):
    app.on_tray(junk)
assert app.cfg["updates"] == {"check": False}
app.on_tray("update-check:on")
assert saved[-1]["updates"] == {"check": True} and rel.check is True
off = A.App(types.SimpleNamespace(snapshot="x", window=False, map=False, list=False, verbose=False),
            cfg=config._merge(cfg, {"updates": {"check": False}}),
            keys=types.SimpleNamespace(send=lambda k: None, hold=lambda *a, **k: None, release=lambda: None, close=lambda **k: None))
assert off.releases.check is False, "and it's remembered"
print("the MFD app: a line in the tray menu, the Settings tab's switch, and only ever this project's own releases page")
