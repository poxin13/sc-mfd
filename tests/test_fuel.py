"""H-FUEL LOW (in the Warnings widget) and REFUEL COMPLETE: only from the game's own data, and only when there's
something to say. Uses
stand-ins for the game and the key sender, and made-up Game.log lines: no keys are sent, and the real Game.log isn't read."""
import copy
import os
import pathlib
import sys
import time
import types

os.environ["SDL_VIDEODRIVER"] = "dummy"
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import scmfd.app as app_mod  # noqa: E402
from scmfd import config, gamelog as G, keys as K, pages, panel as P, render  # noqa: E402


def never(*args, **kwargs):
    raise SystemExit("FAILED: tried to send a real key")


K._key_event = K.KeySender.__init__ = never
ARGS = types.SimpleNamespace(snapshot="x", window=False, map=False, list=False, verbose=False)
# every button mapped, as on a real MFD (Windows button number -> what it is)
BUTTONS = {**{str(n): f"osb{n}" for n in range(1, 21)}, **{str(20 + n): f"inner{n}" for n in range(1, 17)},
           **{str(40 + n): a for n, a in enumerate(("brt_up", "brt_down", "brt_push", "cont_up", "cont_down", "mode_day",
                                                     "mode_ngt", "profile_1", "profile_2", "profile_3", "sym_up", "sym_down",
                                                     "gain_up", "gain_down"))}}


def test_panel():
    """The usual panel, with a key on every button (a new panel has none, because everyone's are different)."""
    panel = P.starter()
    for n, b in enumerate(panel["buttons"].values()):
        if "choices" in b:
            b["choices"] = ["period", "rctrl+period", "ralt+rctrl+period"]
        elif not b.get("in_game"):
            b["keys"] = f"ralt+{'abcdefghijklmnopqrstuvwxyz'[n]}"
    return panel


CFG = config._merge(config.DEFAULTS, {"gamelog": {"enabled": False}, "telemetry": {"enabled": False},
                                      "hangar": {"enabled": False}, "controls": {"mapped": True, "buttons": BUTTONS}})
P.apply(test_panel(), CFG)

app_mod.save_config = app_mod.save_state = pages.save_config = lambda *a: None
pages.keys.foreground_exe = lambda: "starcitizen.exe"
app = app_mod.App(ARGS, cfg=copy.deepcopy(CFG),
                  keys=types.SimpleNamespace(send=lambda k: None, hold=lambda *a, **k: None, release=lambda: None, close=lambda **k: None))
app.start()
tel = app.tel
tel.update = lambda dt: None
real_text = render.Painter.text


def middle():
    """The words in the warnings area."""
    app.goto("SHIP", remember=False)
    app.popup = None
    drawn = []

    def note(self, surface, text, pos, *a, **k):
        S = surface.get_width()
        if S * 0.2 < pos[0] < S * 0.8 and S * 0.26 < pos[1] < S * 0.6:
            drawn.append(str(text))
        return real_text(self, surface, text, pos, *a, **k)

    render.Painter.text = note
    app.render()
    render.Painter.text = real_text
    return " | ".join(drawn)


def fly(h2, secs=0.1, ship="ORIGIN M80", **changes):
    tel.live, tel.source, tel.locomotion, tel.on_foot, tel.ship = True, "TLM", "SEATED", False, ship
    tel.power = {k: True for k in ("PWR", "THR", "WPN", "SHLD", "COOL", "RADR", "LIFE", "GRAV", "EMIT")}
    tel.annun, tel.ifcs, tel.quantum, tel.nav, tel.crew_role = {}, {"CPLD": True, "ESP": True}, False, False, None
    tel.h2, tel.qt = h2, 0.0
    tel.__dict__.update(changes)
    for _ in range(max(1, round(secs / 0.05))):
        app.update(0.05)
    return app.pages["SHIP"].fuel_warning


app.goto("SHIP", remember=False)
amber, red = app.paint.color("warn"), app.paint.color("alert")
assert fly(0.9, 1.0) is None and "SYSTEMS NORMAL" in middle()
assert fly(0.21, 3.0) is None, "above 20%: nothing"
assert fly(0.19, 1.5) is None, "not straight away"
assert fly(0.19, 0.6) == "minor" and "H-FUEL LOW" in middle() and "SYSTEMS NORMAL" not in middle(), "amber after 2 seconds"
assert fly(0.215, 1.0) == "minor", "it doesn't flicker just above 20%"
assert fly(0.09, 0.1) == "major", "red at 10% or less, straight away once it's showing"
assert fly(0.15, 0.1) == "minor"
app.cfg["ship_page"]["assist_defaults"] = {"ESP": True, "GSAFE": False, "LIMIT": False}
fly(0.15, 0.1, ifcs={"CPLD": True, "ESP": False, "LIMIT": True})
words = middle()
assert "H-FUEL LOW" in words and "ESP OFF" in words and words.index("H-FUEL LOW") < words.index("ESP OFF"), ("fuel first", words)
assert fly(0.24, 0.1) is None and "H-FUEL LOW" not in middle(), "gone above 23%"
assert fly(0.19, 1.0) is None and fly(0.5, 0.1) is None and fly(0.19, 1.9) is None, "a dip shorter than 2 seconds never shows"
assert fly(0.19, 0.3) == "minor"
assert fly(0.19, 0.1, crew_role="GUNNER") == "minor" and "H-FUEL LOW" not in middle(), "a gunner doesn't see it"
assert fly(0.19, 0.1) == "minor" and "H-FUEL LOW" in middle()
assert fly(0.0, 3.0, ship="ANVIL ARROW") is None, "another ship that has only ever sent 0: nothing, as it may not send it"
assert fly(0.0, 3.0, ship="ANVIL ARROW") is None
assert fly(0.5, 0.1, ship="ANVIL ARROW") is None and fly(0.05, 2.5, ship="ANVIL ARROW") == "major", "once it has sent a reading, it counts"
assert fly(0.05, 0.1, ship=None) is None, "out of the ship: nothing"
assert fly(0.05, 3.0, ship="ANVIL ARROW", live=False) is None, "no live telemetry: nothing"
for junk in (None, float("nan"), float("inf"), "x"):
    assert fly(junk, 3.0, ship="RSI ZEUS CL") is None, junk
assert fly(0.5, 0.2, ship="RSI ZEUS CL") is None and fly(0.0, 3.0, ship="RSI ZEUS CL", qt=0.0) == "major"
assert "Q-FUEL" not in middle(), "no quantum fuel warning: the game doesn't send a usable value"
fly(0.9, 0.5)
print("H-FUEL LOW: amber at 20%, red at 10%, after 2 seconds, without flickering, and only from a real reading")

# ================================================================ REFUEL COMPLETE from Game.log
NAME = "Somebody1234"                # stands in for whatever the game puts after the title


def stamp(t):
    return time.strftime("<%Y-%m-%dT%H:%M:%S", time.gmtime(t)) + f".{int(t % 1 * 1000):03d}Z> "


def line(t, title):
    return (stamp(t) + f'[Notice] <SHUDEvent_OnNotification> Added notification "{title}: <= {NAME} =>" [42] to queue. '
            f"New queue size: 1, MissionId: [00000000-0000-0000-0000-000000000000], ObjectiveId: [] [Team_CoreGameplayFeatures]")


gl = G.GameLog()
now = time.time()
gl.feed(line(now - 3600, "Refuel Request Complete"))
assert abs(gl.state().refuelled_at - (now - 3600)) < 0.01
gl.feed(line(now - 5, "Refuel Request Accepted"))
assert abs(gl.state().refuelled_at - (now - 3600)) < 0.01, "accepted isn't complete"
gl.feed(stamp(now - 4) + '[Notice] <UpdateNotificationItem> Notification "Refuel Request Complete: <= x =>" [42], Action: Remove')
assert abs(gl.state().refuelled_at - (now - 3600)) < 0.01, "only the line that adds it"
state = gl.state()
assert NAME not in repr(state.__dict__), "what comes after the title is never kept"

app.gamelog = types.SimpleNamespace(state=gl.state)
popups = []
real_popup = app.popup_text
app.popup_text = lambda text, dur=1.5: popups.append((text, dur)) or real_popup(text, dur)
fly(0.9, 1.0)
assert popups == [], "one from an hour ago, already in the log when the app started: nothing"
gl.feed(line(time.time() - 2, "Refuel Request Complete"))
fly(0.9, 0.2)
assert popups == [("REFUEL COMPLETE", 5.0)] and app_mod.REFUEL_POPUP_S == 5.0, popups
fly(0.9, 2.0)
assert len(popups) == 1, "only once"
for title in ("Refuel Request Accepted", "Repair Request Complete", "Restock Request Complete", "Refuel Request Completed Elsewhere"):
    gl.feed(line(time.time(), title))
    fly(0.9, 0.2)
assert len(popups) == 1, "nothing else"
gl.feed(line(time.time(), "Refuel Request Complete"))
fly(0.9, 0.2)
assert len(popups) == 2, "the next refuel shows again"
app.gamelog = None
fly(0.9, 0.2)
print("REFUEL COMPLETE: once for each refuel that's just finished, never old ones, and only the title is read")
print("ALL OK")
