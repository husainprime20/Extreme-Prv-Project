# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller build for ExtremeAppPlayer (Windows one-folder).

Build on a Windows machine (or the GitHub Actions windows-latest runner):

    pip install -r requirements-dev.txt
    pyinstaller ExtremeAppPlayer.spec --noconfirm

Output: dist/ExtremeAppPlayer/ExtremeAppPlayer.exe (+215 MB of Qt DLLs).
The Android SDK / system image are NOT bundled - they download on first
run, which keeps the setup small and the build fast.
"""
import os

ROOT = os.path.abspath(SPECPATH)  # noqa: F821 - defined by PyInstaller
ICON = os.path.join(ROOT, "assets", "extreme.ico")

# Ship the icon assets AND the Extreme Game Center home-screen sources
# (compiled on the user's PC at first run - see app/core/home_launcher.py).
DATAS = []
for _dir in ("assets", "android-home"):
    _path = os.path.join(ROOT, _dir)
    if os.path.isdir(_path):
        DATAS.append((_path, _dir))

a = Analysis(
    [os.path.join(ROOT, "app", "main.py")],
    pathex=[ROOT],
    binaries=[],
    datas=DATAS,
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "numpy", "pandas"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="ExtremeAppPlayer",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,  # windowed app
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=ICON if os.path.exists(ICON) else None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="ExtremeAppPlayer",
)
