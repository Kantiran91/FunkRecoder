from __future__ import annotations

import os
import sys
from pathlib import Path


def set_windows_autostart(enabled: bool) -> None:
    if sys.platform != "win32":
        return
    import winreg

    key_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
    command = f'"{Path(sys.executable).resolve()}"'
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_SET_VALUE) as key:
        # Remove the former product name so upgrades cannot create two entries.
        try:
            winreg.DeleteValue(key, "LocalVoice")
        except FileNotFoundError:
            pass
        if enabled:
            winreg.SetValueEx(key, "FunkRecoder", 0, winreg.REG_SZ, command)
        else:
            try:
                winreg.DeleteValue(key, "FunkRecoder")
            except FileNotFoundError:
                pass
