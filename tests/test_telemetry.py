"""The game's telemetry: levels that may come as 0 to 1 or as a percentage, and a game whose message format can't be
read. Uses stand-ins and a temporary folder: no game, and nothing is connected to."""
import logging
import os
import pathlib
import sys
import tempfile
import types

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from scmfd import gamelog, scschema, sctelemetry as G, telemetry as T  # noqa: E402

# ---- a level, such as hydrogen: 0 to 1, or a percentage
level = T.Level()
assert [level.read(v) for v in (0.0, 0.2, 0.76, 1.0)] == [0.0, 0.2, 0.76, 1.0], "a game that sends 0 to 1"
assert level.read(1.2) == 1.0 and level.read(-0.1) == 0.0, "kept within 0 to 1"
level = T.Level()
assert [level.read(v) for v in (76, 20.0, 5)] == [0.76, 0.2, 0.05], "a game that sends a percentage"
assert level.read(1.2) == 0.012 and level.read(1.0) == 0.01 and level.read(0.4) == 0.004, "nearly empty isn't taken for full"
assert level.read(0) == 0.0 and level.read(100) == 1.0 and level.read(250) == 1.0
for junk in (None, "5", float("nan"), float("inf"), True, [1]):
    assert T.Level().read(junk) is None, junk
print("levels: once the game has sent a percentage, a nearly empty tank never reads as full")

# ---- the same, from the game's own messages (when this PC has read them before)
try:
    Resp, _, _ = scschema.build(scschema.load()[0])
except Exception as e:
    Resp = None
    print(f"from the game's messages: skipped, because Star Citizen's telemetry schema isn't available ({type(e).__name__})")
if Resp is not None:
    veh, act = Resp(), Resp()
    veh.vehicle.state.name = "ORIG_M80_123456789"
    act.actor.state.locomotion = 3                     # SEATED
    frames = {"vehicle": veh.vehicle, "actor": act.actor}
    tel = T.LiveTelemetry(types.SimpleNamespace(live=True, status="live", frame=lambda kind, max_age=None: frames.get(kind)))
    fuel = veh.vehicle.state.flight.instruments

    def reads(value):
        fuel.hydrogen_fuel = value
        tel.update(0.1)
        return round(tel.h2, 4)

    assert tel.ship == "ORIGIN M80" and reads(0.5) == 0.5 and reads(1.0) == 1.0
    assert reads(60) == 0.6 and reads(1.2) == 0.012, "after a percentage, 1.2 is 1.2%"
    print("from the game's messages: hydrogen is read the same way")

# ---- a game whose message format can't be read
tmp = tempfile.TemporaryDirectory()
folder = pathlib.Path(tmp.name)
scschema.CACHE_PATH = folder / "telemetry_schema.json"
exe = folder / "StarCitizen.exe"
exe.write_bytes(b"nothing like a schema in here" * 100)
gamelog.running_sc_exe = lambda: str(exe)
reads_tried, real_extract = [], scschema.extract
scschema.extract = lambda path: reads_tried.append(path) or real_extract(path)
logged = []
handler = logging.Handler()
handler.emit = lambda r: logged.append((r.levelname, r.getMessage(), bool(r.exc_info)))
logging.getLogger("scmfd").addHandler(handler)
logging.getLogger("scmfd").setLevel(logging.INFO)

game = G.GameTelemetry()
for _ in range(5):
    game._session()               # what its thread does every few seconds, while the game runs
assert len(reads_tried) == 1, "the game's file is searched once, not every few seconds"
assert game.status == "CAN'T READ GAME FILES" and not game.connected and not game.live, game.status
problems = [m for m in logged if m[0] in ("ERROR", "WARNING") and "telemetry" in m[1]]
assert len([m for m in logged if m[0] == "ERROR"]) == 1 and not any(trace for _, _, trace in logged), ("one line in the log", logged)
assert problems and "StarCitizen.exe" in problems[-1][1]

os.utime(exe, (exe.stat().st_atime, exe.stat().st_mtime + 60))         # the game was updated
game._session()
assert len(reads_tried) == 2 and game.status == "CAN'T READ GAME FILES", "an updated game is tried again"
game._session()
assert len(reads_tried) == 2
real_clock = G.time.monotonic
G.time.monotonic = lambda: real_clock() + G.SCHEMA_RETRY_S + 1
game._session()
G.time.monotonic = real_clock
assert len(reads_tried) == 3, "and now and then anyway"
gamelog.running_sc_exe = lambda: None
game._session()
assert game.status == "WAITING FOR GAME"
print("a game whose format can't be read: tried once, one line in the log, and Settings says what's wrong")
print("ALL OK")
