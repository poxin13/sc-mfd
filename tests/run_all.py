"""Runs every test, each as its own program, and says which ones failed:  python tests/run_all.py

Each test file also runs by itself. They use temporary folders and stand-ins for the MFD, so they're safe to run while
the MFD app is running. check_my_panel.py isn't one of them: it needs the author's own files."""
import os
import pathlib
import subprocess
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
EACH_S = 600


def main(names):
    sys.stdout.reconfigure(errors="replace")        # a test's output can have characters this window can't show
    tests = sorted(HERE.glob("test_*.py"))
    if names:
        tests = [t for t in tests if t.stem in names or t.name in names]
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    failed, began = [], time.monotonic()
    for test in tests:
        start = time.monotonic()
        try:
            done = subprocess.run([sys.executable, str(test)], cwd=HERE.parent, env=env, capture_output=True, text=True,
                                  encoding="utf-8", errors="replace", timeout=EACH_S)
            ok, output = done.returncode == 0, done.stdout + done.stderr
        except subprocess.TimeoutExpired as e:
            ok, output = False, f"{e.stdout or ''}{e.stderr or ''}\nstill running after {EACH_S} s"
        print(f"{'ok    ' if ok else 'FAILED'} {test.name}  ({time.monotonic() - start:.0f} s)", flush=True)
        if not ok:
            failed.append(test.name)
            print("\n".join("    " + line for line in output.strip().splitlines()[-25:]), flush=True)
    print(f"\n{len(tests) - len(failed)} of {len(tests)} passed in {time.monotonic() - began:.0f} s"
          + (f". Failed: {', '.join(failed)}" if failed else ""))
    return 1 if failed or not tests else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
