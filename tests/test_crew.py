"""In a gunner's seat, such as a MOLE's mining turret, the Warnings widget leaves out the pilot's flight warnings (assists,
thrusters, DECOUPLED), because flying is the pilot's job. Pilot, copilot and crew seats, and seats the game sends no
role for, are unchanged. With stand-ins for the game and the key sender: no keys are sent."""
import logging
import os
import pathlib
import sys
import types

os.environ["SDL_VIDEODRIVER"] = "dummy"
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import scmfd.app as A  # noqa: E402
from scmfd import config, keys, layout, pages, panel as P, render, scschema, telemetry as T  # noqa: E402


def never(*args, **kwargs):
    raise SystemExit("FAILED: tried to send a real key")


keys._key_event = keys.KeySender.__init__ = never
A.save_config = pages.save_config = A.save_state = lambda *a: None
pages.keys.foreground_exe = lambda: "starcitizen.exe"
cfg = config._merge(config.DEFAULTS, {"gamelog": {"enabled": False}, "telemetry": {"enabled": False}, "hangar": {"enabled": False}})
P.apply(P.starter(), cfg)
app = A.App(types.SimpleNamespace(snapshot="x", window=False, map=False, list=False, verbose=False), cfg=cfg,
            keys=types.SimpleNamespace(send=lambda k: None, hold=lambda *a, **k: None, release=lambda: None, close=lambda **k: None))
app.start()
tel = app.tel
tel.update = lambda dt: None
drawn = []
real_text = render.Painter.text


def words(page="SHIP"):
    """What's written in the middle of the page, where the Warnings widget is."""
    app.goto(page, remember=False)
    app.popup = None
    drawn.clear()

    def note(self, surface, text, pos, *a, **k):
        S = surface.get_width()
        if S * 0.2 < pos[0] < S * 0.8 and S * layout.AREAS["middle"].start < pos[1] < S * layout.AREAS["middle"].end:
            drawn.append(str(text))
        return real_text(self, surface, text, pos, *a, **k)

    render.Painter.text = note
    app.render()
    render.Painter.text = real_text
    return " | ".join(drawn)


def flying(role, **changes):
    """A ship whose pilot has ESP off, the limiter on, decoupled mode and a thruster caution, and shields and weapons off."""
    tel.live, tel.source, tel.locomotion, tel.ship, tel.on_foot = True, "TLM", "SEATED", "ARGO MOLE", False
    tel.quantum = tel.nav = False
    tel.power = {k: True for k in ("PWR", "THR", "WPN", "SHLD", "COOL", "RADR", "LIFE", "GRAV", "EMIT")}
    tel.power.update(SHLD=False, WPN=False)
    tel.annun = {"THR": "MAJOR_ON", "COOL": "MINOR_ON"}
    tel.ifcs = {"CPLD": False, "ESP": False, "GSAFE": False, "LIMIT": True, "PROX": False}
    tel.crew_role = role
    tel.__dict__.update(changes)
    app.t += 5.0
    return words()


app.cfg["ship_page"]["assist_defaults"] = {"ESP": True, "GSAFE": False, "LIMIT": False}
for role in ("PILOT", None, "UNSPECIFIED", "CREW"):
    text = flying(role)
    for want in ("ESP OFF", "LIMIT ON", "THR", "DECOUPLED", "COOL", "WPN SHLD OFF"):
        assert want in text, (role, want, text)
text = flying("GUNNER")
for gone in ("ESP OFF", "LIMIT ON", "DECOUPLED", "THR"):
    assert gone not in text, (gone, text)
assert "COOL" in text and "WPN SHLD OFF" in text, "everything else still shows"
text = flying("GUNNER", power=dict(tel.power, THR=False))
assert "THR" not in text and "WPN SHLD OFF" in text, "nor are the thrusters being off"
text = flying("GUNNER", annun={}, power={k: True for k in tel.power}, ifcs={"CPLD": False, "ESP": False, "LIMIT": True})
assert "SYSTEMS NORMAL" in text and "DECOUPLED" not in text, text
text = flying("GUNNER", annun={"HIT": "MAJOR_FLASHING", "MISL": "MAJOR_FLASHING"})
app.update(0.1)
assert app.alerting and app.misl_alert and "HIT" in text and "MISL" in text, "HIT and missile alerts always show"
tel.annun = {}
app.misl_ignored, app.hit_until = False, -1.0
app.update(0.1)
text = flying("PILOT", power=dict(tel.power, THR=False))
assert "THR" in text and "OFF" in text, "the pilot is told the thrusters are off"
text = flying("GUNNER", quantum=True)
assert "ESP OFF" not in text
# a panel with its own usual assists: still none in a gunner's seat
own = P.starter()
own["widgets"]["middle"] = [{"type": "warnings", "assists": {"ESP": False, "GSAFE": True, "LIMIT": True}}]
app.use_panel(P.clean(own))
assert "GSAFE OFF" in flying("PILOT") and "GSAFE OFF" not in flying("GUNNER")
# the widgets that always show everything still do
every = P.starter()
every["widgets"] = {"top": [{"type": "modes"}], "middle": [{"type": "cautions"}, {"type": "power"}], "bottom": []}
app.use_panel(P.clean(every))
drawn.clear()
flying("GUNNER")
app.goto("SHIP", remember=False)
allwords = []
render.Painter.text = lambda self, surface, text, *a, **k: allwords.append(str(text)) or real_text(self, surface, text, *a, **k)
app.render()
render.Painter.text = real_text
assert "THR" in allwords and "ESP" in " ".join(allwords), "Caution lights, Power and Flight modes show everything, in any seat"
print("in a gunner's seat: no assist, thruster or DECOUPLED warnings. Pilot, copilot, crew and unknown seats are unchanged")

# ================================================================ from the game's own messages
try:
    blobs, where = scschema.load()          # the copy the app keeps, from when it last read the game
    Resp, _, _ = scschema.build(blobs)
except Exception as e:           # (the app hasn't read the game's telemetry on this PC yet)
    Resp = None
    print(f"from the game's messages: skipped, because Star Citizen's telemetry schema isn't available ({type(e).__name__})")
if Resp is not None:
    roles = {v.name.rsplit("_", 1)[-1]: v.number for v in Resp().actor.state.DESCRIPTOR.fields_by_name["crew_role"].enum_type.values}
    assert set(roles) >= {"UNSPECIFIED", "PILOT", "GUNNER", "CREW"}, roles

    def live(role=None):
        veh, act = Resp(), Resp()
        st = veh.vehicle.state
        st.name, st.class_name = "ARGO_MOLE_123456789", "ARGO_MOLE"
        st.power.engines = True
        act.actor.state.locomotion = 3                         # SEATED
        act.actor.state.seat_name = "ARGO_MOLE_Turret_Right_940119229728"
        if role is not None:
            act.actor.state.crew_role = roles[role]
        frames = {"vehicle": veh.vehicle, "actor": act.actor}
        return T.LiveTelemetry(types.SimpleNamespace(live=True, status="live", frame=lambda kind, max_age=None: frames.get(kind)))

    logged = []
    handler = logging.Handler()
    handler.emit = lambda r: logged.append(r.getMessage())
    logging.getLogger("scmfd.telemetry").addHandler(handler)
    logging.getLogger("scmfd.telemetry").setLevel(logging.INFO)
    t = live("GUNNER")
    assert t.crew_role == "GUNNER" and t.gunner and t.live
    t.update(0.1)
    t.update(0.1)
    assert logged.count("crew role: GUNNER") == 1, ("once, when it changes", logged)
    flight = [m for m in logged if m.startswith("flight state")]
    assert flight and not any(w in m.lower() for m in flight for w in ("seat", "turret", "gunner", "9401")), "that line is ship data only"
    for role in ("PILOT", "CREW", "UNSPECIFIED", None):
        t = live(role)
        assert t.gunner is False and t.crew_role == (role or "UNSPECIFIED"), role
    assert not any("9401" in m or "TURRET" in m.upper() for m in logged), "the seat's name is never written anywhere"
    print("from the game's messages: the crew role is read, and written in the log on a line of its own")
assert T.ShipData().crew_role is None and not T.ShipData().gunner
print("ALL OK")
