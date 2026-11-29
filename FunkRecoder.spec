# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_all, collect_dynamic_libs

datas, binaries, hiddenimports = [], [], []
datas.append(("localvoice/data", "localvoice/data"))
for package in ("faster_whisper", "ctranslate2", "silero_vad", "onnxruntime", "sounddevice", "pynput", "llama_cpp"):
    d, b, h = collect_all(package)
    datas += d; binaries += b; hiddenimports += h
binaries += collect_dynamic_libs("torch")

a = Analysis(
    ["main.py"], pathex=[], binaries=binaries, datas=datas,
    hiddenimports=hiddenimports + ["numpy", "torch"],
    hookspath=[], hooksconfig={}, runtime_hooks=[], excludes=["tkinter"], noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, a.binaries, a.datas, [], name="FunkRecoder",
    debug=False, bootloader_ignore_signals=False, strip=False, upx=True,
    console=False, disable_windowed_traceback=False, argv_emulation=False,
    target_arch=None, codesign_identity=None, entitlements_file=None,
)
