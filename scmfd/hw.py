"""MFD hardware input: finds the MFD among game controllers and turns its events
into simple tuples. Button/axis numbers in config.json are 1-based (as Windows shows
them); pygame's are 0-based, the conversion happens here."""
import logging
import time

import pygame

log = logging.getLogger("scmfd.hw")

# Right after a controller appears, Windows reports switches that are already ON
# as button presses. Ignore the MFD for this long so they count as state, not presses.
SETTLE_S = 0.6


def vidpid(joy):
    """USB vendor/product id from an SDL joystick GUID."""
    g = joy.get_guid()
    try:
        return int(g[10:12] + g[8:10], 16), int(g[18:20] + g[16:18], 16)
    except (ValueError, IndexError):
        return 0, 0


class InputManager:
    def __init__(self, cfg):
        self.cfg = cfg
        self.joys = {}       # instance id -> Joystick (every controller)
        self.mfd = None      # the MFD's Joystick, if connected
        self.mfd_id = None
        self._settle_until = None

    # ---- device detection -------------------------------------------------
    def is_exactly_mfd(self, joy):
        """Is this the MFD itself, by its USB IDs?"""
        dev = self.cfg["device"]
        try:
            want = (int(str(dev.get("vid", "0")), 16), int(str(dev.get("pid", "0")), 16))
        except ValueError:
            return False
        return vidpid(joy) == want

    def is_mfd(self, joy):
        """The MFD itself, or a controller that's only named like one. Other makers' MFDs are named like one too, so
        the MFD itself always comes first (see process())."""
        if self.is_exactly_mfd(joy):
            return True
        name = (joy.get_name() or "").upper()
        return any(str(s).upper() in name for s in self.cfg["device"].get("name_contains", []) if s)

    def process(self, ev):
        """Returns a list of ("connected",) / ("disconnected",) /
        ("button", index0, down) / ("axis", index0, value) for MFD events only."""
        t = ev.type
        if t == pygame.JOYDEVICEADDED:
            joy = pygame.joystick.Joystick(ev.device_index)
            iid = joy.get_instance_id()
            self.joys[iid] = joy
            vid, pid = vidpid(joy)
            log.info("controller added: %r vid=%04X pid=%04X buttons=%d axes=%d",
                     joy.get_name(), vid, pid, joy.get_numbuttons(), joy.get_numaxes())
            if not self.is_mfd(joy):
                return []
            if self.mfd is None:
                log.info("  -> using it as the MFD")
                self._use(joy, iid)
            elif self.is_exactly_mfd(joy) and not self.is_exactly_mfd(self.mfd):
                # Windows listed a controller that's only named like an MFD first. Its buttons must never be this one's.
                log.info("  -> this is the MFD itself, so it's used instead of %r", self.mfd.get_name())
                announced = self._settle_until is None
                self._use(joy, iid)
                return [("disconnected",)] if announced else []
            return []
        if t == pygame.JOYDEVICEREMOVED:
            self.joys.pop(ev.instance_id, None)
            if ev.instance_id != self.mfd_id:
                return []
            log.info("MFD disconnected")
            announced = self._settle_until is None
            self.mfd = self.mfd_id = self._settle_until = None
            left = [(iid, joy) for iid, joy in self.joys.items() if self.is_mfd(joy)]
            for iid, joy in [x for x in left if self.is_exactly_mfd(x[1])] or left[:1]:
                self._use(joy, iid)
                break
            return [("disconnected",)] if announced else []
        if (self.mfd is None or self._settle_until is not None
                or getattr(ev, "instance_id", None) != self.mfd_id):
            return []
        if t == pygame.JOYBUTTONDOWN:
            act = self.button_action(ev.button)
            if act is None:
                log.info("unmapped MFD button %d pressed", ev.button + 1)
            else:
                log.debug("button %d down -> %s", ev.button + 1, act)
            return [("button", ev.button, True)]
        if t == pygame.JOYBUTTONUP:
            return [("button", ev.button, False)]
        if t == pygame.JOYAXISMOTION:
            return [("axis", ev.axis, ev.value)]
        return []

    def _use(self, joy, iid):
        self.mfd, self.mfd_id = joy, iid
        self._settle_until = time.monotonic() + SETTLE_S

    def poll(self):
        """Call every frame: announces the MFD once its initial state has settled."""
        if self._settle_until is not None and time.monotonic() >= self._settle_until:
            self._settle_until = None
            return [("connected",)]
        return []

    # ---- mapping lookups ----------------------------------------------------
    def button_action(self, b):
        return self.cfg["controls"]["buttons"].get(str(b + 1))

    def axis_mapping(self, a):
        return self.cfg["controls"]["axes"].get(str(a + 1))

    def held(self, b):
        j = self.mfd
        return bool(j and 0 <= b < j.get_numbuttons() and j.get_button(b))

    def buttons_for(self, action):
        out = []
        for k, a in self.cfg["controls"]["buttons"].items():
            if a == action:
                try:
                    out.append(int(k) - 1)
                except ValueError:
                    pass
        return out

    def action_held(self, action):
        return any(self.held(b) for b in self.buttons_for(action))

    def mapped_actions(self):
        return set(self.cfg["controls"]["buttons"].values())
