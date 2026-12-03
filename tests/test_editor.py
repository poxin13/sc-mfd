"""The editor: who can use it, and changing, undoing, saving and recovering a panel. Uses a temporary folder only."""
import copy
import gzip
import http.client
import json
import os
import pathlib
import socket
import sys
import tempfile
import threading
import time
import types

os.environ["SDL_VIDEODRIVER"] = "dummy"
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import scmfd.editor as E  # noqa: E402
from scmfd import keys, panel as P  # noqa: E402


def never(*args, **kwargs):
    raise SystemExit("FAILED: the editor tried to send a key")


keys._key_event = keys.KeySender.__init__ = never
E.WAIT_S = 0.6
results = {}


def checks(editor, folder):
    port, key = editor.port, editor.key

    def ask(method, path, body=None, headers=None, raw=None, add=True):
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
        for pause in (1, 2, 4, 8, 15, 30, None):
            try:
                c.connect()
                break
            except OSError as e:
                # after very many requests in a row, Windows can have no port left for a new one for a while
                if getattr(e, "winerror", None) != 10048 or pause is None:
                    raise
                time.sleep(pause)
        h = {"X-Editor-Key": key} if add else {}
        if body is not None:
            raw = json.dumps(body).encode()
            h["Content-Type"] = "application/json"
        h.update(headers or {})
        h = {k: v for k, v in h.items() if v is not None}
        c.putrequest(method, path, skip_host="Host" in h, skip_accept_encoding=True)
        if raw is not None and "Content-Length" not in h and "Transfer-Encoding" not in h:
            h["Content-Length"] = str(len(raw))
        for k, v in h.items():
            c.putheader(k, v)
        c.endheaders()
        if raw is not None:
            try:
                c.send(raw)
            except OSError:
                pass            # refused before it was read
        r = c.getresponse()
        data = r.read()
        c.close()
        return r.status, r, data

    def get(path, **k):
        status, _, data = ask("GET", path, **k)
        return status, json.loads(data) if data else None

    def post(path, body=None, **k):
        status, _, data = ask("POST", path, body={} if body is None else body, **k)
        return status, json.loads(data) if data else None

    # ---- who can use it
    assert editor.server.server_address[0] == "127.0.0.1" and len(key) >= 32
    own = socket.gethostbyname(socket.gethostname())
    if own != "127.0.0.1":
        try:
            socket.create_connection((own, port), 1).close()
            raise AssertionError("other PCs must not be able to connect")
        except OSError:
            pass
    other = socket.socket()
    try:
        other.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        other.bind(("127.0.0.1", port))
        raise AssertionError("another program must not be able to take over the port")
    except OSError:
        pass
    finally:
        other.close()
    everything = [*E.Editor.GET, "/api/frame?after=-1", "/api/pictures?kind=marks", "/api/ping", "/api/mfd/picture?have=-1"]
    posts = [*E.Editor.POST, *E.Editor.FROM_MFD, "/api/mfd/show", "/api/stop"]
    paths = [("GET", p) for p in everything] + [("POST", p) for p in posts]
    before = get("/api/state")[1]["rev"]
    site = f"http://127.0.0.1:{port}"
    bad = [{"X-Editor-Key": None}, {"X-Editor-Key": ""}, {"X-Editor-Key": key[:-1]}, {"X-Editor-Key": key + "x"},
           {"X-Editor-Key": "\u00e9"}, {"Host": "evil.example"}, {"Host": f"evil.example:{port}"}, {"Host": "127.0.0.1"},
           {"Host": f"127.0.0.1:{port + 1}"}, {"Host": ""}, {"Origin": "https://evil.example"}, {"Origin": "null"},
           {"Origin": f"https://127.0.0.1:{port}"}, {"Origin": "http://127.0.0.1"}, {"Sec-Fetch-Site": "cross-site"},
           {"Sec-Fetch-Site": "same-site"}]
    for method, path in paths:
        for headers in bad:
            status, r, data = ask(method, path, body={} if method == "POST" else None, headers=headers)
            assert status == 403 and r.getheader("Access-Control-Allow-Origin") is None, (method, path, headers, status)
            assert key.encode() not in data
    assert get("/api/state", headers={"Origin": site, "Sec-Fetch-Site": "same-origin"})[0] == 200
    assert get("/api/state", headers={"Host": f"localhost:{port}", "Origin": f"http://localhost:{port}"})[0] == 200
    assert ask("OPTIONS", "/api/panel", headers={"Origin": "https://evil.example"})[0] == 501, "other websites are never given permission"
    for method in ("PUT", "DELETE", "PATCH"):
        assert ask(method, "/api/panel")[0] == 501
    for path in ("/api/nope", "/api/", "/api/save"):
        assert get(path)[0] == 404, path
    assert post("/api/nope")[0] == 404 and post("/")[0] == 404
    for path in ("/../config.py", "/..%2f..%2fmy-setup/editor.json", "/editor.py", "/my-setup/editor.json", "//etc/passwd",
                 "/editor.json", "/C:/Windows/win.ini", "/index.html/..", "/%2e%2e/editor.py"):
        assert ask("GET", path, add=False)[0] == 404, path
    for path, (name, _) in E.FILES.items():
        status, r, data = ask("GET", path, add=False)
        assert status == 200 and data == (E.WEB / name).read_bytes() and key.encode() not in data
        policy = r.getheader("Content-Security-Policy")
        assert "default-src 'none'" in policy and "frame-ancestors 'none'" in policy and "unsafe" not in policy
        assert r.getheader("X-Frame-Options") == "DENY" and r.getheader("Cache-Control") == "no-store"
        assert r.getheader("X-Content-Type-Options") == "nosniff" and r.getheader("Referrer-Policy") == "no-referrer"
        assert ask("GET", path, add=False, headers={"Host": "evil.example"})[0] == 403
        # nothing is ever loaded from anywhere else. The one address in it is a link you click: where a newer version is
        link = b'const RELEASES_PAGE = "https://github.com/poxin13/sc-mfd/releases/latest";'
        assert data.count(link) == (1 if name == "editor.js" else 0)
        assert b"http://" not in data.replace(b"http://www.w3.org/2000/svg", b"") and b"https://" not in data.replace(link, b""), "works offline"
    for headers, raw, want in (
            ({"Content-Type": "text/plain"}, b"{}", 415), ({}, b"{}", 415),
            ({"Content-Type": "application/x-www-form-urlencoded"}, b"a=1", 415),
            ({"Content-Type": "application/json", "Transfer-Encoding": "chunked"}, b"2\r\n{}\r\n0\r\n\r\n", 415),
            ({"Content-Type": "application/json"}, b"", 400), ({"Content-Type": "application/json"}, b"[]", 400),
            ({"Content-Type": "application/json"}, b"{", 400), ({"Content-Type": "application/json"}, b"\xff", 400),
            ({"Content-Type": "application/json"}, b"[" * 50000, 400),
            ({"Content-Type": "application/json", "Content-Length": "-5"}, b"", 413),
            ({"Content-Type": "application/json", "Content-Length": "lots"}, b"", 413),
            ({"Content-Type": "application/json", "Content-Length": str(E.MAX_BODY + 1)}, b"", 413)):
        for path in posts:
            assert ask("POST", path, raw=raw, headers=headers)[0] == want, (headers, raw[:20], path)
    # a refused request always gets its reply, even if there's a lot of it left to read
    for n in range(40):
        raw = json.dumps({"rev": before, "panel": "x" * 200000}).encode()
        status, _, data = ask("POST", "/api/panel", raw=raw, headers={"Content-Type": "application/json", "Origin": "null"})
        assert status == 403 and b"Other websites" in data, n
    assert get("/api/state")[1]["rev"] == before, "none of that changed anything"
    print("who can use it: only this page, on this PC, with this run's key")

    # ---- changing and undoing
    state = get("/api/state")[1]
    start = state["panel"]
    assert not state["unsaved"] and not state["can_undo"] and len(state["places"]) == 36 and len(state["keys"]) + 6 == len(keys.SCAN)

    def label(text, merge=None, rev=None):
        nonlocal state
        new = copy.deepcopy(state["panel"])
        new["buttons"]["11"]["label"] = text
        status, reply = post("/api/panel", {"rev": state["rev"] if rev is None else rev, "panel": new, "merge": merge})
        if status == 200:
            state = reply
        return status, reply

    for text in ("W", "WH", "WHE"):
        assert label(text, "11 label")[0] == 200
    assert state["unsaved"] and state["panel"]["buttons"]["11"]["label"] == "WHE"
    time.sleep(E.MERGE_S + 0.1)
    label("WHEEL", "11 label")
    label("A")
    shown = []
    for _ in range(4):
        state = post("/api/undo")[1]
        shown.append(state["panel"]["buttons"]["11"]["label"])
    assert shown == ["WHEEL", "WHE", "GEAR", "GEAR"] and not state["can_undo"] and not state["unsaved"], shown
    shown = [post("/api/redo")[1]["panel"]["buttons"]["11"]["label"] for _ in range(4)]
    assert shown == ["WHE", "WHEEL", "A", "A"], shown
    state = get("/api/state")[1]
    label("B")
    assert not state["can_redo"], "a new change replaces what could be redone"
    rev = state["rev"]
    assert label("B")[0] == 200 and state["rev"] == rev, "no change, so nothing to undo"
    status, reply = label("MUCH TOO LONG A LABEL")
    assert status == 422 and reply["where"] == "button 11" and get("/api/state")[1]["panel"] == state["panel"]
    for junk in ({}, {"rev": rev}, {"rev": rev, "panel": None}, {"rev": rev, "panel": {"format": 1, "buttons": {"18": {}}}}):
        assert post("/api/panel", junk)[0] in (409, 422), junk
    assert label("C", rev=rev - 1)[0] == 409 and post("/api/save", {"rev": rev - 1})[0] == 409, "another tab changed it"
    assert get("/api/state")[1]["panel"]["buttons"]["11"]["label"] == "B"
    print("changes: checked, undone and redone, and two tabs can't overwrite each other")

    # ---- unsaved changes, saving and discarding
    store = P.Store(folder)
    time.sleep(E.DRAFT_SAVE_S + 1.2)
    draft = P.Store.read(store.draft_file("ship"))
    assert draft["buttons"]["11"]["label"] == "B" and store.read(store.path) == start, "kept, but not saved"
    state = post("/api/discard", {"rev": state["rev"]})[1]
    assert state["panel"] == start and not state["unsaved"] and state["can_undo"]
    state = post("/api/undo")[1]
    assert state["panel"]["buttons"]["11"]["label"] == "B" and state["unsaved"], "discarding can be undone"
    status, state = post("/api/save", {"rev": state["rev"]})
    assert status == 200 and not state["unsaved"] and store.load()[0]["buttons"]["11"]["label"] == "B"
    assert not store.draft_file("ship").exists()
    label("D")
    state = post("/api/save", {"rev": state["rev"]})[1]
    assert [P.Store.read(f)["buttons"]["11"]["label"] for f in store._versions("ship")] == ["GEAR", "B"]
    real, E.panels.Store.save = E.panels.Store.save, lambda self, panel, pid: (_ for _ in ()).throw(PermissionError(13, "Permission denied"))
    label("E")
    status, reply = post("/api/save", {"rev": state["rev"]})
    E.panels.Store.save = real
    assert status == 500 and "Permission denied" in reply["error"] and get("/api/state")[1]["unsaved"], "a failed save says so"
    print("saving: unsaved changes are kept, older versions too, and Discard can be undone")

    # ---- widgets
    state = get("/api/state")[1]
    info = state["widgets"]
    assert set(info["kinds"]) == set(E.layout.KINDS) == set(info["new"]) and info["default"] == state["panel"]["widgets"]
    assert [w["type"] for w in state["layout"]["places"]] == ["ship", "place", "status", "warnings", "hangar", "server"]
    assert set(state["layout"]["room"]) == {"top", "middle", "bottom"} and state["layout"]["fits"]["ship"] == []
    assert info["usual"] == {"minutes": 30, "assists": {"ESP": True, "GSAFE": False, "LIMIT": False}}
    assert len(get("/api/pictures?kind=widgets")[1]) == len(E.layout.KINDS)
    moved = copy.deepcopy(state["panel"])
    moved["widgets"]["middle"].append(moved["widgets"]["bottom"].pop())
    revs = state["rev"]
    for step in ("one", "two"):            # a drag that moves it twice
        status, state = post("/api/panel", {"rev": state["rev"], "panel": moved, "merge": "drag 1"})
        assert status == 200
        moved = copy.deepcopy(state["panel"])
        moved["widgets"]["middle"].reverse()
    assert state["rev"] == revs + 2 and [w["type"] for w in state["panel"]["widgets"]["middle"]] == ["server", "warnings"]
    assert [(w["area"], w["index"]) for w in state["layout"]["places"] if w["type"] == "server"] == [("middle", 0)]
    crowded = copy.deepcopy(state["panel"])
    crowded["widgets"]["top"] += [{"type": "cautions"}, {"type": "power"}]
    status, reply = post("/api/panel", {"rev": state["rev"], "panel": crowded})
    assert status == 422 and reply["where"] == "widgets" and "enough room" in reply["error"]
    assert get("/api/state")[1]["panel"] == state["panel"], "refused, so nothing changed"
    state = post("/api/undo")[1]
    assert state["panel"]["widgets"] == E.layout.default(), "a whole drag is one undo"
    for value, kept in ((0.7, 0.7), (None, None), (1, 1), (0.1, 1), ("x", 1), (True, 1), ([], 1), (1e999, 1)):
        assert post("/api/settings", {"joystick": value})[1]["settings"] == {"joystick": kept, "keys_checked": False}, value
        assert json.loads((folder / "editor-settings.json").read_text()) == {"joystick": kept, "keys_checked": False}
    # "I've checked my keys", for the setup list: on or off, and choosing it leaves the shade alone
    for value, kept in ((True, True), ("yes", True), (None, True), (1, True), (False, False), (True, True), (False, False)):
        assert post("/api/settings", {"keys_checked": value})[1]["settings"] == {"joystick": 1, "keys_checked": kept}, value
        assert json.loads((folder / "editor-settings.json").read_text()) == {"joystick": 1, "keys_checked": kept}
    assert get("/api/state")[1]["settings"] == {"joystick": 1, "keys_checked": False}
    print("widgets: what doesn't fit is refused, a whole drag is one undo, and the joystick shade is kept")

    # ---- your own color sets
    blue = {k: [10 + n, 100, 250] for n, k in enumerate(P.COLORS)}
    rev, draft = state["rev"], state["panel"]
    status, reply = post("/api/sets/save", {"name": " Deep  blue ", "colors": blue})
    assert status == 200 and reply["sets"] == [{"name": "Deep blue", "colors": blue}] == store.load_sets()[0]
    for bad in ({"name": "deep BLUE", "colors": blue}, {"name": "Teal", "colors": blue}, {"name": "", "colors": blue},
                {"colors": blue}, {"name": "X"}, {"name": "X", "colors": {"fg": [1, 2, 3]}}, {}):
        status, reply = post("/api/sets/save", bad)
        assert status == 422 and reply["where"] == "sets", bad
    red = dict(blue, fg=[255, 0, 0])
    reply = post("/api/sets/save", {"name": "DEEP blue", "colors": red, "replace": True})[1]
    assert reply["sets"] == [{"name": "Deep blue", "colors": red}], "updated, and keeps its name"
    post("/api/sets/save", {"name": "Second", "colors": blue})
    assert post("/api/sets/rename", {"name": "Second", "to": "deep blue"})[0] == 422
    assert post("/api/sets/rename", {"name": "Second", "to": ""})[0] == 422
    reply = post("/api/sets/rename", {"name": "Second", "to": "SECOND"})[1]
    assert [s["name"] for s in reply["sets"]] == ["Deep blue", "SECOND"], "you can change just its capitals"
    assert len(post("/api/sets/rename", {"name": "nope", "to": "X"})[1]["sets"]) == 2
    for bad in ({}, {"name": "nope"}, {"name": 5}):
        assert len(post("/api/sets/delete", bad)[1]["sets"]) == 2
    reply = post("/api/sets/delete", {"name": "SECOND"})[1]
    assert [s["name"] for s in reply["sets"]] == ["Deep blue"] == [s["name"] for s in store.load_sets()[0]]
    assert reply["rev"] == rev and reply["panel"] == draft, "color sets never change the panel"
    print("color sets: saved straight away, and never change the panel")

    # ---- the live picture is exactly what the app draws
    # stop the clock and the server timer, so a picture only changes if the panel does
    import scmfd.app as A
    A.time = types.SimpleNamespace(strftime=lambda f: "3:00 PM", monotonic=time.monotonic, time=time.time)
    editor.session.preview.app.gamelog.now.joined_at = None

    def frame(after=-1, have=-1):
        status, r, data = ask("GET", f"/api/frame?after={after}&have={have}")
        if status == 204:
            return None
        pixels = gzip.decompress(data) if data else None
        return int(r.getheader("X-No")), int(r.getheader("X-Frame")), json.loads(r.getheader("X-Status")), pixels

    size = state_size = get("/api/state")[1]["size"]
    post("/api/show", {"situation": "flying"})
    time.sleep(0.3)
    no, number, status, pixels = frame()
    time.sleep(1.5)                                   # let messages from earlier go away
    while (new := frame(no, number)) is not None:
        no, number, status = new[:3]
        pixels = new[3] or pixels
    assert len(pixels) == size * state_size * 4 and status["situation"] == "flying"
    assert pixels == editor.session.preview.frame, "exactly the app's own pixels"
    label("LIVE")
    new = frame(no, number)
    assert new is not None and new[3] != pixels and new[1] != number, "a change shows straight away"
    time.sleep(0.3)
    while (later := frame(new[0], new[1])) is not None:
        new = later
    time.sleep(1.2)
    assert frame(new[0], new[1]) is None, "and nothing else does"
    started = time.monotonic()
    for text in ("ONE", "TWO", "THREE", "FOUR"):
        label(text)
        new = frame(new[0], new[1])
        assert new[3] is not None
    took = (time.monotonic() - started) / 4
    assert took < 0.25, f"each change took {took:.2f} s to show"
    post("/api/show", {"button": "11"})
    seen, texts, end, after, have = set(), [], time.monotonic() + 6, -1, -1
    while time.monotonic() < end:
        new = frame(after, have)
        if new:
            after, have, demo = new[0], new[1], new[2]["demo"]
            if new[3]:
                seen.add(hash(new[3]))
            if not texts or texts[-1] != new[2]["text"]:
                texts.append(new[2]["text"])
    assert any("it blinks while it moves" in text for text in texts) and demo == "11" and len(seen) >= 3, (texts, demo, len(seen))
    for junk in ("after=x&have=y", "after=&have=", "", "after=99999999999999999999"):
        assert ask("GET", f"/api/frame?{junk}")[0] in (200, 204), junk
    print(f"live picture: exactly the app's pixels, and each change shows in {took * 1000:.0f} ms")

    # ---- trying buttons, and odd requests
    post("/api/show", {"situation": "flying"})
    post("/api/press", {"button": "15", "down": True})
    post("/api/press", {"button": "15", "down": False})
    time.sleep(0.3)
    sent = frame()[2]["sent"]
    assert (sent[0]["name"], sent[0]["what"], sent[0]["keys"]) == ("DOORS", "sends", "Right Alt + D"), sent
    for path in ("/api/show", "/api/press", "/api/view", "/api/let-go"):
        for junk in ({}, {"button": 5}, {"button": "18", "down": True}, {"button": "nope", "down": True}, {"situation": []},
                     {"button": "11", "down": "yes"}, {"glow": "x", "brightness": None}, {"glow": 1e999}, {"glow": True},
                     {"button": "\u0000"}, {"situation": "__init__"}):
            assert post(path, junk)[0] == 200, (path, junk)
    assert post("/api/pretty", {"keys": "RALT + l"})[1] == {"keys": "ralt+l", "pretty": "Right Alt + L"}
    # the Settings tab, without the MFD app
    assert get("/api/app") == (200, {"mfd": "closed", "settings": None})
    assert post("/api/app", {"command": "flash:50"})[0] == 409, "the MFD app isn't running"
    for junk in ({"command": "exit"}, {"command": "restart"}, {}, {"command": 7}, {"command": "x" * 2000}):
        assert post("/api/app", junk)[0] == 422, junk
    assert editor.take_commands() == []
    assert post("/api/pretty", {"keys": "what"})[0] == 422 and post("/api/pretty", {})[0] == 422
    for kind in ("plus_minus", "marks", "black_marks", "groups"):
        assert len(get(f"/api/pictures?kind={kind}")[1]) == len(E.styles.CHOICES[kind])
    assert get("/api/pictures?kind=nope") == (200, {}) and get("/api/pictures") == (200, {})
    real_tick, count = editor.session.preview.tick, []
    editor.session.preview.tick = lambda dt: count.append(1) or (_ for _ in ()).throw(RuntimeError("made up"))
    frame()
    time.sleep(0.3)
    editor.session.preview.tick = real_tick
    assert count and frame() is not None and get("/api/state")[0] == 200, "a problem in the preview doesn't stop the editor"
    print("odd requests: never stop the editor")

    # ---- opening it twice
    where = folder / "editor.json"
    assert E.already_open(where) is None
    where.write_text(json.dumps({"port": port, "key": key}), encoding="utf-8")
    assert E.already_open(where) == (editor.url, E.BUILD) and len(E.BUILD) == 16
    opened = []
    E.webbrowser.open = opened.append
    (folder / "editor.log").write_text("the log of the one that's running", encoding="utf-8")
    E.main(["--folder", str(folder)])
    assert opened == [editor.url] and (folder / "editor.log").read_text(encoding="utf-8").startswith("the log")
    for junk in ({"port": port, "key": "wrong"}, {"port": 1, "key": key}, {"port": "x"}, {}, []):
        where.write_text(json.dumps(junk), encoding="utf-8")
        assert E.already_open(where) is None, junk
    where.write_text("{", encoding="utf-8")
    assert E.already_open(where) is None
    label("LAST")
    results["last"] = state["panel"]
    print("opening it twice: opens the one that's already running, and keeps its log")


def in_background(editor, folder):
    try:
        checks(editor, folder)
        results["ok"] = True
    except BaseException as e:
        results["error"] = e
    finally:
        editor.stop()


with tempfile.TemporaryDirectory() as tmp:
    folder = pathlib.Path(tmp) / "my setup"
    panel = P.starter()
    for key, b in panel["buttons"].items():
        if "choices" in b:
            b["choices"] = ["f1", "f2", "f3"]
        elif not b.get("in_game"):
            b["keys"] = {"15": "ralt+d"}.get(key, "n")
    P._write(folder / "original" / "ship.json", P.clean(panel))
    (folder / "config.json").write_text("{ not json", encoding="utf-8")        # it must still open
    editor = E.Editor(E.Session(P.Store(folder), *E.read_settings(folder)))
    threading.Thread(target=in_background, args=(editor, folder), daemon=True).start()
    editor.run()
    if "error" in results:
        raise results["error"]
    assert results.get("ok")
    try:
        socket.create_connection(("127.0.0.1", editor.port), 1).close()
        raise AssertionError("it must stop listening when it closes")
    except OSError:
        pass

    # closing keeps unsaved changes, and opening it again brings them back
    session = E.Session(P.Store(folder), *E.read_settings(folder))
    assert session.settings == {"joystick": 1, "keys_checked": False}
    for junk in ("{", "[]", '{"joystick": "x"}', '{"joystick": 99}', '{"keys_checked": "yes"}', '{"keys_checked": 1}'):
        (folder / "editor-settings.json").write_text(junk)
        assert E.Session(P.Store(folder), *E.read_settings(folder)).settings == {"joystick": None, "keys_checked": False}, junk
    (folder / "editor-settings.json").write_text('{"joystick": 0.5, "keys_checked": true}')
    assert E.Session(P.Store(folder), *E.read_settings(folder)).settings == {"joystick": 0.5, "keys_checked": True}
    session = E.Session(P.Store(folder), *E.read_settings(folder))
    assert session.draft == results["last"] and session.draft != session.saved
    state = session.everything()
    assert "unsaved changes from last time" in state["message"] and state["unsaved"]
    assert session.everything()["message"] == "", "only said once"
    session.discard()
    session.save_draft("ship")
    kept = P.Store(folder).draft_file("ship")
    assert not kept.exists()
    for junk in (b"{", b"[]", b'{"format": 1, "buttons": {"18": {}}}'):
        kept.write_bytes(junk)
        assert E.Session(P.Store(folder), *E.read_settings(folder)).draft == session.saved, "a damaged one is ignored"
    kept.unlink()
    print("closing: unsaved changes are kept and come back, and it stops listening")

    # it closes by itself once the page has been gone for a while
    E.IDLE_STOP_S = 1.2
    editor = E.Editor(E.Session(P.Store(folder), *E.read_settings(folder)))
    started = time.monotonic()
    editor.run()
    assert 1.0 < time.monotonic() - started < 6
    print("idle: closes by itself")

    # starting from older settings
    old, new = pathlib.Path(tmp) / "old", pathlib.Path(tmp) / "new"
    old.mkdir()
    settings = {"sc_keys": {"buttons": {"11": {"label": "GEAR", "keys": "n", "name": "LANDING GEAR", "state": "gear"}}}}
    (old / "config.json").write_text(json.dumps(settings), encoding="utf-8")
    (old / "state.json").write_text('{"glow": 0.4}', encoding="utf-8")
    before = {f.name: f.read_bytes() for f in old.iterdir()}
    E.main(["--start-from", str(old), "--folder", str(new)])
    assert P.Store(new).original()["buttons"]["11"]["preset"] == "gear"
    assert {n: (new / n).read_bytes() for n in before} == before == {f.name: f.read_bytes() for f in old.iterdir()}
    try:
        E.main(["--start-from", str(old), "--folder", str(new)])
        raise AssertionError("it must never replace the panel you started with")
    except SystemExit as e:
        assert "nothing was changed" in str(e)
    assert E.read_settings(new)[1] == {"glow": 0.4}
    print("older settings: copied exactly, and never replaced")
print("ALL OK")
