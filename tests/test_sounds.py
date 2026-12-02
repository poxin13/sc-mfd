"""Button sounds: which sound each press makes, that nothing else ever makes one, and the sounds themselves. It uses a test
panel, with a stand-in for the sound device, so nothing is heard. No keys are sent."""
import copy
import math
import os
import pathlib
import subprocess
import sys
import types

os.environ["SDL_VIDEODRIVER"] = "dummy"
os.environ["SDL_AUDIODRIVER"] = "dummy"       # the real pygame code, but nothing is heard
APP = str(pathlib.Path(__file__).resolve().parent.parent)
sys.path.insert(0, APP)
import scmfd.app as app_mod  # noqa: E402
from scmfd import config, keys as K, pages, panel as P, sounds as snd  # noqa: E402
from scmfd.sounds import ButtonSounds  # noqa: E402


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


class Keys:
    def __init__(self):
        self.log = []

    def send(self, keys):
        self.log.append("send")

    def hold(self, keys, ok=None):
        self.log.append("hold")

    def release(self):
        self.log.append("release")

    def close(self, timeout=0):
        pass


class FakeMixer:
    """Stands in for pygame.mixer, and writes down which sound was played."""
    def __init__(self, fail=None, rate=44100, channels=2, size=-16):
        self.ready, self.fail, self.format = None, fail, (rate, size, channels)
        self.played, self.inits, self.quits = [], 0, 0

    def get_init(self):
        return self.ready

    def init(self, frequency, size, channels, buffer):
        self.inits += 1
        if self.fail:
            raise self.fail
        assert (frequency, size, channels) == (44100, -16, 2) and buffer <= 512, "small buffer, so it's quick"
        self.ready = self.format

    def Sound(self, buffer):
        mixer = self

        class Sound:
            def play(self):
                mixer.played.append(buffer)
        return Sound()

    def quit(self):
        self.quits += 1
        self.ready = None


def kind_of(mixer, data):
    rate, _, channels = mixer.format
    for style in snd.STYLES:
        for volume in snd.VOLUMES:
            for kind in snd.KINDS:
                if style != "off" and snd.pcm(style, kind, volume, rate, channels) == data:
                    return style, volume, kind
    raise AssertionError("not one of the sounds")


saved = []
app_mod.save_config = lambda cfg: saved.append(copy.deepcopy(cfg["sounds"]))
pages.save_config = lambda cfg: None
app_mod.save_state = lambda state: None
active = ["starcitizen.exe"]
pages.keys.foreground_exe = lambda: active[0]
app = app_mod.App(ARGS, cfg=copy.deepcopy(CFG), keys=Keys())
app.start()
tel = app.tel
tel.update = lambda dt: None
mixer = FakeMixer()
app.sounds = ButtonSounds("tick", 50, mixer=mixer)


def step(secs=0.05):
    for _ in range(max(1, round(secs / 0.05))):
        app.update(0.05)


def button(act, down=True):
    app.on_input(("button", app.hw.buttons_for(act)[0], down))


def heard(*acts, hold=0.05):
    """Press and let go of each one, and say which sounds were played."""
    mixer.played.clear()
    for act in acts:
        button(act)
        step(hold)
        button(act, False)
        step(0.05)
    return [kind_of(mixer, data)[2] for data in mixer.played]


def fresh(page="SHIP"):
    active[0] = "starcitizen.exe"
    for act in list(app.held):
        button(act, False)
    tel.live, tel.annun, tel.locomotion = True, {}, "SEATED"
    tel.power = {k: True for k in ("PWR", "THR", "WPN", "SHLD", "COOL", "RADR", "LIFE", "GRAV", "EMIT")}
    app.hit_until, app.misl_preview_until, app.misl_ignored = -1.0, -1.0, False
    app.goto(page, remember=False)
    step(3.0)
    app.keys.log.clear()
    mixer.played.clear()


buttons = app.cfg["sc_keys"]["buttons"]
act = {k: f"inner{k[1:]}" if k.startswith("i") else f"osb{k}" for k in buttons}
eject = next(k for k, b in buttons.items() if b.get("confirm") is True)
off = next(k for k, b in buttons.items() if b.get("confirm") == "off" and b.get("state") == "weapons")
gear = next(k for k, b in buttons.items() if b.get("state") == "gear")
in_game = next(k for k, b in buttons.items() if b.get("in_game"))
menu = next(k for k, b in buttons.items() if b.get("choices"))
hold = next(k for k, b in buttons.items() if b.get("hold"))

# ================================================================ which sound each press makes
fresh()
assert heard(act[gear]) == ["press"] and app.keys.log == ["send"], "a press, after its key is sent"
fresh()
assert heard(act[eject]) == ["armed"] and app.keys.log == [], "EJECT waits for a second press"
step(0.5)
assert heard(act[eject]) == ["confirm"] and app.keys.log == ["send"], "and then sends it: confirmed"
fresh()
assert heard(act[off]) == ["armed"], "turning weapons off waits for a second press"
step(0.5)
assert heard(act[off]) == ["confirm"] and app.keys.log == ["send"], "turned off: confirmed"
fresh()
tel.power["WPN"] = False
assert heard(act[off]) == ["press"] and app.keys.log == ["send"], "turning them on is one press"
fresh()
heard(act[off])
tel.power["WPN"] = False
step(0.5)
assert heard(act[off]) == ["refused"] and app.keys.log == [], "something else turned it off in between"
fresh()
active[0] = "notepad.exe"
step(1.0)
assert [heard(act[k])[0] for k in (gear, eject, off, menu, hold)] == ["refused"] * 5 and app.keys.log == [], "nothing sent"
fresh()
assert heard(act[in_game]) == ["press"] and app.keys.log == [], "the game reads that one itself"
fresh()
assert heard(*[act[menu]] * 3) == ["press"] * 3, "each press in the turret menu"
mixer.played.clear()
step(2.0)
assert app.keys.log == ["send"] and [kind_of(mixer, d)[2] for d in mixer.played] == ["confirm"], "sending your turret: confirmed"
fresh()
heard(act[menu])
active[0] = "notepad.exe"
mixer.played.clear()
step(2.0)
assert app.keys.log == [] and [kind_of(mixer, d)[2] for d in mixer.played] == ["refused"], "not sent, because the game wasn't active"
active[0] = "starcitizen.exe"
fresh()
fresh()
assert heard(act[hold], hold=1.2) == ["press"] and app.keys.log == ["send", "hold", "release"], "holding is one sound"
fresh()
app.pages["SHIP"].binds[int(gear) if gear.isdigit() else gear] = ("X", None, "X", "nokey")
assert heard(act[gear]) == ["refused"], "a key the MFD doesn't know"
app.pages["SHIP"].load()
fresh()
real_keys, buttons[gear]["keys"] = buttons[gear]["keys"], ""
app.pages["SHIP"].load()
assert heard(act[gear]) == ["refused"] and app.keys.log == [], "a button with no key set"
buttons[gear]["keys"] = real_keys
app.pages["SHIP"].load()
fresh()
empty = next(f"osb{n}" for n in range(1, 21) if str(n) not in buttons and n != 18)
assert heard(empty) == ["press"], "even an empty button"
fresh()
assert heard("osb18") == ["press"] and app.page.name == "MENU"
assert heard("osb15") == ["armed"] and app.page.name == "MENU", "EXIT waits for a second press"
step(4.0)
assert heard("osb15") == ["armed"] and app.running
assert heard("osb18") == ["press"]
for page in ("HSI", "SYS", "TEST", "CAL"):
    fresh(page)
    assert heard("osb11", "inner3") == ["press", "press"], page
fresh()
mixer.played.clear()
pressed = [f"osb{n}" for n in range(1, 21) if n != 18] + [f"inner{n}" for n in range(1, 17)]
for a in pressed:
    app.goto("SHIP", remember=False)
    button(a)
    button(a, False)
    step(2.5)                          # (so nothing is still waiting for a second press)
kinds = [kind_of(mixer, d)[2] for d in mixer.played]
assert len(pressed) == 35 and len(kinds) == 36 and kinds.count("confirm") == 1, ("one for every press, and the turret's confirm", kinds)
print("presses: a sound for every button around the screen, a different one to wait for a second press, and another "
      "when nothing is sent")

# ================================================================ nothing else makes a sound
fresh()
mixer.played.clear()
tel.annun = {"HIT": "MAJOR_FLASHING", "MISL": "MAJOR_FLASHING"}
step(6.0)
assert app.misl_alert and app.hit_until > app.t and not mixer.played, "HIT and missile warnings never do"
assert heard("inner16") == ["press"] and not app.misl_alert, "MISL CLR is a button, so it does"
tel.annun = {}
mixer.played.clear()
app.preview_alert("hit")
app.preview_alert("missile")
step(3.0)
assert not mixer.played
fresh()
others = [a for a in ("brt_up", "brt_down", "brt_push", "cont_up", "cont_down", "mode_day", "mode_ngt", "profile_1",
                      "profile_2", "profile_3", "sym_up", "sym_down", "gain_up", "gain_down", "power_off") if app.hw.buttons_for(a)]
assert len(others) >= 10, others
for a in others:
    button(a)
    step(0.2)
    button(a, False)
    step(0.2)
    if a == "brt_push":                # it turned the screen off, so turn it back on
        button(a)
        button(a, False)
    app.goto("SHIP", remember=False)
assert not mixer.played, "the knob, rockers and switches never make a sound"
mixer.played.clear()
for a in [f"osb{n}" for n in range(1, 21)]:
    button(a, False)
assert not mixer.played, "letting go never does"
app.goto("MAP")
heard("osb11", "inner2")
assert not mixer.played, "nor does mapping buttons"
app.cancel_mapping()
fresh()
app.popup_text("MFD CONNECTED")
app.on_input(("disconnected",))
app.on_input(("axis", 0, 0.5))
step(1.0)
assert not mixer.played
print("nothing else: alerts, the knob, switches, letting go and mapping never make a sound")

# ================================================================ off, and the tray menu
fresh()
quiet = FakeMixer()
app.sounds = ButtonSounds("off", 50, mixer=quiet)
heard(act[gear], act[eject], "osb18", "osb18")
assert quiet.inits == 0 and not quiet.played, "off: the sound device isn't even opened"
assert ButtonSounds("nope", 7).style == "off" and ButtonSounds("tick", 7).volume == 50 and ButtonSounds("tick", True).volume == 50
app.mfd_screen = types.SimpleNamespace(backlight=4, backlight_max=9)      # (only for the tray menu)
menu_items = {i.text: i for i in app.tray_menu()}
sub = {i.text: i for i in menu_items["Button sounds"].items}
assert list(sub)[:6] == list(snd.STYLES.values()) and sub["Off"].checked and not sub["Volume 50%"].enabled
saved.clear()
for style in [s for s in snd.STYLES if s != "off"] + ["off"]:
    quiet.played.clear()
    app.on_tray(f"sound:{style}")
    assert app.sounds.style == style and saved[-1] == {"style": style, "volume": 50}
    assert quiet.played == ([] if style == "off" else [snd.pcm(style, "press", 50)]), "you hear the one you chose"
    assert {i.text: i for i in {i.text: i for i in app.tray_menu()}["Button sounds"].items}[snd.STYLES[style]].checked
app.on_tray("sound:chirp")
for volume in (25, 100, 75):
    app.on_tray(f"sound-volume:{volume}")
    assert app.sounds.volume == volume and saved[-1] == {"style": "chirp", "volume": volume}
    assert quiet.played[-1] == snd.pcm("chirp", "press", volume)
for junk in ("sound:", "sound:../x", "sound-volume:x", "sound-volume:", "sound-volume:30"):
    app.on_tray(junk)
assert (app.sounds.style, app.sounds.volume) == ("chirp", 75) and app.running, "odd ones are ignored, and never stop the app"
demo_text = "Play them all (press, waiting, confirm, nothing sent)"
item = {i.text: i for i in {i.text: i for i in app.tray_menu()}["Button sounds"].items}[demo_text]
assert item.enabled and item.command == "sound-demo"
quiet.played.clear()
app.on_tray("sound-demo")
heard_at = []
for _ in range(80):                    # 4 seconds
    before = len(quiet.played)
    step(0.05)
    heard_at += [(round(app.t, 2), kind_of(quiet, d)[2]) for d in quiet.played[before:]]
assert [k for _, k in heard_at] == ["press", "armed", "confirm", "refused"], heard_at
gaps = [b[0] - a[0] for a, b in zip(heard_at, heard_at[1:])]
assert all(0.5 < g < 1.0 for g in gaps), ("one after another, with a gap between", gaps)
app.on_tray("sound:off")
assert not {i.text: i for i in {i.text: i for i in app.tray_menu()}["Button sounds"].items}[demo_text].enabled, "nothing to play when off"
app.on_tray("sound:chirp")
print("off: nothing is opened or played. The tray menu chooses a style and volume, plays it, and saves it. Play them all plays the four")

# ================================================================ a sound device that doesn't work
broken = FakeMixer(fail=RuntimeError("no audio device"))
app.sounds = ButtonSounds("tick", 50, mixer=broken)
fresh()
app.keys.log.clear()
assert heard(act[gear]) == [] and app.keys.log == ["send"] and broken.inits == 1, "the button still works"
heard(act[gear], act[gear])
assert broken.inits == 1, "and it isn't tried on every press"
assert "No sound: check the PC's sound device" in [i.text for i in {i.text: i for i in app.tray_menu()}["Button sounds"].items]
broken.fail = None
app.on_tray("sound:switch")
assert broken.inits == 2 and kind_of(broken, broken.played[-1]) == ("switch", 50, "press"), "choosing again tries again"
broken.played.clear()
for fmt in ((48000, -16, 1), (22050, 16, 2)):
    other = FakeMixer(rate=fmt[0], channels=fmt[2], size=fmt[1])
    s = ButtonSounds("tone", 75, mixer=other)
    s.play("armed")
    assert kind_of(other, other.played[0]) == ("tone", 75, "armed"), fmt
s = ButtonSounds("tone", 75, mixer=FakeMixer(size=8))
s.play()
assert s.problem and "8-bit" in s.problem
s = ButtonSounds("beep" if "beep" in snd.STYLES else "tick", 50, mixer=FakeMixer())
s.play("press")
s.close()
assert s._mixer.quits == 1
print("a sound device that doesn't work never stops a button, and choosing a style tries it again")

# ================================================================ snapshots and previews never use sound
preview = app_mod.App(ARGS, cfg=config._merge(CFG, {"sounds": {"style": "tick", "volume": 100}}), keys=Keys())
assert preview.sounds.style == "off"
assert config.DEFAULTS["sounds"] == {"style": "off", "volume": 50}, "off unless you choose one"

# ================================================================ the sounds themselves
for style in [s for s in snd.STYLES if s != "off"]:
    for kind in snd.KINDS:
        s = snd.samples(style, kind)
        assert 0.01 < len(s) / snd.RATE < 0.2, (style, kind, "short")
        assert max(abs(v) for v in s) <= 0.98, (style, kind)
    loud = [snd._loudness(snd.samples(style, k)[:int(snd.RATE * 0.06)], snd.RATE) for k in snd.KINDS]
    by_kind = dict(zip(snd.KINDS, loud))
    assert by_kind["refused"] < by_kind["press"] and 0.08 < min(loud) and max(loud) < 0.2, (style, by_kind)
    assert snd.samples(style, "press") == snd.samples(style, "press"), "the same every time"
    sizes = [max(abs(v) for v in __import__("array").array("h", snd.pcm(style, "press", v))) for v in snd.VOLUMES]
    assert sizes == sorted(sizes) and len(set(sizes)) == 4, (style, sizes)
    assert len(snd.pcm(style, "press", 50, channels=2)) == 2 * len(snd.pcm(style, "press", 50, channels=1))
# the three are easy to tell apart: one sound, two rising, and two lower and falling
assert [pitch for pitch, _ in snd.PARTS["press"]] == [1.0]
armed, refused = ([pitch for pitch, _ in snd.PARTS[k]] for k in ("armed", "refused"))
confirm = [pitch for pitch, _ in snd.PARTS["confirm"]]
assert len(confirm) == 2 and confirm[0] == confirm[1] > 1.0, ("confirm: two quick, high", confirm)
assert snd.PARTS["confirm"][1][1] < snd.PARTS["armed"][1][1], "quicker than waiting for a second press"
assert len(armed) == len(refused) == 2 and armed[0] == 1.0 < armed[1] and 1.0 > refused[0] > refused[1], (armed, refused)
for style in [s for s in snd.STYLES if s != "off"]:
    length = {k: len(snd.samples(style, k)) / snd.RATE for k in snd.KINDS}
    assert all(length[k] > length["press"] + 0.04 for k in ("armed", "confirm", "refused")), (style, length)
everyone = [snd._loudness(snd.samples(s, "press")[:int(snd.RATE * 0.06)], snd.RATE) for s in snd.STYLES if s != "off"]
assert max(everyone) / min(everyone) < 1.8, ("every style about as loud as the others", everyone)

# and with the real pygame.mixer (its silent "dummy" device), in a separate program
code = ("import sys; sys.path.insert(0, sys.argv[1]); from scmfd.sounds import ButtonSounds, STYLES, KINDS\n"
        "for style in list(STYLES)[1:]:\n    s = ButtonSounds(style, 50)\n    [s.play(k) for k in KINDS]\n"
        "    assert not s.problem, s.problem\n    s.close()\nprint('played')")
done = subprocess.run([sys.executable, "-c", code, APP], capture_output=True, text=True, timeout=60,
                      env=dict(os.environ, SDL_AUDIODRIVER="dummy", PYTHONDONTWRITEBYTECODE="1"))
assert done.returncode == 0 and "played" in done.stdout, done.stderr[-600:]
print(f"the sounds: {len(snd.STYLES) - 1} styles, each short, about as loud as the others, and never clipped")
print("ALL OK")
