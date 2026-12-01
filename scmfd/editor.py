"""The panel editor: a page in your browser that shows every change on a live preview.

  python -m scmfd.editor                       open the editor
  python -m scmfd.editor --start-from FOLDER   start with the panel in older settings (FOLDER\\config.json)

The page is only available on this PC. Its address has a new random key each time, and every request needs that key,
so other websites can't change your panel. Nothing here sends keys or controls the MFD (see preview.py). With Show on
MFD, the MFD app asks for pictures of the preview and decides whether to show them (see mirror.py)."""
import argparse
import copy
import hashlib
import hmac
import json
import logging
import queue
import secrets
import socket
import sys
import threading
import time
import urllib.request
import webbrowser
import zlib
from concurrent.futures import Future, TimeoutError as FutureTimeout
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from . import config, keys, layout, panel as panels, styles
from .panel import PanelError
from .preview import SITUATIONS, Preview

log = logging.getLogger("scmfd.editor")
WEB = Path(__file__).parent / "web"
FILES = {"/": ("index.html", "text/html; charset=utf-8"), "/editor.css": ("editor.css", "text/css; charset=utf-8"),
         "/editor.js": ("editor.js", "text/javascript; charset=utf-8"), "/icon.svg": ("icon.svg", "image/svg+xml")}
FPS = 30
WATCHED_S = 3.0          # draw while the page has asked for a picture this recently
WAIT_S = 10.0            # how long the page waits for a new picture before asking again
IDLE_STOP_S = 600.0      # close once the page has been gone for this long
MAX_BODY = 256 * 1024
MAX_UNDO = 200
MERGE_S = 1.5            # typing in the same box counts as one change, unless you pause for this long
DRAFT_SAVE_S = 1.0
MFD_WAIT_S = 1.0         # how long the MFD app waits for a new picture before asking again
MFD_GONE_S = 4.0         # the MFD app has closed if it hasn't asked for this long
PAGE_GONE_S = 75.0       # the page has closed if it's been quiet for this long (hidden pages check in once a minute)
MFD_BLOCKED = ("game", "screen", "setup", "starting")      # why the MFD app can't show the preview
MODIFIERS = ("lctrl", "lshift", "lalt", "rctrl", "rshift", "ralt")


def _build():
    """Changes whenever any part of the app does."""
    folder, total = Path(__file__).parent, hashlib.sha256()
    for f in sorted(folder.rglob("*")):
        if f.is_file() and "__pycache__" not in f.parts:
            total.update(f.relative_to(folder).as_posix().encode() + b"\0" + f.read_bytes())
    return total.hexdigest()[:16]


BUILD = _build()


class Conflict(Exception):
    """The panel was changed somewhere else, such as in another tab."""


class Session:
    """The draft being edited, its undo history and the preview. Only used from the main thread."""

    def __init__(self, store, cfg, state):
        self.store = store
        self.saved, self.message = store.load()
        self.sets, problem = store.load_sets()
        self.message = " ".join(m for m in (self.message, problem) if m)
        self.draft = copy.deepcopy(self.saved)
        self.draft_path = store.folder / "draft.json"
        self._save_draft_at = None
        try:
            if self.draft_path.exists():
                draft = store.read(self.draft_path)
                if draft != self.saved:
                    self.draft = draft
                    self.message = (self.message + " " if self.message else "") + \
                        "Your unsaved changes from last time are back. Press Discard if you don't want them."
        except (OSError, ValueError) as e:
            log.warning("couldn't read the unsaved changes: %s", e)
        self.undo_list, self.redo_list, self.merge = [], [], None
        self.settings_path = store.folder / "editor-settings.json"
        self.settings = {"joystick": None}       # below this height (0-1), your joystick hides the screen
        try:
            self._use_settings(json.loads(self.settings_path.read_text(encoding="utf-8")))
        except (OSError, ValueError, AttributeError):
            pass
        self.usual = {"minutes": cfg["hangar"].get("closing_soon_min", 30),
                      "assists": dict(cfg.get("ship_page", {}).get("assist_defaults", {}))}
        self.rev = 1
        self.mode = "edit"             # or "try": what the MFD's buttons do while the preview is on the MFD
        self.picked = [0, ""]          # how many buttons have been chosen on the MFD, and the last one
        self.preview = Preview(self.draft, cfg, state)

    # ---- changes -------------------------------------------------------------
    def _use(self, panel):
        self.preview.set_panel(panel)
        self.draft = panel
        self.rev += 1
        if self._save_draft_at is None:
            self._save_draft_at = time.monotonic() + DRAFT_SAVE_S

    def change(self, data):
        if data.get("rev") != self.rev:
            raise Conflict
        new = panels.clean(data.get("panel"))
        if new != self.draft:
            merge, now = data.get("merge"), time.monotonic()
            merge = merge if isinstance(merge, str) else None
            same = merge and self.merge and self.merge[0] == merge and now - self.merge[1] < MERGE_S and self.undo_list
            if not same:
                self.undo_list = (self.undo_list + [self.draft])[-MAX_UNDO:]
            self.merge = (merge, now) if merge else None
            self.redo_list.clear()
            self._use(new)
        return self.changes()

    def _replace(self, panel):
        """Change everything at once. It can be undone."""
        if panel != self.draft:
            self.undo_list = (self.undo_list + [self.draft])[-MAX_UNDO:]
            self.redo_list.clear()
            self.merge = None
            self._use(copy.deepcopy(panel))
        return self.changes()

    def undo(self, data=None):
        if self.undo_list:
            self.redo_list.append(self.draft)
            self.merge = None
            self._use(self.undo_list.pop())
        return self.changes()

    def redo(self, data=None):
        if self.redo_list:
            self.undo_list.append(self.draft)
            self.merge = None
            self._use(self.redo_list.pop())
        return self.changes()

    def discard(self, data=None):
        return self._replace(self.saved)

    def original(self, data=None):
        return self._replace(self.store.original())

    def save(self, data=None):
        if data is not None and data.get("rev") != self.rev:
            raise Conflict
        self.saved = copy.deepcopy(self.store.save(self.draft))
        self.merge = None
        self.save_draft()
        return self.changes()

    def save_draft(self):
        """Keep unsaved changes in a file, in case the editor or PC stops."""
        self._save_draft_at = None
        try:
            if self.draft == self.saved:
                self.draft_path.unlink(missing_ok=True)
            else:
                panels._write(self.draft_path, self.draft)
        except OSError as e:
            log.warning("couldn't keep the unsaved changes: %s", e)

    def tick(self):
        if self._save_draft_at is not None and time.monotonic() >= self._save_draft_at:
            self.save_draft()

    # ---- your own color sets: saved straight away, and separate from the panel ----
    def save_set(self, data):
        """Add a color set. With "replace", update the one that already has this name."""
        name = panels.clean_set_name(data.get("name"))
        new = {"name": name, "colors": data.get("colors")}
        at = self._set_at(name)
        if at is not None and data.get("replace") is True:
            new["name"] = self.sets[at]["name"]
            self.sets = self.store.save_sets(self.sets[:at] + [new] + self.sets[at + 1:])
        else:
            self.sets = self.store.save_sets(self.sets + [new])
        return self.changes()

    def rename_set(self, data):
        at, to = self._set_at(data.get("name")), panels.clean_set_name(data.get("to"))
        if at is not None:
            self.sets = self.store.save_sets(self.sets[:at] + [dict(self.sets[at], name=to)] + self.sets[at + 1:])
        return self.changes()

    def delete_set(self, data):
        at = self._set_at(data.get("name"))
        if at is not None:
            self.sets = self.store.save_sets(self.sets[:at] + self.sets[at + 1:])
        return self.changes()

    def _set_at(self, name):
        name = name.casefold() if isinstance(name, str) else None
        return next((i for i, s in enumerate(self.sets) if s["name"].casefold() == name), None)

    # ---- the editor's own settings --------------------------------------------
    def _use_settings(self, data):
        value = data.get("joystick")
        if value is not None and (isinstance(value, bool) or not isinstance(value, (int, float)) or not 0.3 <= value <= 1):
            return
        self.settings["joystick"] = value

    def save_settings(self, data):
        self._use_settings(data)
        panels._write(self.settings_path, self.settings)
        return {"settings": self.settings}

    # ---- what the page needs ---------------------------------------------------
    def changes(self, data=None):
        """Everything that can change."""
        labels, notes = self.preview.labels()
        return {"rev": self.rev, "panel": self.draft, "unsaved": self.draft != self.saved,
                "can_undo": bool(self.undo_list), "can_redo": bool(self.redo_list),
                "is_original": self.draft == self.store.original(), "labels": labels, "sets": self.sets,
                "notes": panels.check(self.draft) + notes,
                "can_show": [name for name in SITUATIONS if self.preview.can_show(name)],
                "layout": {"places": self.preview.widget_places(), "room": layout.room(self.draft["widgets"]),
                           "fits": layout.where_fits(self.draft["widgets"])},
                "pretty": {c: panels.pretty(c) for b in self.draft["buttons"].values() for c in panels.combos(b) if c}}

    def everything(self, data=None):
        message, self.message = self.message, ""
        return dict(self.changes(), message=message, size=self.preview.area().w, places=self.preview.places(),
                    presets=panels.PRESETS, styles=styles.CHOICES, themes=panels.THEMES,
                    states={k: {"title": t, "does": d} for k, (t, d) in panels.STATES.items()},
                    colors={k: {"title": t, "use": u} for k, (t, u) in panels.COLORS.items()},
                    original_colors=self.store.original()["colors"], settings=self.settings,
                    widgets={"kinds": {k: v._asdict() for k, v in layout.KINDS.items()},
                             "areas": {k: v._asdict() for k, v in layout.AREAS.items()},
                             "new": {k: layout.new(k) for k in layout.KINDS}, "parts": layout.PARTS,
                             "server": layout.SERVER_SHOWS, "note_colors": layout.NOTE_COLORS,
                             "assists": layout.ASSISTS, "usual": self.usual, "default": layout.default(),
                             "max_minutes": layout.MAX_MINUTES, "note_letters": layout.NOTE_LETTERS},
                    situations={k: t for k, (t, _) in SITUATIONS.items()}, view=self.preview.defaults,
                    limits={"lines": panels.MAX_LINES, "line": panels.MAX_LINE, "name": panels.MAX_NAME,
                            "choices": panels.MAX_CHOICES, "set_name": panels.MAX_SET_NAME},
                    modifiers=[[k, panels.key_name(k)] for k in MODIFIERS],
                    keys=[[k, panels.key_name(k)] for k in keys.SCAN if k not in MODIFIERS])

    def show(self, data):
        if isinstance(data.get("button"), str):
            self.preview.show_button(data["button"])
        elif isinstance(data.get("situation"), str):
            self.preview.show(data["situation"])
        return {}

    def press(self, data):
        if isinstance(data.get("button"), str) and isinstance(data.get("down"), bool):
            self.preview.press(data["button"], data["down"], yours=True)
        return {}

    def let_go(self, data=None):
        self.preview.let_go()
        return {}

    def set_mode(self, data):
        if data.get("mode") in ("edit", "try") and data["mode"] != self.mode:
            self.mode = data["mode"]
            self.preview.let_go()
        return {}

    def mfd_button(self, data):
        """A button on the MFD itself, while the preview is on it: choose it here, or try it."""
        key, down = data.get("button"), data.get("down")
        if not isinstance(key, str) or not isinstance(down, bool) or key not in self.preview.places():
            return {}
        if self.mode == "try":
            self.preview.press(key, down, yours=True)
        elif down:
            self.picked = [self.picked[0] + 1, key]
        return {}

    def view(self, data):
        self.preview.view(data.get("glow"), data.get("brightness"))
        return {}

    def pretty(self, data):
        """How to show a key combo, or a PanelError if it can't be used."""
        combo = panels._combo(data.get("keys"), "keys")
        return {"keys": combo, "pretty": panels.pretty(combo)}

    def pictures(self, kind):
        if kind == "widgets":
            return self.preview.widget_pictures()
        return self.preview.pictures(kind) if kind in styles.CHOICES else {}


class Editor:
    """Runs the preview in the main thread, and answers the page from others."""
    GET = {"/api/state": "everything"}
    POST = {"/api/panel": "change", "/api/undo": "undo", "/api/redo": "redo", "/api/save": "save",
            "/api/discard": "discard", "/api/original": "original", "/api/show": "show", "/api/press": "press",
            "/api/let-go": "let_go", "/api/view": "view", "/api/pretty": "pretty", "/api/mode": "set_mode",
            "/api/settings": "save_settings", "/api/sets/save": "save_set", "/api/sets/rename": "rename_set", "/api/sets/delete": "delete_set"}

    def __init__(self, session, port=0):
        self.session = session
        self.key = secrets.token_urlsafe(24)
        self.jobs = queue.Queue()
        self.stopping = False
        self.watched_at = -99.0
        self.idle = 0.0
        self.news = threading.Condition(threading.RLock())
        self.no, self.frame_no, self.body, self.status = 0, 0, b"", "{}"
        self.size = session.preview.area().w
        self.show = False              # Show on MFD. This and the next three are only used with news locked
        self.mfd_at, self.mfd_blocked = -99.0, ""      # when the MFD app last asked, and why it can't show it
        self.page_at = time.monotonic()
        # kept in memory, so the page always matches this version, even if the files are updated
        self.files = {path: ((WEB / name).read_bytes(), kind) for path, (name, kind) in FILES.items()}
        self.server = Server(("127.0.0.1", port), Handler)
        self.server.editor = self
        self.port = self.server.server_address[1]
        self.hosts = {f"127.0.0.1:{self.port}", f"localhost:{self.port}"}
        self.url = f"http://127.0.0.1:{self.port}/#{self.key}"

    def call(self, fn, *args):
        """Run something in the main thread and wait for its result."""
        job = Future()
        self.jobs.put((job, fn, args))
        return job.result(timeout=15)

    def watch(self):
        """The page wants pictures."""
        asleep = time.monotonic() - self.watched_at > WATCHED_S
        self.watched_at = time.monotonic()
        if asleep:
            self.jobs.put(None)

    # ---- Show on MFD -------------------------------------------------------------
    def mfd(self):
        """"closed" (the MFD app isn't running), why it can't show the preview, "ready" or "showing"."""
        with self.news:
            if time.monotonic() - self.mfd_at > MFD_GONE_S:
                return "closed"
            return self.mfd_blocked or ("showing" if self.show else "ready")

    def set_show(self, on):
        with self.news:
            on = bool(on) and self.mfd() in ("ready", "showing")
            changed, self.show = on != self.show, on
            if changed:
                log.info("Show on MFD: %s", "on" if on else "off")
                self.news.notify_all()
        if changed and not on:
            self.jobs.put((Future(), self.session.let_go, ()))      # nothing stays pressed
        return {"mfd": self.mfd()}

    def _check_mfd(self):
        with self.news:
            gone = time.monotonic() - self.page_at > PAGE_GONE_S
            if self.show and (gone or self.mfd() != "showing"):
                self.set_show(False)

    def mfd_picture(self, blocked, have):
        """The MFD app asks for the preview: (its number, the picture), or None if it shouldn't be shown.
        There's no picture if the MFD already has it."""
        with self.news:
            self.mfd_at, self.mfd_blocked = time.monotonic(), blocked if blocked in MFD_BLOCKED else "setup" if blocked else ""
            if self.mfd_blocked and self.show:
                self.set_show(False)
            if not self.show and not self.news.wait_for(lambda: self.stopping or self.show, MFD_WAIT_S):
                return None
        self.watch()
        with self.news:
            self.news.wait_for(lambda: self.stopping or not self.show or (self.body and self.frame_no != have), MFD_WAIT_S)
            self.mfd_at = time.monotonic()
            if self.stopping or not self.show or not self.body:
                return None
            return self.frame_no, b"" if have == self.frame_no else self.body

    def stop(self):
        self.stopping = True
        self.jobs.put(None)

    def run(self):
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.2}, name="web", daemon=True).start()
        last = due = time.monotonic()
        try:
            while not self.stopping:
                now = time.monotonic()
                watched = now - self.watched_at < WATCHED_S
                self._do_jobs(max(0.0, due - now) if watched else 0.5)
                now = time.monotonic()
                self.session.tick()
                self._check_mfd()
                if now - self.watched_at < WATCHED_S:
                    if now >= due:
                        self._draw(now - last)
                        last, due = now, max(due + 1 / FPS, now)
                    if now - self.page_at < WATCHED_S or self.show:
                        self.idle = 0.0
                else:
                    self.idle += min(now - last, 5.0)      # time asleep doesn't count
                    last = due = now
                    if self.idle > IDLE_STOP_S:
                        log.info("nothing has used the editor for a while, so it's closing")
                        break
        finally:
            self.session.save_draft()
            self.server.shutdown()
            self.server.server_close()
            self.session.preview.close()

    def _do_jobs(self, wait):
        try:
            job = self.jobs.get(timeout=wait) if wait > 0 else self.jobs.get_nowait()
            while True:
                if job is not None:
                    future, fn, args = job
                    if future.set_running_or_notify_cancel():
                        try:
                            future.set_result(fn(*args))
                        except Exception as e:
                            future.set_exception(e)
                job = self.jobs.get_nowait()
        except queue.Empty:
            pass

    def _draw(self, dt):
        preview = self.session.preview
        try:
            changed = preview.tick(dt)
        except Exception:
            log.exception("the preview had a problem, so it went back to flying")
            try:
                preview.show("flying")
            except Exception:
                log.exception("and it couldn't go back to flying")
            return
        status = json.dumps(dict(preview.status(), mfd=self.mfd(), picked=self.session.picked))
        if changed or status != self.status or not self.body:
            if changed or not self.body:
                squeeze = zlib.compressobj(1, zlib.DEFLATED, 31)       # gzip, quickly
                body = squeeze.compress(preview.frame) + squeeze.flush()
            else:
                body = self.body
            with self.news:
                self.body, self.status, self.frame_no = body, status, preview.frame_no
                self.size = preview.area().w
                self.no += 1
                self.news.notify_all()

    def next_frame(self, after, have):
        """Wait for something new: (number, picture's number, status, picture), or None. There's no picture if
        the page already has it."""
        self.watch()
        with self.news:
            if not self.news.wait_for(lambda: self.stopping or (self.no and self.no != after), WAIT_S) or self.stopping:
                return None
            return self.no, self.frame_no, self.status, b"" if have == self.frame_no else self.body


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):       # nothing else can take over this port
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

    def handle_error(self, request, client_address):
        if not isinstance(sys.exc_info()[1], (ConnectionError, TimeoutError)):     # the page just closed
            log.exception("a request failed")


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version, sys_version = "scmfd", ""
    timeout = 30

    @property
    def editor(self):
        return self.server.editor

    def log_message(self, *args):
        pass

    def _send(self, status, body=b"", kind="application/json", headers=()):
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Cross-Origin-Opener-Policy", "same-origin")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Security-Policy",
                         "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
                         "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
        for name, value in headers:
            self.send_header(name, value)
        self.end_headers()
        if body and self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, status, data):
        self._send(status, json.dumps(data).encode("utf-8"))

    def _refuse(self, status, text):
        self.close_connection = True
        self._json(status, {"error": text})
        # Read and ignore the rest of the request. If any of it's left, Windows can drop the connection before
        # the reply arrives, and the page would think the editor had closed.
        try:
            self.connection.shutdown(socket.SHUT_WR)
            self.connection.settimeout(0.5)
            left, end = 4 * MAX_BODY, time.monotonic() + 2.0
            while left > 0 and time.monotonic() < end:
                part = self.rfile.read1(65536)
                if not part:
                    break
                left -= len(part)
        except OSError:
            pass

    def _allowed(self, api):
        """Only this page, on this PC, with this run's key."""
        hosts = self.headers.get_all("Host") or []
        if len(hosts) != 1 or hosts[0].lower() not in self.editor.hosts:      # stops DNS rebinding
            self._refuse(403, "That address can't be used")
            return False
        if not api:
            return True
        origin = self.headers.get("Origin")
        if (origin is not None and origin.lower() not in {f"http://{h}" for h in self.editor.hosts}) or \
                self.headers.get("Sec-Fetch-Site", "same-origin") not in ("same-origin", "none"):
            self._refuse(403, "Other websites can't use the editor")
            return False
        key = (self.headers.get("X-Editor-Key") or "").encode("utf-8", "replace")
        if not hmac.compare_digest(key, self.editor.key.encode("utf-8")):
            self._refuse(403, "Open the editor with edit.bat")
            return False
        if self.headers.get("X-From") != "mfd":
            with self.editor.news:
                self.editor.page_at = time.monotonic()
                self.editor.idle = 0.0
        return True

    def do_GET(self):
        url = urlsplit(self.path)
        api = url.path.startswith("/api/")
        if not self._allowed(api):
            return
        if not api:
            if url.path not in FILES:
                self._refuse(404, "Not found")
                return
            self._send(200, *self.editor.files[url.path])
            return
        query = parse_qs(url.query)

        def number(name):
            try:
                return int(query.get(name, ["-1"])[0])
            except ValueError:
                return -1

        if url.path == "/api/frame":
            new = self.editor.next_frame(number("after"), number("have"))
            if new is None:
                self._send(204)
                return
            no, frame_no, status, body = new
            headers = [("X-No", str(no)), ("X-Frame", str(frame_no)), ("X-Status", status)]
            if body:
                headers.append(("Content-Encoding", "gzip"))
            self._send(200, body, "application/octet-stream", headers)
        elif url.path == "/api/pictures":
            self._run(self.editor.session.pictures, query.get("kind", [""])[0])
        elif url.path == "/api/mfd/picture":
            new = self.editor.mfd_picture(query.get("blocked", [""])[0], number("have"))
            if new is None:
                self._send(200, b"", "application/octet-stream", [("X-Show", "0")])
            else:
                self._send(200, new[1], "application/octet-stream",
                           [("X-Show", "1"), ("X-Frame", str(new[0])), ("X-Size", str(self.editor.size))])
        elif url.path == "/api/ping":
            self._json(200, {"scmfd": True, "build": BUILD})
        elif url.path in self.editor.GET:
            self._run(getattr(self.editor.session, self.editor.GET[url.path]))
        else:
            self._refuse(404, "Not found")

    do_HEAD = do_GET

    def do_POST(self):
        if not self._allowed(True):
            return
        path = urlsplit(self.path).path
        name = self.editor.POST.get(path)
        if name is None and path not in ("/api/mfd/show", "/api/mfd/button", "/api/stop"):
            self._refuse(404, "Not found")
            return
        if self.headers.get_content_type() != "application/json" or self.headers.get("Transfer-Encoding"):
            self._refuse(415, "That isn't something the editor understands")
            return
        try:
            length = int(self.headers.get("Content-Length", ""))
        except ValueError:
            length = -1
        if not 0 <= length <= MAX_BODY:
            self._refuse(413, "That's too big")
            return
        try:
            data = json.loads(self.rfile.read(length).decode("utf-8"))
            if not isinstance(data, dict):
                raise ValueError
        except (ValueError, RecursionError):
            self._refuse(400, "That isn't something the editor understands")
            return
        if path == "/api/mfd/show":
            self._json(200, self.editor.set_show(data.get("on") is True))
        elif path == "/api/mfd/button":
            if self.editor.mfd() == "showing":
                self._run(self.editor.session.mfd_button, data)
            else:
                self._json(200, {})        # the MFD's buttons only work here while the preview is on it
        elif path == "/api/stop":
            self._json(200, {})
            log.info("a newer version of the editor is starting, so this one is closing")
            self.editor.stop()
        else:
            self._run(getattr(self.editor.session, name), data)

    def _run(self, fn, *args):
        try:
            self._json(200, self.editor.call(fn, *args))
        except PanelError as e:
            self._json(422, {"error": str(e), "where": e.where})
        except Conflict:
            self._json(409, {"error": "This panel was also changed in another tab, so here's that version."})
        except FutureTimeout:
            self._json(503, {"error": "The editor is busy. Try again."})
        except OSError as e:
            log.exception("couldn't save")
            self._json(500, {"error": f"Windows couldn't save it: {e.strerror or 'unknown error'}"})
        except Exception:
            log.exception("a request failed")
            self._json(500, {"error": "Something went wrong. Details are in my-setup\\editor.log."})


# ---- starting it -----------------------------------------------------------------------
def read_settings(folder):
    """(settings, state) from a my-setup folder. Problems never stop the editor: it uses the defaults instead."""
    out = []
    for name in ("config.json", "state.json"):
        try:
            data = json.loads((folder / name).read_text(encoding="utf-8"))
            out.append(data if isinstance(data, dict) else {})
        except FileNotFoundError:
            out.append({})
        except (OSError, ValueError) as e:
            log.warning("couldn't read %s, so the defaults are used: %s", name, e)
            out.append({})
    return config._merge(config.DEFAULTS, out[0]), out[1]


def start_from(old, folder):
    """Copy older settings into an empty my-setup folder, and use their panel as the one to start with."""
    store = panels.Store(folder)
    raw = (old / "config.json").read_bytes()
    panel = store.start_from(config._merge(config.DEFAULTS, json.loads(raw.decode("utf-8"))))
    for name in ("config.json", "state.json"):
        if (old / name).exists() and not (folder / name).exists():
            (folder / name).write_bytes((old / name).read_bytes())
    return panel


def _open_url(url, key, body=None, timeout=2):
    headers = {"X-Editor-Key": key, "X-From": "mfd"}      # this isn't the page
    if body is not None:
        headers["Content-Type"] = "application/json"
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))       # never through a proxy
    with opener.open(urllib.request.Request(url, data=body, headers=headers), timeout=timeout) as reply:
        return json.loads(reply.read(1000))


def replace_older(path, build):
    """Close an editor that's from a different version (it keeps its unsaved changes). True if it's closed."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        _open_url(f"http://127.0.0.1:{int(data['port'])}/api/stop", str(data["key"]), b"{}")
    except (OSError, ValueError, KeyError, TypeError):
        return False              # it's too old to be asked
    for _ in range(40):
        found = already_open(path)
        if found is None and not path.exists():
            return True
        if found and found[1] != build:
            return False          # another one has already taken its place
        time.sleep(0.2)
    return False


def already_open(path):
    """(address, version) of an editor that's already running, or None."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        port, key = int(data["port"]), str(data["key"])
        reply = _open_url(f"http://127.0.0.1:{port}/api/ping", key)
        if reply.get("scmfd") is True:
            return f"http://127.0.0.1:{port}/#{key}", str(reply.get("build", ""))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass
    return None


def main(argv=None):
    ap = argparse.ArgumentParser(prog="scmfd.editor", description="Edit your MFD panel in a browser")
    ap.add_argument("--start-from", metavar="FOLDER", type=Path, help="start with the panel in older settings, then exit")
    ap.add_argument("--folder", type=Path, default=config.DATA, help="where your settings and panels are kept")
    ap.add_argument("--port", type=int, default=0, help="use this port instead of any free one")
    ap.add_argument("--no-browser", action="store_true", help="don't open the browser, just show the address")
    args = ap.parse_args(argv)
    args.folder.mkdir(parents=True, exist_ok=True)

    if args.start_from:
        try:
            panel = start_from(args.start_from, args.folder)
        except FileExistsError:
            sys.exit("There's already a panel to start with, so nothing was changed.")
        print(f"Done: {len(panel['buttons'])} buttons and {len(panel['groups'])} groups.")
        return

    where = args.folder / "editor.json"
    found = already_open(where)
    if found and found[1] != BUILD and replace_older(where, found[1]):
        found = None
    url = found[0] if found else None
    if url:
        if args.no_browser:
            print(f"Already open: {url}", flush=True)
        else:
            webbrowser.open(url)
        return
    # only now, because starting a new log erases the old one
    handlers = [logging.FileHandler(args.folder / "editor.log", mode="w", encoding="utf-8")]
    if sys.stderr is not None:
        handlers.append(logging.StreamHandler())
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s", handlers=handlers)
    try:
        editor = Editor(Session(panels.Store(args.folder), *read_settings(args.folder)), args.port)
        where.write_text(json.dumps({"port": editor.port, "key": editor.key}), encoding="utf-8")
        log.info("the editor is ready on port %d", editor.port)       # the key is never logged
        try:
            if args.no_browser:
                print(f"Open {editor.url}", flush=True)
            else:
                webbrowser.open(editor.url)
            editor.run()
        except KeyboardInterrupt:
            pass
        finally:
            where.unlink(missing_ok=True)
        log.info("closed")
    except Exception:
        log.exception("the editor couldn't run")
        raise


if __name__ == "__main__":
    main()
