"""What's different when the app is the built program, SC-MFD.exe: where your files go, how it starts its editor and
restarts itself, what the sign-in task runs, and which programs count as an MFD app. Nothing real is started, changed
or closed: it only pretends to be the built program, with stand-ins for Windows."""
import os
import pathlib
import sys
import tempfile
import types

os.environ["SDL_VIDEODRIVER"] = "dummy"
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import scmfd.app as A  # noqa: E402
from scmfd import config, launch, startup  # noqa: E402

# ---- the commands for its parts
assert config.program() == [sys.executable, "-m", "scmfd"] and config.program("scmfd.editor") == [sys.executable, "-m", "scmfd.editor"]
assert config.program("scmfd", "--replace") == [sys.executable, "-m", "scmfd", "--replace"]
real_exe, real_frozen = sys.executable, config.FROZEN
exe = r"C:\\Games\\SC MFD\\SC-MFD.exe"
sys.executable, config.FROZEN = exe, True
try:
    assert config.program() == [exe] and config.program("scmfd.editor") == [exe, "--editor"]
    assert config.program("scmfd", "--replace") == [exe, "--replace"] and config.program("scmfd.editor", "--no-browser") == [
        exe, "--editor", "--no-browser"]
    startup.FROZEN = True
    assert startup._command() == (pathlib.Path(exe), "--background"), "the sign-in task starts SC-MFD.exe itself"
finally:
    sys.executable, config.FROZEN, startup.FROZEN = real_exe, real_frozen, real_frozen
assert startup._command() == (startup._pythonw(), "-m scmfd --background"), "from the source code: Python with the app"
print("its parts: python -m scmfd / scmfd.editor, or SC-MFD.exe / SC-MFD.exe --editor, and the sign-in task to match")

# ---- the front door
called = []
fake_app = types.SimpleNamespace(main=lambda argv: called.append(("app", argv)) or 0)
fake_editor = types.SimpleNamespace(main=lambda argv: called.append(("editor", argv)) or 0)
real_modules = {k: sys.modules[k] for k in ("scmfd.app", "scmfd.editor") if k in sys.modules}
sys.modules["scmfd.app"], sys.modules["scmfd.editor"] = fake_app, fake_editor
try:
    launch.main(["--background"])
    launch.main(["--editor", "--no-browser"])
    launch.main([])
finally:
    sys.modules.update(real_modules)
assert called == [("app", ["--background"]), ("editor", ["--no-browser"]), ("app", [])], called
print("SC-MFD.exe runs the MFD app with its options, and --editor the editor with its own")

# ---- which programs count as an MFD app (the one to close for a restart)
lines = {"pythonw.exe -m scmfd --background": True, '"C:\\Games\\SC MFD\\SC-MFD.exe" --background': True,
         '"C:\\Games\\SC MFD\\SC-MFD.exe" --editor': False, "pythonw.exe -m scmfd.editor": False,
         "notepad.exe": False, "": False}
real_run = A.subprocess.run
try:
    for frozen in (False, True):
        A.FROZEN = frozen
        sys.executable = exe if frozen else real_exe
        for line, want in lines.items():
            A.subprocess.run = lambda *a, line=line, **k: types.SimpleNamespace(stdout=line + "\n", returncode=0)
            got = A._is_mfd_app(1234)
            assert got == (want if frozen or "SC-MFD" not in line else False), (frozen, line, got)
finally:
    A.subprocess.run, A.FROZEN, sys.executable = real_run, real_frozen, real_exe
print("an MFD app is Python running scmfd, or (for the built program) SC-MFD.exe, never the editor or anything else")

# ---- where your files go
with tempfile.TemporaryDirectory() as tmp:
    tmp = pathlib.Path(tmp)
    real_root, real_frozen = config.ROOT, config.FROZEN
    try:
        config.FROZEN = True
        config.ROOT = tmp / "SC MFD"
        config.ROOT.mkdir()
        assert config._data_folder() == config.ROOT / "my-setup" and (config.ROOT / "my-setup").is_dir(), "next to it"
        assert not (config.ROOT / "my-setup" / ".can-write").exists(), "and the check leaves nothing behind"
        config.ROOT = tmp / "read only"
        config.ROOT.mkdir()
        real_mkdir = pathlib.Path.mkdir

        def refuse(self, *a, **k):
            if "read only" in str(self):
                raise PermissionError("not allowed")
            return real_mkdir(self, *a, **k)

        pathlib.Path.mkdir = refuse
        os.environ["LOCALAPPDATA"], real_local = str(tmp / "local"), os.environ.get("LOCALAPPDATA")
        try:
            assert config._data_folder() == tmp / "local" / "SC MFD" / "my-setup", "somewhere it can't write: your app data"
        finally:
            pathlib.Path.mkdir = real_mkdir
            if real_local is None:
                os.environ.pop("LOCALAPPDATA")
            else:
                os.environ["LOCALAPPDATA"] = real_local
        config.FROZEN = False
        assert config._data_folder() == config.ROOT / "my-setup", "from the source code: always in its folder"
    finally:
        config.ROOT, config.FROZEN = real_root, real_frozen
print("your files: my-setup next to SC-MFD.exe, or in your own app data if it can't write there")
print("ALL OK")
