from __future__ import annotations

import logging
from collections.abc import Callable

log = logging.getLogger(__name__)


class GlobalHotkeys:
    def __init__(self, toggle: str, copy: str, on_toggle: Callable[[], None], on_copy: Callable[[], None]) -> None:
        self.listener = None
        try:
            from pynput import keyboard

            mappings = {}
            if toggle: mappings[toggle] = on_toggle
            if copy: mappings[copy] = on_copy
            self.listener = keyboard.GlobalHotKeys(mappings)
            self.listener.start()
        except Exception as exc:
            log.warning("Globale Hotkeys nicht verfügbar: %s", exc)

    def stop(self) -> None:
        if self.listener:
            self.listener.stop()
