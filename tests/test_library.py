"""Your library of panels and the switch: the first run, saving, deleting, broken files, and two programs changing things
at the same time. Uses temporary folders only."""
import copy
import json
import os
import pathlib
import random
import subprocess
import sys
import tempfile
import threading
import time

APP = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(APP))
from scmfd import config, layout, panel as P  # noqa: E402
from scmfd.book import Book  # noqa: E402

if "--writer" in sys.argv:          # a second program, for the test at the end
    store, name = P.Store(sys.argv[2]), sys.argv[3]
    for k in range(60):
        panel = copy.deepcopy(store.read(store.path))
        panel["name"] = f"{name} {k}"
        store.save(panel)
        store.save_switch({"1": ["ship"], "2": ["panel-2", "ship"][: 1 + k % 2], "3": ["panel-3"]}, store.ids())
    sys.exit(0)

tmp = tempfile.TemporaryDirectory()
count = 0


def new_store(original=True):
    global count
    count += 1
    store = P.Store(pathlib.Path(tmp.name) / f"setup {count}")
    if original:
        P._write(store.original_path, mine)
    return store


def files(store):
    return {str(f.relative_to(store.folder)): f.read_bytes() for f in sorted(store.folder.rglob("*")) if f.is_file()}


def refused(work, *args):
    try:
        work(*args)
    except P.PanelError as e:
        return str(e)
    raise AssertionError("this should have been refused")


def panel(name, **buttons):
    return P.clean({"format": 1, "name": name, "buttons": {k.strip("_"): v for k, v in buttons.items()}})


mine = P.starter()
mine["name"] = "SHIP"
mine["buttons"]["11"]["keys"] = "n"
mine["colors"]["fg"] = [1, 200, 30]
mine["style"]["marks"] = next(k for k in P.styles.CHOICES["marks"] if k != mine["style"]["marks"])
mine = P.clean(mine)

# ================================================================ the first run
store = new_store()
store.set_up()
assert store.ids() == ["ship", "panel-2", "panel-3"], "your panel, and two blank ones"
assert store.read(store.path) == mine == store.original(), "your panel is exactly as it was"
for pid, name in (("panel-2", "PANEL 2"), ("panel-3", "PANEL 3")):
    p = store.read(store.file(pid))
    assert p["name"] == name and P.is_blank(p) and not p["buttons"] and p["groups"] == []
    assert p["colors"] == mine["colors"] and p["style"] == mine["style"], "in the same colors and style"
    assert p["widgets"] == {area: [] for area in layout.AREAS} and P.check(p) == [], "and nothing to point out"
assert not P.is_blank(mine)
assert store.switch(store.ids()) == {"1": ["ship"], "2": ["panel-2"], "3": ["panel-3"]}
assert json.loads(store.switch_path.read_text()) == {"format": 1, "positions": {"1": ["ship"], "2": ["panel-2"], "3": ["panel-3"]}}
before = files(store)
store.set_up()
assert files(store) == before, "doing it again changes nothing"

store = new_store()                 # a panel saved before there was a library
P._write(store.path, panel("OLDER", _4={"label": "A", "keys": "f1"}))
before = store.path.read_bytes()
store.set_up()
assert store.path.read_bytes() == before and not store.older.exists() and store.load()[0]["name"] == "OLDER"
store = new_store(original=False)    # someone else's new setup
store.set_up()
first = store.load()[0]
assert first == P.example() and any(c for b in first["buttons"].values() for c in P.combos(b)), "the example panel, keys and all"
assert all(P.is_blank(store.load(pid)[0]) for pid in ("panel-2", "panel-3"))
store = new_store()                  # an unreadable panel is left alone
store.panels.mkdir(parents=True)
store.path.write_bytes(b"{broken")
store.set_up()
assert store.path.read_bytes() == b"{broken" and store.load()[0] == mine
store = new_store()                  # deleted panels don't come back
store.set_up()
store.delete("panel-2")
store.set_up()
assert store.ids() == ["ship", "panel-3"]
store = new_store()                  # the disk is full: it still works, with your panel
real_write = P._write
P._write = lambda path, data: (_ for _ in ()).throw(OSError("the disk is full"))
real_config, P.load_config = P.load_config, lambda write_back=True: config._merge(config.DEFAULTS, {})
real_save, P.save_config = P.save_config, lambda cfg: None
cfg = P.load_settings(store)
book = Book(store)
P._write, P.load_config, P.save_config = real_write, real_config, real_save
assert cfg["sc_keys"]["buttons"] == mine["buttons"] and cfg["ship_page"]["name"] == "SHIP"
assert book.panels == {"ship": mine} and [book.at(p) for p in "123"] == ["ship"] * 3 and not store.panels.exists()
print("first run: your panel on 1, blank ones on 2 and 3, and nothing that's already there ever changes")

# ================================================================ ids, adding, saving and deleting
for bad in ("", "..", "../ship", "a/b", "a\\b", "Ship", "ship.json", "a b", "x" * 25, "con", "nul", "com1", "lpt9", "é", "ship\n", None, 5,
            ["ship"], "C:x", "*", "$x"):
    assert not P.is_id(bad), bad
    refused(new_store().file, bad)
    refused(new_store().draft_file, bad)
for good in ("ship", "panel-2", "panel-123456", "a", "console"):
    assert P.is_id(good), good

store = new_store()
store.set_up()
mining = panel("MINING", _5={"label": "LASER", "keys": "m"})
pid = store.add(mining)
assert pid == "panel-4" and store.load(pid) == (mining, "")
assert store.add(mining) == "panel-5" and store.ids() == ["ship", "panel-2", "panel-3", "panel-4", "panel-5"]
kept = store.delete("panel-5")
assert store.ids()[-1] == "panel-4" and store.add(mining) == "panel-6", "a deleted panel's id is never used for another one"
assert [(d["file"], d["name"]) for d in store.deleted()] == [(kept, "MINING")]
assert time.strptime(store.deleted()[0]["when"], "%Y-%m-%d %H:%M:%S")
assert store.restore(kept) == "panel-5" and store.deleted() == [] and store.load("panel-5") == (mining, "")
kept = store.delete("panel-5")
P._write(store.file("panel-5"), panel("OTHER"))
pid = store.restore(kept)
assert pid == "panel-7" and store.load("panel-5")[0]["name"] == "OTHER" and store.load(pid)[0] == mining, "nothing is replaced"
draft = store.draft_file("panel-9")
P._write(draft, mining)
assert store.add(mining) == "panel-10", "a leftover draft keeps its id too"
for bad in ("..\\ship.json", "../panels/ship.json", "ship.json", "deleted ship.json", "deleted ../x 2026-12-01 10-00-00.json", "", None, 3,
            "deleted ship 2026-12-01 10-00-00.json", "deleted ship 2026-12-01 10-00-00.json\n"):
    refused(store.restore, bad)
refused(store.delete, "panel-99")
for k in range(3):                   # three in the same second
    store.delete(store.add(panel(f"D{k}")))
assert [d["name"] for d in store.deleted()][:3] == ["D2", "D1", "D0"], "newest first"
(store.older / "deleted junk 2030-01-01 00-00-00.json").write_text("{", encoding="utf-8")
(store.older / "deleted.json").write_text("{}", encoding="utf-8")
assert [d["name"] for d in store.deleted()][:3] == ["D2", "D1", "D0"] and len(store.deleted(2)) == 2, "unreadable ones are skipped"

store = new_store()
store.set_up()
while len(store.ids()) < P.MAX_PANELS:
    store.add(mining)
kept = store.delete("panel-9")
assert store.ids()[1:] == sorted(store.ids()[1:], key=lambda i: int(i[6:])), "10 comes after 9"
store.add(mining)
before = files(store)
assert "30" in refused(store.add, mining) and "30" in refused(store.restore, kept)
assert files(store) == before and P.MAX_PANELS == 30

store = new_store()
store.set_up()
a, b = store.add(panel("A0")), store.add(panel("B0"))
for k in range(1, 26):
    store.save(panel(f"A{k}"), a)
store.save(panel("B1"), b)
store.save(dict(mine, name="X"))
assert [store.read(f)["name"] for f in store._versions(a)] == [f"A{k}" for k in range(5, 25)], "each panel keeps its own 20"
order, oldest = [f.name for f in store._versions(a)], min(f.stat().st_mtime_ns for f in store._versions(a))
for f in store._versions(a):
    os.utime(f, ns=(oldest, oldest))            # a disk that only keeps time to the second: they all look as old
assert [f.name for f in store._versions(a)] == order, "the order is in their names, so it can't be mixed up"
assert len({P._made(name)[0] for name in order}) <= 3 and len({P._made(name) for name in order}) == 20, "(made in the same second or two)"
assert P._made("ship 2026-12-01 18-00-00.json") == ("2026-12-01 18-00-00", 1) and P._made("ship 2026-12-01 18-00-00 12.json")[1] == 12
assert P._made("unreadable ship 2026-12-01 18-00-00 3.json") == ("2026-12-01 18-00-00", 3) and P._made("ship.json") == ("", 0)
assert [store.read(f)["name"] for f in store._versions(b)] == ["B0"] and [store.read(f) for f in store._versions("ship")] == [mine]
assert store._versions("panel") == []
assert not list(store.folder.rglob("*.tmp"))
print("library: up to 30 panels, each with its last 20 versions. Deleted ones can be put back, and ids are never reused")

# ================================================================ files that can't be read
store.file(a).write_bytes(b"\xff\xfe broken")
loaded, message = store.load(a)
assert loaded["name"] == "A24" and "unreadable" in message and "the version saved before it" in message
kept = list(store.older.glob(f"unreadable {a} *.json"))
assert len(kept) == 1 and kept[0].read_bytes() == b"\xff\xfe broken" and kept[0].name in message
store.load(a)
assert len(list(store.older.glob("unreadable *.json"))) == 1, "it's only kept once"
store._versions(a)[-1].write_text("{", encoding="utf-8")
assert store.load(a)[0]["name"] == "A23", "older versions can be broken too"
lone = store.add(panel("LONE"))
store.file(lone).write_text("[]", encoding="utf-8")
loaded, message = store.load(lone)
assert loaded is None and "isn't in your library" in message and store.file(lone).exists(), "it's never deleted"
store.path.write_text("", encoding="utf-8")
for f in store._versions("ship"):
    f.write_text("", encoding="utf-8")
assert store.load()[0] == mine and "started with" in store.load()[1]
library, problems = store.library()
assert list(library) == ["ship", "panel-2", "panel-3", a, b] and len(problems) == 3 and lone not in library
(store.panels / "Not A Panel.json").write_text("{}", encoding="utf-8")
(store.panels / "notes.txt").write_text("hi", encoding="utf-8")
assert list(store.library()[0]) == list(library), "other files are ignored"
empty = new_store()
assert empty.library() == ({"ship": mine}, []) and empty.switch(["ship"]) == {p: ["ship"] for p in "123"}, "there's always a panel"
print("broken files: kept, and the newest good version is used")

# ================================================================ the switch
ids = ["ship", "panel-2", "panel-3", "panel-4"]
tidy = P.Store.tidy_switch
usual = {"1": ["ship"], "2": ["panel-2"], "3": ["panel-3"]}
for junk in (None, [], "x", 5, {}, {"positions": None}, {"positions": []}, {"positions": {"1": "ship"}}, {"positions": {"1": [None, 5, {}]}},
             {"positions": {"9": ["ship"]}}, {"positions": {"1": {"ship": 1}}}):
    assert tidy(junk, ids) == usual, junk
assert tidy({"positions": {"1": ["panel-4", "gone", "ship", "panel-4"], "2": ["gone"], "3": ["ship"]}}, ids) == \
    {"1": ["panel-4", "ship"], "2": ["panel-2"], "3": ["ship"]}
assert tidy({"positions": {"1": ["panel-2"]}}, ["panel-2", "panel-9"]) == {"1": ["panel-2"], "2": ["panel-9"], "3": ["panel-2"]}
assert tidy(None, ["panel-7"]) == {p: ["panel-7"] for p in "123"}
assert tidy({"positions": {"1": [f"p{n}" for n in range(20)]}}, [f"p{n}" for n in range(20)])["1"] == [f"p{n}" for n in range(10)]
rng = random.Random(4)
for _ in range(3000):
    data = {"positions": {rng.choice("1234"): rng.choice([[rng.choice([*ids, "x", None, 3]) for _ in range(rng.randrange(6))], "x", None])
                          for _ in range(rng.randrange(5))}}
    have = rng.sample(ids, rng.randrange(1, 5))
    out = tidy(data, have)
    assert list(out) == ["1", "2", "3"]
    assert all(out[p] and len(set(out[p])) == len(out[p]) and set(out[p]) <= set(have) for p in out), (data, out)
    assert tidy({"positions": out}, have) == out

store = new_store()
store.set_up()
four = store.add(mining)
assert store.save_switch({"3": ["ship"], "1": [four, "ship"], "2": ["panel-2"]}, store.ids()) == store.switch(store.ids())
before = store.switch_path.read_bytes()
for bad in (None, [], {}, {"1": ["ship"], "2": ["ship"]}, {**usual, "4": ["ship"]}, {**usual, "1": []}, {**usual, "1": ["gone"]},
            {**usual, "1": ["ship", "ship"]}, {**usual, "1": "ship"}, {**usual, "1": [5]}, {**usual, "1": [["ship"]]},
            {**usual, "1": None}, {**usual, "1": ["ship"] * 11}):
    refused(store.save_switch, bad, store.ids())
many = [f"p{n}" for n in range(11)]
assert "10 panels at most" in refused(store.save_switch, {**usual, "1": many}, [*store.ids(), *many])
assert store.switch_path.read_bytes() == before
store.switch_path.write_text("{broken", encoding="utf-8")
assert store.switch(store.ids()) == usual and len(list(store.older.glob("unreadable switch *.json"))) == 1
store.set_up()
assert store.switch_path.read_text(encoding="utf-8") == "{broken", "an unreadable switch doesn't start everything again"
print("the switch: every position always has a panel from your library, and anything that isn't right is refused")


# ================================================================ Book: what's showing
def save(store, pid, name):
    time.sleep(0.02)
    store.save(panel(name), pid)


store = new_store()
store.set_up()
four, five = store.add(mining), store.add(panel("COMBAT"))
book = Book(store)
assert list(book.panels) == ["ship", "panel-2", "panel-3", four, five] and book.current == {"1": "ship", "2": "panel-2", "3": "panel-3"}
assert [book.at(p) for p in "123"] == ["ship", "panel-2", "panel-3"] and book.place("1") == (1, 1)
assert book.step("1", +1) == book.step("1", -1) == "ship", "with one panel, SYM stays on it"
book.open("1", four)
assert book.at("1") == four and book.place("1") is None and book.current["1"] == "ship", "opened for now"
assert book.step("1", +1) == "ship" and book.visiting is None, "SYM goes back first"
book.open("1", four)
assert book.go("2") == "panel-2" and book.at("2") == "panel-2" and book.at("1") == "ship", "so does the switch"

store.save_switch({"1": ["ship", four, five], "2": ["panel-2"], "3": ["panel-3"]}, store.ids())
book._next = 0.0
assert book.poll(100.0) and book.switch["1"] == ["ship", four, five] and book.at("1") == "ship"
assert [book.step("1", +1) for _ in range(4)] == [four, five, "ship", four] and book.place("1") == (2, 3)
assert [book.step("1", -1) for _ in range(3)] == ["ship", five, four], "both ways, all the way around"
here = book.current["1"]
book.open("1", "panel-2")
assert book.at("1") == "panel-2" and book.step("1", +1) == here == book.at("1"), "after opening one, it goes back and doesn't move on"
book.open("1", five)
assert book.at("1") == five and book.place("1") == (3, 3) and book.visiting is None, "opening one on this position moves to it"
again = Book(store, dict(book.current))
assert again.current == book.current == {"1": five, "2": "panel-2", "3": "panel-3"}, "remembered next time"
for junk in (None, [], "x", {"1": "gone"}, {"1": None}, {"1": ["ship"]}, {"1": "panel-2"}, {"7": "ship"}):
    assert Book(store, junk).current["1"] == "ship", junk

# only as often as it should look, and only when something really changed
assert not book.poll(100.2) and not book.poll(100.6)
save(store, five, "COMBAT 2")
assert not book.poll(100.9), "not yet"
assert book.poll(101.2) and book.panels[five]["name"] == "COMBAT 2" and not book.poll(102.0)
os.utime(store.file(five), ns=(1, 1))
assert not book.poll(103.0), "saved again without any changes"
# two saves so close together that Windows gives them the same time, and the same size as well
watching = Book(store)                   # (another program watching the same files, so the times here don't matter)
save(store, five, "COMBAT 3")
assert watching.poll(200.0) and watching.panels[five]["name"] == "COMBAT 3"
when = store.file(five).stat().st_mtime_ns
save(store, five, "COMBAT 4")
os.utime(store.file(five), ns=(when, when))
assert store.file(five).stat().st_mtime_ns == when and watching.poll(201.0) and watching.panels[five]["name"] == "COMBAT 4",     "it's a different file on the disk, so the change is still noticed"
save(store, five, "COMBAT 2")
assert watching.poll(202.0) and watching.panels[five]["name"] == "COMBAT 2"
assert not book.poll(103.5) and book.panels[five]["name"] == "COMBAT 2", "(back as it was, so for the first one nothing has changed)"

# swapping, removing and deleting what's showing
book.open("1", four)
store.save_switch({"1": ["ship", "panel-3", five], "2": ["panel-2"], "3": ["panel-3"]}, store.ids())
assert book.poll(104.0) and book.at("1") == "panel-3", "if it's swapped, you see the one that took its place"
store.save_switch({"1": ["ship"], "2": ["panel-2"], "3": ["panel-3"]}, store.ids())
assert book.poll(105.0) and book.at("1") == "ship"
book.open("1", four)
store.save_switch({"1": ["ship"], "2": [five], "3": ["panel-3"]}, store.ids())
assert book.poll(106.0) and book.at("1") == four and book.at("2") == four, "one you opened stays open"
store.delete(four)
assert book.poll(107.0) and book.visiting is None and book.at("1") == "ship" and four not in book.panels
store.save_switch({"1": ["ship"], "2": [five], "3": ["panel-3"]}, store.ids())
store.delete(five)
assert book.poll(108.0) and book.switch["2"] == ["panel-2"] and book.at("2") == "panel-2"

# a broken or busy file never takes away the panel that's showing
save(store, "ship", "GOOD")
assert book.poll(108.6)
good = copy.deepcopy(book.panels["ship"])
assert good["name"] == "GOOD" != store.read(store._versions("ship")[-1])["name"]
store.path.write_text("{half", encoding="utf-8")
assert not book.poll(109.2) and book.panels["ship"] == good and book.at("1") == "ship"
assert not book.poll(110.0)
save(store, "ship", "FIXED")
assert book.poll(111.0) and book.panels["ship"]["name"] == "FIXED"
real, tries = store.read, []


def busy(path):
    tries.append(path)
    raise PermissionError("another program is using it")


save(store, "panel-3", "LATER")
store.read = busy
assert not book.poll(112.0) and book.panels["panel-3"]["name"] == "PANEL 3"
assert not book.poll(113.0) and len(tries) == 2, "it keeps trying"
store.read = real
assert book.poll(114.0) and book.panels["panel-3"]["name"] == "LATER", "and gets the change in the end"
real_switch = store.switch
store.save_switch({"1": ["ship", "panel-2"], "2": ["panel-2"], "3": ["panel-3"]}, store.ids())


def busy_switch(ids):
    raise PermissionError("busy")


store.switch = busy_switch
assert not book.poll(115.0) and book.switch["1"] == ["ship"]
store.switch = real_switch
assert book.poll(116.0) and book.switch["1"] == ["ship", "panel-2"]
for f in store.panels.glob("*.json"):
    f.unlink()
have = book.panels, book.switch
assert not book.poll(117.0) and (book.panels, book.switch) == have, "if every file disappears, it keeps what it has"
assert Book(store).panels == {"ship": mine}, "and there's always at least one"
print("what's showing: follows every change, remembers each position, and a broken file never takes a panel away")

# ================================================================ Book: putting a panel on a position
store = new_store()
store.set_up()
four, five = store.add(mining), store.add(panel("COMBAT"))
book = Book(store)
panels_before = {pid: store.file(pid).read_bytes() for pid in store.ids()}
book.put_here("2", four)
assert book.at("2") == four and book.switch["2"] == [four] == store.switch(store.ids())["2"]
assert {pid: store.file(pid).read_bytes() for pid in store.ids()} == panels_before, "no panel is changed or deleted"
book.put_here("2", "panel-2")
assert store.switch(store.ids()) == usual, "and swapped back"
store.save_switch({"1": ["ship", five], "2": ["panel-2"], "3": ["panel-3"]}, store.ids())       # the editor, just now
book.put_here("1", four)
assert store.switch(store.ids())["1"] == [four, five], "it starts from the newest version, and only replaces the one showing"
before = store.switch_path.stat().st_mtime_ns
book.put_here("1", five)
assert book.at("1") == five and store.switch(store.ids())["1"] == [four, five] and store.switch_path.stat().st_mtime_ns == before
book.open("1", "panel-2")
book.put_here("1", "ship")
assert book.at("1") == "ship" and book.visiting is None and store.switch(store.ids())["1"] == [four, "ship"]
assert not book.poll(1e9), "its own change isn't news"
store.delete(five)
was = store.switch_path.read_bytes()
refused_text = ""
try:
    book.put_here("3", five)
except ValueError as e:
    refused_text = str(e)
assert "isn't in your library" in refused_text and store.switch_path.read_bytes() == was
real_write = P._write


def full(path, data):
    raise OSError("the disk is full")


P._write = full
try:
    book.put_here("3", "ship")
    raise AssertionError("it should have failed")
except OSError:
    pass
P._write = real_write
assert book.at("3") == "panel-3" and book.switch["3"] == ["panel-3"] and store.switch_path.read_bytes() == was, "nothing changes"
print("putting a panel on a position: saved straight away, from the newest version, and panels are never changed")

# ================================================================ another program is using the same files
store = new_store()
store.set_up()
for k in range(P.KEEP_OLDER):
    store.save(dict(mine, name=f"V{k}"))
real_versions, real_replace, real_read = P.Store._versions, pathlib.Path.replace, pathlib.Path.read_bytes
tries = []


def already_gone(self, pid):
    found = real_versions(self, pid)
    if len(found) > P.KEEP_OLDER:
        found[0].unlink()           # another program removes it first
        tries.append(found[0])
    return found


P.Store._versions = already_gone
store.save(dict(mine, name="SAVED"))
assert tries and store.read(store.path)["name"] == "SAVED", "a version that's already gone doesn't stop a save"
P.Store._versions = real_versions
store.save(dict(mine, name="SAVED 1"))
with open(real_versions(store, "ship")[0], "rb"):       # in use, so Windows won't let it be removed
    store.save(dict(mine, name="SAVED 2"))
    assert store.read(store.path)["name"] == "SAVED 2" and len(store._versions("ship")) == P.KEEP_OLDER + 1
store.save(dict(mine, name="SAVED 3"))
assert len(store._versions("ship")) == P.KEEP_OLDER, "it's removed next time"


def slow(real, name):
    """Fails twice first, as if another program is using the file."""
    left = [2]

    def work(self, *args):
        if self == store.path if name == "read" else self.suffix == ".tmp":
            if left[0]:
                left[0] -= 1
                tries.append(name)
                raise PermissionError("in use")
        return real(self, *args)
    return work


tries.clear()
pathlib.Path.read_bytes = slow(real_read, "read")
pathlib.Path.replace = slow(real_replace, "replace")
store.save(dict(mine, name="SAVED 4"))
pathlib.Path.read_bytes, pathlib.Path.replace = real_read, real_replace
assert tries == ["read", "read", "replace", "replace"] and store.read(store.path)["name"] == "SAVED 4", "it tries again"
assert store.read(store._versions("ship")[-1])["name"] == "SAVED 3"

names, start = [], threading.Barrier(8)


def keep(n):
    start.wait()
    for k in range(10):
        names.append((n, k, store._keep("same name", lambda new: P._write_new(new, b"%d %d" % (n, k)))))


threads = [threading.Thread(target=keep, args=(n,)) for n in range(8)]
[t.start() for t in threads]
[t.join() for t in threads]
assert len({name for _, _, name in names}) == 80, "every copy gets its own name"
assert all((store.older / name).read_bytes() == b"%d %d" % (n, k) for n, k, name in names), "and none is replaced"
print("files in use: it tries again, and clearing old versions never stops a save")

# ================================================================ two programs at once
store = new_store()
store.set_up()
book, problems, done = Book(store), [], threading.Event()


def watch():
    t = 0.0
    while not done.is_set():
        t += 1.0
        try:
            book.poll(t)
            if not book.panels["ship"]["buttons"]:
                problems.append("lost its buttons")
            if any(not book.switch[p] for p in "123"):
                problems.append("empty position")
        except Exception as e:
            problems.append(repr(e))


watcher = threading.Thread(target=watch)
watcher.start()
writers = [subprocess.Popen([sys.executable, __file__, "--writer", str(store.folder), name], stderr=subprocess.PIPE)
           for name in ("A", "B")]
for w in writers:
    err = w.communicate(timeout=120)[1]
    if w.returncode:
        problems.append(err.decode("utf-8", "replace")[-600:])
done.set()
watcher.join()
assert not problems, problems[:3]
assert store.read(store.path)["buttons"] == mine["buttons"] and set(store.switch(store.ids())) == {"1", "2", "3"}
assert not list(store.folder.rglob("*.tmp")) and not list(store.older.glob("unreadable*")), "never half written"
print("two programs saving the same files at once: never broken, and always readable")

# Windows sometimes says "permission denied", not "it's already there", about a name another program is making or
# removing at that moment. The next name is used. A folder that really can't be written to still fails.
store = new_store()
tried = []


def busy_twice(path):
    tried.append(path.name)
    if len(tried) <= 2:
        raise PermissionError(13, "Permission denied")
    path.write_bytes(b"{}")


kept = store._keep("ship", busy_twice)
assert len(tried) == 3 and kept == tried[-1] and kept.endswith(" 3.json") and (store.older / kept).exists(), tried
tried.clear()


def never_allowed(path):
    tried.append(path.name)
    raise PermissionError(13, "Permission denied")


try:
    store._keep("ship", never_allowed)
    raise AssertionError("a folder that can't be written to is an error")
except PermissionError:
    assert 5 < len(tried) < 40, len(tried)
print("a name that's busy for a moment: the next one is used, and a folder that can't be written to is still an error")
print("ALL OK")
