"""Switching between this version and the original MFD app. Uses stand-ins for both, in temporary folders. It never
touches the real apps, the MFD or the sign-in task."""
import pathlib
import shutil
import subprocess
import sys
import tempfile
import time

APP = pathlib.Path(__file__).resolve().parent.parent
NO_WINDOW = subprocess.CREATE_NO_WINDOW
PYTHON = pathlib.Path(sys.base_prefix) / "python.exe"       # the venv's is only a launcher
STANDIN = '''import os, pathlib, sys, time
mode = pathlib.Path("mode.txt").read_text().strip()
if mode == "crash":
    sys.exit(1)
pid = pathlib.Path({pid!r})
pid.parent.mkdir(exist_ok=True)
pid.write_text(str(os.getpid()))
time.sleep(2 if mode == "late crash" else 120)
pid.unlink()
'''
tmp = pathlib.Path(tempfile.mkdtemp(prefix="scmfd switch "))
original, new = tmp / "original app", tmp / "original app" / "new version"
pids = {original: original / "scmfd.pid", new: new / "my-setup" / "scmfd.pid"}


def build(folder, pid):
    (folder / "scmfd").mkdir(parents=True)
    (folder / "scmfd" / "app.py").write_text("")
    (folder / "scmfd" / "__main__.py").write_text(STANDIN.format(pid=pid))
    (folder / "mode.txt").write_text("ok")


def running(folder):
    try:
        pid = int(pids[folder].read_text())
    except (OSError, ValueError):
        return False
    out = subprocess.run(["tasklist", "/fi", f"PID eq {pid}", "/fo", "csv", "/nh"], capture_output=True, text=True,
                         creationflags=NO_WINDOW).stdout
    return f'"{pid}"' in out


def start(folder):
    subprocess.Popen([str(PYTHON), "-m", "scmfd"], cwd=folder, creationflags=NO_WINDOW)
    end = time.time() + 10
    while not running(folder):
        assert time.time() < end
        time.sleep(0.1)


def switch(to, *options, answer="", game="no-such-game", python=PYTHON):
    r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(new / "switch.ps1"), "-To", to,
                        "-Task", "", "-Game", game, "-Python", str(python), "-WaitS", "6", *options],
                       input=answer, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=120,
                       creationflags=NO_WINDOW)
    return r.returncode, r.stdout


def files():
    return {f.relative_to(tmp).as_posix(): f.read_bytes() for f in tmp.rglob("*")
            if f.is_file() and f.suffix != ".pid" and "__pycache__" not in f.parts and f.name != "mode.txt"}


def kill_all(keep=None):
    """Stop both stand-ins, but never the program a leftover file names."""
    for folder, pid in pids.items():
        if running(folder) and pid.read_text() != str(keep):
            subprocess.run(["taskkill", "/f", "/pid", pid.read_text()], capture_output=True, creationflags=NO_WINDOW)
        pid.unlink(missing_ok=True)


try:
    build(original, "scmfd.pid")
    build(new, "my-setup/scmfd.pid")
    for name in ("switch.ps1", "stop.bat", "run.bat"):
        shutil.copy(APP / name, new / name)
    # the original's own stop.bat only differs in where its pid file is
    (original / "stop.bat").write_bytes((APP / "stop.bat").read_bytes().replace(b"my-setup\\scmfd.pid", b"scmfd.pid"))
    (original / "run.bat").write_bytes(f'@echo off\r\ncd /d "%~dp0"\r\nstart "" /b "{PYTHON}" -m scmfd\r\n'.encode("ascii"))
    before = files()

    # ---- asking first
    start(original)
    for answer in ("n\n", "\n", "no\n"):
        code, text = switch("New", answer=answer)
        assert code == 0 and "Cancelled" in text and running(original) and not running(new), (answer, text)
    print("asks first, and does nothing unless you type Y")

    # ---- never while the game's running
    code, text = switch("New", "-Yes", game="python")        # Python stands in for Star Citizen
    assert code == 1 and "close Star Citizen first" in text and running(original) and not running(new), text
    print("does nothing while the game's running")

    # ---- there and back
    code, text = switch("New", answer="y\n")
    assert code == 0 and "on your MFD" in text and running(new) and not running(original), text
    code, text = switch("New", "-Yes")
    assert code == 0 and "already running" in text and running(new) and not running(original), text
    code, text = switch("Original", "-Yes")
    assert code == 0 and "running again" in text and running(original) and not running(new), text
    code, text = switch("Original", "-Yes", game="python")
    assert code == 0 and running(original) and not running(new), ("going back always works", text)
    print("switches there and back, and only one ever runs")

    # ---- the new version doesn't start: the original comes back
    for mode in ("crash", "late crash"):
        (new / "mode.txt").write_text(mode)
        code, text = switch("New", "-Yes")
        assert code == 1 and "FAILED" in text and "Your original MFD app is running again" in text, (mode, text)
        assert running(original) and not running(new), mode
    code, text = switch("New", "-Yes", python=tmp / "no such python.exe")
    assert code == 1 and "running again" in text and running(original) and not running(new), text
    print("if the new version doesn't start, or stops straight away, the original comes back")

    # ---- unless it wasn't running before
    kill_all()
    (new / "mode.txt").write_text("crash")
    code, text = switch("New", "-Yes")
    assert code == 1 and "wasn't running before" in text and not running(original) and not running(new), text
    (new / "mode.txt").write_text("ok")
    code, text = switch("New", "-Yes")
    assert code == 0 and running(new) and not running(original), text
    print("if the original wasn't running before, it isn't started")

    # ---- leftover pid files
    kill_all()
    other = subprocess.Popen([str(PYTHON), "-c", "import time; time.sleep(100)"], creationflags=NO_WINDOW)
    try:
        for text in (str(other.pid), "junk", "", "99999999"):
            for pid in pids.values():
                pid.write_text(text)
            code, out = switch("New", "-Yes")
            assert code == 0 and other.poll() is None and running(new), (text, out)
            kill_all(keep=other.pid)
            pids[original].write_text(text)
            code, out = switch("Original", "-Yes")
            assert code == 0 and other.poll() is None and running(original), (text, out)
            kill_all(keep=other.pid)
    finally:
        other.kill()
    print("a leftover pid file never stops another program")

    # ---- an app that won't close
    (original / "stop.bat").write_bytes(b"@exit /b 0\r\n")
    start(original)
    code, text = switch("New", "-Yes")
    assert code == 1 and "won't close" in text and running(original) and not running(new), text
    kill_all()
    (new / "stop.bat").write_bytes(b"@exit /b 0\r\n")
    start(new)
    code, text = switch("Original", "-Yes")
    assert code == 1 and "won't close" in text and running(new) and not running(original), text
    kill_all()
    shutil.copy(APP / "stop.bat", new / "stop.bat")
    (original / "stop.bat").write_bytes(before["original app/stop.bat"])
    print("an app that won't close: nothing else is started")

    # ---- no original app
    (original / "run.bat").rename(original / "run.old")
    for to in ("New", "Original"):
        code, text = switch(to, "-Yes")
        assert code == 1 and "isn't in" in text and not running(new), text
    (original / "run.old").rename(original / "run.bat")
    assert files() == before, "switching never changes a file"
    print("no files are ever changed")

    # ---- this version's own run.bat and stop.bat
    for name in ("try-on-mfd.bat", "back-to-my-mfd.bat"):
        shutil.copy(APP / name, new / name)
        assert b'"switch.ps1" -To ' + (b"New" if "try" in name else b"Original") in (new / name).read_bytes()
    start(new)
    subprocess.run([str(new / "stop.bat")], cwd=tempfile.gettempdir(), stdin=subprocess.DEVNULL, capture_output=True, timeout=60,
                   creationflags=NO_WINDOW)
    assert not running(new) and not pids[new].exists()
    print("stop.bat: closes this version")
    print("ALL OK")
finally:
    kill_all()
    time.sleep(0.5)
    shutil.rmtree(tmp, ignore_errors=True)
