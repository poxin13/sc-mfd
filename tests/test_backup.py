"""Backing up and restoring your setup from the editor: one file with your panels, the switch, the panels that change by
themselves, the other controls, your color sets and the Settings tab's settings. It uses the real editor session and
the real editor's web server, with temporary folders."""
import copy
import json
import os
import pathlib
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request

os.environ["SDL_VIDEODRIVER"] = "dummy"
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from scmfd import editor as E, panel as P  # noqa: E402
from scmfd.panel import PanelError  # noqa: E402

tmp = tempfile.TemporaryDirectory()
home = pathlib.Path(tmp.name)


def make(name, **buttons):
    return P.clean({"format": 1, "name": name, "buttons": {k.lstrip("b"): v for k, v in buttons.items()}})


def setup(folder):
    """A setup with three panels of its own, rules, a color set and a control with keys."""
    store = P.Store(folder)
    ship = P.starter()
    ship["buttons"]["11"]["keys"] = "n"
    P._write(store.original_path, P.clean(ship))
    store.set_up()
    mining = store.add(make("MINING", b11={"label": "LASER", "keys": "m"}, b8={"label": "HOME", "open": "ship"}))
    store.save_switch({"1": ["ship", mining], "2": ["panel-2"], "3": ["panel-3"]}, store.ids())
    store.save_auto({"1": {"foot": "ship", "ship:MOLE, PROSPECTOR": mining}, "2": {}, "3": {}}, store.ids())
    store.save_controls({"gain_up": {"does": "keys", "keys": "f8", "name": "ZOOM"}, "sym_up": {"does": "nothing"}})
    store.save_sets([{"name": "Amber", "colors": dict(P.THEMES["Teal"], fg=[255, 180, 40])}])
    return store, mining


def session(store):
    return E.Session(store, *E.read_settings(store.folder))


def refused(work):
    try:
        work()
    except PanelError as e:
        return str(e)
    raise AssertionError("this should have been refused")


SETTINGS = {"auto": False, "off_after": 15, "wake": 10, "lights": 75, "flash": 100, "animation": False, "signal_lost": False,
            "effects": {"dim": False, "link": True, "ship_power": True, "death": False}, "auto_panels": False,
            "sound": "tone", "volume": 75, "startup": True, "gamelog": {"chosen": "C:\\x\\Game.log"}, "backlight": 4,
            "telemetry": {"windows": True}, "mfd": {"controls": True}}

# ---- what's in a backup
old, mining = setup(home / "old pc")
s = session(old)
panel = copy.deepcopy(s.draft)
panel["buttons"]["11"]["label"] = "NOT SAVED"
s.change({"id": s.current, "rev": s.rev, "panel": panel})
backup = s.backup(SETTINGS)
assert backup["sc_mfd_backup"] == 1 and backup["app"] and backup["made"]
assert list(backup["panels"]) == ["ship", "panel-2", "panel-3", mining] and backup["panels"][mining]["name"] == "MINING"
assert backup["panels"]["ship"]["buttons"]["11"]["label"] != "NOT SAVED", "your saved panels: changes you haven't saved aren't in it"
assert backup["switch"]["1"] == ["ship", mining] and backup["auto"]["1"] == {"foot": "ship", "ship:MOLE, PROSPECTOR": mining}
assert backup["controls"] == {"sym_up": {"does": "nothing"}, "gain_up": {"does": "keys", "keys": "f8", "name": "ZOOM"}}
assert [c["name"] for c in backup["colors"]] == ["Amber"] and backup["original"]["buttons"]["11"]["keys"] == "n"
assert backup["settings"] == {k: SETTINGS[k] for k in ("auto", "off_after", "wake", "lights", "flash", "animation", "signal_lost",
                                                         "effects", "auto_panels", "sound", "volume")}, backup["settings"]
assert "settings" not in s.backup(None), "the MFD app isn't running: its settings can't be asked for, so they're left out"
text = json.dumps(backup)
assert "Game.log" not in text and "backlight" not in text, "nothing about this PC is in it"
assert json.loads(text) == backup
s.preview.close()
print("a backup: your saved panels, the switch, rules, other controls, color sets and settings, in one file")

# ---- restoring it on a new setup
new = P.Store(home / "new pc")
new.set_up()
new.add(make("TEMP", b1={"label": "T", "keys": "t"}))            # (it gets the id that MINING has in the backup)
own = new.add(make("MINE", b1={"label": "X", "keys": "x"}))
s = session(new)
panel = copy.deepcopy(s.draft)
panel["buttons"]["11"]["label"] = "DRAFT"
s.change({"id": s.current, "rev": s.rev, "panel": panel})
s.save_drafts()
before = {f.relative_to(new.folder).as_posix(): f.read_bytes() for f in new.folder.rglob("*") if f.is_file()}

looked = s.restore({"backup": json.loads(text), "check": True})
assert looked == {"restore": {"made": backup["made"], "app": backup["app"], "panels": ["SHIP", "PANEL 2", "PANEL 3", "MINING"],
                              "settings": True}}, looked
assert {f.relative_to(new.folder).as_posix(): f.read_bytes() for f in new.folder.rglob("*") if f.is_file()} == before, \
    "looking at a backup changes nothing"

done = s.restore({"backup": json.loads(text)})
assert [p["name"] for p in done["library"]] == ["SHIP", "PANEL 2", "PANEL 3", "MINING"] and not any(p["unsaved"] for p in done["library"])
assert done["switch"]["1"] == ["ship", mining] and done["auto"]["1"] == {"foot": "ship", "ship:MOLE, PROSPECTOR": mining}
assert done["controls"] == backup["controls"] and [c["name"] for c in done["sets"]] == ["Amber"]
assert done["panel"] == backup["panels"]["ship"] and not done["can_undo"], "the panel you're looking at is the restored one"
assert {pid: new.load(pid)[0] for pid in new.ids()} == backup["panels"], "exactly the backup's panels are in your library"
assert new.switch(new.ids()) == backup["switch"] and new.controls() == backup["controls"] and new.auto(new.ids()) == backup["auto"]
assert sorted(done["commands"]) == sorted([
    "auto:off", "off_after:15", "wake:10", "lights:75", "flash:100", "animation:off", "signal-lost:off", "effect:dim:off",
    "effect:link:on", "effect:ship_power:on", "effect:death:off", "auto-panels:off", "sound:tone", "sound-volume:75"]), done["commands"]
assert all(E.app_may_use(c) for c in done["commands"]), "each one is something the Settings tab could have asked for"
assert not list(new.drafts.glob("*.json")), "unsaved changes to the setup that was replaced are gone with it"
kept = [f for f in new.older.glob("backup before restore *.json")]
assert len(kept) == 1, "what you had is kept first, as a backup of its own"
was = json.loads(kept[0].read_text(encoding="utf-8"))
assert [p["name"] for p in was["panels"].values()] == ["SHIP", "PANEL 2", "PANEL 3", "TEMP", "MINE"]
assert [d["name"] for d in done["deleted"]] == ["MINE"], "and a panel the backup doesn't have can be put back from Recently deleted"
assert done["restored"]["kept"] == kept[0].name
assert not new.original_path.exists() or new.original() == backup["original"]
print("restoring: your library becomes the backup's, what you had is kept first, and the settings are handed to the MFD app")

# going back: the file that was kept restores what you had
again = s.restore({"backup": was})
assert [p["name"] for p in again["library"]] == ["SHIP", "PANEL 2", "PANEL 3", "TEMP", "MINE"] and again["switch"]["1"] == ["ship"]
assert again["commands"] == [], "it had no settings in it (the MFD app wasn't running), so none are changed"
assert again["controls"] == {} and again["sets"] == []
s.preview.close()
print("going back: the kept file is a backup too")

# ---- a file that isn't right changes nothing
s = session(new)
before = {f.relative_to(new.folder).as_posix(): f.read_bytes() for f in new.folder.rglob("*") if f.is_file()}
good = json.loads(text)
for change in (lambda b: b.update(sc_mfd_backup=2), lambda b: b.pop("sc_mfd_backup"), lambda b: b.update(panels={}),
               lambda b: b.update(panels=[]), lambda b: b["panels"].update({"../evil": b["panels"]["ship"]}),
               lambda b: b["panels"].update({"Ship": b["panels"]["ship"]}), lambda b: b["panels"]["ship"].update(format=9),
               lambda b: b["panels"]["ship"]["buttons"]["11"].update(keys="nokey"),
               lambda b: b["panels"].update({f"panel-{n}": b["panels"]["ship"] for n in range(50, 50 + P.MAX_PANELS)}),
               lambda b: b.update(colors="red"), lambda b: b.update(original={"format": 1, "buttons": {"99": {}}})):
    bad = copy.deepcopy(good)
    change(bad)
    for check in (True, False):
        refused(lambda: s.restore({"backup": bad, "check": check}))
for junk in (None, [], "text", 5, {}):
    refused(lambda: s.restore({"backup": junk}))
assert {f.relative_to(new.folder).as_posix(): f.read_bytes() for f in new.folder.rglob("*") if f.is_file()} == before, "nothing changed"
odd = copy.deepcopy(good)          # parts that aren't right are left out, and the rest is used: as when the files are read
odd["switch"], odd["auto"], odd["controls"] = {"1": ["gone", mining], "9": ["ship"]}, "x", {"gain_up": {"does": "fly"}, "sym_up": {"does": "nothing"}}
odd["settings"] = {"sound": "../../x", "volume": "loud", "effects": {"dim": "yes", "hack": True}, "off_after": 15, "run": "calc.exe", "flash": True}
done = s.restore({"backup": odd})
assert done["switch"] == {"1": [mining], "2": ["panel-2"], "3": ["panel-3"]} and done["auto"] == {"1": {}, "2": {}, "3": {}}
assert done["controls"] == {"sym_up": {"does": "nothing"}} and done["commands"] == ["off_after:15"], done["commands"]
s.preview.close()
print("a file that isn't right: refused, and nothing changes")

# ---- through the editor's own web server: a backup is asked for and given back
editor = E.Editor(session(old))
results = {}


def ask(path, data=None, key=None):
    headers = {"X-Editor-Key": editor.key if key is None else key}
    body = None
    if data is not None:
        headers["Content-Type"], body = "application/json", json.dumps(data).encode()
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(urllib.request.Request(f"http://127.0.0.1:{editor.port}{path}", data=body, headers=headers), timeout=20) as reply:
            return reply.status, json.loads(reply.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


EVERY = ["auto:off", "off_after:15", "wake:10", "lights:75", "flash:100", "animation:off", "signal-lost:off", "effect:dim:off",
         "effect:link:on", "effect:ship_power:on", "effect:death:off", "auto-panels:off", "sound:tone", "sound-volume:75"]


def page():
    """What the page does, while the editor runs."""
    try:
        assert ask("/api/backup", key="wrong")[0] == 403, "only this page can ask for it"
        status, got = ask("/api/backup")
        assert status == 200 and list(got["panels"]) == ["ship", "panel-2", "panel-3", mining] and "settings" not in got
        editor.from_app(SETTINGS)                       # the MFD app is running, and has said what its settings are
        editor.mfd_at = time.monotonic()
        status, got = ask("/api/backup")
        assert status == 200 and got["settings"]["sound"] == "tone"
        status, reply = ask("/api/restore", {"backup": got, "check": True})
        assert status == 200 and reply["restore"]["panels"] == ["SHIP", "PANEL 2", "PANEL 3", "MINING"]
        status, reply = ask("/api/restore", {"backup": {"sc_mfd_backup": 1, "panels": {}}})
        assert status == 422 and reply["error"], reply
        big = dict(got, padding="x" * 300_000)          # bigger than anything else the page sends, but a backup can be
        editor.mfd_at = time.monotonic()
        status, reply = ask("/api/restore", {"backup": big})
        assert status == 200 and reply["settings_sent"] is True and "commands" not in reply, reply
        assert sorted(editor.take_commands()) == sorted(EVERY)
        editor.mfd_at = -99.0                           # the MFD app has closed
        status, reply = ask("/api/restore", {"backup": got})
        assert status == 200 and reply["settings_sent"] is False and editor.take_commands() == [], "nobody to hand the settings to"
        status, reply = ask("/api/restore", {"backup": "x" * 3_000_000})
        assert status == 413, "but not anything at all"
        results["ok"] = True
    except BaseException as e:
        results["error"] = e
    finally:
        editor.stop()


threading.Thread(target=page, daemon=True).start()
editor.run()
if "error" in results:
    raise results["error"]
assert results.get("ok")
print("the editor's page: asks for a backup, and gives one back, with the settings handed to the MFD app if it's running")
print("ALL OK")
