"""Opening a newer version of the editor while an older one is running: the older one closes, and its unsaved changes
are kept. Uses real programs, with temporary folders."""
import http.client
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import time

APP = pathlib.Path(__file__).resolve().parent.parent
tmp = pathlib.Path(tempfile.mkdtemp(prefix="scmfd update "))
folder = tmp / "my-setup"
env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8")
started = []


def wait(check, secs=15.0):
    end = time.monotonic() + secs
    while time.monotonic() < end:
        if check():
            return True
        time.sleep(0.1)
    return False


def build(name, extra):
    """A copy of this version that counts as a different one."""
    shutil.copytree(APP / "scmfd", tmp / name / "scmfd", ignore=shutil.ignore_patterns("__pycache__"))
    with open(tmp / name / "scmfd" / "styles.py", "a", encoding="utf-8") as f:
        f.write(f"\n# {extra}\n")
    return tmp / name


def open_editor(app):
    p = subprocess.Popen([sys.executable, "-m", "scmfd.editor", "--no-browser", "--folder", str(folder)], cwd=app, env=env,
                         stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, creationflags=subprocess.CREATE_NO_WINDOW)
    started.append(p)
    return p


def address():
    try:
        return json.loads((folder / "editor.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def ask(method, path, body=None):
    a = address()
    c = http.client.HTTPConnection("127.0.0.1", a["port"], timeout=10)
    c.request(method, path, body=None if body is None else json.dumps(body),
              headers={"X-Editor-Key": a["key"], "Content-Type": "application/json"})
    r = c.getresponse()
    data = json.loads(r.read())
    c.close()
    return r.status, data


try:
    older, newer = build("older", "an older version"), build("newer", "a newer version")
    first = open_editor(older)
    assert wait(lambda: address() is not None)
    old_address, old_build = address(), ask("GET", "/api/ping")[1]["build"]
    state = ask("GET", "/api/state")[1]
    state["panel"]["buttons"]["11"]["label"] = "UNSAVED"
    status, reply = ask("POST", "/api/panel", {"rev": state["rev"], "panel": state["panel"]})
    saved = lambda: json.loads((folder / "panels" / "ship.json").read_text(encoding="utf-8"))      # noqa: E731
    assert status == 200 and reply["unsaved"] and saved()["buttons"]["11"]["label"] != "UNSAVED", "not saved"
    # straight away, before the older one has had time to keep the change in a file

    second = open_editor(newer)
    assert wait(lambda: first.poll() is not None), "the older one closes"
    assert wait(lambda: address() is not None and address() != old_address), "and the newer one opens"
    assert first.returncode == 0, "it closed normally"
    assert ask("GET", "/api/ping")[1]["build"] != old_build
    state = ask("GET", "/api/state")[1]
    assert state["panel"]["buttons"]["11"]["label"] == "UNSAVED" and state["unsaved"], "unsaved changes are kept"
    assert "unsaved changes from last time" in state["message"] and saved()["buttons"]["11"]["label"] != "UNSAVED"
    print("a newer version replaces an older one, and keeps its unsaved changes")

    # the same version again: it just opens the one that's running
    again = open_editor(newer)
    assert again.wait(15) == 0 and "Already open" in again.stdout.read() and second.poll() is None
    print("the same version again: the one that's running is used")

    # one that can't be asked to close (from before this existed) is left running
    second.kill()
    second.wait()
    (folder / "editor.json").unlink()
    for name in ("editor.py",):
        f = older / "scmfd" / name
        s = f.read_bytes().decode("utf-8")
        assert s.count('"/api/stop"') == 2
        f.write_bytes(s.replace('"/api/stop"', '"/api/no-such-thing"').encode("utf-8"))
    first = open_editor(older)
    assert wait(lambda: address() is not None)
    kept = address()
    second = open_editor(newer)
    assert second.wait(30) == 0 and "Already open" in second.stdout.read()
    assert first.poll() is None and address() == kept
    print("one that's too old to be asked is left running")

    # an address left behind by a crash doesn't get in the way
    first.kill()
    first.wait()
    assert address() == kept
    second = open_editor(newer)
    assert wait(lambda: address() is not None and address() != kept)
    assert ask("GET", "/api/state")[1]["panel"]["buttons"]["11"]["label"] == "UNSAVED"
    print("after a crash: it opens normally, and unsaved changes are still there")
    print("ALL OK")
finally:
    for p in started:
        p.kill()
        p.wait()
    time.sleep(0.3)
    shutil.rmtree(tmp, ignore_errors=True)
