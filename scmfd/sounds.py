"""Optional sounds for the MFD's buttons: short, military-style sounds, made here so there are no sound files.

Only pressing one of the buttons around the screen makes a sound. Alerts never do, and neither does anything the app
does by itself. Each style has three sounds:
  press     the button did its job
  armed     it's waiting for a second press, such as EJECT, or turning a system off (two rising)
  confirm   the MFD accepted a two-step input: that second press, or the turret menu sending your choice (two quick, high)
  refused   nothing was sent, such as when the game isn't the active window (two lower, falling)"""
import array
import logging
import math
import random
import wave

log = logging.getLogger("scmfd.sounds")
RATE = 44100
STYLES = {"off": "Off", "switch": "Switch click", "tick": "Avionics tick", "chirp": "Keypad chirp", "tone": "Short tone",
          "comm": "Radio click"}
VOLUMES = (25, 50, 75, 100)
KINDS = ("press", "armed", "confirm", "refused")
TAU = 2 * math.pi


def clean_style(style):
    return style if style in STYLES else "off"


def clean_volume(volume):
    return volume if type(volume) is int and volume in VOLUMES else 50


# ---- making the sounds -------------------------------------------------------------
def _envelope(t, length, attack, release):
    return max(0.0, min(1.0, t / attack if attack else 1.0, (length - t) / release if release else 1.0))


def _voice(style, pitch, rate):
    """One sound, as numbers from about -1 to 1. pitch 1.0 is the usual one."""
    out = []
    if style == "switch":                # a guarded toggle switch: a sharp snap with a short body
        rnd, last = random.Random(7), 0.0
        for i in range(int(rate * 0.018)):
            t = i / rate
            noise = rnd.uniform(-1, 1)
            snap, last = noise - 0.7 * last, noise
            out.append(0.4 * snap * math.exp(-t / 0.0012) + 0.55 * math.sin(TAU * 1400 * pitch * t) * math.exp(-t / 0.0035)
                       + 0.45 * math.sin(TAU * 180 * pitch * t) * math.exp(-t / 0.007))
    elif style == "tick":                # a short cockpit tick
        f = 2400 * pitch
        for i in range(int(rate * 0.026)):
            t = i / rate
            out.append((math.sin(TAU * f * t) + 0.3 * math.sin(TAU * 2 * f * t)) * min(1.0, t / 0.0005) * math.exp(-t / 0.005))
    elif style == "chirp":               # a keypad chirp that rises quickly
        length, phase = 0.030, 0.0
        for i in range(int(rate * length)):
            t = i / rate
            phase += TAU * (1500 + 1100 * t / length) * pitch / rate
            out.append(math.sin(phase) * _envelope(t, length, 0.002, 0.008))
    elif style == "tone":                # a brief square-ish tone, softened
        length, f = 0.045, 880 * pitch
        for i in range(int(rate * length)):
            t = i / rate
            square = math.sin(TAU * f * t) + math.sin(TAU * 3 * f * t) / 3 + math.sin(TAU * 5 * f * t) / 5
            out.append(0.8 * square * _envelope(t, length, 0.002, 0.010))
    else:                                # keying a radio: a short burst of crackle, tuned like a headset
        rnd, y1, y2 = random.Random(11), 0.0, 0.0
        r, w = 0.94, TAU * 2400 * pitch / rate
        for i in range(int(rate * 0.028)):
            t = i / rate
            y = rnd.uniform(-1, 1) + 2 * r * math.cos(w) * y1 - r * r * y2
            y1, y2 = y, y1
            out.append(0.12 * y * _envelope(t, 0.028, 0.001, 0.020) * (1.0 if t < 0.004 else 0.55))
    return out


# each part of a sound: (pitch, when it starts in seconds)
PARTS = {"press": ((1.0, 0.0),), "armed": ((1.0, 0.0), (1.5, 0.075)), "confirm": ((1.5, 0.0), (1.5, 0.065)),
         "refused": ((0.62, 0.0), (0.5, 0.095))}


def _loudness(sound, rate):
    """About how loud a short sound seems: its energy over the first 60 ms."""
    part = sound[:int(rate * 0.06)]
    return math.sqrt(sum(v * v for v in part) / (rate * 0.06))


def samples(style, kind, rate=RATE):
    """A whole sound, as numbers from -1 to 1. Every style is about as loud as the others."""
    out = []
    for pitch, start in PARTS[kind]:
        voice, at = _voice(style, pitch, rate), int(start * rate)
        level = min(0.16 / _loudness(voice, rate), 0.9 / max(abs(v) for v in voice))      # as loud as the others, if it can be
        level *= 0.85 if kind == "refused" else 1.0          # "nothing sent" is a little quieter
        out.extend([0.0] * max(0, at + len(voice) - len(out)))
        for i, v in enumerate(voice):
            out[at + i] += v * level
    return [max(-0.98, min(0.98, v)) for v in out]


def pcm(style, kind, volume, rate=RATE, channels=2):
    """16-bit sound data, ready to play."""
    gain = (clean_volume(volume) / 100) ** 1.2       # so each step sounds about as big as the last
    one = array.array("h", (round(v * gain * 32767) for v in samples(style, kind, rate)))
    if channels == 1:
        return one.tobytes()
    both = array.array("h", bytes(len(one) * 2 * channels))
    for c in range(channels):
        both[c::channels] = one
    return both.tobytes()


def write_wav(path, parts, volume=75):
    """A WAV file of these (style, kind, seconds of silence after) one after another, to listen to."""
    data = b""
    for style, kind, gap in parts:
        data += pcm(style, kind, volume, channels=1) + bytes(int(RATE * gap) * 2)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(data)


# ---- playing them --------------------------------------------------------------------
class ButtonSounds:
    """Plays a sound for a button press, if you've chosen one. The sound device is only opened once a style is
    chosen, and a problem with it never stops the app: there's just no sound."""

    def __init__(self, style="off", volume=50, mixer=None):
        self.style, self.volume = clean_style(style), clean_volume(volume)
        self._mixer = mixer          # pygame.mixer, or a stand-in for tests
        self._sounds = {}
        self.problem = ""            # why sounds can't be played, if they can't

    def set(self, style=None, volume=None):
        """Change the style or volume. Anything that isn't one of the choices is ignored."""
        if style in STYLES:
            self.style = style
        if type(volume) is int and volume in VOLUMES:
            self.volume = volume
        self._sounds, self.problem = {}, ""        # (and try the sound device again)

    def prepare(self):
        """Open the sound device now, so the first press isn't slower than the rest."""
        self._ready()

    def _ready(self):
        if self.style == "off" or self.problem:
            return False
        if not self._sounds:
            try:
                mixer = self._mixer
                if mixer is None:
                    import pygame.mixer as mixer          # (only once sounds are used)
                    self._mixer = mixer
                if not mixer.get_init():
                    mixer.init(frequency=RATE, size=-16, channels=2, buffer=256)      # a small buffer, so it's quick
                rate, size, channels = mixer.get_init()
                if size not in (-16, 16):
                    raise RuntimeError(f"the sound device wants {abs(size)}-bit sound")
                self._sounds = {kind: mixer.Sound(buffer=pcm(self.style, kind, self.volume, rate, channels)) for kind in KINDS}
                log.info("button sounds: %s, %d%%", self.style, self.volume)
            except Exception as e:      # no sound device, or it's in use: no sounds, but everything else still works
                self.problem = str(e) or type(e).__name__
                log.warning("button sounds can't be played: %s", self.problem)
                return False
        return True

    def play(self, kind="press"):
        if kind in KINDS and self._ready():
            try:
                self._sounds[kind].play()
            except Exception as e:
                log.warning("couldn't play a button sound: %s", e)

    def close(self):
        if self._mixer is not None and self._sounds:
            try:
                self._mixer.quit()
            except Exception:
                pass
        self._sounds = {}
