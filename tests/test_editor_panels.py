"""The editor with several panels: each one's changes and undo, the switch, your library, and changes made on the MFD.
Uses temporary folders only."""
import copy
import http.client
import json
import logging
import os
import pathlib
import sys
import tempfile
import threading
import time
import types

os.environ["SDL_VIDEODRIVER"] = "dummy"
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import scmfd.app as A  # noqa: E402
import scmfd.editor as E  # noqa: E402
from scmfd import keys, panel as P  # noqa: E402
from scmfd.book import Book  # noqa: E402


def never(*args, **kwargs):
    raise SystemExit("FAILED: the editor tried to send a key")


keys._key_event = keys.KeySender.__init__ = never
logging.getLogger("scmfd").setLevel(logging.ERROR + 1)
A.time = types.SimpleNamespace(strftime=lambda f: "3:00 PM", monotonic=time.monotonic, time=time.time)
tmp = tempfile.TemporaryDirectory()
start = P.starter()
for n, b in enumerate(start["buttons"].values()):
    if "choices" in b:
        b["choices"] = ["f1", "f2", "f3"]
    elif not b.get("in_game"):
        b["keys"] = f"ralt+{'abcdefghijklmnopqrstuvwxyz'[n]}"
start["name"] = "SHIP"
start = P.clean(start)
folders = 0


def new_folder():
    global folders
    folders += 1
    folder = pathlib.Path(tmp.name) / f"setup {folders}"
    P._write(folder / "original" / "ship.json", start)
    return folder


def open_editor(folder):
    s = E.Session(P.Store(folder), *E.read_settings(folder))
    s.book.EVERY_S = 0.0
    s.preview.app.gamelog.now.joined_at = None
    return s


def refused(work, data, words="", kind=P.PanelError):
    stamp = session.stamp
    before = session.changes()
    files = {f: f.read_bytes() for f in session.store.folder.rglob("*.json")}
    try:
        work(data)
    except kind as e:
        assert words in str(e), str(e)
        after = session.changes()
        assert {k: after[k] for k in after if k != "stamp"} == {k: before[k] for k in before if k != "stamp"}, "nothing changes"
        assert {f: f.read_bytes() for f in session.store.folder.rglob("*.json")} == files and session.stamp >= stamp
        return
    raise AssertionError(f"this should have been refused: {data}")


def change(edit, pid=None, merge=None):
    pid = pid or session.current
    doc = session.docs[pid]
    new = json.loads(json.dumps(doc.draft))
    edit(new)
    return session.change({"id": pid, "rev": doc.rev, "panel": new, "merge": merge})


def label(text, pid=None):
    return change(lambda p: p["buttons"].update({"11": {"label": text, "keys": "f5"}}), pid)


def names(state=None):
    return [p["name"] for p in (state or session.changes())["library"]]


def unsaved():
    return [p["id"] for p in session.changes()["library"] if p["unsaved"]]


def agrees():
    """Everything the page is told, the preview and the files all agree."""
    session.tick()
    state = session.changes()
    pid = state["id"]
    assert session.shown == pid == session.current == session.preview.app.panel_id
    assert state["panel"] == session.docs[pid].draft == session.preview.panel and state["rev"] == session.docs[pid].rev
    assert session.preview.app.cfg["ship_page"]["name"] == state["panel"]["name"]
    assert {str(k) for k in session.preview.page.binds} == set(state["panel"]["buttons"])
    assert [p["id"] for p in state["library"]] == list(session.docs) == store.ids() == list(session.book.panels)
    assert state["switch"] == store.switch(store.ids()) and all(state["at"][p] in state["switch"][p] for p in "123")
    assert len({d.rev for d in session.docs.values()}) == len(session.docs), "no two drafts have the same rev"
    for p_id, doc in session.docs.items():
        assert doc.saved == store.load(p_id)[0]
    assert Book(store).switch == state["switch"]
    json.dumps(state)
    return pid


# ================================================================ opening it
folder = new_folder()
session = open_editor(folder)
store = session.store
assert agrees() == "ship" and session.position == "1" and names() == ["SHIP", "PANEL 2", "PANEL 3"] and unsaved() == []
everything = session.everything()
assert everything["message"] == "" and everything["limits"]["panels"] == 30 and everything["panel"] == start and everything["deleted"] == []
assert everything["limits"]["panel_name"] == 12 and everything["limits"]["on_position"] == 10
assert session.changes()["switch"] == {"1": ["ship"], "2": ["panel-2"], "3": ["panel-3"]}

# ================================================================ each panel has its own changes
label("ONE")
assert session.select({"open": "panel-2"})["id"] == "panel-2" and agrees() == "panel-2" and session.position == "2"
state = session.changes()
assert not state["can_undo"] and not state["unsaved"] and unsaved() == ["ship"] and state["panel"]["buttons"] == {}
label("TWO")
label("TWO B")
assert unsaved() == ["ship", "panel-2"]
session.undo()
assert session.draft["buttons"]["11"]["label"] == "TWO" and session.docs["ship"].draft["buttons"]["11"]["label"] == "ONE"
session.select({"open": "ship"})
assert session.undo()["panel"] == start and not session.changes()["can_undo"] and unsaved() == ["panel-2"]
session.redo()
assert session.draft["buttons"]["11"]["label"] == "ONE" and agrees() == "ship"
session.save({"id": "ship", "rev": session.rev})
assert store.load("ship")[0]["buttons"]["11"]["label"] == "ONE" and store.load("panel-2")[0]["buttons"] == {}, "only that one"
assert unsaved() == ["panel-2"]
session.discard({"id": "panel-2"})
assert unsaved() == [] and session.current == "ship" and agrees(), "a request can be about another panel"
session.undo({"id": "panel-2"})
label("ONE B")
session.save_all({"id": "ship", "rev": session.rev})
assert unsaved() == [] and store.load("ship")[0]["buttons"]["11"]["label"] == "ONE B"
assert store.load("panel-2")[0]["buttons"]["11"]["label"] == "TWO" and agrees()

# a change that was on its way when the MFD's switch moved goes to the panel it was made on
on_its_way = copy.deepcopy(session.draft)
on_its_way["buttons"]["11"]["label"] = "LATE"
rev = session.rev
session.mfd_position({"position": "3"})
assert agrees() == "panel-3"
reply = session.change({"id": "ship", "rev": rev, "panel": on_its_way, "merge": None})
assert reply["id"] == "panel-3" and reply["panel"]["buttons"] == {} and reply["rev"] == session.rev
assert reply["sent_rev"] == session.docs["ship"].rev != rev and session.docs["ship"].draft == on_its_way
refused(session.change, {"id": "ship", "rev": rev, "panel": start}, "another tab", E.Conflict)
refused(session.change, {"id": "ship", "rev": session.rev, "panel": start}, "another tab", E.Conflict)     # another panel's rev
refused(session.change, {"id": "gone", "rev": rev, "panel": start}, "isn't in your library", E.Conflict)
for bad in ({"id": None}, {"id": ["ship"]}, {"id": "../ship"}, {"id": "gone"}):
    for work in (session.undo, session.redo, session.discard, session.save, session.save_all, session.use_everywhere, session.add_panel):
        refused(work, dict(bad, rev=session.rev, kind="blank", what="colors"), kind=E.Conflict)
    refused(session.select, {"open": bad["id"]}, kind=E.Conflict)
    refused(session.delete_panel, {"panel": bad["id"]}, kind=E.Conflict)
refused(session.save, {"id": "ship", "rev": 1}, kind=E.Conflict)
refused(session.save_all, {"id": "panel-3", "rev": 1}, kind=E.Conflict)
assert agrees() == "panel-3" and unsaved() == ["ship"]
session.select({"open": "ship"})
session.undo()
assert unsaved() == []

# one panel can't be saved: the others still are
label("A")
label("B", "panel-2")
label("C", "panel-3")
real = P.Store.save
P.Store.save = lambda self, panel, pid: real(self, panel, pid) if pid != "panel-2" else (_ for _ in ()).throw(PermissionError(13, "no"))
try:
    session.save_all({"id": "ship", "rev": session.rev})
    raise AssertionError("it should say that one failed")
except PermissionError:
    pass
P.Store.save = real
assert unsaved() == ["panel-2"] and store.load("panel-3")[0]["buttons"]["11"]["label"] == "C" and agrees()
session.save_all()
assert unsaved() == []
print("each panel has its own changes, undo and Save, and nothing ends up on the wrong panel")

# ================================================================ unsaved changes are kept for each panel
label("KEEP 1")
label("KEEP 3", "panel-3")
for doc in session.docs.values():
    if doc.keep_at is not None:
        doc.keep_at = 0.0
session.tick()
assert {f.name for f in store.drafts.glob("*")} == {"ship.json", "panel-3.json"}
session = open_editor(folder)
store = session.store
message = session.everything()["message"]
assert "unsaved changes from last time" in message and "(SHIP, PANEL 3)" in message, message
assert session.draft["buttons"]["11"]["label"] == "KEEP 1" and session.docs["panel-3"].draft["buttons"]["11"]["label"] == "KEEP 3"
assert unsaved() == ["ship", "panel-3"] and agrees() == "ship"
label("KEEP 2", "panel-2")
session.save_drafts()
assert len(list(store.drafts.glob("*"))) == 3
session.save_all()
assert list(store.drafts.glob("*")) == [], "and removed once they're saved"
# from the version before this one, with one panel and one draft
older = new_folder()
P._write(older / "panels" / "ship.json", start)
before = dict(start, name="BEFORE")
P._write(older / "draft.json", before)
moved = open_editor(older)
assert moved.draft == before and moved.saved == start and not (older / "draft.json").exists()
assert P.Store(older).draft_file("ship").exists() and moved.store.ids() == ["ship", "panel-2", "panel-3"]
P._write(older / "draft.json", start)
assert open_editor(older).draft == before and (older / "draft.json").exists(), "never replaces newer changes"
(older / "original" / "ship.json").write_text("{", encoding="utf-8")
broken = open_editor(older)
assert "started with couldn't be read" in broken.message and broken.draft == before and broken.everything()["original_colors"]
real, full_folder = P._write, new_folder()
P._write = lambda path, data: (_ for _ in ()).throw(OSError("the disk is full"))
full = open_editor(full_folder)
P._write = real
assert "the disk is full" in full.message and full.draft == start and full.everything()["id"] == "ship"
print("unsaved changes: kept for every panel, and brought over from the version with one panel")

# ================================================================ the switch
assert agrees() == "ship"
was = {pid: store.file(pid).read_bytes() for pid in store.ids()}


def put(position, ids, opened=None, was_=None):
    return session.set_switch({"position": position, "was": session.book.switch[position] if was_ is None else was_, "ids": ids,
                               "open": opened})


state = put("2", ["panel-3"], "panel-3")
assert state["switch"] == {"1": ["ship"], "2": ["panel-3"], "3": ["panel-3"]} and state["id"] == "panel-3" and state["position"] == "2"
assert agrees() == "panel-3" and unsaved() == [], "swapped straight away, without saving"
put("2", ["panel-2"], "panel-2")
put("1", ["ship", "panel-2", "panel-3"])
assert agrees() == "panel-2" and session.position == "2", "changing another position doesn't change what you're editing"
assert {pid: store.file(pid).read_bytes() for pid in store.ids()} == was, "and panels are never changed"
session.select({"open": "ship"})
put("1", ["panel-3", "ship"])
assert agrees() == "ship"
put("1", ["panel-3"])
assert agrees() == "panel-3", "if the one you're editing is taken off, you see what's left"
put("1", ["ship"], "ship")
for bad in ([], ["gone"], ["ship", "ship"], "ship", None, [5], ["ship"] * 11):
    refused(session.set_switch, {"position": "1", "was": ["ship"], "ids": bad})
for bad in (None, "4", 1, ["1"], {}):
    refused(session.set_switch, {"position": bad, "was": ["ship"], "ids": ["ship"]})
for bad in (None, [], ["panel-2"], "ship"):
    refused(session.set_switch, {"position": "1", "was": bad, "ids": ["panel-2"]}, "changed somewhere else", E.Conflict)
# a panel that was just put there on the MFD is never lost
mfd = Book(P.Store(folder))
session.book.EVERY_S = 999
session.book.poll(1e9)
mfd.put_here("1", "panel-3")
try:
    session.set_switch({"position": "1", "was": ["ship"], "ids": ["panel-2"]})
    raise AssertionError("it should have been refused")
except E.Conflict:
    pass
session.book.EVERY_S = session.book._next = 0.0
assert session.book.switch["1"] == ["panel-3"] == store.switch(store.ids())["1"] and agrees() == "panel-3", "and you see it"
label("MINE", "panel-2")
mfd.refresh()
mfd.put_here("3", "ship")
stamp = session.stamp
session.tick()
assert session.stamp > stamp and session.changes()["switch"]["3"] == ["ship"] and agrees() == "panel-3"
assert session.docs["panel-2"].draft["buttons"]["11"]["label"] == "MINE", "unsaved changes are kept"
mfd.refresh()
mfd.put_here("1", "ship")
mfd.put_here("3", "panel-3")
# a change on the MFD that's noticed while saving
session.tick()
label("X")
session.book.EVERY_S = 999
session.book.poll(1e9)
mfd.refresh()
mfd.put_here("1", "panel-2")
session.save({"id": "ship", "rev": session.docs["ship"].rev})
assert session.current == session.shown == "panel-2" and session.docs["ship"].draft == session.docs["ship"].saved
session.book.EVERY_S = session.book._next = 0.0
mfd.refresh()
mfd.put_here("1", "ship")
assert agrees() == "ship"
session.discard({"id": "panel-2"})
print("the switch: changes straight away, and never undoes a change just made on the MFD")

# ================================================================ adding panels
first = session.add_panel({"kind": "blank", "id": "ship"})
assert first["added"] == first["id"] == "panel-4" == agrees() and names() == ["SHIP", "PANEL 2", "PANEL 3", "PANEL 4"]
assert first["switch"] == {"1": ["ship"], "2": ["panel-2"], "3": ["panel-3"]} and P.is_blank(first["panel"]) and not first["unsaved"]
assert first["panel"]["colors"] == start["colors"] and session.book.place(session.position) is None
session.select({"open": "ship"})
change(lambda p: p.update(name="COMBAT MODE", colors=P.THEMES["Teal"]))
label("DRAFT")
copied = session.add_panel({"kind": "copy", "id": "ship", "position": "2", "instead": "panel-2"})
assert copied["panel"] == dict(session.docs["ship"].draft, name="COMBAT MOD 2") and copied["panel"]["buttons"]["11"]["label"] == "DRAFT"
assert copied["switch"]["2"] == ["panel-5"] and copied["position"] == "2" and agrees() == "panel-5", "a copy of what you see"
assert session.docs["ship"].draft != session.docs["ship"].saved, "and the first one still has its unsaved changes"
again = session.add_panel({"kind": "copy", "id": "ship", "position": "2"})
assert again["panel"]["name"] == "COMBAT MOD 3" and again["switch"]["2"] == ["panel-5", "panel-6"] and agrees() == "panel-6"
mine = session.add_panel({"kind": "original"})
assert mine["panel"] == dict(start, name="SHIP") and agrees() == "panel-7", "your original panel, with its keys"
mine = session.add_panel({"kind": "original"})
assert mine["panel"] == dict(start, name="SHIP 2")
usual = session.add_panel({"kind": "usual"})["panel"]
assert usual["buttons"] and all(not c for b in usual["buttons"].values() for c in P.combos(b)), "no keys"
blue = session.select({"open": "ship"}) and session.add_panel({"kind": "blank", "id": "ship"})
assert blue["panel"]["colors"] == P.THEMES["Teal"], "a blank one uses the colors of the panel you were on"
for bad in ({}, {"kind": "x"}, {"kind": None}, {"kind": ["blank"]}, {"kind": "blank", "position": "4"}, {"kind": "blank", "position": 1}):
    refused(session.add_panel, bad)
refused(session.add_panel, {"kind": "blank", "position": "1", "instead": "gone"}, "changed somewhere else", E.Conflict)
put("3", [p for p in store.ids()][:10])
refused(session.add_panel, {"kind": "blank", "position": "3"}, "10 panels at most")
put("3", ["panel-3"])
while len(store.ids()) < P.MAX_PANELS:
    session.add_panel({"kind": "blank"})
assert len(set(names())) == 30, "every name is different"
for kind in ("blank", "copy", "original", "usual"):
    refused(session.add_panel, {"kind": kind, "position": "1", "instead": "ship"}, "30 panels")
agrees()
print("adding panels: blank, a copy, your original, or the usual layout without keys")

# ================================================================ deleting them, and putting them back
for pid in store.ids()[8:]:
    session.delete_panel({"panel": pid})
assert len(session.changes()["deleted"]) == 10 and agrees()
session.select({"open": "ship"})
put("1", ["panel-4", "ship", "panel-5"], "ship")
put("2", ["panel-5", "panel-6"])
session.select({"open": "panel-5", "position": "1"})
label("UNSAVED", "panel-5")
draft = copy.deepcopy(session.docs["panel-5"].draft)
saved = store.file("panel-5").read_bytes()
gone = session.delete_panel({"panel": "panel-5"})
assert gone["switch"] == {"1": ["panel-4", "ship"], "2": ["panel-6"], "3": ["panel-3"]} and "panel-5" not in store.ids()
assert agrees() in ("panel-4", "ship") and gone["deleted"][0]["file"] == gone["file"] and (store.older / gone["file"]).read_bytes() == saved
opener = session.add_panel({"kind": "blank"})["added"]
assert opener != "panel-5"
change(lambda p: p["buttons"].update({"4": {"label": "GO", "open": "panel-5"}}))
assert "GO opens a panel that's been deleted." in [n["text"] for n in session.changes()["notes"]]
back = session.restore_panel({"file": gone["file"]})
assert back["added"] == "panel-5" == agrees() and back["panel"] == draft and back["unsaved"], "with its unsaved changes"
assert back["switch"] == {"1": ["panel-4", "ship", "panel-5"], "2": ["panel-5", "panel-6"], "3": ["panel-3"]}, "and back on the switch"
assert store.file("panel-5").read_bytes() == saved
session.select({"open": opener})
assert not any("deleted" in n["text"] for n in session.changes()["notes"])
refused(session.delete_panel, {"panel": "panel-3"}, "the only panel on position 3")
put("2", ["panel-3"])
refused(session.delete_panel, {"panel": "panel-3"}, "the only panel on position 2 and 3")
for bad in (None, "", "..", "deleted ship.json", gone["file"], 5, ["x"]):
    refused(session.restore_panel, {"file": bad})
gone = session.delete_panel({"panel": "panel-6"})["file"]
session = open_editor(folder)                  # after closing it, it goes back to the library only
store = session.store
assert session.changes()["deleted"][0]["file"] == gone
session.restore_panel({"file": gone})
assert agrees() == "panel-6" and not any("panel-6" in ids for ids in session.book.switch.values())
P.Store.delete, real = (lambda self, pid: (_ for _ in ()).throw(PermissionError(13, "no"))), P.Store.delete
try:
    session.delete_panel({"panel": "panel-6"})
    raise AssertionError("it should have failed")
except PermissionError:
    pass
P.Store.delete = real
assert agrees() == "panel-6"
print("deleting: kept with its unsaved changes, and it goes back where it was. A position is never left empty")

# ================================================================ colors or style on every panel
session.select({"open": "ship"})
change(lambda p: p.update(colors=P.THEMES["Teal"]))
change(lambda p: p["style"].update(marks=list(P.styles.CHOICES["marks"])[2]))
session.save_all()
label("EARLIER", "panel-2")
change(lambda p: p["colors"].update(fg=[10, 250, 20]))
others = {pid: copy.deepcopy(doc.draft) for pid, doc in session.docs.items() if pid != "ship"}
reply = session.use_everywhere({"id": "ship", "rev": session.rev, "what": "colors"})
assert reply["count"] == len(others) and all(d.draft["colors"]["fg"] == [10, 250, 20] for d in session.docs.values())
assert all(dict(session.docs[pid].draft, colors=0) == dict(p, colors=0) for pid, p in others.items()), "only their colors"
assert len(unsaved()) == len(session.docs) and agrees() == "ship", "and you still have to save them"
label("SINCE", "panel-3")
session.undo_everywhere()
assert all(session.docs[pid].draft == p for pid, p in others.items() if pid != "panel-3")
assert session.docs["panel-3"].draft["colors"]["fg"] == [10, 250, 20], "except one you've changed since"
assert session.docs["panel-3"].draft["buttons"]["11"]["label"] == "SINCE", "and that change is kept"
session.undo_everywhere()
assert session.docs["panel-2"].draft == others["panel-2"], "only once"
assert session.use_everywhere({"id": "ship", "rev": session.rev, "what": "style"})["count"] > 0
assert session.use_everywhere({"id": "ship", "rev": session.rev, "what": "style"})["count"] == 0
for bad in ("buttons", "name", None, ["colors"], "widgets"):
    refused(session.use_everywhere, {"id": "ship", "rev": session.rev, "what": bad})
refused(session.use_everywhere, {"id": "ship", "rev": 1, "what": "colors"}, kind=E.Conflict)
for pid in session.docs:
    session.discard({"id": pid})
print("colors and style: can be used on every panel, and undone together")

# ================================================================ a button Star Citizen reads itself
repair = next(k for k, b in start["buttons"].items() if b.get("in_game"))
session.select({"open": "panel-3"})
assert not any("Star Citizen reads" in n["text"] for n in session.changes()["notes"])
change(lambda p: p["buttons"].update({repair: {"label": "X", "keys": "f7"}}))
assert [n["where"] for n in session.changes()["notes"] if "Star Citizen reads" in n["text"]] == [f"button {repair}"]
session.discard()

# ================================================================ trying buttons that open a panel
session.select({"open": "ship", "position": "1"})
put("1", ["ship", "panel-4"])
change(lambda p: p["buttons"].update({"8": {"label": "TWO", "open": "panel-2"}, "9": {"label": "FOUR", "open": "panel-4"},
                                      "10": {"label": "GONE", "open": "panel-99"}, "7": {"label": "NONE", "open": ""}}))
preview = session.preview


def wait(secs=0.4):
    for _ in range(round(secs / 0.05)):
        preview.tick(0.05)


def press(key, secs=0.4):
    session.press({"button": key, "down": True})
    preview.tick(0.05)
    session.press({"button": key, "down": False})
    wait(secs)


wait()
press("8")
assert agrees() == "panel-2" and session.position == "1" and session.changes()["position"] == "1" and session.book.place("1") is None
assert preview.app.popup[1] == preview.name_of("panel-2") == "PANEL 2" and not preview.down
session.mfd_step({"by": 1})
wait()
assert agrees() == "ship" and preview.app.popup[1] == f"1 · {session.draft['name']}\n1 OF 2", "SYM goes back, as on the MFD"
press("9")
assert agrees() == "panel-4" and preview.app.popup[1] == f"1 · {session.draft['name']}\n2 OF 2"
session.mfd_step({"by": -1})
wait()
for key, text in (("10", "PANEL NOT FOUND"), ("7", "NO PANEL CHOSEN")):
    press(key)
    assert agrees() == "ship" and preview.app.popup[1] == text
assert not preview.sent, "nothing is sent"
assert preview.page.labels()[8][1] is False
change(lambda p: p["buttons"].update({"8": {"label": "HERE", "open": "ship"}}))
assert preview.page.labels()[8][1] is True, "it's lit on its own panel"
change(lambda p: p["buttons"].update({"8": {"label": "TWO", "open": "panel-2"}}))

# "Show it" says where it goes, without leaving the panel you're editing
for key, text, popup in (("8", "Pressed: it opens PANEL 2", "PANEL 2"), ("10", "Its panel has been deleted", "PANEL NOT FOUND"),
                         ("7", "It doesn't have a panel to open yet", "NO PANEL CHOSEN")):
    session.show({"button": key})
    preview.tick(0.1)
    seen = set()
    for _ in range(24):
        preview.tick(0.05)
        seen.add((preview.text, preview.app.popup and preview.app.popup[1]))
    assert (text, popup) in seen and agrees() == "ship", (key, seen)
assert "11" in session.docs["panel-2"].draft["buttons"]
session.show({"button": "11"})
preview.tick(0.1)
assert preview.demo == "11"
session.select({"open": "panel-2"})
assert preview.demo is None and preview.situation == "flying", "it stops when you change panels, even if that one has the same button"
session.select({"open": "ship", "position": "1"})

# what's on screen never carries over, and the first moment is ignored, as on the MFD
session.show({"situation": "flying"})
eject = next(k for k, b in start["buttons"].items() if b.get("confirm") is True)
hold = next(k for k, b in start["buttons"].items() if b.get("hold"))
menu = next(k for k, b in start["buttons"].items() if "choices" in b)
for key in (eject, menu):
    wait()
    press(key, 0.1)
    assert preview.page.prompting
    session.mfd_position({"position": "3"})
    assert not preview.page.prompting and preview.page.note[0] == "" and agrees() == "panel-3"
    for _ in range(60):
        preview.tick(0.05)
    assert not preview.sent
    session.mfd_position({"position": "1"})
wait()
session.press({"button": hold, "down": True})
for _ in range(16):
    preview.tick(0.05)
assert preview.keys.held
session.mfd_position({"position": "2"})
assert not preview.keys.held and not preview.down and preview.page.hold is None
session.press({"button": hold, "down": False})
session.mfd_position({"position": "1"})
count = preview.sent_count
gear = next(k for k, b in start["buttons"].items() if b.get("state") == "gear")
change(lambda p: p["buttons"].update({gear: start["buttons"][gear]}))          # (earlier tests changed it)
session.press({"button": gear, "down": True})
session.press({"button": gear, "down": False})
assert preview.sent_count == count, "too soon"
for _ in range(8):
    preview.tick(0.05)
press(gear)
assert preview.sent_count == count + 1 and preview.ship.gear == "DEPLOYING"
session.mfd_position({"position": "2"})
assert preview.ship.gear == "DEPLOYING", "the made-up ship stays as it is"
session.mfd_position({"position": "1"})
session.show({"situation": "second_press"})
session.mfd_position({"position": "3"})
assert preview.situation == "flying", "a blank panel can't show that"
for bad in ({}, {"position": "4"}, {"position": 2}, {"position": None}, {"position": ["1"]}):
    assert session.mfd_position(bad) == {} and agrees() == "panel-3"
for bad in ({}, {"by": 2}, {"by": 0}, {"by": True}, {"by": "1"}, {"by": None}, {"by": 1.0}):
    assert session.mfd_step(bad) == {} and agrees() == "panel-3"
session.select({"open": "ship", "position": "1"})

# switching panels leaves nothing behind: the picture is the same as before
session.show({"situation": "flying"})
for _ in range(60):
    preview.tick(0.05)
preview.draw()
picture = preview.frame
for pid in store.ids():
    session.select({"open": pid})
    for _ in range(3):
        preview.tick(0.05)
session.select({"open": "ship", "position": "1"})
session.show({"situation": "flying"})
for _ in range(60):
    preview.tick(0.05)
preview.draw()
assert preview.frame == picture
print("trying buttons that open a panel: works as it does on the MFD, and Show it never leaves your panel")

# ================================================================ files changed outside the editor
session.discard()
session.tick()
store.save(dict(store.load("ship")[0], name="OUTSIDE"))
session.tick()
assert session.draft["name"] == "OUTSIDE" and unsaved() == [] and agrees() == "ship"
change(lambda p: p.update(name="MINE"))
time.sleep(0.02)
store.save(dict(store.load("ship")[0], name="AGAIN"))
session.tick()
assert session.draft["name"] == "MINE" and session.saved["name"] == "AGAIN" and unsaved() == ["ship"], "your changes are kept"
store.file("panel-2").unlink()
session.tick()
assert "panel-2" not in session.docs and agrees() == "ship" and session.book.switch["2"]
P._write(store.file("from-a-friend"), P.blank("FRIEND", start))
session.tick()
assert session.docs["from-a-friend"].draft["name"] == "FRIEND" and agrees()
store.file("from-a-friend").write_text("{", encoding="utf-8")
session.tick()
assert session.docs["from-a-friend"].draft["name"] == "FRIEND", "one that can't be read any more is kept as it was"
store.file("from-a-friend").unlink()
session.tick()
agrees()
print("files changed outside the editor: used straight away, and your unsaved changes are kept")

# ================================================================ over HTTP, and Show on MFD
folder = new_folder()
editor = E.Editor(open_editor(folder))
session, store = editor.session, editor.session.store
results = {}


def ask(path, body=None, mfd=False):
    c = http.client.HTTPConnection("127.0.0.1", editor.port, timeout=10)
    headers = {"X-Editor-Key": editor.key, "Content-Type": "application/json", **({"X-From": "mfd"} if mfd else {})}
    c.request("GET" if body is None else "POST", path, None if body is None else json.dumps(body), headers)
    r = c.getresponse()
    data, status = r.read(), r.getheader("X-Status")
    c.close()
    return r.status, json.loads(status) if status else json.loads(data) if data and not path.startswith("/api/mfd/pic") else None


def over_http():
    for path, body in (("/api/mfd/position", {"position": "2"}), ("/api/mfd/step", {"by": 1})):
        assert ask(path, body, mfd=True) == (200, {})
    assert ask("/api/changes")[1]["position"] == "1", "the MFD's switch does nothing here unless the preview is on it"
    state = ask("/api/state")[1]
    status = ask("/api/frame?after=-1")[1]
    assert status["stamp"] == state["stamp"]
    threading.Thread(target=ask, args=("/api/mfd/picture?have=-1&blocked=", None, True), daemon=True).start()
    time.sleep(0.2)
    assert ask("/api/mfd/show", {"on": True})[1] == {"mfd": "showing"}
    ask("/api/mfd/position", {"position": "2"}, True)
    new = ask("/api/changes")[1]
    assert new["position"] == "2" and new["id"] == "panel-2" and new["stamp"] > state["stamp"]
    end = time.monotonic() + 3
    while ask("/api/frame?after=-1")[1]["stamp"] != new["stamp"]:
        assert time.monotonic() < end, "the page finds out"
        time.sleep(0.05)
    ask("/api/mfd/show", {"on": False})
    code, reply = ask("/api/library/add", {"kind": "copy", "id": "ship", "position": "3", "instead": "panel-3"})
    assert code == 200 and reply["added"] == "panel-4" and reply["switch"]["3"] == ["panel-4"]
    code, reply = ask("/api/switch", {"position": "3", "was": ["panel-3"], "ids": ["ship"]})
    assert code == 409 and "switch was just changed" in reply["error"]
    code, reply = ask("/api/switch", {"position": "3", "was": ["panel-4"], "ids": ["panel-3"], "open": "panel-3"})
    assert code == 200 and reply["id"] == "panel-3"
    code, reply = ask("/api/library/delete", {"panel": "panel-4"})
    assert code == 200 and ask("/api/library/restore", {"file": reply["file"]})[1]["id"] == "panel-4"
    code, reply = ask("/api/library/delete", {"panel": "ship"})
    assert code == 422 and "only panel on position 1" in reply["error"]
    assert ask("/api/select", {"open": "ship"})[1]["id"] == "ship" and ask("/api/select", {"open": "nope"})[0] == 409
    state = ask("/api/changes")[1]
    assert ask("/api/save-all", {"id": "ship", "rev": state["rev"]})[0] == 200
    assert ask("/api/everywhere", {"id": "ship", "rev": state["rev"], "what": "colors"})[1]["count"] == 0
    assert ask("/api/everywhere/undo", {})[0] == 200
    assert ask("/api/original", {})[0] == 404
    for path in ("/api/select", "/api/switch", "/api/library/add", "/api/library/delete", "/api/library/restore", "/api/everywhere"):
        assert ask(path, {})[0] in (409, 422), path


def when_nothing_moves():
    """Nothing moves on an empty panel, so the page waits a long time for each picture. A change must still show
    straight away, however long it's been waiting."""
    ask("/api/select", {"open": "panel-2"})
    ask("/api/show", {"situation": "flying"})
    time.sleep(E.MFD_GONE_S + 0.5)            # until it can tell that the made-up MFD app above has gone
    usual_wait = E.WAIT_S
    for wait_s in (0.2, E.WATCHED_S + 2.0):
        c = http.client.HTTPConnection("127.0.0.1", editor.port, timeout=20)

        def frame(after):
            c.request("GET", f"/api/frame?after={after}", None, {"X-Editor-Key": editor.key})
            r = c.getresponse()
            r.read()
            return r.status, int(r.getheader("X-No") or -1), json.loads(r.getheader("X-Status") or "{}")

        no, E.WAIT_S = frame(-1)[1], 2.0
        while (new := frame(no))[0] == 200:          # until nothing is moving any more
            no = new[1]
        E.WAIT_S = usual_wait
        got = {}

        def wait_for_it():
            got["reply"] = frame(no)
            got["at"] = time.monotonic()

        waiting = threading.Thread(target=wait_for_it, daemon=True)
        waiting.start()
        time.sleep(wait_s)
        assert "at" not in got, "nothing has changed yet"
        state = ask("/api/changes")[1]
        new = dict(state["panel"], name=f"WAIT {round(wait_s)}")
        changed = time.monotonic()
        assert ask("/api/panel", {"id": "panel-2", "rev": state["rev"], "panel": new})[0] == 200
        waiting.join(15)
        assert got["reply"][0] == 200 and got["at"] - changed < 0.5, f"it took {got['at'] - changed:.1f} s after waiting {wait_s} s"
        c.close()
    ask("/api/discard", {"id": "panel-2"})
    ask("/api/select", {"open": "ship"})


def in_background():
    try:
        over_http()
        when_nothing_moves()
        results["ok"] = True
    except BaseException as e:
        results["error"] = e
    finally:
        editor.stop()


threading.Thread(target=in_background, daemon=True).start()
editor.run()
if "error" in results:
    raise results["error"]
assert results.get("ok") and store.switch(store.ids()) == {"1": ["ship"], "2": ["panel-2"], "3": ["panel-3"]}
assert store.load("ship")[0] == start, "your panel is exactly as it was"
print("when nothing moves on the screen, changes still show straight away")
print("Show on MFD: its switch and SYM choose the panel, but only while the preview is on it")
print("ALL OK")
