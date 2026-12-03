"""The ship list (each ship's usual name and ejection seats, from the Star Citizen Wiki) and what uses it: the ship's
name, the hint on EJECT, and the panels that change by themselves. Also the Ship transform button. Everything from the
list is a hint: nothing is stopped because of it. With temporary folders and stand-ins: the internet isn't used."""
import copy
import json
import os
import pathlib
import sys
import tempfile
import types

os.environ["SDL_VIDEODRIVER"] = "dummy"
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from scmfd import panel as P, scschema, ships as S, situation as SIT, telemetry as T  # noqa: E402
from scmfd.preview import Preview  # noqa: E402


def never(*args, **kwargs):
    raise SystemExit("FAILED: tried to use the internet")


S.urllib.request.urlopen = never


def made(day, **ships):
    """A ship list made on this day, with enough ships to count as one."""
    filler = [{"class": f"TEST_Ship_{n}", "name": f"Ship {n}", "maker": "TEST", "eject": 0} for n in range(S.MIN_SHIPS)]
    return {"format": 1, "made": day, "game": "4.10.3-LIVE",
            "ships": filler + [{"class": c, "name": n, "maker": c.split("_")[0], "eject": e} for c, (n, e) in ships.items()]}


# ---- what a ship list can have in it
good = made("2026-12-01", RSI_Zeus_CL=("Zeus Mk II CL", 0), ANVL_Arrow=("Arrow", 1), ORIG_890Jump=("890 Jump", None))
clean = S.clean(good)
assert clean["made"] == "2026-12-01" and len(clean["ships"]) == S.MIN_SHIPS + 3 and S.clean(json.loads(json.dumps(clean))) == clean
odd = copy.deepcopy(good)
odd["ships"] += [None, "x", {"class": "../evil", "name": "X"}, {"class": "A_B", "name": ""}, {"class": "A_C", "name": "N" * 41},
                 {"class": "A_D", "name": "bad\x07name"}, {"class": "anvl_arrow", "name": "A second Arrow"}, {"name": "No class"},
                 {"class": "A_E", "name": "Seats", "maker": "A", "eject": "two"}, {"class": "A_F", "name": "Run", "run": "calc.exe"}]
kept = {s["class"]: s for s in S.clean(odd)["ships"]}
assert set(kept) - {s["class"] for s in clean["ships"]} == {"A_E", "A_F"}, "ships that aren't right are left out"
assert kept["A_E"]["eject"] is None and set(kept["A_F"]) == {"class", "name", "maker", "eject"}, "and only known things are kept"
for bad in (None, [], "x", {}, dict(good, format=2), dict(good, made="yesterday"), dict(good, ships="all"),
            dict(good, ships=good["ships"][:10]), dict(good, ships=[{"class": "x"}] * 100)):
    try:
        S.clean(bad)
        raise AssertionError(bad)
    except ValueError:
        pass
print("a ship list: only what's known and right is used, and anything else isn't a ship list")

# ---- looking a ship up, and its name
ships = S.Ships(clean)
assert S.key("ANVL_Arrow_200000439556") == S.key("anvl_arrow") and S.key("ORIG_890Jump") == "orig_890jump"
assert ships.find("ANVL_Arrow_200000439556")["name"] == "Arrow" and ships.find(None, "", "RSI_Zeus_CL")["eject"] == 0
assert ships.find("DRAK_Unknown") is None and S.Ships().find("ANVL_Arrow") is None and len(S.Ships()) == 0
assert S.title(ships.find("RSI_Zeus_CL")) == "RSI ZEUS MK II CL" and S.title(ships.find("ANVL_Arrow")) == "ANVIL ARROW"
assert S.title({"class": "NEWCO_Thing", "name": "Thing", "maker": "NEWCO"}) == "THING", "a maker it doesn't know: just the name"
assert S.title({"class": "ARGO_MOLE", "name": "Argo MOLE", "maker": "ARGO"}) == "ARGO MOLE", "never the maker twice"
assert "ANVIL ARROW" in ships.titles() and ships.titles() == sorted(ships.titles())
assert T.name_ship(ships, "ORIG_890Jump_123456789", "ORIG_890Jump") == ("ORIGIN 890 JUMP", "ORIGIN 890JUMP", None)
assert T.name_ship(ships, "ANVL_Arrow_200000439556", "") == ("ANVIL ARROW", None, 1), "the same name both ways: just one"
assert T.name_ship(ships, "DRAK_Cutter_123456", "DRAK_Cutter") == ("DRAKE CUTTER", None, None), "not in the list: as before"
assert T.name_ship(None, "ANVL_Arrow_200000439556", "") == ("ANVIL ARROW", None, None), "no list at all: as before"
print("names: the one players know it by, with its maker; a ship that isn't in the list is named as before")

# ---- the copy the app comes with
bundled = S.read(S.BUNDLED)
assert bundled is not None and len(bundled["ships"]) >= 100, "scmfd/ships.json is there, and is a whole list"
assert S.BUNDLED.stat().st_size < 200_000, "and it's small"
assert S.Ships(bundled).find("ANVL_Arrow_200000439556") is not None
assert all(SIT.ship_name(t) is None or len(t) <= SIT.MAX_SHIP_NAME for t in S.Ships(bundled).titles())
print(f"the app's own copy: {len(bundled['ships'])} ships, made {bundled['made']} for {bundled['game']}")

# ---- the newest one on this PC is used, and a newer one is fetched now and then
tmp = tempfile.TemporaryDirectory()
folder = pathlib.Path(tmp.name) / "my setup"
assert S.load(folder).made == bundled["made"] and S.load(None).made == bundled["made"], "no cache: the app's own copy"
folder.mkdir()
newer = made("2999-01-01", NEW_Ship=("Brand New", 2))
(folder / S.CACHE_NAME).write_text(json.dumps(newer), encoding="utf-8")
assert S.load(folder).find("NEW_Ship")["eject"] == 2, "a newer one that's been fetched"
(folder / S.CACHE_NAME).write_text(json.dumps(made("2000-01-01", OLD_Ship=("Old", 0))), encoding="utf-8")
assert S.load(folder).find("OLD_Ship") is None and S.load(folder).made == bundled["made"], "an older one isn't"
for junk in ("{", "[]", json.dumps(dict(newer, format=9)), "x" * (S.MAX_BYTES + 1)):
    (folder / S.CACHE_NAME).write_text(junk, encoding="utf-8")
    assert S.load(folder).made == bundled["made"], "one that can't be read never matters"
(folder / S.CACHE_NAME).unlink()

fetched = []
replies = [newer]


def get():
    fetched.append(1)
    if isinstance(replies[0], Exception):
        raise replies[0]
    return S.clean(replies[0])


ship_list = S.ShipList(folder, network=True, get=get)
assert ship_list.find("NEW_Ship") is None
ship_list.refresh()
assert ship_list.find("NEW_Ship")["name"] == "Brand New" and ship_list.error is None
assert S.read(folder / S.CACHE_NAME)["made"] == "2999-01-01" and not list(folder.glob("*.tmp")), "kept for next time"
replies[0] = made("2998-01-01", OLDER_Ship=("Older", 0))
ship_list.refresh()
assert ship_list.find("OLDER_Ship") is None and ship_list.find("NEW_Ship") is not None, "never back to an older one"
for problem in (OSError("no internet"), ValueError("not a list"), dict(newer, ships=[])):
    replies[0] = problem
    ship_list.refresh()
    assert ship_list.find("NEW_Ship") is not None and ship_list.error, "a problem never matters: the one that's here is used"
quiet = S.ShipList(folder, network=False, get=never)
quiet.start()
assert quiet.find("NEW_Ship") is not None, "with the internet switched off, it still uses what's on this PC"
print("keeping it up to date: a newer list is fetched and kept, and nothing else ever changes the one in use")

# ---- the panels that change by themselves work with either name
now = SIT.Now("seat", "ORIGIN 890 JUMP", "PILOT", "ORIGIN 890JUMP")
assert SIT.fits("ship:890 JUMP", now) == 2 and SIT.fits("ship:890JUMP", now) == 2 and SIT.fits("ship:ORIGIN:PILOT", now) == 3
assert SIT.fits("ship:ARROW", now) is None and SIT.fits("ship:890JUMP", SIT.Now("seat", "ORIGIN 890 JUMP", "PILOT")) is None
tel = types.SimpleNamespace(live=True, locomotion="SEATED", ship="ORIGIN 890 JUMP", ship_alias="ORIGIN 890JUMP", crew_role="PILOT")
assert SIT.read(tel) == now
print("panels that change by themselves: a rule written with the game's own name for a ship still fits")

# ---- EJECT in a ship with no ejection seat: dimmed, and it says so, but it still works
example = P.example()
pv = Preview(example)
ship, page = pv.ship, pv.page
assert ship.eject_seats is None and page._looks()[17][2] == "fg", "nothing known: as before"


def words_drawn():
    out, real = [], pv.app.paint.text
    pv.app.paint.text = lambda s, t, pos, *a, **k: (out.append(str(t)), real(s, t, pos, *a, **k))[1]
    try:
        pv.app.render()
    finally:
        del pv.app.paint.text
    return out


for seats, color, asks in ((1, "fg", "PRESS AGAIN"), (2, "fg", "PRESS AGAIN"), (None, "fg", "PRESS AGAIN"),
                           (0, "dim", "NO SEAT LISTED - PRESS AGAIN")):
    pv.show("flying")
    ship.eject_seats = seats
    pv.tick(0.05)
    assert page._looks()[17][2] == color, (seats, page._looks()[17])
    pv.press("17", True, yours=True)
    pv.press("17", False, yours=True)
    pv.tick(0.3)
    assert page.warning_up and asks in words_drawn() and not pv.sent, (seats, words_drawn())
    assert page._looks()[17][2] == "alert", "waiting for the second press, it's red as always"
    pv.press("17", True, yours=True)
    pv.press("17", False, yours=True)
    assert [s["what"] for s in pv.sent] == ["sends"], (seats, "the second press always sends it: the list is only a hint")
    pv.sent.clear()
ship.eject_seats = 0
ship.ship, ship.locomotion = None, "ON_FOOT"
pv.tick(0.05)
assert page._looks()[17][2] == "dim", "(on foot, every ship button is dim anyway)"
pv.show("flying")
assert ship.eject_seats is None, "another situation starts again"
print("EJECT: dimmed in a ship the list says has no ejection seat, and it says so, but two presses still send it")

# ---- Ship transform: a preset with a status light that works like gear and VTOL
assert "transform" in P.STATES and P.PRESET["transform"]["button"]["state"] == "transform"
xfm = example["buttons"]["19"]                      # on a new setup's panel: TRT, then stagger on the black button, then this
assert example["buttons"]["i16"]["preset"] == "stagger" and "i15" not in example["buttons"]
assert xfm["preset"] == "transform" and xfm["state"] == "transform" and xfm["keys"] == "lalt+k", xfm
assert not P.check(example) and not pv.labels()[1], ("its words fit between its neighbors", P.check(example), pv.labels()[1])
assert ship.transform == "RETRACTED" and ship.state_of("transform") is False and not ship.transit_of("transform")
ship.toggle("transform")
assert ship.transform == "DEPLOYING" and ship.transit_of("transform") and ship.state_of("transform") is True
looks = set()
for _ in range(30):
    pv.tick(1 / 24)
    looks.add(page._looks()[19][1:])
assert looks == {(True, "warn"), (False, "warn")}, ("it blinks amber while it moves", looks)
pv.tick(0.25)
for _ in range(20):
    pv.tick(0.25)
assert ship.transform == "DEPLOYED" and page._looks()[19][1] is True, "then it's lit"
ship.quantum = True
ship.transform = "RETRACTING"
assert not ship.transit_of("transform"), "never in quantum travel, like the gear"
pv.close()
print("Ship transform: lit when it's deployed, and blinks amber while it moves")

# ---- from the game's own messages (when this PC has read them before)
try:
    Resp, _, _ = scschema.build(scschema.load()[0])
except Exception as e:
    Resp = None
    print(f"from the game's messages: skipped, because Star Citizen's telemetry schema isn't available ({type(e).__name__})")
if Resp is not None:
    veh, act = Resp(), Resp()
    veh.vehicle.state.name, veh.vehicle.state.class_name = "ORIG_890Jump_123456789", "ORIG_890Jump"
    act.actor.state.locomotion = 3                     # SEATED
    frames = {"vehicle": veh.vehicle, "actor": act.actor}
    game = types.SimpleNamespace(live=True, status="live", frame=lambda kind, max_age=None: frames.get(kind))
    tel = T.LiveTelemetry(game, S.ShipList(folder, network=False))
    tel.ships.ships = ships
    tel._named.clear()
    tel.update(0.1)
    assert (tel.ship, tel.ship_alias, tel.eject_seats) == ("ORIGIN 890 JUMP", "ORIGIN 890JUMP", None), (tel.ship, tel.ship_alias)
    tel.ships.ships = S.Ships()                        # a list that changes while you're flying never renames your ship
    tel.update(0.1)
    assert tel.ship == "ORIGIN 890 JUMP"
    state = veh.vehicle.state.flight.state
    numbers = {v.name.rsplit("_", 1)[-1]: v.number for v in state.DESCRIPTOR.fields_by_name["transformation"].enum_type.values}
    state.transformation = numbers["DEPLOYED"]
    tel.update(0.1)
    assert tel.transform is None, "a ship that only ever says one thing may not transform at all, so it doesn't count yet"
    state.transformation = numbers["RETRACTING"]
    tel.update(0.1)
    assert tel.transform == "RETRACTING" and tel.transit_of("transform"), "once it changes, it counts"
    state.transformation = numbers["RETRACTED"]
    tel.update(0.1)
    assert tel.transform == "RETRACTED" and tel.state_of("transform") is False
    assert T.LiveTelemetry(game).ship == "ORIGIN 890JUMP", "without a ship list, it's named as before"
    print("from the game's messages: the ship's name and its transform")
print("ALL OK")
