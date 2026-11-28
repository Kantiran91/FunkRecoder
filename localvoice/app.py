from __future__ import annotations

import logging
import sys
from pathlib import Path

# A direct `python localvoice/app.py` launch has no package context. Add the
# project root before importing through the package name; module and bundled
# launches already have the correct path and skip this branch.
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from localvoice.config import AppConfig, data_dir
from localvoice.main_window import MainWindow


def main() -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=[logging.FileHandler(data_dir() / "funkrecoder.log", encoding="utf-8"), logging.StreamHandler()],
    )
    QApplication.setAttribute(Qt.AA_ShareOpenGLContexts)
    app = QApplication(sys.argv)
    app.setApplicationName("FunkRecoder"); app.setOrganizationName("FunkRecoder")
    app.setQuitOnLastWindowClosed(False)
    window = MainWindow(AppConfig.load()); window.show()
    app.aboutToQuit.connect(window.controller.shutdown)
    app.aboutToQuit.connect(lambda: window.hotkeys.stop())
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
