"""Compare a panel that's been through the editor with the record of how it looked and what it sent before.

  python tests/check_my_panel.py MAIN_FOLDER     (the folder with my-panel and tests/reference.py)

It loads the old settings, changes and undoes things in the editor, saves and reopens the panel, and puts it back into
the settings. Then reference.py draws everything and presses every button: every pixel and every key must match.
Then it does all of that again the way the MFD app really works, with your library of panels. Before every test, it
switches to two very different panels and back. Only MENU, and what SYM and the 1/2/3 switch show, may be different.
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
# changed on purpose since the record was made: EJECT's first press shows a big warning (2026-12-02)
# ...and MENU shows the version number, which was 0.1.0 when the record was made
# ...and while the game isn't running, where you were in the last session isn't shown (2026-12-02)
ON_PURPOSE = {f"pictures: {name!r} is different" for name in
              ("prompt: EJECT", "prompt: EJECT, after the press", *(f"prompt: EJECT frame {k:02d}" for k in range(12)),
               "page MENU", "MENU from SHIP", "popup: profile_3", "server line: last session", "server line: game not running")}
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
    while session.doc.undo_list:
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
    assert settings["ship_page"].pop("name") == start["name"]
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
    different = {line for line in r.stdout.splitlines() if line.startswith(("pictures:", "keys:"))}
    assert different == ON_PURPOSE and f"DIFFERENT: {len(ON_PURPOSE)} differences" in r.stdout, \
        (sorted(different ^ ON_PURPOSE), r.stdout[-1500:] + r.stderr[-1500:])

    # ---- again, with a library
    first_start = ("import pathlib, sys; from scmfd import config, panel; folder = pathlib.Path(sys.argv[1]); "
                   "config.CONFIG_PATH = folder / 'config.json'; panel.load_settings(panel.Store(folder))")
    subprocess.run([sys.executable, "-c", first_start, str(setup)], cwd=APP, check=True, capture_output=True, timeout=60,
                   env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))         # what the MFD app does first
    store = P.Store(setup)
    assert store.switch(store.ids()) == {"1": ["ship"], "2": ["panel-2"], "3": ["panel-3"]} and store.load() == (start, "")
    busy = copy.deepcopy(start)
    busy.update(name="BUSY", groups=[], colors=dict(P.THEMES["Teal"]), style={k: list(v)[-1] for k, v in styles.CHOICES.items()},
                widgets={"top": [{"type": "heading"}], "middle": [{"type": "note", "text": "HI"}], "bottom": []})
    for key, b in busy["buttons"].items():
        b.update(label=f"B{key}", color=[90, 160, 255])
        if not b.get("in_game") and "choices" not in b:
            b["keys"] = "f12"
    store.save(P.clean(busy), "panel-2")
    settings = json.loads((setup / "config.json").read_text(encoding="utf-8"))
    assert not settings.get("sc_keys", {}).get("buttons") and "colors" not in settings, "the settings have no buttons of their own"
    (tmp / "my-panel" / "config.json").write_text(json.dumps(settings, indent=2), encoding="utf-8")
    checker = tmp / "tests" / "reference.py"
    text = checker.read_bytes().decode("utf-8").replace("\r\n", "\n")
    for was, now in (('map=False, list=False, verbose=False))\n',
                      f'map=False, list=False, verbose=False),\n            store=__import__("scmfd.panel").panel.Store({str(setup)!r}))\n'
                      'app.profile, SHOWN = 1, []\n'),
                     ("    app.brt, app.glow, app.lights, app.profile = saved_state",
                      "    for n in (2, 3, 1):\n        app.set_profile(n)\n        SHOWN.append((n, app.panel_id, len(app.pages['SHIP'].binds)))\n"
                      "    app.brt, app.glow, app.lights, app.profile = saved_state"),
                     ('print(f"{len(hashes)} pictures', 'print("SHOWN", len(SHOWN), sorted(set(SHOWN)))\nprint(f"{len(hashes)} pictures')):
        assert text.count(was) == 1, was
        text = text.replace(was, now)
    checker.write_text(text, encoding="utf-8")
    r = subprocess.run([sys.executable, str(checker), "check", str(APP)], capture_output=True, text=True, encoding="utf-8",
                       timeout=300, env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8"))
    lines = r.stdout.splitlines()
    shown = [line for line in lines if line.startswith("SHOWN")]
    n = len(start["buttons"])
    assert len(shown) == 1 and shown[0].endswith(f" [(1, 'ship', {n}), (2, 'panel-2', {n}), (3, 'panel-3', 0)]"), r.stdout[-900:] + r.stderr[-900:]
    different = {line for line in lines if line.startswith(("pictures:", "keys:"))}
    allowed = {f"pictures: {name!r} is different" for name in ("page MENU", "MENU from SHIP", "popup: sym_up", "popup: profile_2",
                                                              "popup: profile_3")} | ON_PURPOSE
    assert different == allowed and f"DIFFERENT: {len(allowed)} differences" in r.stdout, sorted(different ^ allowed)
    counted = next(line for line in lines if line.endswith("button tests"))
    print(f"with a library: {counted}, after showing other panels {shown[0].split()[1]} times. Only MENU, and what SYM and the "
          "switch show, are different (and EJECT's warning, on purpose)")
assert config.DATA == APP / "my-setup"
print("ALL OK")
