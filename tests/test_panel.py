"""Panel files: what's allowed, presets, warnings, and saving. Uses temporary folders only."""
import copy
import json
import pathlib
import random
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from scmfd import config, keys, panel as P, styles  # noqa: E402

BASE = {"format": 1, "name": "ship", "buttons": {"11": {"label": "gear", "keys": "N", "state": "gear"}}}


def refused(change, where=None):
    data = copy.deepcopy(BASE)
    change(data)
    try:
        P.clean(data)
    except P.PanelError as e:
        assert where is None or e.where == where, (e.where, where)
        return str(e)
    raise AssertionError("this should have been refused")


def button(**b):
    return lambda data: data["buttons"]["11"].update(b)


# ---- what's allowed
p = P.clean(BASE)
assert p["name"] == "SHIP" and p["buttons"]["11"] == {"label": "GEAR", "keys": "n", "state": "gear"}
assert p["style"] == {k: next(iter(v)) for k, v in styles.CHOICES.items()} and set(p["colors"]) == set(P.COLORS)
assert P.clean(p) == p and P.clean(json.loads(json.dumps(p))) == p
extra = copy.deepcopy(BASE)
extra["send_to"], extra["buttons"]["11"]["run"] = "", "calc.exe"
assert P.clean(extra) == p, "unknown settings are never kept"
for bad in (None, [], "x", 3, {}, {"format": 2}, {"format": True}, {"format": "1"}):
    try:
        P.clean(bad)
        raise AssertionError(bad)
    except P.PanelError:
        pass
for key in ("18", "0", "21", "i0", "i17", "x", "", "01", " 1", "I1", "1.0", "-1"):
    refused(lambda d, key=key: d["buttons"].update({key: {"label": "X", "keys": ""}}))
for change in (button(label=5), button(label="A" * 13), button(label="A\nB\nC\nD"), button(label="A\x07B"), button(name="N" * 31),
               button(name="A\nB"), button(keys=7), button(keys="nokey"), button(keys="n+n"), button(keys="a+b+c+d+e+f+g"),
               button(keys="n+"), button(state="warp"), button(state=["gear"]), button(confirm="maybe"), button(confirm=1),
               button(hold=4), button(hold="MAX", confirm=True), button(in_game="yes"), button(in_game=1),
               button(on_foot="no"), button(choices=["a"]), button(choices=["a"] * 7), button(choices="ab"), button(choices=[]),
               button(choices=["a", 5]), button(choices=["a", "b"], confirm=True), button(choices=["a", "b"], hold="X"),
               button(choices=["a", "b"], in_game=True), button(color=[1, 2]), button(color=[1, 2, 256]),
               button(color=[True, 2, 3]), button(color="red"), button(color=[1.5, 2, 3]), button(symbol="stars"),
               button(symbol=["arrows"]), button(preset="nope"), button(preset={}), button(preset="eject"),
               button(preset="eject", confirm="off")):
    refused(change, "button 11")
refused(lambda d: d["buttons"].update({"11": None}), "button 11")
refused(lambda d: d.update(colors={"fg": [0, 0]}), "color fg")
refused(lambda d: d.update(style={"marks": "stars"}), "style marks")
refused(lambda d: d.update(style={"marks": ["upright"]}), "style marks")
for what in ("buttons", "groups", "colors", "style", "widgets"):
    refused(lambda d: d.update({what: 5}))
assert P.clean(dict(BASE, buttons={"11": {"label": " a  b \r\n c ", "keys": " RALT + L "}}))["buttons"]["11"] == {
    "label": "A B\nC", "keys": "ralt+l"}
# Some letters are longer in capitals (the German sharp s becomes SS), and it's the capitals that are shown and saved
sharp = dict(BASE, name="straße", buttons={"11": {"label": "außen", "name": "weiß", "hold": "groß", "keys": "n"}})
assert P.clean(sharp)["name"] == "STRASSE" and P.clean(sharp)["buttons"]["11"] == {
    "label": "AUSSEN", "name": "WEISS", "hold": "GROSS", "keys": "n"}
assert P.clean(P.clean(sharp)) == P.clean(sharp), "anything that's accepted can always be read back"
assert "12 letters" in refused(lambda d: d.update(name="Große Straße"), "name"), "12 letters as typed, but 14 in capitals"
for change in (button(label="Außenlichter"), button(name="ß" * 16), button(hold="ß" * 16)):
    assert "letters" in refused(change, "button 11")
print("what's allowed: anything else is refused, and the message says which button")

# ---- buttons that open a panel
opens = P.clean_button({"label": "mining", "open": "panel-4", "keys": "ralt+x", "state": "gear", "on_foot": True, "color": [1, 2, 3]}, "x")
assert opens == {"label": "MINING", "keys": "", "open": "panel-4", "color": [1, 2, 3]}, "it never has keys or a status light"
assert P.combos(opens) == [] and P.clean_button(opens, "x") == opens and P.clean_button({"label": "A", "open": ""}, "x")["open"] == ""
for change in (button(open=5), button(open="../ship"), button(open="Ship"), button(open=["ship"]), button(open="con"), button(open=True),
               button(open="ship", action="stopwatch"), button(open="ship", confirm=True), button(open="", confirm="off"),
               button(open="ship", hold="MAX"), button(open="", choices=["a", "b"]), button(open="ship", in_game=True),
               button(open="ship", preset="eject")):
    refused(change, "button 11")
refused(lambda d: d.update(name="N" * (P.MAX_PANEL_NAME + 1)))
assert P.clean(dict(BASE, name="n" * P.MAX_PANEL_NAME))["name"] == "N" * 12 and P.clean(dict(BASE, name=" "))["name"] == "PANEL"
empty = P.blank("panel 2", p)
assert empty["name"] == "PANEL 2" and P.is_blank(empty) and not P.is_blank(p) and P.check(empty) == []
assert (empty["colors"], empty["style"]) == (p["colors"], p["style"]) and empty["colors"] is not p["colors"]
for change in ({"buttons": BASE["buttons"]}, {"widgets": {"top": [{"type": "ship"}], "middle": [], "bottom": []}}):
    assert not P.is_blank(P.clean(dict(empty, **change)))
library = {"ship": P.clean(dict(BASE, buttons={"16": {"label": "REPAIR\nALL", "in_game": True}})), "panel-2": empty}


def notes(buttons, panels=library):
    mine = P.clean(dict(empty, name="MINE", buttons=buttons, widgets={"top": [], "middle": [{"type": "warnings"}], "bottom": []}))
    return [(n["where"], n["text"]) for n in P.check(mine, None if panels is None else dict(panels, me=mine))]


assert notes({"5": {"label": "A", "open": "panel-2"}, "6": {"label": "B", "open": "panel-2"}}) == [], "two can open the same one"
assert notes({"5": {"label": "A", "open": ""}}) == [("button 5", "A needs a panel to open.")]
assert notes({"5": {"label": "A", "open": "panel-9"}}) == [("button 5", "A opens a panel that's been deleted.")]
assert notes({"5": {"label": "A", "open": "panel-9"}}, None) == []
assert notes({"16": {"label": "A", "keys": "f5"}}) == [
    ("button 16", "Star Citizen reads button 16 itself on every panel, so this also does REPAIR ALL. Use a different button.")]
assert notes({"16": {"label": "FIX", "in_game": True}, "15": {"label": "A", "keys": "f5"}}) == []
same = dict(library, me=P.clean(dict(empty, name="ship")))
assert [(n["where"], n["text"]) for n in P.check(same["me"], same)] == [("panels", "Another panel is called SHIP too.")]
assert P.check(same["panel-2"], same) == []
print("buttons that open a panel: checked, and you're told about buttons Star Citizen reads itself")

# ---- groups
for groups in ([["1"]], [["1", "1"]], [["1", "11"]], [["1", "6"]], [["5", "20"]], [["10", "11"]], [["1", "18"]], [["1", "i16"]],
               [["17", "19"]], [["16", "20"]], [["i13", "19"]], ["12"], [[1, 2]], [["1", "2"], ["2", "3"]],
               [["1", "3"], ["i1", "2"]], [["6", "8"], ["i6", "9"]], [["1", "2"]] * 2, [["i1", "01"]], [["1", "2"]] * 11):
    refused(lambda d: d.update(groups=groups), "groups")
assert P.clean(dict(BASE, groups=[["2", "1"], ["i2", "3"], ["12", "i9"]]))["groups"] == [["1", "2"], ["i2", "3"], ["i9", "12"]]
assert P.clean(dict(BASE, groups=[["19", "20"]], buttons={"i16": {"label": "X", "keys": "x"}}))["buttons"]["i16"]["label"] == "X", \
    "every black button is yours, and only MENU can't be in a group (MISL CLR takes MENU's place during a missile warning)"
assert P.clean(dict(BASE, groups=[["7", "6"], ["10", "i7"], ["16", "i13"]]))["groups"] == [["6", "7"], ["i7", "10"], ["16", "i13"]]
assert P.clean(dict(BASE, groups=[["6", "10"], ["11", "15"], ["1", "5"], ["16", "17"]]))["groups"] == \
    [["6", "10"], ["11", "15"], ["1", "5"], ["16", "17"]], "a whole row or side"
for menu in ([["17", "19"]], [["i14", "i15"]], [["i15", "17"]], [["17", "20"]]):      # across MENU
    try:
        P.clean(dict(BASE, groups=menu))
        raise AssertionError(menu)
    except P.PanelError as e:
        assert str(e) == "A group can't include MENU", (menu, e)
print("groups: on any side, one side each, no overlaps, never MENU, always in order along the side")

# ---- presets
assert len({p["id"] for p in P.PRESETS}) == len(P.PRESETS) == 27
for preset in P.PRESETS:
    b = preset["button"]
    assert "keys" not in b and not any(b.get("choices", [])), "presets never come with keys"
    clean = P.clean_button(dict(b, preset=preset["id"]), "x")
    assert all(clean[k] == v for k, v in b.items()), preset["id"]
    assert P.which_preset(b) == preset["id"], preset["id"]
assert P.PRESET["eject"]["button"]["confirm"] is True
start = P.starter()
right = [P.STARTER.get(k) for k in ("11", "i9", "12", "i10", "13", "i11", "14", "i12", "15")]
assert right == ["gear", "vtol", "dock", None, "headlights", "light_amp", None, "port_lock", "doors"], right
assert ["13", "i11"] in P.STARTER_GROUPS and not any({"i12", "15"} & set(g) for g in P.STARTER_GROUPS), \
    "HDLT and LAMP joined; PORT LOCK and DOORS not"
example = P.example()
assert {k: b.get("preset") for k, b in example["buttons"].items()} == P.STARTER and example["groups"] == P.STARTER_GROUPS, \
    "the usual layout is the example's, button for button"
assert sum(1 for b in example["buttons"].values() if any(P.combos(b))) == 24 and not P.check(example), "the example has keys"
assert example["name"] == "SHIP" and P.clean(example) == example
assert len(start["buttons"]) == 25 and start["groups"] == P.STARTER_GROUPS
assert not any(c for b in start["buttons"].values() for c in P.combos(b)), "a new panel has no keys"
assert all("needs" in n["text"] for n in P.check(start)) and len(P.check(start)) == 24
assert not config.DEFAULTS["sc_keys"]["buttons"] and not config.DEFAULTS["ship_page"]["groups"], "nobody gets anyone else's keys"
print("presets: 26, none has keys, EJECT always needs two presses, and new panels have no keys")

# ---- the order never changes, whatever order the browser sends
order = list(P.starter()["buttons"])
assert order[:6] == ["1", "i1", "2", "i2", "3", "i3"] and order[-1] == "20"
for seed in range(5):
    shuffled = copy.deepcopy(start)
    items = list(shuffled["buttons"].items())
    random.Random(seed).shuffle(items)
    shuffled["buttons"] = dict(items)
    assert list(P.clean(shuffled)["buttons"]) == order
print("order: always the same, around the MFD")

# ---- older settings
cfg = config._merge(config.DEFAULTS, {
    "sc_keys": {"buttons": {"11": {"label": "GEAR", "keys": "n", "name": "LANDING GEAR", "state": "gear"},
                            "12": {"label": "X", "keys": "x", "confirm": False, "on_foot": False},
                            "20": {"label": "TRT\n1-3", "name": "REMOTE TURRET", "choices": ["a", "b", "c"]},
                            "18": {"label": "NO", "keys": "q"}, "junk": {}}},
    "ship_page": {"groups": [["11", "12"]]}, "colors": {"fg": [1, 2, 3]}})
before = copy.deepcopy(cfg)
old = P.from_settings(cfg)
assert cfg == before and old["buttons"]["11"]["preset"] == "gear" and old["buttons"]["20"]["preset"] == "turrets"
assert set(old["buttons"]) == {"11", "12", "20"} and old["buttons"]["12"] == {"label": "X", "keys": "x"}
assert old["groups"] == [["11", "12"]] and old["colors"]["fg"] == [1, 2, 3]
target = config._merge(config.DEFAULTS, {})
P.apply(old, target)
assert target["sc_keys"]["buttons"] == old["buttons"] and target["sc_keys"]["send_to"] == "StarCitizen.exe"
target["sc_keys"]["buttons"]["11"]["label"] = "CHANGED"
assert old["buttons"]["11"]["label"] == "GEAR", "changing the app's settings never changes the panel"
print("older settings: converted, and never changed")


# ---- warnings
def notes(buttons, **more):
    return [n["text"] for n in P.check(P.clean(dict(BASE, buttons=buttons, **more)))]


assert notes({"1": {"label": "A", "keys": "n"}, "2": {"label": "B", "keys": "ralt+n"}}) == []
assert notes({"1": {"label": "A", "keys": "lalt+n"}, "2": {"label": "B", "keys": "n+lalt"}}) == ["B sends the same keys as A."]
assert notes({"i5": {"label": "VTOL", "keys": "k"}, "i9": {"label": "VTOL", "keys": "k"}}) == [
    "VTOL (Black button 11/12) sends the same keys as VTOL (Black button 6/7)."]
assert notes({"1": {"label": "T", "choices": ["a", "a", "a"]}}) == ["T uses A more than once."]
assert notes({"1": {"label": "T", "choices": ["a", ""]}}) == ["T still needs keys."]
assert notes({"1": {"label": "R", "in_game": True}, "2": {"label": "S", "in_game": True}}) == []
assert notes({"1": {"label": "Q", "keys": "lalt+f4"}}) == ["Q sends Left Alt + F4, which closes the game."]
assert notes({"1": {"label": "Q", "keys": "ralt+rshift+f4"}})[0].endswith("which closes the game.")
assert notes({"1": {"label": "", "keys": "n"}}) == ["Button 1 has no words, so only its mark shows."]
assert notes({"1": {"label": "A", "keys": "n", "color": [10, 10, 10]}}) == ["A's color may be too dark to read."]
assert "looks like Alert" in notes({"1": {"label": "A", "keys": "n", "color": [255, 70, 50]}})[0]
assert all(not P.check(dict(P.clean(BASE), colors=c)) for c in P.THEMES.values()), "the themes have no warnings"
for name in P.COLORS:
    dark = dict(P.THEMES["Hornet green"], **{name: [8, 8, 8]})
    assert any(n["where"] == f"color {name}" for n in P.check(dict(P.clean(BASE), colors=dark))), name
alike = dict(P.THEMES["Hornet green"], warn=[255, 135, 25])
assert any(n["text"] == "Caution and Missile look too alike." for n in P.check(dict(P.clean(BASE), colors=alike)))
assert [P.place(k) for k in ("6", "i1", "i4", "i5", "i8", "i9", "i13", "i16")] == [
    "Button 6", "Black button 1/2", "Black button 4/5", "Black button 6/7", "Black button 9/10", "Black button 11/12",
    "Black button 16/17", "Black button 19/20"]
print("warnings: duplicate, missing and risky keys, missing words, and colors that are hard to read or mix up")

for name in keys.SCAN:
    assert P.pretty_sent(keys.parse(name)) == P.pretty(name) and P.pretty(name), name
assert P.pretty("ralt+rctrl+comma") == "Right Alt + Right Ctrl + ,"
print("key names: every key has one")

# ---- files
with tempfile.TemporaryDirectory() as tmp:
    tmp = pathlib.Path(tmp)
    store = P.Store(tmp / "my setup")
    assert store.load() == (P.example(), "") and not store.folder.exists(), "the example panel, and just looking creates nothing"
    first = store.start_from(cfg)
    original = store.original_path.read_bytes()
    assert store.load() == (first, "") and store.original() == first
    try:
        store.start_from(config._merge(config.DEFAULTS, {}))
        raise AssertionError("the panel you started with must never be replaced")
    except FileExistsError:
        pass
    versions = []
    for n in range(25):
        panel = copy.deepcopy(first)
        panel["buttons"]["11"]["label"] = f"V{n}"
        versions.append(store.save(panel))
        assert store.load() == (panel, "")
    older = sorted(store.older.glob("ship *.json"), key=lambda f: (f.stat().st_mtime_ns, f.name))
    assert len(older) == P.KEEP_OLDER, len(older)
    assert sorted(P.Store.read(f)["buttons"]["11"]["label"] for f in older) == sorted(f"V{n}" for n in range(4, 24))
    assert store.original_path.read_bytes() == original, "saving never touches the panel you started with"
    try:
        store.save({"format": 1, "buttons": {"18": {}}})
        raise AssertionError("a bad panel must never be saved")
    except P.PanelError:
        pass
    assert store.load()[0] == versions[-1]
    for junk in (b"", b"{", b"[]", b"\xff\xfe", b'{"format": 9}'):
        store.path.write_bytes(junk)
        panel, message = store.load()
        assert panel == versions[-2] and "couldn't be read" in message and "saved before it" in message, junk
        assert any(f.read_bytes() == junk for f in store.older.glob("unreadable*.json")), "the unreadable file is kept"
    for f in store._versions("ship"):
        f.unlink()
    panel, message = store.load()
    assert panel == first and "started with" in message, "with nothing else left, it's the one you started with"
    assert store.original_path.read_bytes() == original
    # your own color sets
    good = {"name": " Night   red ", "colors": P.THEMES["Teal"]}
    assert store.load_sets() == ([], "")
    sets = store.save_sets([good, {"name": "Ice", "colors": dict(P.THEMES["Teal"], extra=5)}])
    assert [s["name"] for s in sets] == ["Night red", "Ice"] and all(set(s["colors"]) == set(P.COLORS) for s in sets)
    assert store.load_sets() == (sets, "")
    for bad in (None, {}, [5], [{}], [dict(good, name="")], [dict(good, name="  ")], [dict(good, name=5)],
                [dict(good, name="N" * 25)], [dict(good, name="A\x07")], [good, dict(good, name="NIGHT RED")],
                [dict(good, name="hornet GREEN")], [dict(good, colors=None)], [dict(good, colors={"fg": [1, 2, 3]})],
                [dict(good, colors=dict(good["colors"], fg=[1, 2, 999]))], [dict(good, name=f"S{n}") for n in range(41)]):
        try:
            store.save_sets(bad)
            raise AssertionError(bad)
        except P.PanelError:
            pass
    assert store.load_sets() == (sets, ""), "a bad one is never saved"
    for junk in (b"{", b"{}", b"\xff"):
        store.sets_path.write_bytes(junk)
        loaded, message = store.load_sets()
        assert loaded == [] and "couldn't be read" in message
        assert any(f.read_bytes() == junk for f in store.older.glob("unreadable colors*.json"))
print("color sets: checked, saved, and an unreadable file is kept")
print("files: saved safely, with 20 older versions, and an unreadable file never stops you")
print("ALL OK")
