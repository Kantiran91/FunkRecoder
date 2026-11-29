from __future__ import annotations

import json
import os
import shutil
import sys
from dataclasses import asdict, dataclass, fields
from pathlib import Path

APP_NAME = "FunkRecoder"


def data_dir() -> Path:
    if sys.platform == "win32":
        root = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData/Local"))
    elif sys.platform == "darwin":
        root = Path.home() / "Library/Application Support"
    else:
        root = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share"))
    path = root / APP_NAME
    legacy = root / "LocalVoice"
    if not path.exists() and legacy.is_dir():
        try:
            shutil.copytree(legacy, path)
        except OSError:
            pass
    path.mkdir(parents=True, exist_ok=True)
    return path


@dataclass(slots=True)
class AppConfig:
    microphone: str = ""
    model: str = "small"
    device: str = "auto"
    compute_type: str = "auto"
    pause_seconds: float = 1.2
    vad_threshold: float = 0.5
    min_speech_ms: int = 250
    preview_interval: float = 1.0
    save_history: bool = False
    theme: str = "system"
    auto_scroll: bool = True
    close_to_tray: bool = True
    hotkey_toggle: str = "<ctrl>+<alt>+r"
    hotkey_copy: str = "<ctrl>+<alt>+c"
    autostart: bool = False
    radio_region: str = "baden_wuerttemberg"
    context_timeout: int = 60
    analysis_model_enabled: bool = False
    analysis_model_path: str = ""
    analysis_model_repo: str = "bartowski/Llama-3.2-1B-Instruct-GGUF"
    analysis_model_file: str = "Llama-3.2-1B-Instruct-Q4_K_M.gguf"

    @classmethod
    def load(cls) -> "AppConfig":
        path = data_dir() / "config.json"
        if not path.exists():
            return cls()
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            if "context_timeout" not in raw and "dialog_timeout" in raw:
                raw["context_timeout"] = raw["dialog_timeout"]
            allowed = {f.name for f in fields(cls)}
            return cls(**{k: v for k, v in raw.items() if k in allowed})
        except (OSError, ValueError, TypeError):
            return cls()

    def save(self) -> None:
        (data_dir() / "config.json").write_text(
            json.dumps(asdict(self), ensure_ascii=False, indent=2), encoding="utf-8"
        )
