"""Compare a panel that's been through the editor with the record of how it looked and what it sent before.

  python tests/check_my_panel.py MAIN_FOLDER     (the folder with my-panel and tests/reference.py)

It loads the old settings, changes and undoes things in the editor, saves and reopens the panel, and puts it back into
the settings. Then reference.py draws everything and presses every button: every pixel and every key must match.
Only temporary folders are changed, and no keys are sent."""
import copy
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile

os.environ["SDL_VIDEODRIVER"] = "dummy"
APP = pathlib.Path(__file__).resolve().parent.parent
MAIN = pathlib.Path(sys.argv[1]).resolve()
sys.path.insert(0, str(APP))
from scmfd import config, editor as E, layout, panel as P, styles  # noqa: E402

old = json.loads((MAIN / "my-panel" / "config.json").read_text(encoding="utf-8"))
with tempfile.TemporaryDirectory(prefix="scmfd check ") as tmp:
    tmp = pathlib.Path(tmp)
    setup = tmp / "my-setup"
    E.main(["--start-from", str(MAIN / "my-panel"), "--folder", str(setup)])
    session = E.Session(P.Store(setup), *E.read_settings(setup))
    start = copy.deepcopy(session.draft)

    def change(edit):
        new = json.loads(json.dumps(session.draft))       # as if it came from the browser
        edit(new)
        new["buttons"] = dict(reversed(new["buttons"].items()))
        session.change({"rev": session.rev, "panel": new})

    for kind, choices in styles.CHOICES.items():
        for choice in choices:
            change(lambda p: p["style"].update({kind: choice}))
    for key in start["buttons"]:
        change(lambda p: p["buttons"][key].update(label="X", color=[200, 100, 250]))
    change(lambda p: p.update(colors=P.THEMES["Teal"], groups=[]))
    change(lambda p: p.update(widgets={"top": [{"type": "heading"}], "middle": [{"type": "note", "text": "HI"}], "bottom": []}))
    session.save()
    while session.undo_list:
        session.undo()
    assert session.draft == start
    session.save()
    panel, message = P.Store(setup).load()
    assert panel == start and not message and list(panel["buttons"]) == list(start["buttons"])

    # put it back into the old settings, then compare everything
    settings = copy.deepcopy(old)
    P.apply(panel, settings)
    for key, b in old["sc_keys"]["buttons"].items():
        new = {k: v for k, v in settings["sc_keys"]["buttons"][key].items() if k != "preset"}
        assert new == b, (key, new, b)
    assert settings["sc_keys"]["buttons"].keys() == old["sc_keys"]["buttons"].keys()
    assert settings["ship_page"].pop("widgets") == layout.default(), "and the usual widgets"
    changed = [k for k in old if k not in ("sc_keys", "ship_page", "colors") and settings[k] != old[k]]
    assert not changed and settings["colors"] == old["colors"] and settings["ship_page"] == old["ship_page"], changed
    P.apply(panel, settings)
    (tmp / "tests").mkdir()
    shutil.copy(MAIN / "tests" / "reference.py", tmp / "tests")
    shutil.copytree(MAIN / "my-panel", tmp / "my-panel")
    (tmp / "my-panel" / "config.json").write_text(json.dumps(settings, indent=2), encoding="utf-8")
    r = subprocess.run([sys.executable, str(tmp / "tests" / "reference.py"), "check", str(APP)], capture_output=True,
                       text=True, encoding="utf-8", timeout=200, env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
    print(r.stdout.strip().splitlines()[-1] if r.stdout.strip() else r.stderr[-800:])
    assert r.returncode == 0 and "IDENTICAL" in r.stdout, r.stdout[-1500:] + r.stderr[-1500:]
assert config.DATA == APP / "my-setup"
print("ALL OK")
