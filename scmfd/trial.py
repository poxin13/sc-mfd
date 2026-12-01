"""While you're trying this version next to an earlier one, in the folder above.

Both use the same single-instance lock, so they never run at the same time and can't both react to a button. Windows
keeps starting the earlier one, so this version leaves "Start with Windows" alone."""
from .config import ROOT


def original():
    """The folder of the earlier version, or None if there isn't one."""
    folder = ROOT.parent
    parts = ("scmfd/app.py", "stop.bat", "run.bat")
    return folder if all((folder / part).is_file() for part in parts) and (ROOT / "switch.ps1").is_file() else None
