import sys
import types

from localvoice.hotkeys import GlobalHotkeys


class FakeListener:
    def __init__(self, mappings):
        self.mappings = mappings
        self.started = False
        self.stopped = False
        self.join_timeout = None

    def start(self):
        self.started = True

    def stop(self):
        self.stopped = True

    def join(self, timeout=None):
        self.join_timeout = timeout

    def is_alive(self):
        return False


def test_hotkey_listener_is_stopped_and_joined(monkeypatch):
    keyboard = types.SimpleNamespace(GlobalHotKeys=FakeListener)
    monkeypatch.setitem(sys.modules, "pynput", types.SimpleNamespace(keyboard=keyboard))

    hotkeys = GlobalHotkeys("<ctrl>+r", "<ctrl>+c", lambda: None, lambda: None)
    listener = hotkeys.listener

    assert listener.started
    assert hotkeys.stop()
    assert listener.stopped
    assert listener.join_timeout == 2.0
    assert hotkeys.listener is None

    # Shutdown can run both explicitly and through QApplication.aboutToQuit.
    assert hotkeys.stop()


def test_stop_reports_listener_that_did_not_exit(monkeypatch):
    class StuckListener(FakeListener):
        def is_alive(self):
            return True

    keyboard = types.SimpleNamespace(GlobalHotKeys=StuckListener)
    monkeypatch.setitem(sys.modules, "pynput", types.SimpleNamespace(keyboard=keyboard))

    hotkeys = GlobalHotkeys("<ctrl>+r", "", lambda: None, lambda: None)

    assert not hotkeys.stop()
