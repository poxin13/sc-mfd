"""The MFD's other controls (DAY/NGT, SYM, CONT and GAIN): each does its usual job, or the one you've given it.
It uses the real app code and the real editor session, with a temporary folder and stand-ins for the MFD, its screen
and the key sender."""
import copy
import json
import logging
import os
import pathlib
import sys
import tempfile
import types

os.environ["SDL_VIDEODRIVER"] = "dummy"
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import pygame  # noqa: E402,F401

import scmfd.app as A  # noqa: E402
from scmfd import config, editor as E, keys, pages, panel as P  # noqa: E402
from scmfd.editor import Conflict  # noqa: E402
from scmfd.panel import PanelError  # noqa: E402


def never(*args, **kwargs):
    raise SystemExit("FAILED: tried to send a real key")


def no_hardware(*args, **kwargs):
    raise SystemExit("FAILED: tried to use the real MFD's screen, lights, tray or game watcher")


keys._key_event = keys.KeySender.__init__ = never
A.Screen = A.Lights = A.Tray = A.GameWatch = A.find_screen = no_hardware
logging.getLogger("scmfd").setLevel(logging.ERROR + 1)
states = []
A.save_config = pages.save_config = lambda cfg: None
A.save_state = states.append
A.load_state = lambda: copy.deepcopy(states[-1]) if states else {}
active = ["starcitizen.exe"]
pages.keys.foreground_exe = lambda: active[0]
tmp = tempfile.TemporaryDirectory()
store = P.Store(pathlib.Path(tmp.name) / "my setup")
F8, RALT_K = keys.parse("f8"), keys.parse("ralt+k")


def refused(work, where=None):
    try:
        work()
    except PanelError as e:
        assert where is None or e.where == where, (e.where, where)
        return str(e)
    raise AssertionError("this should have been refused")


# ---- what a control can be given to do
assert set(P.CONTROLS) == {"mode_day", "mode_ngt", "sym_up", "sym_down", "cont_up", "cont_down", "gain_up", "gain_down"}
assert P.clean_controls({}) == {} and P.clean_controls({"gain_up": None}) == {}, "nothing chosen: its usual job"
rules = P.clean_controls({"gain_down": {"does": "nothing"}, "gain_up": {"does": "keys", "keys": " RALT + K ", "name": "zoom  in", "run": "calc"},
                          "sym_up": {"does": "open", "panel": "panel-4", "keys": "f1"}, "cont_up": {"does": "panel_next"},
                          "cont_down": {"does": "panel_prev"}, "mode_day": {"does": "stopwatch"}})
assert rules == {"mode_day": {"does": "stopwatch"}, "sym_up": {"does": "open", "panel": "panel-4"}, "cont_up": {"does": "panel_next"},
                 "cont_down": {"does": "panel_prev"}, "gain_up": {"does": "keys", "keys": "ralt+k", "name": "ZOOM IN"},
                 "gain_down": {"does": "nothing"}}, rules
assert P.clean_controls(rules) == rules and list(rules) == [c for c in P.CONTROLS if c in rules], "only known settings, in order"
assert P.clean_controls({"gain_up": {"does": "keys"}}) == {"gain_up": {"does": "keys", "keys": ""}}, "keys can be chosen afterwards"
assert P.clean_controls({"gain_up": {"does": "open"}}) == {"gain_up": {"does": "open", "panel": ""}}
for bad in (None, [], "x", {"osb1": {"does": "nothing"}}, {"brt_push": {"does": "nothing"}}, {"gain_up": "keys"}, {"gain_up": {}},
            {"gain_up": {"does": "usual"}}, {"gain_up": {"does": ["keys"]}}, {"gain_up": {"does": "keys", "keys": "nokey"}},
            {"gain_up": {"does": "keys", "keys": 5}}, {"gain_up": {"does": "keys", "keys": "f8", "name": "N" * 31}},
            {"gain_up": {"does": "open", "panel": "../ship"}}, {"gain_up": {"does": "open", "panel": 4}}):
    refused(lambda bad=bad: P.clean_controls(bad))
print("what a control can do: send keys, change or open a panel, the stopwatch, or nothing. Anything else is refused")

# ---- the file
assert store.controls() == {} and not store.controls_path.exists(), "no file: every control does its usual job"
assert store.save_controls({"gain_up": {"does": "keys", "keys": "F8"}}) == {"gain_up": {"does": "keys", "keys": "f8"}}
assert json.loads(store.controls_path.read_text()) == {"format": 1, "controls": {"gain_up": {"does": "keys", "keys": "f8"}}}
assert store.controls() == {"gain_up": {"does": "keys", "keys": "f8"}}
refused(lambda: store.save_controls({"gain_up": {"does": "fly"}}))
assert store.controls() == {"gain_up": {"does": "keys", "keys": "f8"}}, "refused, so nothing changed"
store.controls_path.write_text(json.dumps({"format": 1, "controls": {"gain_up": {"does": "fly"}, "sym_up": {"does": "nothing"}, "x": 1}}))
assert store.controls() == {"sym_up": {"does": "nothing"}}, "reading: what isn't right is left out, and the rest is used"
for junk in ("{", "[]", "null", '{"controls": 5}'):
    store.controls_path.write_text(junk)
    assert store.controls() == {}, junk
store.controls_path.unlink()
print("controls.json: checked when it's saved, and a damaged one never stops anything")

# ---- on the MFD
ship = P.starter()
for n, b in enumerate(ship["buttons"].values()):
    if "choices" in b:
        b["choices"] = ["f1", "f2", "f3"]
    elif not b.get("in_game"):
        b["keys"] = f"ralt+{'abcdefghijklmnopqrstuvwxyz'[n]}"
P._write(store.original_path, P.clean(ship))
store.set_up()
second = store.add(P.clean({"format": 1, "name": "MINING", "buttons": {"11": {"label": "LASER", "keys": "m"}}}))
store.save_switch({"1": ["ship", second], "2": ["panel-2"], "3": ["panel-3"]}, store.ids())
BUTTONS = {**{str(n): f"osb{n}" for n in range(1, 21)}, **{str(20 + n): f"inner{n}" for n in range(1, 17)},
           **{str(40 + n): a for n, a in enumerate(("brt_up", "brt_down", "brt_push", "cont_up", "cont_down", "mode_day", "mode_ngt",
                                                     "profile_1", "profile_2", "profile_3", "sym_up", "sym_down", "gain_up", "gain_down"))}}


class Keys:
    def __init__(self):
        self.sent = []

    def send(self, k):
        self.sent.append(list(k))

    def hold(self, k, ok=None):
        self.sent.append("hold")

    def release(self):
        pass

    def close(self, timeout=0):
        pass


cfg = config._merge(config.DEFAULTS, {"gamelog": {"enabled": False}, "telemetry": {"enabled": False}, "hangar": {"enabled": False},
                                      "controls": {"mapped": True, "buttons": BUTTONS}})
app = A.App(types.SimpleNamespace(snapshot=None, window=True, map=False, list=False, verbose=False, editor=True), cfg=cfg,
            keys=Keys(), store=store)
app.start()
assert not app.hardware and app.mfd_screen is None, "never the real MFD"
app.book.EVERY_S = 0.0
app.check_monitor, app.stopwatch = lambda: None, A.Stopwatch(clock=lambda: app.t)
app.tel.update = lambda dt: None
app.hw.poll = lambda: []


def step(secs=0.05):
    for _ in range(max(1, round(secs / 0.05))):
        app.update(0.05)


def press(act):
    number = app.hw.buttons_for(act)[0]
    app.on_input(("button", number, True))
    step()
    app.on_input(("button", number, False))
    step()


def give(**jobs):
    """Save what the controls do, as the editor does. The app notices by itself."""
    store.save_controls(jobs)
    step(0.2)
    assert app.book.controls == P.clean_controls(jobs)


def said():
    return app.pages["SHIP"].note[0]


step(3.0)
ship_page = app.pages["SHIP"]
assert app.page is ship_page and app.panel_id == "ship" and app.book.controls == {}

# their usual jobs
lights, glow = app.lights, app.glow
press("mode_day")
assert app.lights == lights + 10
press("mode_ngt")
assert app.lights == lights
press("cont_down")
assert app.glow < glow
press("cont_up")
assert app.glow == glow
press("sym_down")
assert app.panel_id == second
press("sym_up")
assert app.panel_id == "ship"
press("gain_up")
assert app.popup[1] == "GAIN UP" and app.keys.sent == [], "GAIN is spare"
step(4.0)
print("usual jobs: DAY and NGT the lights, CONT the glow, SYM the panel, and GAIN is spare")

# a job of your own: keys
give(gain_up={"does": "keys", "keys": "f8", "name": "ZOOM IN"}, gain_down={"does": "keys", "keys": "ralt+k"})
press("gain_up")
assert app.keys.sent == [F8] and said() == "ZOOM IN" and app.popup is None, "its keys are sent, and it says so"
press("gain_down")
assert app.keys.sent == [F8, RALT_K] and said() == "GAIN DOWN", "without a message of its own, it's named after the control"
press("mode_day")
assert app.lights == lights + 10 and len(app.keys.sent) == 2, "the other controls keep their usual jobs"
press("mode_ngt")
active[0] = "notepad.exe"
press("gain_up")
assert len(app.keys.sent) == 2 and said() == "NOT SENT - GAME NOT ACTIVE", "only ever to the game"
active[0] = "starcitizen.exe"
step(3.0)
ship_page.armed = (17, app.t)                   # EJECT? PRESS AGAIN is up
press("gain_up")
assert app.keys.sent[-1] == F8 and ship_page.armed[0] is None, "like any other button, it cancels a prompt that was waiting"
app.goto("MENU")
before = len(app.keys.sent)
press("gain_up")
assert len(app.keys.sent) == before and app.popup[1] == "GAIN UP", "only on your panel: on MENU and the other pages, it's as usual"
app.go_home()
step(3.0)
app.mirroring = True                            # the editor's preview is on the MFD: nothing is sent to the game
press("gain_up")
assert len(app.keys.sent) == before
app.mirroring = False
app.panel_guard = app.t + 5.0                   # the panel has only just appeared
press("gain_up")
assert len(app.keys.sent) == before, "a panel's first moment: nothing is sent"
app.panel_guard = -1.0
give(gain_up={"does": "keys", "keys": ""})
press("gain_up")
assert len(app.keys.sent) == before and "NO KEY SET" in said()
print("keys of your own: sent only to the game, only on your panel, never during Show on MFD")

# the other jobs
give(gain_up={"does": "panel_next"}, gain_down={"does": "panel_prev"}, sym_up={"does": "nothing"}, sym_down={"does": "nothing"},
     cont_up={"does": "open", "panel": second}, cont_down={"does": "open", "panel": "panel-99"}, mode_day={"does": "stopwatch"})
step(3.0)
press("sym_down")
assert app.panel_id == "ship", "SYM does nothing now"
press("gain_up")
assert app.panel_id == second
press("gain_down")
assert app.panel_id == "ship"
glow = app.glow
press("cont_up")
assert app.panel_id == second and app.glow == glow, "CONT opens a panel instead of changing the glow"
step(3.0)
press("cont_down")
assert app.panel_id == second and app.popup[1] == "PANEL NOT FOUND", "a panel that's been deleted"
step(3.0)
lights = app.lights
press("mode_day")
assert app.stopwatch.running and app.lights == lights and "STOPWATCH STARTED" in said()
press("mode_day")
assert not app.stopwatch.running
press("mode_ngt")
assert app.lights == lights - 10, "NGT still dims the lights"
assert len(app.keys.sent) == before, "none of these send anything"
give()
step(3.0)
press("sym_down")
assert app.panel_id == "ship", "with nothing chosen, each is back to its usual job"
print("other jobs: the next or previous panel, opening a panel, the stopwatch, or nothing at all")

# ---- MENU's button is MISL CLR while a missile warning is up
app.go_home()
step(3.0)
app.misl_preview_until = app.t + 8.0
step(0.1)
assert app.misl_alert and app._misl_button()
press("osb18")
assert app.page is ship_page and not app.misl_alert, "it clears the warning, and doesn't open MENU"
press("osb18")
assert app.page.name == "MENU", "then it's MENU again"
app.misl_preview_until = app.t + 8.0
step(0.1)
assert app.misl_alert and not app._misl_button(), "on MENU itself, that button still goes back to your panel"
press("osb18")
assert app.page is ship_page and app.misl_alert
press("osb18")
assert app.page is ship_page and not app.misl_alert
app.misl_preview_until = -1.0
step(0.5)
print("MISL CLR: on MENU's button during a missile warning, and MENU again once it's cleared")

# ---- in the editor: saved straight away, and never over a change made somewhere else
app.shutdown()
session = E.Session(store, *E.read_settings(store.folder))
state = session.everything()
assert state["controls"] == {} and set(state["control_info"]["controls"]) == set(P.CONTROLS)
assert set(state["control_info"]["jobs"]) == set(P.JOBS)
state = session.set_control({"control": "gain_up", "job": {"does": "keys", "keys": "F8"}, "was": None})
assert state["controls"] == {"gain_up": {"does": "keys", "keys": "f8"}} == store.controls()
try:
    session.set_control({"control": "gain_up", "job": {"does": "nothing"}, "was": None})
    raise AssertionError("the page had an old version")
except Conflict:
    pass
store.save_controls({"gain_up": {"does": "nothing"}})             # changed somewhere else
session.book.EVERY_S = 0.0
session.tick()
assert session.changes()["controls"] == {"gain_up": {"does": "nothing"}}, "it notices"
state = session.set_control({"control": "gain_up", "job": None, "was": {"does": "nothing"}})
assert state["controls"] == {} == store.controls(), "back to its usual job"
for bad in ({"control": "osb1", "job": {"does": "nothing"}, "was": None}, {"control": ["gain_up"], "job": None, "was": None},
            {"control": "gain_up", "job": {"does": "fly"}, "was": None}, {"control": "gain_up", "job": "keys", "was": None}):
    refused(lambda bad=bad: session.set_control(bad))
assert store.controls() == {}
session.preview.close()
print("the editor: saved straight away, refused if it isn't right, and never over a change made somewhere else")
print("ALL OK")
