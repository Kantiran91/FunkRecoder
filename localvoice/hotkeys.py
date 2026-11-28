from __future__ import annotations

import logging
import threading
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

    def stop(self) -> bool:
        listener = self.listener
        if listener is None:
            return True
        # Clear first so repeated shutdown calls are harmless.  pynput uses a
        # native event-loop thread on macOS; starting its replacement before
        # that thread has exited can terminate the complete process.
        self.listener = None
        try:
            listener.stop()
            if listener is not threading.current_thread():
                listener.join(timeout=2.0)
                if listener.is_alive():
                    log.warning("Globaler Hotkey-Listener wurde nicht rechtzeitig beendet.")
                    return False
            return True
        except Exception as exc:
            log.warning("Globaler Hotkey-Listener konnte nicht sauber beendet werden: %s", exc)
            return False
