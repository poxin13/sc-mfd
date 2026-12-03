"""Button-mapping wizard: walks through every control on the MFD and records which
Windows button / axis it sends. Writes the result to config.json.

There's always a way out, and it's always on the screen. If the MFD is already mapped, MAP asks before it starts,
and BACK (MENU's button) leaves. Once it has started, holding any button around the screen for 3 seconds leaves, with
a countdown while you hold. Either way the mapping you had is kept."""
import math
from dataclasses import dataclass

from .config import save_config
from .pages import Page, draw_title

# Clockwise from the top-left: top row, right column, bottom row, left column.
OSB_ORDER = [6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 5, 4, 3, 2, 1]
INNER_ORDER = [5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 4, 3, 2, 1]
HOLD_CANCEL_S = 3.0
HOLD_SHOWN_S = 0.6       # a hold this long is on purpose, so the countdown shows
START_OSB, BACK_OSB = 13, 18       # on the screen before it starts: MAP's own button again, and MENU's


@dataclass
class Step:
    kind: str      # "osb" | "inner" | "press" | "knob" | "state"
    action: str
    prompt: str
    osb: int = 0


def build_steps():
    steps = [Step("osb", f"osb{n}", "PRESS THE BUTTON NEXT TO\nTHE FLASHING PUSH LABEL", n) for n in OSB_ORDER]
    steps += [Step("inner", f"inner{i}", "NOW PRESS THE INNER BUTTON\nIN THE FLASHING GAP", i) for i in INNER_ORDER]
    # Switch steps run first (profile switch, then NGT/DAY), so that when one is
    # confirmed without being moved, its held button is the only unassigned one held.
    steps += [
        Step("state", "profile_1", "SET THE SIDE PROFILE\nSWITCH TO 1"),
        Step("state", "profile_2", "SET THE SIDE PROFILE\nSWITCH TO 2"),
        Step("state", "profile_3", "SET THE SIDE PROFILE\nSWITCH TO 3"),
        Step("state", "mode_ngt", "SET THE NGT/DAY\nCONTROL TO NGT"),
        Step("state", "mode_day", "SET THE NGT/DAY\nCONTROL TO DAY"),
        Step("knob", "brt_up", "TURN THE BRT KNOB UP\n(CLOCKWISE) A FEW CLICKS"),
        Step("press", "brt_down", "TURN THE BRT KNOB DOWN\n(ANTI-CLOCKWISE)"),
        Step("press", "brt_push", "PUSH THE BRT KNOB IN"),
        Step("state", "power_off", "IF THE BRT KNOB HAS AN\nOFF POSITION, TURN IT THERE"),
        Step("press", "sym_up", "PUSH THE SYM\nROCKER UP"),
        Step("press", "sym_down", "PUSH THE SYM\nROCKER DOWN"),
        Step("press", "cont_up", "PUSH THE CONT\nROCKER UP"),
        Step("press", "cont_down", "PUSH THE CONT\nROCKER DOWN"),
        Step("press", "gain_up", "PUSH THE GAIN\nROCKER UP"),
        Step("press", "gain_down", "PUSH THE GAIN\nROCKER DOWN"),
    ]
    return steps


class MapWizard(Page):
    name = "MAP"
    osb_ticks = False
    menu_button = False
    raw_input = True
    exclusive = True
    force_on = True
    transient = True

    def on_enter(self):
        # with a mapping to go back to, it asks first. On a new MFD there's nothing to keep, so it just starts
        self._begin_again(intro=bool(self.app.cfg["controls"].get("mapped")))

    def _begin_again(self, intro=False):
        self.intro = intro
        self.steps = build_steps()
        self.i = 0
        self.buttons = {}        # 0-based button -> action
        self.axes = {}           # 0-based axis -> mapping
        self.knob_axis = None    # (axis, invert) when BRT is analog
        self.axis_off = None
        self.done = False
        self.saved = True
        self.msg, self.msg_until = "", -1.0
        self.last = ""
        self.armed = (None, -1.0)   # (command, until) waiting for its confirming press
        self.hold = None            # (button, since) for hold-to-cancel
        self._begin()

    @property
    def step(self):
        return self.steps[self.i]

    def _osb_btn(self, n):
        for b, a in self.buttons.items():
            if a == f"osb{n}":
                return b
        return None

    @property
    def ok_btn(self):
        return self._osb_btn(18)

    @property
    def osbs_done(self):
        return self.done or self.step.kind != "osb"

    def _command(self, b):
        """CNCL (OSB 20) and RSTR (OSB 16) work once the green buttons are mapped."""
        if not self.osbs_done:
            return None
        return {self._osb_btn(20): "cancel", self._osb_btn(16): "restart"}.get(b)

    def _run(self, cmd):
        if cmd == "cancel":
            self.app.cancel_mapping()
        else:
            self._begin_again()
            self.app.popup_text("MAPPING RESTARTED")

    def update(self, dt):
        if self.hold and self.app.t - self.hold[1] >= HOLD_CANCEL_S:
            if self.app.hw.held(self.hold[0]):
                self.hold = None
                self.app.cancel_mapping()
            else:
                self.hold = None

    def _flash(self, text):
        self.msg, self.msg_until = text, self.app.t + 2.5

    def _begin(self):
        self.last_unused = None
        joy = self.app.hw.mfd
        self.base = {a: joy.get_axis(a) for a in range(joy.get_numaxes())} if joy else {}
        if self.step.action == "brt_down" and self.knob_axis is not None:
            self._next()  # an analog knob needs no second direction

    def _next(self):
        self.i += 1
        if self.i >= len(self.steps):
            self._finish()
        else:
            self._begin()

    def _finish(self):
        cfg = self.app.cfg
        cfg["controls"]["buttons"] = {str(b + 1): a for b, a in sorted(self.buttons.items())}
        cfg["controls"]["axes"] = {str(a + 1): m for a, m in sorted(self.axes.items())}
        cfg["controls"]["mapped"] = True
        if self.axis_off is not None:
            cfg["brightness"]["axis_off_threshold"] = round(self.axis_off, 3)
        self.saved = save_config(cfg) is not False      # if not, the new mapping still works until the app closes
        self.done = True

    # ---- input --------------------------------------------------------------
    def on_raw(self, e):
        if e[0] == "button":
            b, down = e[1], e[2]
            self.last = f"LAST: BUTTON {b + 1} {'DOWN' if down else 'UP'}"
            if not down:
                if self.hold and self.hold[0] == b:
                    self.hold = None
                return
            if self.intro:
                act = self.app.hw.button_action(b)        # nothing has changed yet, so the buttons are still as they were
                if act == f"osb{BACK_OSB}":
                    self.app.goto("MENU")
                elif act == f"osb{START_OSB}":
                    self._begin_again()
                return
            self._button(b)
            # Holding a green/inner button cancels. Switches are never green buttons,
            # so a switch that stays on can't trigger it.
            if self.app.page is self and self.buttons.get(b, "").startswith(("osb", "inner")):
                self.hold = (b, self.app.t)
        elif e[0] == "axis" and not self.done:
            a, v = e[1], e[2]
            base = self.base.setdefault(a, v)
            if abs(v - base) > 0.1:
                self.last = f"LAST: AXIS {a + 1} {v:+.2f}"
            if self.step.kind == "knob" and abs(v - base) > 0.3:
                inv = v < base
                self.axes[a] = {"action": "brightness", "invert": inv}
                self.knob_axis = (a, inv)
                self._next()

    def _button(self, b):
        if self.done:
            if b == self.ok_btn:
                self.app.finish_mapping()
            elif b == self._osb_btn(16):
                self._run("restart")
            return
        cmd = self._command(b)
        if cmd:
            if self.armed[0] == cmd and self.app.t < self.armed[1]:
                self.armed = (None, -1.0)
                self._run(cmd)
            else:
                self.armed = (cmd, self.app.t + 3.0)
                self._flash("PRESS AGAIN TO " + ("CANCEL" if cmd == "cancel" else "START OVER"))
            return
        st = self.step
        if st.kind != "osb" and b == self.ok_btn:
            self._ok(st)
            return
        if b in self.buttons:
            if st.kind != "state":
                self._flash(f"BUTTON {b + 1} IS ALREADY\n{self.buttons[b].upper()}")
            return
        if st.kind == "state":
            self.last_unused = b  # remembered; confirmed with OK
            return
        self.buttons[b] = st.action
        self._next()

    def _ok(self, st):
        """OK/SKIP pressed (the MENU button)."""
        joy = self.app.hw.mfd
        if st.kind == "inner":
            while self.i + 1 < len(self.steps) and self.steps[self.i + 1].kind == "inner":
                self.i += 1  # skip the remaining inner buttons too
        elif st.kind == "state" and joy:
            if st.action == "power_off" and self.knob_axis is not None:
                a, inv = self.knob_axis
                v01 = (joy.get_axis(a) + 1) / 2
                self.axis_off = min(0.5, (1 - v01 if inv else v01) + 0.03)
            else:
                # Prefer the newest unassigned button pressed during this step. If nothing
                # was pressed, the switch was probably already in place: take its held
                # button, but only if it is the only unassigned button held.
                pick = self.last_unused
                if pick is None:
                    held = [b for b in range(joy.get_numbuttons())
                            if joy.get_button(b) and b not in self.buttons and b != self.ok_btn]
                    if len(held) > 1:
                        self._flash("MORE THAN ONE SWITCH IS ON\nMOVE IT AWAY AND BACK, THEN OK")
                        return
                    pick = held[0] if held else None
                if pick is not None:
                    self.buttons[pick] = st.action
        self._next()

    # ---- display ------------------------------------------------------------
    def labels(self):
        if self.intro:
            return {START_OSB: "START", BACK_OSB: ("BACK", True)}
        if self.done:
            return {18: ("DONE", True), 16: "REDO"}
        st = self.step
        if st.kind == "osb":
            return self._markers("osb", 20, st.osb)
        armed = self.armed[0] if self.app.t < self.armed[1] else None
        out = {20: ("CNCL", armed == "cancel", "warn" if armed == "cancel" else "fg"),
               16: ("RSTR", armed == "restart", "warn" if armed == "restart" else "fg")}
        if st.kind != "inner":
            out[18] = ("OK", True) if st.kind == "state" else ("SKIP", True)
        return out

    def inner_labels(self):
        if not self.done and self.step.kind == "inner":
            return self._markers("inner", 16, self.step.osb)
        return {}

    def _markers(self, prefix, count, target):
        blink = (self.app.t * 2.5) % 1 < 0.65
        mapped = set(self.buttons.values())
        out = {}
        for n in range(1, count + 1):
            if n == target:
                out[n] = ("PUSH", blink)
            elif f"{prefix}{n}" in mapped:
                out[n] = ("OK", False, "dim")
            else:
                out[n] = ("·", False, "dim")
        return out

    def draw(self, s):
        p = self.p
        S = s.get_width()
        draw_title(self, s, "BUTTON MAPPING")
        if self.intro:
            p.text(s, "THIS TEACHES THE APP EVERY BUTTON,\nSWITCH AND KNOB ON THE MFD AGAIN,\nONE AT A TIME", (S / 2, S * 0.30), size=22)
            p.text(s, "ONLY NEEDED IF BUTTONS DO THE WRONG THING.\nIF THE LABELS JUST DON'T LINE UP, USE CAL INSTEAD", (S / 2, S * 0.44),
                   size=17, color="dim")
            p.text(s, "YOU KEEP THE MAPPING YOU HAVE NOW\nUNTIL THE LAST STEP IS DONE", (S / 2, S * 0.56), size=20)
            p.text(s, "PRESS START TO BEGIN, OR BACK TO LEAVE", (S / 2, S * 0.70), size=20, color="dim")
            return
        if self.done:
            self._draw_summary(s)
            return
        if not self.app.hw.mfd:
            p.text(s, "MFD NOT CONNECTED\n\nPLUG IN THE MFD'S USB CABLE", (S / 2, S * 0.45), size=22, color="warn")
            return
        st = self.step
        p.text(s, f"STEP {self.i + 1} / {len(self.steps)}", (S / 2, S * 0.22), size=18, color="dim")
        p.text(s, st.prompt, (S / 2, S * 0.40), size=26)
        if st.action == "power_off":
            hint = "THEN PRESS OK\n\nKNOB SPINS FREELY WITH NO OFF STOP?\nJUST PRESS OK - THE KNOB PUSH SWITCHES OFF"
        elif st.kind == "state":
            hint = "THEN PRESS OK\n\nNO BUTTON FOR THIS POSITION? JUST PRESS OK"
        elif st.kind == "inner":
            hint = ("NO INNER BUTTONS? PRESS THE OUTER\nBOTTOM-CENTRE (MENU) BUTTON\n"
                    "TO SKIP ALL OF THEM")
        elif st.kind != "osb":
            hint = "NO SUCH CONTROL? PRESS SKIP"
        else:
            hint = ("BUTTONS ARE MAPPED CLOCKWISE\nFROM THE TOP LEFT\n\n"
                    "MARKER A LITTLE OFF? PRESS THE NEAREST\nBUTTON - LINE THEM UP IN CAL AFTERWARDS")
        p.text(s, hint, (S / 2, S * 0.57), size=17, color="dim")
        if self.app.t < self.msg_until:
            p.text(s, self.msg, (S / 2, S * 0.69), size=20, color="warn")
        p.text(s, self.last, (S / 2, S * 0.75), size=16, color="dim")
        # the way out, at every step. While a button is held, it counts down
        held = self.app.t - self.hold[1] if self.hold else 0.0
        if held >= HOLD_SHOWN_S:
            left = max(1, math.ceil(HOLD_CANCEL_S - held - 1e-6))
            p.text(s, f"KEEP HOLDING TO LEAVE  {left}", (S / 2, S * 0.82), size=22, color="warn")
        else:
            p.text(s, "TO LEAVE: HOLD ANY BUTTON AROUND\nTHE SCREEN FOR 3 SECONDS", (S / 2, S * 0.82), size=17)

    def _draw_summary(self, s):
        p = self.p
        S = s.get_width()
        acts = set(self.buttons.values())
        osbs = sum(1 for a in acts if a.startswith("osb"))
        inner = sum(1 for a in acts if a.startswith("inner"))
        if self.knob_axis is not None:
            brt = "ANALOG AXIS"
        elif "brt_up" in acts:
            brt = "ENCODER"
        else:
            brt = "NOT FOUND"
        off = "SWITCH" if "power_off" in acts else ("KNOB POSITION" if self.knob_axis else "BRT AT ZERO")
        prof = " ".join(str(i) if f"profile_{i}" in acts else "-" for i in (1, 2, 3))
        rows = [("OSB BUTTONS", str(osbs)), ("INNER BUTTONS", str(inner)), ("BRT KNOB", brt),
                ("KNOB PUSH", "YES" if "brt_push" in acts else "NO"), ("OFF", off),
                ("NGT/DAY", "YES" if {"mode_ngt", "mode_day"} & acts else "NO"), ("PROFILE SW", prof)]
        if self.saved:
            p.text(s, "MAPPING SAVED", (S / 2, S * 0.26), size=26)
        else:
            p.text(s, "MAPPING NOT SAVED", (S / 2, S * 0.24), size=26, color="warn")
            p.text(s, "IT WORKS UNTIL THE APP CLOSES. REDO TO TRY AGAIN", (S / 2, S * 0.295), size=16, color="warn")
        y = S * 0.36
        for k, v in rows:
            p.text(s, k, (S * 0.25, y), size=20, anchor="midleft", color="dim")
            p.text(s, v, (S * 0.75, y), size=20, anchor="midright")
            y += S * 0.05
        p.text(s, "CHECK IT ON THE TEST PAGE\nPRESS DONE, OR REDO TO START OVER", (S / 2, S * 0.76), size=18, color="dim")
