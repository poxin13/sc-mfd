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

from . import __version__, config, keys, layout, panel as panels, ships as ship_list, situation as situations, styles
from .mirror import MAX_COMMANDS, usable as app_may_use
from .book import Book, panel_popup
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
MAX_RESTORE = 2 * 1024 * 1024      # a backup is the one thing the page sends that can be bigger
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
    if config.FROZEN:                    # the built program: its code is inside SC-MFD.exe, which changes with every build
        st = Path(sys.executable).stat()
        total.update(f"{st.st_size}:{st.st_mtime_ns}".encode())
    for f in sorted(folder.rglob("*")):
        if f.is_file() and "__pycache__" not in f.parts:
            total.update(f.relative_to(folder).as_posix().encode() + b"\0" + f.read_bytes())
    return total.hexdigest()[:16]


BUILD = _build()


class Conflict(Exception):
    """Something was changed somewhere else, such as in another tab or on the MFD."""
    def __init__(self, text="This panel was also changed in another tab, so here's that version."):
        super().__init__(text)


class Doc:
    """One of your panels while you edit it."""
    def __init__(self, saved, rev):
        self.saved, self.draft = saved, copy.deepcopy(saved)
        self.undo_list, self.redo_list, self.merge = [], [], None
        self.rev = rev             # changes whenever the draft does, and is never used again
        self.keep_at = None        # when to keep its unsaved changes in a file


class Session:
    """Your panels while you edit them, the switch, and the preview. Only used from the main thread.

    Changes to a panel are drafts until you save them, and each panel has its own undo. Your library and the switch
    are different: adding, deleting or swapping panels happens straight away."""

    def __init__(self, store, cfg, state):
        self.store = store
        problems = []
        try:
            store.set_up()
        except (OSError, ValueError) as e:
            problems.append(f"Your panels couldn't be set up ({e}).")
        problems += store.library()[1]
        self.book = Book(store)          # the saved panels and the switch, the same way the MFD app follows them
        self._ships = (None, [])         # (when state.json changed, the ships you've sat in)
        self.position = "1"              # the switch position you're working on
        self.stamp = 1                   # goes up with every change, so pages know when to ask for the newest version
        self._rev = 0
        self.sets, problem = store.load_sets()
        problems.append(problem)
        try:
            self.first = store.original()
        except (OSError, ValueError) as e:
            self.first = panels.starter()
            problems.append(f"The panel you started with couldn't be read ({e}). Its file hasn't been changed.")
        old_draft = store.folder / "draft.json"           # from before there were several panels
        if old_draft.exists() and not store.draft_file(panels.FIRST).exists():
            try:
                store.drafts.mkdir(exist_ok=True)
                old_draft.rename(store.draft_file(panels.FIRST))
            except OSError as e:
                log.warning("couldn't move the unsaved changes: %s", e)
        self.docs = {pid: self._open_doc(pid, panel) for pid, panel in self.book.panels.items()}
        unsaved = [doc.draft["name"] for doc in self.docs.values() if doc.draft != doc.saved]
        if unsaved:
            problems.append("Your unsaved changes from last time are back" + (f" ({', '.join(unsaved)})" if len(self.docs) > 1 else "")
                            + ". Press Discard if you don't want them.")
        self.message = " ".join(m for m in problems if m)
        self.deleted = store.deleted()
        self.removed = {}                # deleted panel's file -> where it was on the switch: {position: index}
        self.spread = []                 # what "use on every panel" changed, to undo it: [(panel, its rev), ...]
        self.settings_path = store.folder / "editor-settings.json"
        # joystick: below this height (0-1), your joystick hides the screen. keys_checked: you've said the keys match
        # your own keybinds, for the setup list
        self.settings = {"joystick": None, "keys_checked": False}
        try:
            self._use_settings(json.loads(self.settings_path.read_text(encoding="utf-8")))
        except (OSError, ValueError, AttributeError):
            pass
        # every ship's name, to choose from for the panels that change by themselves: from the ship list on this PC,
        # unless you've switched it off. The editor never fetches it.
        known = ship_list.load(store.folder).titles() if (cfg.get("ships") or {}).get("enabled", True) else []
        self.all_ships = [name for name in known if situations.ship_name(name)]
        self.usual = {"minutes": cfg["hangar"].get("closing_soon_min", 30),
                      "assists": dict(cfg.get("ship_page", {}).get("assist_defaults", {}))}
        self.mode = "edit"             # or "try": what the MFD's buttons do while the preview is on the MFD
        self.picked = [0, ""]          # how many buttons have been chosen on the MFD, and the last one
        self.shown = self.current
        self.preview = Preview(self.draft, cfg, state, self.shown)
        self.preview.name_of = lambda pid: self.docs[pid].draft["name"] if pid in self.docs else None
        self.preview.on_open = self._opened

    # ---- the panel you're editing ----------------------------------------------
    @property
    def current(self):
        """The id of the panel you're editing, which is also the one in the preview."""
        return self.book.at(self.position)

    @property
    def doc(self):
        return self.docs[self.current]

    @property
    def draft(self):
        return self.doc.draft

    @property
    def saved(self):
        return self.doc.saved

    @property
    def rev(self):
        return self.doc.rev

    def _next_rev(self):
        self._rev += 1
        return self._rev

    def _open_doc(self, pid, panel):
        """Get a panel ready to edit, with any unsaved changes from before."""
        doc = Doc(copy.deepcopy(panel), self._next_rev())
        try:
            if self.store.draft_file(pid).exists():
                doc.draft = self.store.read(self.store.draft_file(pid))
        except (OSError, ValueError) as e:
            log.warning("couldn't read the unsaved changes for %s: %s", pid, e)
        return doc

    def _doc_for(self, data, check_rev=True):
        """(id, its Doc) for a request. The page says which panel it means, because the MFD's switch can change which
        one you're editing at any time."""
        pid = self.current if data is None else data.get("id", self.current)
        doc = self.docs.get(pid) if isinstance(pid, str) else None
        if doc is None:
            raise Conflict("That panel isn't in your library any more.")
        if check_rev and data is not None and data.get("rev") != doc.rev:
            raise Conflict
        return pid, doc

    def _show(self, popup=False):
        """Show the panel you're editing, if it isn't already."""
        self.stamp += 1
        pid = self.current
        if pid != self.shown:
            self.shown = pid
            self.preview.switch_panel(pid, self.draft, self._popup() if popup else "")
        elif popup:
            self.preview.app.popup_text(self._popup())

    def _popup(self):
        return panel_popup(self.position, self.draft["name"], self.book.place(self.position))

    def select(self, data):
        """Choose a panel to edit. position: the switch position you chose it on."""
        pid, position = data.get("open"), data.get("position")
        self._doc_for({"id": pid}, check_rev=False)
        self._select(pid, position if position in panels.POSITIONS else None)
        return self.changes()

    def _select(self, pid, position=None):
        if position is None and pid not in self.book.switch[self.position]:
            position = next((p for p, ids in self.book.switch.items() if pid in ids), None)
        self.position = position or self.position
        self.book.open(self.position, pid)
        self._show()

    def _opened(self, pid):
        """You opened a panel with one of the buttons you're trying."""
        self.book.open(self.position, pid)
        self._show(popup=True)

    # ---- changes -------------------------------------------------------------
    def _use(self, pid, doc, panel):
        if pid == self.shown:
            self.preview.set_panel(panel)
        doc.draft, doc.rev = panel, self._next_rev()
        self.stamp += 1
        if doc.keep_at is None:
            doc.keep_at = time.monotonic() + DRAFT_SAVE_S

    def change(self, data):
        pid, doc = self._doc_for(data)
        new = panels.clean(data.get("panel"))
        if new != doc.draft:
            merge, now = data.get("merge"), time.monotonic()
            merge = merge if isinstance(merge, str) else None
            same = merge and doc.merge and doc.merge[0] == merge and now - doc.merge[1] < MERGE_S and doc.undo_list
            if not same:
                doc.undo_list = (doc.undo_list + [doc.draft])[-MAX_UNDO:]
            doc.merge = (merge, now) if merge else None
            doc.redo_list.clear()
            self._use(pid, doc, new)
        return dict(self.changes(), sent_rev=doc.rev)

    def _replace(self, pid, doc, panel):
        """Change everything at once. It can be undone."""
        if panel != doc.draft:
            doc.undo_list = (doc.undo_list + [doc.draft])[-MAX_UNDO:]
            doc.redo_list.clear()
            doc.merge = None
            self._use(pid, doc, copy.deepcopy(panel))

    def _step_back(self, pid, doc):
        if doc.undo_list:
            doc.redo_list.append(doc.draft)
            doc.merge = None
            self._use(pid, doc, doc.undo_list.pop())

    def undo(self, data=None):
        self._step_back(*self._doc_for(data, check_rev=False))
        return self.changes()

    def redo(self, data=None):
        pid, doc = self._doc_for(data, check_rev=False)
        if doc.redo_list:
            doc.undo_list.append(doc.draft)
            doc.merge = None
            self._use(pid, doc, doc.redo_list.pop())
        return self.changes()

    def discard(self, data=None):
        pid, doc = self._doc_for(data, check_rev=False)
        self._replace(pid, doc, doc.saved)
        return self.changes()

    def save(self, data=None):
        self._save(*self._doc_for(data))
        return self.changes()

    def save_all(self, data=None):
        """Save every panel with unsaved changes. If one can't be saved, the others still are."""
        self._doc_for(data)
        problem = None
        for pid, doc in list(self.docs.items()):
            if doc.draft != doc.saved:
                try:
                    self._save(pid, doc)
                except OSError as e:
                    problem = problem or e
        if problem:
            raise problem
        return self.changes()

    def _save(self, pid, doc):
        doc.saved = copy.deepcopy(self.store.save(doc.draft, pid))
        doc.merge = None
        self.stamp += 1
        self.save_draft(pid)
        self._refresh()

    def save_draft(self, pid):
        """Keep a panel's unsaved changes in a file, in case the editor or PC stops."""
        doc, path = self.docs[pid], self.store.draft_file(pid)
        doc.keep_at = None
        try:
            if doc.draft == doc.saved:
                path.unlink(missing_ok=True)
            else:
                panels._write(path, doc.draft)
        except OSError as e:
            log.warning("couldn't keep the unsaved changes for %s: %s", pid, e)

    def save_drafts(self):
        """Keep every panel's unsaved changes, before closing."""
        for pid, doc in self.docs.items():
            if doc.keep_at is not None or doc.draft != doc.saved:
                self.save_draft(pid)

    def tick(self):
        now = time.monotonic()
        for pid, doc in self.docs.items():
            if doc.keep_at is not None and now >= doc.keep_at:
                self.save_draft(pid)
        before = dict(self.book.panels)
        if self.book.poll(now):
            self._follow(before)

    def _follow(self, before):
        """Something changed outside the editor, such as a panel put on the switch in the MFD's MENU. Your unsaved
        changes are always kept."""
        for pid, panel in self.book.panels.items():
            doc = self.docs.get(pid)
            if doc is None:
                self.docs[pid] = self._open_doc(pid, panel)
            elif panel is not before.get(pid) and panel != doc.saved:
                unchanged, doc.saved = doc.draft == doc.saved, copy.deepcopy(panel)
                if unchanged:
                    self._replace(pid, doc, panel)
        self._tidy_docs()
        self._show()

    def _tidy_docs(self):
        for pid in set(self.docs) - set(self.book.panels):
            self.save_draft(pid)           # in case it's put back
            del self.docs[pid]
        self.docs = {pid: self.docs[pid] for pid in self.book.panels}

    # ---- your library and the switch: saved straight away --------------------------
    def set_switch(self, data):
        """Put these panels on one switch position. was: the ones the page thought were there, so a change that was
        just made on the MFD is never lost. open: a panel to show next."""
        position, was, ids, opened = (data.get(k) for k in ("position", "was", "ids", "open"))
        if position not in panels.POSITIONS:
            raise PanelError("The switch has positions 1, 2 and 3", "switch")
        self._refresh()
        if was != self.book.switch[position]:
            raise Conflict("The switch was just changed somewhere else, so here's the newest version.")
        self._save_switch({**self.book.switch, position: ids})
        if isinstance(opened, str) and opened in self.docs:
            self._select(opened, position if opened in self.book.switch[position] else None)
        self._show()
        return self.changes()

    def set_auto(self, data):
        """Choose the panel one switch position shows by itself in one situation, or none. Saved straight away. A panel
        that isn't on that position yet is put on it too. was: the panel the page thought it had, so a change just made
        somewhere else is never lost."""
        position, key, pid, was = (data.get(k) for k in ("position", "situation", "panel", "was"))
        if position not in panels.POSITIONS:
            raise PanelError("The switch has positions 1, 2 and 3", "auto")
        key = situations.clean_key(key)
        if key is None:
            raise PanelError("That isn't a situation, or a ship's name can't be like that", "auto")
        self._refresh()
        rules = {p: dict(r) for p, r in self.book.auto.items()}
        if was != rules[position].get(key):
            raise Conflict("That was just changed somewhere else, so here's the newest version.")
        if pid in (None, ""):
            rules[position].pop(key, None)
        else:
            if not isinstance(pid, str) or pid not in self.docs:
                raise PanelError("That panel isn't in your library any more", "auto")
            ids = list(self.book.switch[position])
            if pid not in ids:
                if len(ids) >= panels.MAX_ON_POSITION:
                    raise PanelError(f"Position {position} already has {panels.MAX_ON_POSITION} panels. Take one off "
                                     "first", "auto")
                self._save_switch({**self.book.switch, position: ids + [pid]})
            rules[position][key] = pid
        self.store.save_auto(rules, self.docs)
        self._refresh()
        return self.changes()

    def set_control(self, data):
        """Choose what one of the MFD's other controls does (DAY/NGT, SYM, CONT or GAIN), or None for its usual job.
        Saved straight away. was: what the page thought it did, so a change just made somewhere else is never lost."""
        control, job, was = (data.get(k) for k in ("control", "job", "was"))
        if not isinstance(control, str) or control not in panels.CONTROLS:
            raise PanelError("That isn't one of the MFD's controls", "controls")
        self._refresh()
        rules = dict(self.book.controls)
        if was != rules.get(control):
            raise Conflict("That was just changed somewhere else, so here's the newest version.")
        if job is None:
            rules.pop(control, None)
        else:
            rules[control] = panels.clean_control(job, f"control {control}")
        self.store.save_controls(rules)
        self._refresh()
        self.stamp += 1
        return self.changes()

    # ---- a backup: your whole setup in one file --------------------------------------------
    def backup(self, app_settings=None):
        """Your saved panels, the switch, the panels that change by themselves, the other controls, your color sets and
        the editor's own settings. app_settings: what the MFD app says its settings are, if it's running: the ones the
        Settings tab can change go in too. Changes you haven't saved yet aren't in it."""
        out = {"sc_mfd_backup": panels.BACKUP, "made": time.strftime("%Y-%m-%d %H:%M"), "app": __version__,
               "panels": {pid: doc.saved for pid, doc in self.docs.items()}, "switch": self.book.switch, "auto": self.book.auto,
               "controls": self.book.controls, "colors": self.sets, "editor": dict(self.settings)}
        if self.store.original_path.exists():
            out["original"] = self.first
        if isinstance(app_settings, dict):
            out["settings"] = {k: app_settings[k] for k in panels.BACKUP_SETTINGS if k in app_settings}
        return copy.deepcopy(out)

    def restore(self, data, app_settings=None):
        """Replace your setup with a backup's. With "check", it only says what's in the backup. All of it is checked
        before anything changes, and what you have now is kept first, as a backup of its own in older/. A panel the
        backup doesn't have is deleted the usual way, so it can be put back. The reply's "commands" are the backup's
        Settings-tab settings, for the MFD app: only it changes those."""
        plan = panels.clean_backup(data.get("backup"))
        if data.get("check") is True:
            return {"restore": {"made": plan["made"], "app": plan["app"], "settings": bool(plan["commands"]),
                                "panels": [p["name"] for p in plan["panels"].values()]}}
        self._refresh()
        store, ids = self.store, list(plan["panels"])
        now = json.dumps(self.backup(app_settings), indent=1).encode("utf-8")
        kept = store._keep("backup before restore", lambda new: panels._write_new(new, now))
        for pid, panel in plan["panels"].items():
            store.save(panel, pid)
        store.save_switch(plan["switch"], ids)
        store.save_auto(plan["auto"], ids)
        store.save_controls(plan["controls"])
        self.sets = store.save_sets(plan["colors"])
        for pid in [p for p in store.ids() if p not in ids]:
            store.delete(pid)
        if plan["original"] is not None and not store.original_path.exists():
            panels._write(store.original_path, plan["original"])
            self.first = plan["original"]
        for draft in store.drafts.glob("*.json"):          # unsaved changes belonged to the setup that's been replaced
            draft.unlink(missing_ok=True)
        self._use_settings(plan["editor"])
        panels._write(self.settings_path, self.settings)
        self.book.refresh()
        self.docs = {pid: Doc(copy.deepcopy(panel), self._next_rev()) for pid, panel in self.book.panels.items()}
        self.deleted, self.removed, self.spread = store.deleted(), {}, []
        self.position, self.book.visiting, self.shown = "1", None, None
        self._show()
        log.info("restored a backup with %d panels (what was here before is in older/%s)", len(ids), kept)
        return dict(self.changes(), commands=plan["commands"], settings=self.settings, restored={"kept": kept, "panels": len(ids)})

    def ships(self):
        """The ships you've sat in, newest first, as the MFD app remembers them in state.json."""
        path = self.store.folder / "state.json"
        try:
            stamp = path.stat().st_mtime_ns
        except OSError:
            return []
        if stamp != self._ships[0]:
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                found = data.get("ships") if isinstance(data, dict) else None
                found = [s for s in found if situations.ship_name(s)] if isinstance(found, list) else []
            except (OSError, ValueError):
                found = []
            self._ships = (stamp, [situations.ship_name(s) for s in found][:20])
        return self._ships[1]

    def _refresh(self):
        before = dict(self.book.panels)
        if self.book.refresh():
            self._follow(before)

    def _save_switch(self, positions):
        self.store.save_switch(positions, self.docs)
        self._refresh()

    def _free_name(self, name):
        """This name, or with a number after it if another panel already has it."""
        used, base, n = {doc.draft["name"] for doc in self.docs.values()}, name, 1
        while name in used:
            n += 1
            name = f"{base[:panels.MAX_PANEL_NAME - len(str(n)) - 1].rstrip()} {n}"
        return name

    def add_panel(self, data):
        """Add a panel to your library and open it. position: also put it there, instead of "instead" or at the end."""
        kind, position, instead = (data.get(k) for k in ("kind", "position", "instead"))
        _, doc = self._doc_for(data, check_rev=False)
        self._refresh()
        if kind == "blank":
            new = panels.blank("PANEL", doc.draft)
        elif kind == "copy":
            new = copy.deepcopy(doc.draft)
        elif kind in ("original", "usual"):
            new = copy.deepcopy(self.first if kind == "original" else panels.starter())
        else:
            raise PanelError("That isn't a kind of panel")
        ids = None
        if position is not None:
            if position not in panels.POSITIONS:
                raise PanelError("The switch has positions 1, 2 and 3", "switch")
            ids = list(self.book.switch[position])
            if instead is not None and instead not in ids:
                raise Conflict("The switch was just changed somewhere else, so here's the newest version.")
            if instead is None and len(ids) >= panels.MAX_ON_POSITION:
                raise PanelError(f"A position can have {panels.MAX_ON_POSITION} panels at most", "switch")
        if kind == "blank":
            new["name"] = f"PANEL {self.store.new_id().rpartition('-')[2]}"
        new["name"] = self._free_name(new["name"])
        pid = self.store.add(new)
        self._refresh()
        if ids is not None:
            if instead is None:
                ids.append(pid)
            else:
                ids[ids.index(instead)] = pid
            self._save_switch({**self.book.switch, position: ids})
        self._select(pid, position)
        return dict(self.changes(), added=pid)

    def delete_panel(self, data):
        """Take a panel out of your library. It's kept, with any unsaved changes, so it can be put back."""
        pid, doc = self._doc_for({"id": data.get("panel")}, check_rev=False)
        self._refresh()
        only = [position for position, ids in self.book.switch.items() if ids == [pid]]
        if only:
            raise PanelError(f"{doc.draft['name']} is the only panel on position {' and '.join(only)}. "
                             "Put another one there first", "switch")
        where = {position: ids.index(pid) for position, ids in self.book.switch.items() if pid in ids}
        self.save_draft(pid)
        if where:
            self._save_switch({position: [i for i in ids if i != pid] for position, ids in self.book.switch.items()})
        kept = self.store.delete(pid)
        self.removed[kept], self.deleted = where, self.store.deleted()
        self._refresh()
        self._show()
        return dict(self.changes(), file=kept)

    def restore_panel(self, data):
        """Put a deleted panel back in your library. If you deleted it since the editor opened, it also goes back
        where it was on the switch."""
        kept = data.get("file")
        pid = self.store.restore(kept)
        self.deleted = self.store.deleted()
        self._refresh()
        where = self.removed.pop(kept, {})
        if where:
            switch = {position: list(ids) for position, ids in self.book.switch.items()}
            for position, index in where.items():
                if len(switch[position]) < panels.MAX_ON_POSITION:
                    switch[position].insert(index, pid)
            self._save_switch(switch)
        self._select(pid)
        return dict(self.changes(), added=pid)

    def use_everywhere(self, data):
        """Use this panel's colors or style on all the others. You still have to save them."""
        pid, doc = self._doc_for(data)
        what = data.get("what")
        if what not in ("colors", "style"):
            raise PanelError("Only colors and style can be used on every panel")
        self.spread = []
        for other_id, other in self.docs.items():
            if other_id != pid and other.draft[what] != doc.draft[what]:
                self._replace(other_id, other, dict(other.draft, **{what: doc.draft[what]}))
                self.spread.append((other_id, other.rev))
        return dict(self.changes(), count=len(self.spread))

    def undo_everywhere(self, data=None):
        """Undo that, except on any panel you've changed since."""
        for pid, rev in self.spread:
            if pid in self.docs and self.docs[pid].rev == rev:
                self._step_back(pid, self.docs[pid])
        self.spread = []
        return self.changes()

    # ---- your own color sets: saved straight away, and separate from the panel ----
    def save_set(self, data):
        """Add a color set. With "replace", update the one that already has this name."""
        name = panels.clean_set_name(data.get("name"))
        new = {"name": name, "colors": data.get("colors")}
        at = self._set_at(name)
        if at is not None and data.get("replace") is True:
            new["name"] = self.sets[at]["name"]
            self._use_sets(self.sets[:at] + [new] + self.sets[at + 1:])
        else:
            self._use_sets(self.sets + [new])
        return self.changes()

    def rename_set(self, data):
        at, to = self._set_at(data.get("name")), panels.clean_set_name(data.get("to"))
        if at is not None:
            self._use_sets(self.sets[:at] + [dict(self.sets[at], name=to)] + self.sets[at + 1:])
        return self.changes()

    def delete_set(self, data):
        at = self._set_at(data.get("name"))
        if at is not None:
            self._use_sets(self.sets[:at] + self.sets[at + 1:])
        return self.changes()

    def _use_sets(self, sets):
        self.sets = self.store.save_sets(sets)
        self.stamp += 1

    def _set_at(self, name):
        name = name.casefold() if isinstance(name, str) else None
        return next((i for i, s in enumerate(self.sets) if s["name"].casefold() == name), None)

    # ---- the editor's own settings --------------------------------------------
    def _use_settings(self, data):
        """Use whichever of the editor's own settings are in data. Anything that isn't right is left as it was."""
        if "joystick" in data:
            value = data["joystick"]
            if value is None or (not isinstance(value, bool) and isinstance(value, (int, float)) and 0.3 <= value <= 1):
                self.settings["joystick"] = value
        if isinstance(data.get("keys_checked"), bool):
            self.settings["keys_checked"] = data["keys_checked"]

    def save_settings(self, data):
        self._use_settings(data)
        panels._write(self.settings_path, self.settings)
        return {"settings": self.settings}

    # ---- what the page needs ---------------------------------------------------
    def changes(self, data=None):
        """Everything that can change."""
        labels, notes = self.preview.labels()
        doc = self.doc
        return {"stamp": self.stamp, "id": self.current, "rev": doc.rev, "panel": doc.draft, "unsaved": doc.draft != doc.saved,
                "can_undo": bool(doc.undo_list), "can_redo": bool(doc.redo_list), "labels": labels, "sets": self.sets,
                "library": [{"id": pid, "name": d.draft["name"], "unsaved": d.draft != d.saved} for pid, d in self.docs.items()],
                "switch": self.book.switch, "position": self.position, "at": self.book.current, "deleted": self.deleted,
                "auto": self.book.auto, "ships": self.ships(), "controls": self.book.controls,
                "notes": panels.check(doc.draft, {pid: d.draft for pid, d in self.docs.items()}) + notes,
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
                    original_colors=self.first["colors"], settings=self.settings,
                    started_with_example=not self.store.original_path.exists(), all_ships=self.all_ships,
                    widgets={"kinds": {k: v._asdict() for k, v in layout.KINDS.items()},
                             "areas": {k: v._asdict() for k, v in layout.AREAS.items()},
                             "new": {k: layout.new(k) for k in layout.KINDS}, "parts": layout.PARTS,
                             "server": layout.SERVER_SHOWS, "hangar_times": layout.HANGAR_TIMES, "note_colors": layout.NOTE_COLORS,
                             "assists": layout.ASSISTS, "usual": self.usual, "default": layout.default(),
                             "max_minutes": layout.MAX_MINUTES, "note_letters": layout.NOTE_LETTERS},
                    situations={k: t for k, (t, _) in SITUATIONS.items()}, view=self.preview.defaults,
                    control_info={"controls": {k: {"title": t, "usual": u} for k, (t, u) in panels.CONTROLS.items()},
                                  "jobs": panels.JOBS},
                    limits={"lines": panels.MAX_LINES, "line": panels.MAX_LINE, "name": panels.MAX_NAME,
                            "choices": panels.MAX_CHOICES, "set_name": panels.MAX_SET_NAME, "panels": panels.MAX_PANELS,
                            "panel_name": panels.MAX_PANEL_NAME, "on_position": panels.MAX_ON_POSITION,
                            "ship_rules": panels.MAX_SHIP_RULES, "ship_name": situations.MAX_SHIP_NAME,
                            "ships_in_rule": situations.MAX_SHIPS_IN_RULE},
                    modifiers=[[k, panels.key_name(k)] for k in MODIFIERS],
                    keys=[[k, panels.key_name(k)] for k in keys.SCAN if k not in MODIFIERS])

    def show(self, data):
        if isinstance(data.get("button"), str):
            self.preview.show_button(data["button"])
        elif isinstance(data.get("situation"), str):
            self.preview.use_alerts(data.get("alerts"))       # (the Settings tab: the style you've just chosen)
            self.preview.use_link(data.get("link"))
            self.preview.use_power_down(data.get("power_down"))
            self.preview.show(data["situation"])
        return {}

    def press(self, data):
        if isinstance(data.get("button"), str) and isinstance(data.get("down"), bool):
            self.preview.press(data["button"], data["down"], yours=True)
        return {}

    def use_clock(self, style):
        """Show the clock in the preview as the MFD app does: "12h" or "24h"."""
        if style in ("12h", "24h"):
            self.preview.app.cfg["display"]["clock"] = style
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

    def mfd_position(self, data):
        """The MFD's 1/2/3 switch, while the preview is on the MFD."""
        if data.get("position") in panels.POSITIONS:
            self.position = data["position"]
            self.book.go(self.position)
            self._show(popup=True)
        return {}

    def mfd_step(self, data):
        """SYM on the MFD, while the preview is on it."""
        if type(data.get("by")) is int and data["by"] in (-1, 1):
            self.book.step(self.position, data["by"])
            self._show(popup=True)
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
    GET = {"/api/state": "everything", "/api/changes": "changes"}
    POST = {"/api/panel": "change", "/api/undo": "undo", "/api/redo": "redo", "/api/save": "save", "/api/save-all": "save_all",
            "/api/discard": "discard", "/api/select": "select", "/api/switch": "set_switch", "/api/auto": "set_auto", "/api/controls": "set_control", "/api/library/add": "add_panel",
            "/api/library/delete": "delete_panel", "/api/library/restore": "restore_panel",
            "/api/everywhere": "use_everywhere", "/api/everywhere/undo": "undo_everywhere", "/api/show": "show", "/api/press": "press",
            "/api/let-go": "let_go", "/api/view": "view", "/api/pretty": "pretty", "/api/mode": "set_mode",
            "/api/settings": "save_settings", "/api/sets/save": "save_set", "/api/sets/rename": "rename_set", "/api/sets/delete": "delete_set"}

    FROM_MFD = {"/api/mfd/button": "mfd_button", "/api/mfd/position": "mfd_position", "/api/mfd/step": "mfd_step"}

    def __init__(self, session, port=0):
        self.session = session
        self._clock = None          # the MFD app's choice of clock, once it has said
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
        self.app_state, self.to_app = None, []          # the Settings tab: what the MFD app says, and what to send it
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
            if not self.show and not self.news.wait_for(lambda: self.stopping or self.show or self.to_app, MFD_WAIT_S):
                return None
            if not self.show:
                return None                     # (a setting to send)
        self.watch()
        with self.news:
            self.news.wait_for(lambda: self.stopping or not self.show or (self.body and self.frame_no != have) or self.to_app,
                               MFD_WAIT_S)
            self.mfd_at = time.monotonic()
            if self.stopping or not self.show or not self.body:
                return None
            return self.frame_no, b"" if have == self.frame_no else self.body

    # ---- the Settings tab: the MFD app's own settings ----------------------------------
    def app(self):
        """What the MFD app says its settings are. None while it isn't running, because then they can't be changed."""
        with self.news:
            mfd = self.mfd()
            return {"mfd": mfd, "settings": None if mfd == "closed" else self.app_state}

    def from_app(self, data):
        with self.news:
            self.app_state = data
        clock = data.get("clock") if isinstance(data, dict) else None
        if clock in ("12h", "24h") and clock != self._clock:        # the preview's clock follows the MFD's
            self._clock = clock
            self.jobs.put((Future(), self.session.use_clock, (clock,)))
        return {}

    def to_app_command(self, data):
        """A setting chosen on the page, such as "flash:50", for the MFD app. It checks it again. False if it isn't
        running."""
        command = data.get("command")
        if not app_may_use(command):
            raise ValueError("That isn't a setting")
        with self.news:
            if self.mfd() == "closed":
                return False
            if len(self.to_app) < MAX_COMMANDS:
                self.to_app.append(command)
            self.news.notify_all()             # the MFD app gets it with its next picture, without waiting
        return True

    def hand_over(self, reply):
        """After a restore: give the backup's settings to the MFD app, if it's running. It checks each one."""
        if "commands" in reply:
            commands = [c for c in reply.pop("commands") if app_may_use(c)][:MAX_COMMANDS]
            with self.news:
                running = self.mfd() != "closed"
                if running and commands:
                    self.to_app = (self.to_app + commands)[-MAX_COMMANDS:]
                    self.news.notify_all()
            reply["settings_sent"] = bool(running and commands)
            reply["settings_in_backup"] = bool(commands)
        return reply

    def take_commands(self):
        with self.news:
            out, self.to_app = self.to_app, []
            return out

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
            self.session.save_drafts()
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
        status = json.dumps(dict(preview.status(), mfd=self.mfd(), picked=self.session.picked, stamp=self.session.stamp))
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
        end = time.monotonic() + WAIT_S
        while True:
            self.watch()          # it's still watching, even if nothing has moved for a while
            with self.news:
                left = max(0.0, end - time.monotonic())
                if self.news.wait_for(lambda: self.stopping or (self.no and self.no != after), min(left, WATCHED_S / 3)):
                    if self.stopping:
                        return None
                    return self.no, self.frame_no, self.status, b"" if have == self.frame_no else self.body
            if left <= WATCHED_S / 3:
                return None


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
            left, end = 2 * MAX_RESTORE, time.monotonic() + 2.0       # (more than the biggest thing that's ever accepted)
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
            self._refuse(403, "Open the editor from the MFD app's tray menu")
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
            commands = self.editor.take_commands()
            extra = [("X-Commands", json.dumps(commands))] if commands else []
            if new is None:
                self._send(200, b"", "application/octet-stream", [("X-Show", "0"), *extra])
            else:
                self._send(200, new[1], "application/octet-stream",
                           [("X-Show", "1"), ("X-Frame", str(new[0])), ("X-Size", str(self.editor.size)), *extra])
        elif url.path == "/api/app":
            self._json(200, self.editor.app())
        elif url.path == "/api/backup":
            self._run(self.editor.session.backup, self.editor.app()["settings"])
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
        if name is None and path not in ("/api/mfd/show", "/api/stop", "/api/app", "/api/mfd/settings", "/api/restore",
                                         *self.editor.FROM_MFD):
            self._refuse(404, "Not found")
            return
        if self.headers.get_content_type() != "application/json" or self.headers.get("Transfer-Encoding"):
            self._refuse(415, "That isn't something the editor understands")
            return
        try:
            length = int(self.headers.get("Content-Length", ""))
        except ValueError:
            length = -1
        if not 0 <= length <= (MAX_RESTORE if path == "/api/restore" else MAX_BODY):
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
        elif path == "/api/mfd/settings":
            self._json(200, self.editor.from_app(data))
        elif path == "/api/app":
            try:
                sent = self.editor.to_app_command(data)
            except ValueError:
                self._json(422, {"error": "That isn't a setting the MFD app has."})
                return
            if sent:
                self._json(200, {"sent": True})
            else:
                self._json(409, {"error": "The MFD app isn't running, so its settings can't be changed."})
        elif path in self.editor.FROM_MFD:
            if self.editor.mfd() == "showing":
                self._run(getattr(self.editor.session, self.editor.FROM_MFD[path]), data)
            else:
                self._json(200, {})        # the MFD's buttons only work here while the preview is on it
        elif path == "/api/restore":
            self._run(self.editor.session.restore, data, self.editor.app()["settings"], then=self.editor.hand_over)
        elif path == "/api/stop":
            self._json(200, {})
            log.info("a newer version of the editor is starting, so this one is closing")
            self.editor.stop()
        else:
            self._run(getattr(self.editor.session, name), data)

    def _run(self, fn, *args, then=None):
        try:
            reply = self.editor.call(fn, *args)
            self._json(200, then(reply) if then else reply)
        except PanelError as e:
            self._json(422, {"error": str(e), "where": e.where})
        except Conflict as e:
            self._json(409, {"error": str(e)})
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
    return config.with_defaults(out[0]), out[1]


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
