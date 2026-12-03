"""Start with Windows: the sign-in task starts this MFD app, with the right Python, and a task that starts another copy
(an earlier one, say) doesn't count and is only replaced when you turn this on. With stand-ins for Task Scheduler and
PowerShell, so nothing on this PC is changed or even looked at."""
import pathlib
import sys
import tempfile
import types

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from scmfd import startup  # noqa: E402

TASK_XML = """<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2"><Settings><Enabled>{enabled}</Enabled></Settings>
<Actions Context="Author"><Exec><Command>x</Command><Arguments>-m scmfd --background</Arguments>
<WorkingDirectory>{folder}</WorkingDirectory></Exec></Actions></Task>"""
state = {"task": None, "enabled": "true", "works": True}
ran, scripts = [], []


def fake_run(command):
    ran.append(command)
    if command[:2] == ["schtasks", "/query"]:
        if state["task"] is None:
            return types.SimpleNamespace(returncode=1, stdout="", stderr="ERROR: The system cannot find the file specified.")
        folder = str(state["task"]).replace("&", "&amp;")
        return types.SimpleNamespace(returncode=0, stdout=TASK_XML.format(enabled=state["enabled"], folder=folder), stderr="")
    if command[:2] == ["schtasks", "/delete"]:
        state["task"] = None
        return types.SimpleNamespace(returncode=0, stdout="", stderr="")
    raise AssertionError(("not expected", command))


def fake_powershell(script):
    scripts.append(script)
    if "Register-ScheduledTask" in script and state["works"]:
        state["task"] = pathlib.Path(script.partition("-WorkingDirectory '")[2].partition("';")[0].replace("''", "'"))
        return True
    return False             # (the Startup folder shortcut: not here)


startup._run, startup._powershell = fake_run, fake_powershell
startup.folder = lambda: pathlib.Path(tempfile.gettempdir()) / "no such startup folder"

with tempfile.TemporaryDirectory() as tmp:
    tmp = pathlib.Path(tmp)
    main, app = tmp / "main", tmp / "main" / "configurable"
    app.mkdir(parents=True)
    startup.ROOT = app

    # ---- the Python it uses: its own, or the one in the folder above
    assert startup._pythonw() == app / ".venv" / "Scripts" / "pythonw.exe", "neither: where it should be"
    (main / ".venv" / "Scripts").mkdir(parents=True)
    (main / ".venv" / "Scripts" / "pythonw.exe").write_bytes(b"")
    assert startup._pythonw() == main / ".venv" / "Scripts" / "pythonw.exe", "the folder above's"
    (app / ".venv" / "Scripts").mkdir(parents=True)
    (app / ".venv" / "Scripts" / "pythonw.exe").write_bytes(b"")
    assert startup._pythonw() == app / ".venv" / "Scripts" / "pythonw.exe", "its own first"
    (app / ".venv" / "Scripts" / "pythonw.exe").unlink()
    print("Python: its own, or the one in the folder above")

    # ---- which folder the task starts
    assert startup.where() is None and startup.how() is None and not startup.is_on()
    state["task"] = pathlib.Path(r"C:\Users\Me\R&D mfd")
    assert startup.where() == pathlib.Path(r"C:\Users\Me\R&D mfd"), "an & in a folder's name"
    assert startup.same_folder(r"C:\A\B", "c:/a/b/") and not startup.same_folder(r"C:\A\B", r"C:\A\BC")
    assert not startup.same_folder(None, r"C:\A") and not startup.same_folder(r"C:\A", None)
    print("reading the task: which folder it starts")

    # ---- another copy's task doesn't count, and is only replaced when you turn this on
    state["task"] = main
    assert startup.how() is None and not startup.is_on(), "it starts another copy, not this one"
    assert startup.turn_off() and state["task"] == main and not any("/delete" in c for c in ran), "turning off leaves it alone"
    assert startup.turn_on() and startup.where() == app and startup.is_on() and startup.how() == "task"
    assert f"-Execute '{main / '.venv' / 'Scripts' / 'pythonw.exe'}'" in scripts[-1], "the folder above's Python"
    assert f"-WorkingDirectory '{app}'" in scripts[-1] and "-Argument '-m scmfd --background'" in scripts[-1]
    state["enabled"] = "false"
    assert not startup.is_on(), "switched off in Task Scheduler"
    state["enabled"] = "true"
    assert startup.turn_off() and state["task"] is None and not startup.is_on(), "this one's: removed"
    state["works"] = False
    assert not startup.turn_on() and state["task"] is None, "it says when it didn't work"
    state["works"] = True
    print("another copy's task doesn't count, and turning this on replaces it; turning off only removes this one's")

    # ---- a ' in the folder's name
    quote = tmp / "it's here"
    quote.mkdir()
    startup.ROOT = quote
    assert startup.turn_on() and startup.where() == quote and startup.is_on()
    assert startup.turn_off() and not startup.is_on()
    print("a ' in the folder's name")

# ---- PowerShell itself reads back exactly the folder that was meant. It takes four other marks for a ' too: the
# typographic ones that Word and phones type. (This only asks PowerShell to repeat some text.)
import subprocess  # noqa: E402

names = ["C:\\Users\\O'Brien\\SC MFD", "C:\\Users\\O\u2019Brien\\SC MFD", "\u2018a\u2019 \u201ab\u201b ''c''", "$env:TEMP `n \"x\" ; calc",
         "plain"]
for name in names:
    script = f"$x = {startup._quoted(name)}; ($x.ToCharArray() | ForEach-Object {{ [int]$_ }}) -join ','"
    done = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", "$ErrorActionPreference = 'Stop'; " + script],
                          capture_output=True, text=True, errors="replace", timeout=60, creationflags=subprocess.CREATE_NO_WINDOW)
    assert done.returncode == 0, (name, done.stderr)
    assert "".join(chr(int(n)) for n in done.stdout.strip().split(",")) == name, (name, done.stdout)
print("PowerShell reads the folder's name back exactly, whatever kind of ' it has")

assert all(c[0] == "schtasks" for c in ran), ran
print("ALL OK")
