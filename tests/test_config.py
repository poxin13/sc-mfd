"""config.json and state.json: a file that's damaged, busy or has the wrong things in it never loses your settings and
never stops the app. Uses a temporary folder only."""
import json
import logging
import pathlib
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from scmfd import config  # noqa: E402

tmp = tempfile.TemporaryDirectory()
folder = pathlib.Path(tmp.name)
config.CONFIG_PATH, config.STATE_PATH = folder / "config.json", folder / "state.json"
config.RETRY_S = (0.0, 0.0)          # no waiting here
warned = []
handler = logging.Handler()
handler.emit = lambda r: warned.append(r.getMessage())
logging.getLogger("scmfd.config").addHandler(handler)
MINE = {"sounds": {"style": "tone"}, "display": {"viewport": [10, 250, 740]}, "controls": {"buttons": {"1": "osb1"}}}


def files():
    return sorted(f.name for f in folder.iterdir())


def write(data):
    config.CONFIG_PATH.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")


# ---- your settings, and the defaults for the rest
assert config.load_config(write_back=False) == config.DEFAULTS and files() == [], "no file yet: the defaults, and nothing is written"
write(MINE)
cfg = config.load_config(write_back=False)
assert cfg["sounds"] == {"style": "tone", "volume": 50} and cfg["display"]["viewport"] == [10, 250, 740]
assert cfg["controls"]["buttons"] == {"1": "osb1"}, "your button mapping replaces the usual one, it isn't added to it"
assert config.save_config(cfg) is True and json.loads(config.CONFIG_PATH.read_text())["sounds"]["style"] == "tone"
assert files() == ["config.json"], "nothing is left behind"
print("your settings: used, with the defaults for anything that isn't there")

# ---- a file that can't be opened right now is never replaced
real_bytes, busy = pathlib.Path.read_bytes, [0]


def read_bytes(self):
    if self.name == "config.json" and busy[0]:
        busy[0] -= 1
        raise PermissionError(13, "The process cannot access the file because it is being used by another process")
    return real_bytes(self)


pathlib.Path.read_bytes = read_bytes
before = config.CONFIG_PATH.read_text()
busy[0] = 2
assert config.load_config()["sounds"]["style"] == "tone", "busy for a moment: it's read as soon as it's free"
busy[0] = 99
try:
    config.load_config()
    raise AssertionError("it must not carry on with the defaults")
except OSError:
    pass
busy[0] = 0
assert files() == ["config.json"] and config.CONFIG_PATH.read_text() == before, "it's left exactly as it was"
pathlib.Path.read_bytes = real_bytes
print("a file that's busy: read when it's free, and never replaced with the defaults")

# ---- a file that's damaged is kept, and the defaults are used
for junk in ("{ not json", "", "[]", "null", "3", '"text"', "\xff\xfe"):
    for f in folder.iterdir():
        f.unlink()
    if junk == "\xff\xfe":
        config.CONFIG_PATH.write_bytes(b"\xff\xfe\x00{")
    else:
        write(junk)
    kept = config.CONFIG_PATH.read_bytes()
    assert config.load_config(write_back=False) == config.DEFAULTS, junk
    assert files() == ["config.broken.json"] and (folder / "config.broken.json").read_bytes() == kept, (junk, files())
write("{ again")
config.load_config(write_back=False)
assert len(list(folder.glob("config.broken*.json"))) == 2 and not config.CONFIG_PATH.exists(), "an earlier damaged file isn't written over"
print("a damaged file: kept as config.broken.json, and the defaults are used")

# ---- the wrong kind of thing in a setting: the default is used for that setting, and the rest are kept
for f in folder.iterdir():
    f.unlink()
warned.clear()
write({"osb": 5, "hangar": None, "display": {"fps": "fast", "topmost": 1, "viewport": None, "glow": 1, "monitor": 2},
       "brightness": {"day": [0.2], "steps": True}, "power": {"wake_min": 10}, "colors": {"fg": "green", "warn": [1, 2, 3]},
       "controls": {"buttons": {"1": "osb1", "2": 7, "3": None}, "axes": {"1": {"action": "brightness"}, "2": "x"}},
       "sc_keys": {"buttons": []}, "sounds": [], "profiles": {"1": "FLT"}, "my_own": {"note": 1}})
cfg = config.load_config(write_back=False)
assert cfg["osb"] == config.DEFAULTS["osb"] and cfg["hangar"] == config.DEFAULTS["hangar"] and cfg["sounds"] == config.DEFAULTS["sounds"]
assert cfg["display"]["fps"] == 30 and cfg["display"]["topmost"] is True, "text where a number goes, a number where on or off goes"
assert cfg["display"]["viewport"] is None and cfg["display"]["glow"] == 1 and cfg["display"]["monitor"] == 2, "these are fine"
assert cfg["brightness"]["day"] == [0.35, 1.0] and cfg["brightness"]["steps"] == 20
assert cfg["power"]["wake_min"] == 10 and cfg["colors"]["fg"] == [80, 255, 100] and cfg["colors"]["warn"] == [1, 2, 3]
assert cfg["controls"]["buttons"] == {"1": "osb1"} and cfg["controls"]["axes"] == {"1": {"action": "brightness"}}
assert cfg["sc_keys"]["buttons"] == {} and cfg["my_own"] == {"note": 1}, "anything the app doesn't know is left alone"
assert cfg["profiles"]["1"] == config.DEFAULTS["profiles"]["1"]
assert any("osb" in w for w in warned) and any("fps" in w for w in warned), "and the log says which ones"
assert files() == ["config.json"], "the file isn't damaged, so it isn't moved"
print("the wrong kind of thing in a setting: the default for that one, and the log says so")

# ---- saving
assert config.save_config(cfg) is True
real_replace = pathlib.Path.replace
fails = [2]


def replace(self, target):
    if pathlib.Path(target).name == "config.json" and fails[0]:
        fails[0] -= 1
        raise PermissionError(13, "Access is denied")
    return real_replace(self, target)


pathlib.Path.replace = replace
cfg["sounds"] = {"style": "chirp", "volume": 75}
assert config.save_config(cfg) is True and json.loads(config.CONFIG_PATH.read_text())["sounds"]["style"] == "chirp", "tried again"
fails[0] = 99
cfg["sounds"]["style"] = "tick"
warned.clear()
assert config.save_config(cfg) is False and warned, "it says when it couldn't, and never raises"
assert json.loads(config.CONFIG_PATH.read_text())["sounds"]["style"] == "chirp" and files() == ["config.json"], "the file is whole"
pathlib.Path.replace = real_replace
print("saving: tried again if the file is busy, and a save that fails never stops the app")

# ---- state.json
assert config.load_state() == {}
for junk in ("[]", "null", "3", "{", ""):
    config.STATE_PATH.write_text(junk, encoding="utf-8")
    assert config.load_state() == {}, junk
config.STATE_PATH.write_text('{"profile": 2}', encoding="utf-8")
assert config.load_state() == {"profile": 2}
for value, position in ((1, 1), (2, 2), (3, 3), ("3", 3), (12, 1), ("23", 1), ("", 1), (None, 1), (0, 1), (2.0, 1), ([2], 1), (True, 1)):
    assert config.switch_position({"profile": value}) == position, (value, config.switch_position({"profile": value}))
assert config.switch_position({}) == 1
print("state.json: anything that isn't right is ignored")
print("ALL OK")
