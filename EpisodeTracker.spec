# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller recipe for EpisodeTracker (Windows, onedir, windowed).

Build (after `pip install pyinstaller`):
    pyinstaller EpisodeTracker.spec --noconfirm

Output:
    dist/EpisodeTracker/EpisodeTracker.exe   <- share this whole folder

The app is a windowed (no console) tray application. Writable data
(the SQLite database, artwork cache and logs) is stored beside the script in
a source checkout, or in `data/` next to the exe for a build (falling back to
%LOCALAPPDATA%/EpisodeTracker when the app folder is read-only).
"""

from pathlib import Path

ROOT = Path(SPECPATH)

datas = [
    (str(ROOT / "episodetracker.ico"), "."),
    (str(ROOT / "watchlist.txt"), "."),
    (str(ROOT / "assets" / "fonts"), "assets/fonts"),
]

a = Analysis(
    [str(ROOT / "main_qt.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=datas,
    hiddenimports=["core", "artwork"],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "customtkinter", "pystray", "PIL", "tkinter",
    ],
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="EpisodeTracker",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(ROOT / "episodetracker.ico"),
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="EpisodeTracker",
)
