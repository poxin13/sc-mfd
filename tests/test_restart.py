"""Restarting: a new copy closes the MFD app that's running first, and only ever an MFD app. It uses stand-in programs
and a pid file in a temporary folder, so the real MFD app is never touched."""
import os
import pathlib
import subprocess
import sys
import tempfile
import time
import types

os.environ["SDL_VIDEODRIVER"] = "dummy"
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import scmfd.app as A  # noqa: E402
from scmfd import config, keys as K, pages, panel as P  # noqa: E402


def never(*args, **kwargs):
    raise SystemExit("FAILED: tried to send a real key")


K._key_event = K.KeySender.__init__ = never
HIDDEN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
SLEEP = "import time; time.sleep(120)"


def stand_in(*words):
    """A program that waits, with these words in its command line."""
    return subprocess.Popen([sys.executable, "-c", SLEEP, *words], creationflags=HIDDEN)


with tempfile.TemporaryDirectory() as tmp:
    A.PID_PATH = pathlib.Path(tmp) / "scmfd.pid"
    assert not A.close_running(), "no pid file: nothing to close"
    for junk in ("", "not a number", "-5", "99999999999999999999"):
        A.PID_PATH.write_text(junk, encoding="utf-8")
        assert not A.close_running(0.5), junk
    A.PID_PATH.write_text(str(os.getpid()), encoding="utf-8")
    assert not A.close_running(0.5), "never itself"
    print("nothing to close: no pid file, an odd one, or this program's own")

    others = [stand_in("notepad"), stand_in("-m", "scmfd.editor")]
    try:
        for other in others:
            A.PID_PATH.write_text(str(other.pid), encoding="utf-8")
            assert not A.close_running(0.5) and other.poll() is None, "another program with its number is left alone"
    finally:
        for other in others:
            other.kill()
    print("another program, even the editor, is never closed")

    app = stand_in("-m", "scmfd", "--background")
    A.PID_PATH.write_text(str(app.pid), encoding="utf-8")
    started = time.monotonic()
    assert A.close_running(1.0), "it's an MFD app"
    assert app.wait(5) is not None and time.monotonic() - started < 15, "one that doesn't close by itself is made to"
    assert A._ended(app.pid, 0.1), "and it has ended"
    print("an MFD app is asked to close, and made to if it doesn't")

# the tray's Restart: a new copy that closes this one first
A.save_config = A.save_state = pages.save_config = lambda *a: None
cfg = config._merge(config.DEFAULTS, {"gamelog": {"enabled": False}, "telemetry": {"enabled": False}, "hangar": {"enabled": False}})
P.apply(P.starter(), cfg)
app = A.App(types.SimpleNamespace(snapshot="x", window=False, map=False, list=False, verbose=False), cfg=cfg,
            keys=types.SimpleNamespace(send=lambda k: None, hold=lambda *a, **k: None, release=lambda: None, close=lambda **k: None))
started = []
app._start_program = started.append
app.on_tray("restart")
assert started == [[sys.executable, "-m", "scmfd", "--replace"]], started
assert app.running, "this one keeps going until the new one asks it to close"

# --replace closes the one that's running before it checks that it's the only one
calls = []
A.close_running = lambda *a: calls.append("close") or True
A.winmon.single_instance = lambda name: calls.append("lock") or False
for argv, want in ((["--replace"], ["close", "lock"]), ([], ["lock"])):
    calls.clear()
    try:
        A.main(argv)
        raise AssertionError("it started")
    except SystemExit as e:
        assert e.code == A.ALREADY_RUNNING and calls == want, (argv, calls)
print("Restart in the tray starts a new copy with --replace, which closes the old one before it checks the lock")
print("ALL OK")
