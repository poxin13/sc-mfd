"""Start the MFD app when you sign in to Windows.

It uses a Task Scheduler task that runs when you sign in. Windows gets to the Startup folder last (measured:
47 seconds after sign-in), so the shortcut there is only used if the task can't be created.

From a command line:  python -m scmfd.startup on|off
"""
import ctypes
import html
import logging
import os
import re
import subprocess
import sys
from pathlib import Path

from .config import FROZEN, ROOT

IS_WIN = sys.platform == "win32"
log = logging.getLogger("scmfd.startup")
TASK = "SC MFD"
SHORTCUT = "SC MFD.lnk"
ARGUMENTS = "-m scmfd --background"      # in the tray, with the screen off until it's needed


def folder():
    """Your Startup folder."""
    buf = ctypes.create_unicode_buffer(260)
    if IS_WIN and ctypes.windll.shell32.SHGetFolderPathW(None, 7, None, 0, buf) == 0:   # CSIDL_STARTUP
        return Path(buf.value)
    return Path(os.environ.get("APPDATA", "")) / "Microsoft/Windows/Start Menu/Programs/Startup"


def how():
    """How this MFD app starts with Windows: "task", "shortcut", or None if it doesn't. A sign-in task that starts the
    MFD app in another folder (an earlier copy, say) doesn't count: turning this on replaces it."""
    if _task() == "on" and same_folder(where(), ROOT):
        return "task"
    return "shortcut" if (folder() / SHORTCUT).exists() else None


def is_on():
    return how() is not None


def turn_on():
    """Create the sign-in task, or the shortcut if that isn't allowed. True if either worked."""
    if _create_task():
        (folder() / SHORTCUT).unlink(missing_ok=True)     # only one of them should start it
        return True
    log.warning("couldn't create the sign-in task, so using the Startup folder instead (it starts later)")
    return _create_shortcut()


def turn_off():
    """Stop this MFD app starting with Windows. Another folder's sign-in task is left alone."""
    (folder() / SHORTCUT).unlink(missing_ok=True)
    if _task() is not None and same_folder(where(), ROOT):
        done = _run(["schtasks", "/delete", "/tn", TASK, "/f"])
        if done is not None and done.returncode != 0:
            log.error("couldn't remove the sign-in task: %s", done.stderr.strip()[:300])
    return not is_on()


def where():
    """The folder the sign-in task starts an MFD app in, or None if there's no task (or it can't be read)."""
    found = re.search(r"<WorkingDirectory>([^<]*)</WorkingDirectory>", _task_xml() or "")
    text = html.unescape(found.group(1)).strip() if found else ""
    return Path(text) if text else None


def same_folder(a, b):
    """Are these the same folder? (Windows ignores case, and a slash at the end.)"""
    if a is None or b is None:
        return False
    a, b = (os.path.normcase(os.path.abspath(str(p))).rstrip("\\/") for p in (a, b))
    return a == b


# ---- how it's done ------------------------------------------------------------
def _run(command):
    """Run a program without showing a window. None if it couldn't run."""
    try:
        return subprocess.run(command, capture_output=True, text=True, errors="replace", timeout=30,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired) as e:
        log.error("%s: %s", command[0], e)
        return None


def _powershell(script):
    """True if the whole script worked."""
    done = _run(["powershell", "-NoProfile", "-NonInteractive", "-Command",
                 "$ErrorActionPreference = 'Stop'; " + script])
    if done is None or done.returncode != 0:
        if done is not None:
            log.error("%s", " ".join(done.stderr.split())[:300])
        return False
    return True


def _quoted(text):
    """Text for a PowerShell script, exactly as it is. PowerShell ends a '...' at any of five marks: the plain ' and
    the four typographic ones. Each is written twice, which means one of that mark."""
    return "'" + re.sub("(['‘’‚‛])", r"\1\1", str(text)) + "'"


def _command():
    """(what to run, its arguments) to start the MFD app at sign-in: SC-MFD.exe, or Python with the app."""
    if FROZEN:
        return Path(sys.executable), "--background"
    return _pythonw(), ARGUMENTS


def _pythonw():
    """The Python for this MFD app, when it's run from the source code: its own, or the one in the folder above."""
    for venv in (ROOT / ".venv", ROOT.parent / ".venv"):
        if (venv / "Scripts" / "pythonw.exe").is_file():
            return venv / "Scripts" / "pythonw.exe"
    return ROOT / ".venv" / "Scripts" / "pythonw.exe"


def _task_xml():
    done = _run(["schtasks", "/query", "/tn", TASK, "/xml"])
    return done.stdout if done is not None and done.returncode == 0 else None


def _task():
    """The sign-in task: "on", "off" (switched off in Task Scheduler), or None if there isn't one."""
    xml = _task_xml()
    if xml is None:
        return None
    settings = xml.partition("<Settings>")[2].partition("</Settings>")[0]
    return "off" if "<Enabled>false</Enabled>" in settings else "on"


def _create_task():
    """Create the task, or replace an older one. It's only for you, and has no admin rights."""
    # By default, Windows would stop it after 3 days, wouldn't run it on battery power, and would run it
    # below normal priority (slow to respond while the game is busy). Priority 5 is normal.
    script = (
        "$me = [Security.Principal.WindowsIdentity]::GetCurrent().Name; "
        f"$action = New-ScheduledTaskAction -Execute {_quoted(_command()[0])} -Argument {_quoted(_command()[1])} "
        f"-WorkingDirectory {_quoted(ROOT)}; "
        "$trigger = New-ScheduledTaskTrigger -AtLogOn -User $me; "
        "$user = New-ScheduledTaskPrincipal -UserId $me -LogonType Interactive -RunLevel Limited; "
        "$settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) -Priority 5 "
        "-AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew; "
        f"Register-ScheduledTask -TaskName {_quoted(TASK)} -Description 'Star Citizen MFD display' "
        "-Action $action -Trigger $trigger -Principal $user -Settings $settings -Force | Out-Null")
    return _powershell(script) and _task() == "on"


def _create_shortcut():
    script = (f"$s = (New-Object -ComObject WScript.Shell).CreateShortcut({_quoted(folder() / SHORTCUT)}); "
              f"$s.TargetPath = {_quoted(_command()[0])}; "
              f"$s.Arguments = {_quoted(_command()[1])}; $s.WorkingDirectory = {_quoted(ROOT)}; "
              f"$s.Description = 'Star Citizen MFD display'; $s.Save()")
    return _powershell(script) and (folder() / SHORTCUT).exists()


def main(argv=None):
    logging.basicConfig(format="%(message)s")
    args = sys.argv[1:] if argv is None else argv
    ways = {"task": "yes, with a sign-in task", "shortcut": "yes, from the Startup folder (it starts later)", None: "no"}
    if args[:1] == ["on"]:
        ok = turn_on()
        print("The MFD app will start in the tray when you sign in to Windows." if ok
              else "Couldn't set it to start with Windows.")
    elif args[:1] == ["off"]:
        ok = turn_off()
        print("The MFD app won't start with Windows any more." if ok
              else "Couldn't turn it off. Look for \"SC MFD\" in Task Scheduler.")
    else:
        ok = True
    print("Starts with Windows:", ways[how()])
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
