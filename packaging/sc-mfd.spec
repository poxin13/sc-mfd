# Builds SC-MFD.exe, one program with Python and everything the app needs inside it:
#   python -m pip install -r requirements.txt -r packaging/requirements-build.txt
#   python -m PyInstaller packaging/sc-mfd.spec
# The program is in dist/. GitHub builds it the same way for each release (.github/workflows/release.yml).
import pathlib

ROOT = pathlib.Path(SPECPATH).parent

a = Analysis(
    [str(ROOT / "packaging" / "entry.py")],
    pathex=[str(ROOT)],
    datas=[
        (str(ROOT / "scmfd" / "web"), "scmfd/web"),
        (str(ROOT / "scmfd" / "presets.json"), "scmfd"),
        (str(ROOT / "scmfd" / "example_panel.json"), "scmfd"),
        (str(ROOT / "scmfd" / "ships.json"), "scmfd"),
        (str(ROOT / "LICENSE"), "."),
        (str(ROOT / "THIRD-PARTY-NOTICES.md"), "."),
    ],
    hiddenimports=["scmfd.app", "scmfd.editor"],
    excludes=["tkinter", "unittest", "pydoc", "pytest"],
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="SC-MFD",
    icon=str(ROOT / "packaging" / "icon.ico"),
    console=False,          # it runs in the tray, with no console window
    upx=False,
)
