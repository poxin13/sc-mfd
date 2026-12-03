"""Buttons you can tap or hold: the usual kind (a tap as you press, then the keys held too), and the kind where holding
is a different command in the game, such as landing gear and auto land (nothing until you let go or keep it down).
It uses the editor's preview, which is the real app code: nothing is really sent."""
import os
import pathlib
import sys

os.environ["SDL_VIDEODRIVER"] = "dummy"
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from scmfd import keys as K, pages, panel as P  # noqa: E402
from scmfd.preview import Preview  # noqa: E402


def never(*args, **kwargs):
    raise SystemExit("FAILED: tried to send a real key")


K._key_event = K.KeySender.__init__ = never
BASE = {"format": 1, "name": "T"}

# ---- in a panel file
gear = {"label": "GEAR", "keys": "n", "name": "LANDING GEAR", "hold": "auto land", "hold_alone": True}
clean = P.clean(dict(BASE, buttons={"11": gear, "1": {"label": "+", "keys": "f5", "hold": "MAX"}}))["buttons"]
assert clean["11"] == {"label": "GEAR", "keys": "n", "name": "LANDING GEAR", "hold": "AUTO LAND", "hold_alone": True}
assert "hold_alone" not in clean["1"], "only when you've said so"
assert "hold_alone" not in P.clean(dict(BASE, buttons={"11": {"label": "X", "keys": "n", "hold_alone": True}}))["buttons"]["11"], \
    "it means nothing on a button that can't be held"
assert "hold_alone" not in P.clean(dict(BASE, buttons={"11": dict(gear, hold_alone=False)}))["buttons"]["11"]
for bad in ("yes", 1, None, []):
    try:
        P.clean(dict(BASE, buttons={"11": dict(gear, hold_alone=bad)}))
        raise AssertionError(bad)
    except P.PanelError as e:
        assert e.where == "button 11", (bad, e.where)
example = P.example()
assert example["buttons"]["11"]["hold"] == "AUTO LAND" and example["buttons"]["11"]["hold_alone"] is True, "a new setup's GEAR"
assert P.starter()["buttons"]["11"]["preset"] == "gear" == example["buttons"]["11"]["preset"]
assert P.which_preset({"name": "LANDING GEAR", "state": "gear", "hold": "AUTO LAND", "hold_alone": True}) == "gear"
assert P.which_preset({"name": "LANDING GEAR", "state": "gear"}) == "gear", "an older GEAR, from before it could be held, is still the preset"
assert P.which_preset({"name": "WEAPONS +"}) is None, "but a + that can't be held isn't WEAPONS +: there, holding is part of what it does"
print("panel files: hold_alone is kept only on a button that can be held, and a new setup's GEAR has it for auto land")

# ---- on the MFD
pv = Preview(example)
app, page = pv.app, pv.page
pv.show("flying")
for _ in range(20):
    pv.tick(0.05)
N, F5 = K.parse("n"), K.parse("f5")
events = []                 # everything it's asked to send, in order (the preview keeps its own list, and clears it)
real_send, real_hold, real_release = pv.keys.send, pv.keys.hold, pv.keys.release
pv.keys.send = lambda keys: (events.append(("sends", list(keys))), real_send(keys))[1]
pv.keys.hold = lambda keys, ok=None: (events.append(("holds", list(keys))), real_hold(keys, ok))[1]
pv.keys.release = lambda: (events.append(("lets go of", list(pv.keys.held))), real_release())[1]


def wait(secs):
    for _ in range(round(secs / 0.05)):
        pv.tick(0.05)


def popup():
    return app.popup[1] if app.popup_showing and app.popup[0] == "text" else None


# GEAR: a short press is a tap, sent when you let go
events.clear()
pv.press("11")
wait(0.2)
assert events == [] and page.hold is not None and popup() is None, "nothing yet: it may be the start of a hold"
pv.press("11", False)
wait(0.1)
assert events == [("sends", list(N))] and page.hold is None, events
wait(1.0)
assert events == [("sends", list(N))], "once"

# GEAR: kept down, the key is held with no tap first, and it says so for as long as you hold it
events.clear()
pv.press("11")
wait(pages.ShipPage.HOLD_AFTER_S + 0.1)
assert events == [("holds", list(N))], ("auto land: the key is held, and the gear isn't toggled first", events)
assert popup() == "AUTO LAND" and page._looks()[11][1] is True, "the message is up, and GEAR is lit"
wait(2.0)
assert events == [("holds", list(N))] and popup() == "AUTO LAND", "for as long as you hold it"
pv.press("11", False)
wait(0.1)
assert events == [("holds", list(N)), ("lets go of", list(N))] and page.hold is None
wait(0.5)
assert popup() is None, "and it goes when you let go"

# the usual kind: a tap as you press, then the keys held too
events.clear()
pv.press("1")
wait(0.05)
assert events == [("sends", list(F5))], "one pip straight away"
wait(pages.ShipPage.HOLD_AFTER_S + 0.1)
assert events == [("sends", list(F5)), ("holds", list(F5))] and popup() == "WEAPONS MAX"
pv.press("1", False)
wait(0.6)
assert events[-1] == ("lets go of", list(F5)) and popup() is None

# another button pressed while GEAR is down: GEAR's tap is dropped, and nothing is left held
events.clear()
pv.press("11")
wait(0.1)
pv.press("i9")
wait(0.1)
pv.press("i9", False)
pv.press("11", False)
wait(1.0)
assert [e for e in events if e[1] == list(N)] == [] and pv.keys.held == [], events

# the game isn't the active window: nothing is sent, tapped or held
pv.show("inactive")
wait(0.5)
events.clear()
pv.press("11")
wait(1.0)
pv.press("11", False)
wait(0.5)
assert events == [] and page.hold is None
print("on the MFD: GEAR taps when you let go, or holds for auto land with its message up. The usual kind is unchanged")
