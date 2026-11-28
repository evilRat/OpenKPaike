# -*- mode: python ; coding: utf-8 -*-

import sys
from pathlib import Path

project = Path(SPECPATH)
hiddenimports = [
    "PySide6.QtWebEngineCore",
    "PySide6.QtWebEngineWidgets",
    "PySide6.QtWebChannel",
]

a = Analysis(
    [str(project / "app.py")],
    pathex=[str(project)],
    binaries=[],
    datas=[
        (str(project / "排课模板.xlsx"), "."),
        (str(project / "certs"), "certs"),
    ],
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    name="OpenKPaike",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    exclude_binaries=True,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="OpenKPaike",
)

if sys.platform == "darwin":
    app = BUNDLE(
        coll,
        name="OpenKPaike.app",
        icon=None,
        bundle_identifier="com.openk.paike",
        info_plist={
            "CFBundleDisplayName": "OpenK 排课",
            "CFBundleName": "OpenKPaike",
            "CFBundleShortVersionString": "1.0.0",
            "CFBundleVersion": "1.0.0",
            "LSMinimumSystemVersion": "11.0",
            "NSHighResolutionCapable": True,
        },
    )
