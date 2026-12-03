"""Setup checks for the editor's Settings tab: is Star Citizen's telemetry switched on for your Windows account?

The game only sends its telemetry when the environment variable GRPC_CLIENT_SERVER_ENABLED is "true" (4.10 LIVE).
Programs see a change to it only when they start, so the RSI Launcher and the game need to be restarted afterwards."""
import ctypes
import logging
import sys

log = logging.getLogger("scmfd.checks")
TELEMETRY_VAR = "GRPC_CLIENT_SERVER_ENABLED"
USER_KEY = "Environment"
SYSTEM_KEY = r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"


def _reg():
    import winreg
    return winreg


def _broadcast():
    """Tell running programs, such as Explorer, that the environment has changed, so programs they start see it."""
    result = ctypes.c_ulong()
    ctypes.windll.user32.SendMessageTimeoutW(0xFFFF, 0x001A, 0, "Environment", 0x0002, 2000, ctypes.byref(result))


def telemetry_enabled():
    """True if the game's telemetry is switched on for you, False if it isn't, or None if Windows can't tell. Your own
    setting wins over the PC's, as it does in Windows."""
    if sys.platform != "win32":
        return None
    try:
        reg = _reg()
        for root, key in ((reg.HKEY_CURRENT_USER, USER_KEY), (reg.HKEY_LOCAL_MACHINE, SYSTEM_KEY)):
            try:
                with reg.OpenKey(root, key) as k:
                    value, _ = reg.QueryValueEx(k, TELEMETRY_VAR)
            except FileNotFoundError:
                continue
            return str(value).strip().lower() == "true"
        return False
    except OSError as e:
        log.warning("couldn't check whether telemetry is switched on: %s", e)
        return None


def turn_on_telemetry():
    """Switch the game's telemetry on for your Windows account. True if it worked."""
    if sys.platform != "win32":
        return False
    try:
        reg = _reg()
        with reg.OpenKey(reg.HKEY_CURRENT_USER, USER_KEY, 0, reg.KEY_SET_VALUE) as k:
            reg.SetValueEx(k, TELEMETRY_VAR, 0, reg.REG_SZ, "true")
    except OSError as e:
        log.error("couldn't switch telemetry on: %s", e)
        return False
    try:
        _broadcast()
    except (OSError, AttributeError) as e:
        log.warning("telemetry is switched on, but Windows couldn't tell other programs yet: %s", e)
    log.info("switched on Star Citizen's telemetry for this Windows account")
    return True


def setup_left(state, keys_checked):
    """What's still to do on the editor's Setup list, in its order. state: the "mfd", "telemetry" and "gamelog" parts of
    what the MFD app tells the Settings tab. The editor works out the same list for itself (setupLeft in editor.js),
    so the two must stay the same."""
    mfd, left = state["mfd"], []
    for done, text in ((mfd["controls"], "Connect the MFD's buttons"), (mfd["screen"], "Connect the MFD's screen"),
                       (mfd["mapped"], "Map the MFD's buttons"), (mfd["calibrated"], "Calibrate the MFD's screen"),
                       (state["telemetry"]["windows"] is not False, "Switch on the game's telemetry"),
                       (state["gamelog"]["reading"], "Find Game.log"), (keys_checked, "Check the keys")):
        if not done:
            left.append(text)
    return left
