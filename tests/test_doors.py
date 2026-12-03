"""Doors: the game says whether they're locked and whether one is open. The Warnings widget says so, and the buttons
with those status lights show it. It uses the editor's preview, with its made-up ship: nothing is sent or connected."""
import copy
import os
import pathlib
import sys
import types

os.environ["SDL_VIDEODRIVER"] = "dummy"
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from scmfd import layout, panel as P, scschema, telemetry as T, widgets as W  # noqa: E402
from scmfd.preview import Preview  # noqa: E402

# ---- what the buttons and presets have
assert "doors_open" in P.STATES and "doors_locked" in P.STATES
assert P.PRESET["doors"]["button"]["state"] == "doors_open" and P.PRESET["port_lock"]["button"]["state"] == "doors_locked"
example = P.example()
assert example["buttons"]["15"]["state"] == "doors_open" and example["buttons"]["i12"]["state"] == "doors_locked", \
    "a new setup's DOORS and PORT LOCK buttons show them"

pv = Preview(example)
ship, page = pv.ship, pv.page
seen = []
real_row = W.word_row
W.word_row = lambda pg, s, items, *a, **k: (seen.extend(items), real_row(pg, s, items, *a, **k))[1]


def look(**doors):
    """(what the Warnings widget says about doors, how PORT LOCK looks, how DOORS looks), with the doors like this."""
    for name, value in doors.items():
        setattr(ship, name, value)
    pv.tick(0.05)
    seen.clear()
    pv.app.render()
    looks = page._looks()
    return [item for item in seen if item[0].startswith("DOORS")], looks["i12"][1:], looks[15][1:]


# ---- flying with the doors closed and locked: nothing to say
assert ship.doors_locked is True and ship.doors_open is False, "the made-up ship starts with its doors closed and locked"
assert look() == ([], (True, "fg"), (False, "fg")), look()
# unlocked: a soft warning, and PORT LOCK's words turn amber
assert look(doors_locked=False) == ([("DOORS UNLOCKED", "soft_warn")], (False, "warn"), (False, "fg")), look()
# open: a caution, and DOORS is lit amber. One line is enough: an open door matters more than an unlocked one
assert look(doors_open=True) == ([("DOORS OPEN", "minor")], (False, "warn"), (True, "warn")), look()
assert look(doors_locked=True) == ([("DOORS OPEN", "minor")], (True, "fg"), (True, "warn")), look()
assert look(doors_open=False) == ([], (True, "fg"), (False, "fg"))
# a ship that doesn't say: nothing is guessed
assert look(doors_locked=None, doors_open=None) == ([], (False, "fg"), (False, "fg")), look()
# in a gunner's seat, the doors are the pilot's job, like the thrusters
assert look(doors_locked=False, doors_open=True, crew_role="GUNNER")[0] == []
assert look(crew_role="PILOT")[0] == [("DOORS OPEN", "minor")]
# on foot there's no ship to warn about
ship.ship, ship.locomotion = None, "ON_FOOT"
assert look()[0] == []
ship.reset()
print("doors: DOORS UNLOCKED and DOORS OPEN in the warnings, and the PORT LOCK and DOORS buttons show them too")

# ---- the Warnings widget can leave them out
assert layout.clean_widget({"type": "warnings", "doors": True}) == {"type": "warnings"}, "on unless you say otherwise"
assert layout.clean_widget({"type": "warnings", "doors": False}) == {"type": "warnings", "doors": False}
for bad in ("no", 0, []):
    try:
        layout.clean_widget({"type": "warnings", "doors": bad})
        raise AssertionError(bad)
    except layout.LayoutError:
        pass
quiet = copy.deepcopy(example)
quiet["widgets"]["middle"] = [{"type": "warnings", "doors": False}]
pv.set_panel(P.clean(quiet))
assert look(doors_locked=False, doors_open=True) == ([], (False, "warn"), (True, "warn")), "the buttons still show it"
pv.set_panel(example)
ship.reset()
print("the Warnings widget: door warnings can be switched off for a panel")

# ---- the made-up ship's buttons still work: PORT LOCK locks and unlocks
assert ship.state_of("doors_locked") is True and ship.state_of("doors_open") is False
ship.toggle("doors_locked")
assert ship.doors_locked is False
ship.reset()
pv.close()
W.word_row = real_row

# ---- from the game's own messages (when this PC has read them before)
assert T.ShipData().doors_open is None and T.ShipData().doors_locked is None
try:
    Resp, _, _ = scschema.build(scschema.load()[0])
except Exception as e:
    Resp = None
    print(f"from the game's messages: skipped, because Star Citizen's telemetry schema isn't available ({type(e).__name__})")
if Resp is not None:
    veh, act = Resp(), Resp()
    veh.vehicle.state.name = "RSI_Zeus_CL_123456789"
    act.actor.state.locomotion = 3                     # SEATED
    frames = {"vehicle": veh.vehicle, "actor": act.actor}
    tel = T.LiveTelemetry(types.SimpleNamespace(live=True, status="live", frame=lambda kind, max_age=None: frames.get(kind)))
    assert (tel.doors_locked, tel.doors_open) == (None, None), "the game hasn't said"
    doors = veh.vehicle.state.doors
    numbers = {f: {v.name.rsplit("_", 1)[-1]: v.number for v in doors.DESCRIPTOR.fields_by_name[f].enum_type.values}
               for f in ("lock_state", "open_state")}
    for lock, opened, expected in (("LOCKED", "CLOSED", (True, False)), ("UNLOCKED", "OPENED", (False, True)),
                                   ("UNLOCKED", "CLOSED", (False, False)), ("UNSPECIFIED", "UNSPECIFIED", (None, None))):
        doors.lock_state, doors.open_state = numbers["lock_state"][lock], numbers["open_state"][opened]
        tel.update(0.1)
        assert (tel.doors_locked, tel.doors_open) == expected, (lock, opened, tel.doors_locked, tel.doors_open)
    print("from the game's messages: locked or unlocked, open or closed, or not said")
print("ALL OK")
