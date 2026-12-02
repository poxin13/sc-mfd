"""The built program's front door. SC-MFD.exe runs the MFD app (with any of its options), and SC-MFD.exe --editor
opens the editor (with any of its options)."""
import sys


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["--editor"]:
        from .editor import main as editor
        return editor(argv[1:])
    from .app import main as app
    return app(argv)
