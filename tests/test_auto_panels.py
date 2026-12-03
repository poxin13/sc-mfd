"""Panels that change by themselves: each switch position can show a panel for what you're doing in the game, one panel
for each situation. It uses the real app code and the real editor session, with a temporary folder, a stand-in for the
game's telemetry, and stand-ins for the MFD, its screen and the key sender."""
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
from scmfd import config, editor as E, keys, mirror, pages, panel as P, situation as SIT  # noqa: E402
from scmfd.editor import Conflict  # noqa: E402
from scmfd.panel import PanelError  # noqa: E402


def never(*args, **kwargs):
    raise SystemExit("FAILED: tried to send a real key")


def no_hardware(*args, **kwargs):
    raise SystemExit("FAILED: tried to use the real MFD's screen, lights, tray or game watcher")


keys._key_event = keys.KeySender.__init__ = never
A.Screen = A.Lights = A.Tray = A.GameWatch = A.find_screen = no_hardware
A.checks.telemetry_enabled = lambda: None
states, saved = [], []
A.save_config = pages.save_config = lambda cfg: saved.append(copy.deepcopy(cfg.get("auto_panels")))
A.save_state = states.append
A.load_state = lambda: copy.deepcopy(states[-1]) if states else {}
active = ["starcitizen.exe"]
pages.keys.foreground_exe = lambda: active[0]


class Lines(logging.Handler):
    def __init__(self):
        super().__init__()
        self.lines = []

    def emit(self, record):
        self.lines.append(record.getMessage())


said = Lines()
logging.getLogger("scmfd").addHandler(said)
logging.getLogger("scmfd").setLevel(logging.INFO)

# ---- the situation keys, and what fits best
for key, kept in (("foot", "foot"), ("seat", "seat"), ("seat:PILOT", "seat:PILOT"), ("seat:GUNNER", "seat:GUNNER"),
                  ("ship:mole", "ship:MOLE"), ("ship:  argo   mole ", "ship:ARGO MOLE"), ("ship:MOLE:GUNNER", "ship:MOLE:GUNNER"),
                  ("ship:F7C-M SUPER HORNET", "ship:F7C-M SUPER HORNET"),
                  ("seat:CREW", None), ("seat:", None), ("ship:", None), ("ship:MOLE:CREW", None), ("ship:A:B:C", None),
                  ("ship:" + "X" * 31, None), ("ship:MOLE\n", "ship:MOLE"), ("ship:BAD\x00", None), ("ship:_X", None),
                  ("walk", None), ("", None), (None, None), (5, None), ("FOOT", None), ("foot:", None), ("seat:pilot", "seat:PILOT"),
                  ("ship:mole,  prospector ,roc,", "ship:MOLE, PROSPECTOR, ROC"), ("ship:MOLE, MOLE", "ship:MOLE"),
                  ("ship:MOLE, PROSPECTOR:gunner", "ship:MOLE, PROSPECTOR:GUNNER"), ("ship:,", None), ("ship:MOLE, _X", None),
                  ("ship:" + ", ".join(f"S{i}" for i in range(SIT.MAX_SHIPS_IN_RULE)), "ship:" + ", ".join(f"S{i}" for i in range(SIT.MAX_SHIPS_IN_RULE))),
                  ("ship:" + ", ".join(f"S{i}" for i in range(SIT.MAX_SHIPS_IN_RULE + 1)), None)):
    assert SIT.clean_key(key) == kept, (key, SIT.clean_key(key), kept)
foot, mole_gunner, mole_pilot = SIT.Now("foot", None, None), SIT.Now("seat", "ARGO MOLE", "GUNNER"), SIT.Now("seat", "ARGO MOLE", "PILOT")
arrow = SIT.Now("seat", "ANVIL ARROW", "PILOT")
assert SIT.fits("foot", foot) == 0 and SIT.fits("foot", arrow) is None and SIT.fits("seat", foot) is None
assert SIT.fits("seat", arrow) == 0 and SIT.fits("seat:PILOT", arrow) == 1 and SIT.fits("seat:GUNNER", arrow) is None
assert SIT.fits("ship:MOLE", mole_gunner) == 2 and SIT.fits("ship:MOLE:GUNNER", mole_gunner) == 3
assert SIT.fits("ship:MOLE:GUNNER", mole_pilot) is None and SIT.fits("ship:MOLE", arrow) is None
assert SIT.fits("ship:ARGO MOLE", mole_gunner) == 2 and SIT.fits("ship:MO", mole_gunner) == 2, "part of a name"
assert SIT.fits("ship:OLE", mole_gunner) is None and SIT.fits("ship:MOLE ARROW", mole_gunner) is None, "each word must start one"
assert SIT.fits("ship:ARGO", mole_gunner) == 2, "the maker's name works too"
assert SIT.fits("ship:PROSPECTOR, MOLE, ROC", mole_gunner) == 2 and SIT.fits("ship:PROSPECTOR, ROC", mole_gunner) is None
assert SIT.fits("ship:NEWSHIP", SIT.Now("seat", "XNAA NEWSHIP MK2", "PILOT")) == 2, "a ship that's new to the game"
assert SIT.fits("ship:MOLE", SIT.Now("other", None, None)) is None
print("situations: on foot, any seat, a kind of seat, ships, ships and seat; any ship's name or part of it, in a list")


# ---- following the game: a new situation counts once it has lasted a moment
LATER = SIT.SETTLE_S + 0.01
class Tel:
    live, locomotion, ship, crew_role = True, "SEATED", "ANVIL ARROW", "UNSPECIFIED"
    power = {"PWR": True}


t, sit = Tel(), SIT.Situation()
assert sit.update(t, 0.0) == [] and sit.now is None
assert sit.update(t, LATER) == [] and sit.now == SIT.Now("seat", "ANVIL ARROW", None), "the first thing it says isn't a change"
t.crew_role = "PILOT"
assert sit.update(t, 1.0) == [] and sit.now.role is None
assert sit.update(t, 1.0 + LATER) == [] and sit.now.role == "PILOT", "the seat a moment later: not sitting down again"
t.locomotion, t.ship = "ON_FOOT", None
sit.update(t, 2.0)
t.locomotion, t.ship = "SEATED", "ANVIL ARROW"
assert sit.update(t, 2.1) == [] and sit.update(t, 2.1 + LATER) == [], "a moment on foot doesn't count"
t.power = {"PWR": False}
assert sit.update(t, 3.0) == [("power", False, "ANVIL ARROW")], "the ship's power counts straight away"
t.locomotion, t.ship = "EVA", None
sit.update(t, 4.0)
assert sit.update(t, 4.0 + LATER) == [("stand", "ANVIL ARROW")] and sit.now == SIT.Now("foot", None, None)
t.locomotion, t.ship, t.crew_role, t.power = "SEATED", "ARGO MOLE", "GUNNER", {"PWR": True}
sit.update(t, 5.0)
assert sit.update(t, 5.0 + LATER) == [("sit", "ARGO MOLE", "GUNNER")]
t.power = {"PWR": True}
assert sit.update(t, 6.0) == [], "another ship's power isn't a change"
t.live = False
assert sit.update(t, 7.0) == [] and sit.now is None
t.live, t.locomotion = True, "UNSPECIFIED"
sit.update(t, 8.0)
assert sit.update(t, 8.0 + LATER) == [] and sit.now.where == "other", "after the game stopped saying, it isn't a change"
print("following the game: a new situation counts after a moment, and only real changes are changes")

# sitting down, as the game said it in a Paladin on 2026-12-02: which seat with its first word, nothing for an
# instant, then the seat again. It counts as soon as it can, and the gap doesn't start the wait over.
QUICK = SIT.SIT_SETTLE_S + 0.01
assert 0.1 <= SIT.SIT_SETTLE_S < SIT.SETTLE_S
t, sit = Tel(), SIT.Situation()
t.locomotion, t.ship = "ON_FOOT", None
sit.update(t, 0.0)
sit.update(t, 1.0)
assert sit.now == SIT.Now("foot", None, None)
t.locomotion, t.ship, t.crew_role = "SEATED", "ANVIL PALADIN", "PILOT"
assert sit.update(t, 10.0) == []
t.crew_role = "UNSPECIFIED"
assert sit.update(t, 10.08) == [] and sit.update(t, 10.12) == []
t.crew_role = "PILOT"
assert sit.update(t, 10.14) == []
assert sit.update(t, 10.0 + QUICK) == [("sit", "ANVIL PALADIN", "PILOT")], "0.15 s after the game's first word, not 0.6"
assert sit.update(t, 11.0) == [] and sit.now.role == "PILOT"
# a seat the game doesn't name straight away: the full moment, as before, and then it sits without one
t.locomotion, t.ship = "ON_FOOT", None
sit.update(t, 20.0)
sit.update(t, 21.0)
t.locomotion, t.ship, t.crew_role = "SEATED", "ARGO MOLE", "UNSPECIFIED"
assert sit.update(t, 30.0) == [] and sit.update(t, 30.0 + QUICK) == [], "which seat may still be coming"
assert sit.update(t, 30.0 + LATER) == [("sit", "ARGO MOLE", None)]
t.crew_role = "GUNNER"
assert sit.update(t, 31.0) == [] and sit.update(t, 31.0 + LATER) == [] and sit.now.role == "GUNNER", "the seat arriving late isn't sitting down again"
# the seat really going away (a seat with no job): after the usual moment
t.crew_role = "UNSPECIFIED"
assert sit.update(t, 40.0) == [] and sit.now.role == "GUNNER", "held for an instant"
sit.update(t, 40.0 + LATER)
assert sit.update(t, 40.0 + 2 * LATER) == [] and sit.now.role is None, "but not for good"
# a moment on foot while changing seats still doesn't count, however quick sitting down is
t.crew_role = "PILOT"
sit.update(t, 50.0)
sit.update(t, 50.0 + LATER)
t.locomotion, t.ship = "ON_FOOT", None
assert sit.update(t, 60.0) == []
t.locomotion, t.ship = "SEATED", "ARGO MOLE"
assert sit.update(t, 60.1) == [] and sit.update(t, 60.1 + QUICK) == [] and sit.update(t, 60.1 + LATER) == [] and sit.now.where == "seat"
print("sitting down: counts 0.15 s after the game names the seat, a dropped seat doesn't restart it, and nothing else is quicker")

# ---- a library in a temporary folder: SHIP, ON FOOT, MINING and GUNNER on position 1
tmp = tempfile.TemporaryDirectory()
folder = pathlib.Path(tmp.name) / "my setup"
store = P.Store(folder)
ship = P.starter()
for n, b in enumerate(ship["buttons"].values()):
    if "choices" in b:
        b["choices"] = ["f1", "f2", "f3"]
    elif not b.get("in_game"):
        b["keys"] = f"ralt+{'abcdefghijklmnopqrstuvwxyz'[n]}"
ship["name"] = "SHIP"
P._write(store.original_path, P.clean(ship))
store.set_up()


def make(name):
    return P.clean({"format": 1, "name": name, "buttons": {"11": {"label": name[:4], "keys": "m"}}})


onfoot, mining, gunner, other = (store.add(make(n)) for n in ("ON FOOT", "MINING", "GUNNER", "OTHER"))
store.save_switch({"1": ["ship", onfoot, mining, gunner], "2": [other], "3": ["ship"]}, store.ids())
RULES = {"1": {"foot": onfoot, "seat": "ship", "seat:GUNNER": gunner, "ship:MOLE": mining, "ship:PROSPECTOR": mining},
         "2": {}, "3": {"foot": onfoot}}
store.save_auto(RULES, store.ids())
names = {"ship": "SHIP", onfoot: "ON FOOT", mining: "MINING", gunner: "GUNNER", other: "OTHER"}

# what's kept, and what's refused
assert store.auto(store.ids()) == RULES
tidy = store.tidy_auto({"positions": {"1": {"foot": onfoot, "walk": onfoot, "seat": "gone", "ship:mole": mining, "ship:MOLE": gunner,
                                            **{f"ship:S{i}": mining for i in range(12)}}, "2": "x", "9": {}}}, store.ids())
assert tidy["1"]["foot"] == onfoot and "walk" not in tidy["1"] and "seat" not in tidy["1"] and tidy["1"]["ship:MOLE"] == mining
assert sum(k.startswith("ship:") for k in tidy["1"]) == P.MAX_SHIP_RULES and tidy["2"] == {} and set(tidy) == {"1", "2", "3"}
assert store.tidy_auto(None, store.ids()) == {"1": {}, "2": {}, "3": {}} == store.tidy_auto([1], store.ids())
for bad in ({"1": {}}, {"1": {"walk": onfoot}, "2": {}, "3": {}}, {"1": {"foot": "gone"}, "2": {}, "3": {}},
            {"1": {"ship:mole": mining}, "2": {}, "3": {}}, {"1": [], "2": {}, "3": {}},
            {"1": {f"ship:S{i}": mining for i in range(P.MAX_SHIP_RULES + 1)}, "2": {}, "3": {}}, "x"):
    try:
        store.save_auto(bad, store.ids())
        raise SystemExit(f"FAILED: saved {bad}")
    except PanelError:
        pass
assert store.auto(store.ids()) == RULES, "nothing that was refused was saved"
store.auto_path.write_text("{not json", encoding="utf-8")
assert store.auto(store.ids()) == {"1": {}, "2": {}, "3": {}} and list(store.older.glob("unreadable auto *.json")), \
    "a file that can't be read means none, and it's kept"
store.save_auto(RULES, store.ids())
print("auto.json: only what's right is kept or saved, and a file that can't be read is kept and ignored")

# ---- the MFD app
BUTTONS = {**{str(n): f"osb{n}" for n in range(1, 21)}, **{str(20 + n): f"inner{n}" for n in range(1, 17)},
           **{str(40 + n): a for n, a in enumerate(("brt_up", "brt_down", "brt_push", "cont_up", "cont_down", "mode_day", "mode_ngt",
                                                     "profile_1", "profile_2", "profile_3", "sym_up", "sym_down", "gain_up"))}}
cfg = config._merge(config.DEFAULTS, {"gamelog": {"enabled": False}, "telemetry": {"enabled": False}, "hangar": {"enabled": False},
                                      "controls": {"mapped": True, "buttons": BUTTONS}})


class Keys:
    def __init__(self):
        self.calls = []

    def send(self, k):
        self.calls.append("send")

    def hold(self, k, ok=None):
        self.calls.append("hold")

    def release(self):
        self.calls.append("release")

    def close(self, timeout=0):
        pass


app = A.App(types.SimpleNamespace(snapshot=None, window=True, map=False, list=False, verbose=False, editor=True), cfg=cfg,
            keys=Keys(), store=store)
app.start()
assert not app.hardware and app.mfd_screen is None and app.mfd_lights is None and app.tray is None, "never the real MFD"
assert app.auto_live and app.cfg["auto_panels"] == {"enabled": True} == config.DEFAULTS["auto_panels"]
app.book.EVERY_S = 0.0
app.check_monitor = lambda: None
app.hw.poll = lambda: []
tel = app.tel
tel.update = lambda dt: None
app.game_tlm = types.SimpleNamespace(events=[], status="LIVE")


def step(secs=0.05):
    for _ in range(max(1, round(secs / 0.05))):
        app.update(0.05)


def be(where, ship=None, role=None):
    """What the game says, and long enough for it to count."""
    tel.live, tel.source = True, "TLM"
    tel.locomotion = {"seat": "SEATED", "foot": "ON_FOOT", "eva": "EVA"}.get(where, where)
    tel.ship, tel.crew_role, tel.on_foot = ship, role, where in ("foot", "eva")
    tel.power = {"PWR": True} if ship else {}
    step(SIT.SETTLE_S + 0.15)


def showing():
    return names[app.panel_id] if app.page is app.pages["SHIP"] else app.page.name


step(0.5)
be("seat", "RSI ZEUS CL", "PILOT")
assert showing() == "SHIP"
said.lines.clear()
be("foot")
assert showing() == "ON FOOT" and app.book.current["1"] == onfoot and app.popup[1] == "1 · ON FOOT\n2 OF 4", app.popup
assert any(line == "auto panel: on foot, so position 1 shows ON FOOT" for line in said.lines), said.lines
be("eva")
assert showing() == "ON FOOT", "EVA is on foot too"
for where, ship, role, panel in (("seat", "ARGO MOLE", "GUNNER", "MINING"), ("seat", "ARGO MOLE", "PILOT", "MINING"),
                                 ("seat", "ANVIL ARROW", "GUNNER", "GUNNER"), ("seat", "ANVIL ARROW", "PILOT", "SHIP"),
                                 ("seat", "MISC PROSPECTOR", "PILOT", "MINING"), ("seat", "MISC PROSPECTO", "PILOT", "SHIP"),
                                 ("seat", "DRAKE GOLEM", "PILOT", "SHIP"),
                                 ("seat", "ANVIL ARROW", "CREW", "SHIP"), ("seat", "ANVIL ARROW", None, "SHIP"),
                                 ("foot", None, None, "ON FOOT")):
    be(where, ship, role)
    assert showing() == panel, (where, ship, role, showing())
print("it shows the panel for what you're doing: on foot, a ship, a kind of seat, the most particular one")
# what never changes it
be("seat", "ANVIL ARROW", "PILOT")
for how in ("unspecified", "no telemetry", "not sent", "seated, no ship yet"):
    if how == "unspecified":
        be("UNSPECIFIED")
    elif how == "no telemetry":
        be("foot")
        be("seat", "ANVIL ARROW", "PILOT")
        tel.live = False
        step(1.0)
    elif how == "not sent":
        be(None)
    else:
        be("seat")
    assert showing() == "SHIP", how
print("never for something the game doesn't say clearly, or without telemetry")

# the panel that's showing stays if nothing fits; a rule for a panel that isn't on the position doesn't count
app.set_profile(2)
step(0.1)
assert showing() == "OTHER"
be("foot")
assert showing() == "OTHER", "position 2 has nothing for that: it stays"
app.set_profile(3)
step(0.1)
assert showing() == "SHIP", "position 3's rule is for a panel that isn't on it"
app.set_profile(1)
assert showing() == "ON FOOT", "moving the switch shows that position's panel for what you're doing, straight away"
print("the switch picks the set; a position with nothing for what you're doing keeps its panel")

# ---- you choose by hand: it stays until what you're doing changes
be("foot")
app.step_panel(+1)
step(0.1)
assert showing() == "MINING", "SYM"
step(2.0)
assert showing() == "MINING", "it stays while you're still on foot"
be("seat", "ANVIL ARROW", "PILOT")
assert showing() == "SHIP", "then it changes again"
app.open_panel(gunner)
step(0.1)
be("seat", "ANVIL ARROW", "PILOT")
assert showing() == "GUNNER", "a panel opened from MENU stays too"
be("foot")
assert showing() == "ON FOOT"
print("a panel you chose with SYM or MENU stays until what you're doing changes")

# ---- it waits while something's going on, then changes
page = app.pages["SHIP"]


def check_waits(how, start, end):
    be("seat", "ANVIL ARROW", "PILOT")
    assert showing() == "SHIP", how
    step(A.PANEL_GUARD_S)                  # a new panel's buttons do nothing for a moment
    start()
    be("foot")
    assert showing() != "ON FOOT", (how, "waits")
    end()
    step(0.5)
    assert showing() == "ON FOOT", (how, "then changes")


app.held.add("profile_1")                    # the switch is always held in one position: that never counts
check_waits("a button held down", lambda: app.held.add("osb3"), lambda: app.held.discard("osb3"))
check_waits("PRESS AGAIN for EJECT", lambda: app.press_osb(17), lambda: step(page.CONFIRM_S + 0.2))
check_waits("the turret menu", lambda: app.press_osb(20), lambda: step(3.0))
check_waits("MENU", lambda: app.goto("MENU"), lambda: app.go_home())
check_waits("Show on MFD", lambda: setattr(app, "mirroring", True), lambda: setattr(app, "mirroring", False))
check_waits("SIGNAL LOST", lambda: setattr(app, "signal_lost_until", app.t + 30), lambda: setattr(app, "signal_lost_until", -1.0))
check_waits("dead", lambda: setattr(app.fx, "dead", app.t), lambda: setattr(app.fx, "dead", None))
print("it waits while a button is held, PRESS AGAIN or the turret menu is up, in MENU, during Show on MFD, SIGNAL LOST or "
      "death, then changes")

# ---- sitting down: DATA LINK brings in the new panel, instead of the panel's own message
be("foot")
be("seat", "ANVIL ARROW", "PILOT")
assert showing() == "SHIP" and app.fx.link is not None and app.fx.link[0] == "up" and app.popup[0] == "link", app.popup
assert app.popup[1][:2] == ("DATA LINK · PILOT", "ANVIL ARROW")
app.cfg["effects"]["link"] = False
be("foot")
be("seat", "ANVIL ARROW", "PILOT")
assert showing() == "SHIP" and app.popup[0] == "text" and app.popup[1].startswith("1 · SHIP"), "without the effect, its message"
app.cfg["effects"]["link"] = True
print("sitting down, the new panel is what DATA LINK brings in")

# ---- switched off in Settings
app.on_tray("auto-panels:off")
assert saved[-1] == {"enabled": False} and app.settings_state()["auto_panels"] is False
be("foot")
assert showing() == "SHIP", "off: it never changes by itself"
for junk in ("auto-panels:", "auto-panels:yes", "auto-panels"):
    app.on_tray(junk)
assert app.cfg["auto_panels"]["enabled"] is False
app.on_tray("auto-panels:on")
step(0.5)
assert app.settings_state()["auto_panels"] is True and showing() == "ON FOOT"
assert mirror.usable("auto-panels:on") and mirror.usable("auto-panels:off")
print("Settings: it can be switched off, and nonsense is ignored")

# ---- the ships you've sat in, for the editor to suggest
app.ships_seen = []
for name in ("ARGO MOLE", "ANVIL ARROW", "ARGO MOLE"):
    be("seat", name, "PILOT")
assert app.ships_seen == ["ARGO MOLE", "ANVIL ARROW"], ("each once, newest first", app.ships_seen)
for name in ["ARGO MOLE", "ANVIL ARROW", "ARGO MOLE"] + [f"SHIP {n}" for n in range(25)] + ["ARGO MOLE"]:
    be("seat", name, "PILOT")
assert app.ships_seen[0] == "ARGO MOLE" and len(app.ships_seen) == A.SHIPS_KEPT == len(set(app.ships_seen))
assert "ANVIL ARROW" not in app.ships_seen and app.ships_seen[1] == "SHIP 24", "newest first, and only the last 20"
app.save_state()
assert states[-1]["ships"] == app.ships_seen
print("the ships you've sat in: newest first, each once, the last 20, kept in state.json")

# ---- the editor: one panel for each situation, saved straight away, and the MFD app follows it
session = E.Session(P.Store(folder), *E.read_settings(folder))
(folder / "state.json").write_text(json.dumps({"ships": ["ARGO MOLE", "bad" + chr(0) + "name", 5, "x" * 40, "anvil  arrow"]}), encoding="utf-8")
assert session.ships() == ["ARGO MOLE", "ANVIL ARROW"], session.ships()
c = session.changes()
assert c["auto"] == RULES and c["ships"] == ["ARGO MOLE", "ANVIL ARROW"]
c = session.set_auto({"position": "1", "situation": "ship:mole:gunner", "panel": gunner, "was": None})
assert c["auto"]["1"]["ship:MOLE:GUNNER"] == gunner and store.auto(store.ids())["1"]["ship:MOLE:GUNNER"] == gunner
for bad, error in (({"position": "4", "situation": "foot", "panel": onfoot, "was": onfoot}, PanelError),
                   ({"position": "1", "situation": "walk", "panel": onfoot, "was": None}, PanelError),
                   ({"position": "1", "situation": "foot", "panel": "panel-99", "was": onfoot}, PanelError),
                   ({"position": "1", "situation": "foot", "panel": mining, "was": "ship"}, Conflict)):
    try:
        session.set_auto(bad)
        raise SystemExit(f"FAILED: {bad}")
    except error:
        pass
assert store.auto(store.ids())["1"]["foot"] == onfoot, "nothing was changed"
c = session.set_auto({"position": "2", "situation": "foot", "panel": mining, "was": None})
assert c["switch"]["2"] == [other, mining] and c["auto"]["2"] == {"foot": mining}, "it's put on that position too"
c = session.set_auto({"position": "2", "situation": "foot", "panel": None, "was": mining})
assert c["auto"]["2"] == {} and c["switch"]["2"] == [other, mining], "taken off again; the panel stays on the position"
step(0.5)
app.set_profile(2)
step(0.1)
be("seat", "ARGO MOLE", "GUNNER")
app.set_profile(1)
assert showing() == "GUNNER", "the MFD app follows what the editor saved: a MOLE's gunner seat is the most particular"
c = session.set_auto({"position": "1", "situation": "ship:golem, roc", "panel": mining, "was": None})
assert c["auto"]["1"]["ship:GOLEM, ROC"] == mining
step(0.5)
be("seat", "DRAKE GOLEM", "PILOT")
assert showing() == "MINING", "a list of ships, any of them"
print("the editor: one panel for each situation, any panel in your library, saved straight away; the MFD follows it")

# ---- never in snapshots or the editor's preview
snap = A.App(types.SimpleNamespace(snapshot="x", window=False, map=False, list=False, verbose=False), cfg=copy.deepcopy(cfg),
             store=P.Store(folder), keys=Keys())
snap.start()
snap.tel.update = lambda dt: None
snap.tel.live, snap.tel.locomotion, snap.tel.ship, snap.tel.crew_role = True, "ON_FOOT", None, None
for _ in range(20):
    snap.update(0.05)
assert not snap.auto_live and snap.panel_id == "ship", "snapshots never change panels by themselves"
assert not session.preview.app.auto_live, "nor does the editor's preview: it shows the panel you're editing"
session.preview.close()
app.quit()
print("never in snapshots or the editor's preview")
print("ALL OK")
