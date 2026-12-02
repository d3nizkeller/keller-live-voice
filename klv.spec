# -*- mode: python ; coding: utf-8 -*-
"""Сборка одного .exe для Windows: PyInstaller klv.spec"""

from PyInstaller.utils.hooks import collect_all

datas = [("klv/web", "klv/web")]
binaries = []
hiddenimports = [
    "klv.gui",
    "klv.sources.tiktok",
    "klv.sources.twitch",
    "klv.sources.demo",
    "edge_tts",
]

# Протоколы TikTok генерируются динамически — собираем пакеты целиком.
for pkg in ("TikTokLive", "TikTokLiveProto", "betterproto2", "edge_tts", "websockets", "httpx"):
    try:
        d, b, h = collect_all(pkg)
        datas += d
        binaries += b
        hiddenimports += h
    except Exception:
        pass

a = Analysis(
    ["run.py"],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    excludes=["matplotlib", "numpy", "pandas", "PyQt5", "PySide6", "scipy", "IPython", "pytest"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="KellerLiveVoice",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,          # оконное приложение, чёрного окна нет
    disable_windowed_traceback=False,
    icon=None,
    version=None,
)