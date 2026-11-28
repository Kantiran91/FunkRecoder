from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QItemSelectionModel, Qt, Signal
from PySide6.QtGui import QAction, QColor, QCloseEvent, QIcon, QPalette
from PySide6.QtWidgets import (
    QApplication, QFileDialog, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
    QMainWindow, QMenu, QMessageBox, QProgressBar, QPushButton, QStyle,
    QSystemTrayIcon, QTableWidget, QTableWidgetItem, QToolBar, QVBoxLayout, QWidget,
)

from .autostart import set_windows_autostart
from .config import AppConfig
from .controller import RecordingController
from .hotkeys import GlobalHotkeys
from .models import TranscriptSegment
from .settings import SettingsDialog
from .storage import TranscriptStore, export_segments


class MainWindow(QMainWindow):
    hotkey_toggle = Signal()
    hotkey_copy = Signal()

    def __init__(self, config: AppConfig) -> None:
        super().__init__()
        self.config = config
        self.segments: list[TranscriptSegment] = []
        self.store: TranscriptStore | None = TranscriptStore() if config.save_history else None
        self.controller = RecordingController(config)
        self._quitting = False
        self.setWindowTitle("FunkRecoder")
        self.resize(1120, 720)
        self.setWindowIcon(self.style().standardIcon(QStyle.SP_MediaVolume))
        self._build_ui(); self._connect(); self._create_tray(); self._install_hotkeys()
        self._apply_theme()

    def _build_ui(self) -> None:
        toolbar = QToolBar("Werkzeuge"); toolbar.setMovable(False); self.addToolBar(toolbar)
        export_action = QAction("Exportieren", self); export_action.triggered.connect(self.export)
        settings_action = QAction("Einstellungen", self); settings_action.triggered.connect(self.settings)
        toolbar.addAction(export_action); toolbar.addAction(settings_action)
        root = QWidget(); layout = QVBoxLayout(root); layout.setContentsMargins(20, 16, 20, 18)
        top = QHBoxLayout()
        self.start_button = QPushButton("●  Aufnahme starten"); self.start_button.setObjectName("primary")
        self.start_button.setMinimumHeight(38)
        self.stop_button = QPushButton("■  Stoppen"); self.stop_button.setEnabled(False); self.stop_button.setMinimumHeight(38)
        self.level = QProgressBar(); self.level.setRange(0, 100); self.level.setTextVisible(False); self.level.setFixedWidth(150)
        self.elapsed = QLabel("00:00:00"); self.status = QLabel("Bereit")
        top.addWidget(self.start_button); top.addWidget(self.stop_button); top.addSpacing(12)
        top.addWidget(QLabel("Pegel")); top.addWidget(self.level); top.addWidget(self.elapsed)
        top.addStretch(); top.addWidget(self.status)
        layout.addLayout(top)
        preview_box = QWidget(); preview_box.setObjectName("previewBox")
        preview_layout = QVBoxLayout(preview_box); preview_layout.setContentsMargins(14, 10, 14, 10)
        preview_layout.addWidget(QLabel("AKTUELL ERKANNT"))
        self.preview = QLabel("Noch kein vorläufiger Text"); self.preview.setWordWrap(True)
        self.preview.setMinimumHeight(42); self.preview.setTextInteractionFlags(Qt.TextSelectableByMouse)
        preview_layout.addWidget(self.preview); layout.addWidget(preview_box)
        controls = QHBoxLayout()
        self.search = QLineEdit(); self.search.setPlaceholderText("Transkriptionen durchsuchen …"); self.search.setClearButtonEnabled(True)
        self.copy_selected_button = QPushButton("Auswahl kopieren"); self.delete_selected_button = QPushButton("Auswahl löschen")
        controls.addWidget(self.search, 1); controls.addWidget(self.copy_selected_button); controls.addWidget(self.delete_selected_button)
        layout.addLayout(controls)
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["Abschnitt", "Uhrzeit", "Dauer", "Transkription", "Aktionen"])
        self.table.setSelectionBehavior(QTableWidget.SelectRows); self.table.setSelectionMode(QTableWidget.ExtendedSelection)
        self.table.setAlternatingRowColors(True); self.table.verticalHeader().setVisible(False)
        header = self.table.horizontalHeader(); header.setSectionResizeMode(3, QHeaderView.Stretch)
        for column in (0, 1, 2, 4): header.setSectionResizeMode(column, QHeaderView.ResizeToContents)
        layout.addWidget(self.table, 1)
        self.setCentralWidget(root)

    def _connect(self) -> None:
        self.start_button.clicked.connect(self.controller.start); self.stop_button.clicked.connect(self.controller.stop)
        self.controller.level_changed.connect(lambda value: self.level.setValue(round(value * 100)))
        self.controller.preview_changed.connect(self._set_preview)
        self.controller.segment_ready.connect(self.add_segment)
        self.controller.state_changed.connect(self._state)
        self.controller.elapsed_changed.connect(self._elapsed)
        self.controller.error.connect(lambda text: QMessageBox.critical(self, "FunkRecoder", text))
        self.search.textChanged.connect(self._filter)
        self.copy_selected_button.clicked.connect(self.copy_selected)
        self.delete_selected_button.clicked.connect(self.delete_selected)
        self.table.itemChanged.connect(self._item_changed)
        self.hotkey_toggle.connect(self.controller.toggle); self.hotkey_copy.connect(self.copy_last)

    def _create_tray(self) -> None:
        self.tray = QSystemTrayIcon(self.windowIcon(), self)
        menu = QMenu(); self.tray_toggle = menu.addAction("Aufnahme starten")
        self.tray_toggle.triggered.connect(self.controller.toggle)
        menu.addAction("Letzten Abschnitt kopieren", self.copy_last)
        menu.addSeparator(); menu.addAction("Öffnen", self.show_and_raise)
        menu.addAction("Beenden", self.quit_application)
        self.tray.setContextMenu(menu); self.tray.setToolTip("FunkRecoder – Bereit")
        self.tray.activated.connect(lambda reason: self.show_and_raise() if reason == QSystemTrayIcon.DoubleClick else None)
        self.tray.show()

    def _install_hotkeys(self) -> None:
        old = getattr(self, "hotkeys", None)
        if old and not old.stop():
            self.statusBar().showMessage(
                "Globale Hotkeys konnten nicht neu gestartet werden; FunkRecoder läuft weiter.", 8000
            )
            return
        self.hotkeys = GlobalHotkeys(
            self.config.hotkey_toggle, self.config.hotkey_copy,
            self.hotkey_toggle.emit, self.hotkey_copy.emit,
        )

    def add_segment(self, segment: TranscriptSegment) -> None:
        if self.store: segment.id = self.store.add(segment)
        self.segments.append(segment)
        self.table.blockSignals(True)
        row = self.table.rowCount(); self.table.insertRow(row)
        number = QTableWidgetItem(str(segment.number)); number.setData(Qt.UserRole, segment)
        number.setFlags(number.flags() & ~Qt.ItemIsEditable)
        time_item = QTableWidgetItem(segment.time_text); time_item.setFlags(time_item.flags() & ~Qt.ItemIsEditable)
        duration = QTableWidgetItem(f"{segment.duration:.1f} s"); duration.setFlags(duration.flags() & ~Qt.ItemIsEditable)
        text = QTableWidgetItem(segment.text)
        self.table.setItem(row, 0, number); self.table.setItem(row, 1, time_item)
        self.table.setItem(row, 2, duration); self.table.setItem(row, 3, text)
        actions = QWidget(); buttons = QHBoxLayout(actions); buttons.setContentsMargins(2, 2, 2, 2)
        copy = QPushButton("Kopieren"); delete = QPushButton("Löschen")
        copy.clicked.connect(lambda _=False, s=segment: QApplication.clipboard().setText(s.text))
        delete.clicked.connect(lambda _=False, s=segment: self.remove_segment(s))
        buttons.addWidget(copy); buttons.addWidget(delete); self.table.setCellWidget(row, 4, actions)
        self.table.blockSignals(False)
        self._filter(self.search.text())
        if self.config.auto_scroll: self.table.scrollToBottom()

    def remove_segment(self, segment: TranscriptSegment) -> None:
        for row in range(self.table.rowCount()):
            if self.table.item(row, 0).data(Qt.UserRole) is segment:
                self.table.removeRow(row); break
        if segment in self.segments: self.segments.remove(segment)
        if self.store and segment.id is not None: self.store.delete(segment.id)

    def copy_selected(self) -> None:
        rows = sorted({index.row() for index in self.table.selectionModel().selectedRows()})
        if not rows:
            return
        QApplication.clipboard().setText("\n".join(self.table.item(row, 3).text() for row in rows))

    def delete_selected(self) -> None:
        rows = sorted({index.row() for index in self.table.selectionModel().selectedRows()}, reverse=True)
        for row in rows:
            self.remove_segment(self.table.item(row, 0).data(Qt.UserRole))

    def copy_last(self) -> None:
        if self.segments: QApplication.clipboard().setText(self.segments[-1].text)

    def _item_changed(self, item: QTableWidgetItem) -> None:
        if item.column() != 3: return
        segment = self.table.item(item.row(), 0).data(Qt.UserRole)
        segment.text = item.text()
        if self.store and segment.id is not None: self.store.update(segment.id, segment.text)

    def _filter(self, query: str) -> None:
        query = query.casefold().strip()
        for row in range(self.table.rowCount()):
            self.table.setRowHidden(row, query not in self.table.item(row, 3).text().casefold())

    def export(self) -> None:
        filename, chosen = QFileDialog.getSaveFileName(self, "Transkriptionen exportieren", "transkription.txt", "Text (*.txt);;CSV (*.csv);;JSON (*.json)")
        if not filename: return
        path = Path(filename)
        if not path.suffix:
            path = path.with_suffix({"Text (*.txt)": ".txt", "CSV (*.csv)": ".csv", "JSON (*.json)": ".json"}.get(chosen, ".txt"))
        try:
            export_segments(path, self.segments); self.statusBar().showMessage(f"Exportiert: {path}", 5000)
        except Exception as exc:
            QMessageBox.critical(self, "Export fehlgeschlagen", str(exc))

    def settings(self) -> None:
        was_persisting = self.config.save_history
        previous_hotkeys = (self.config.hotkey_toggle, self.config.hotkey_copy)
        if SettingsDialog(self.config, self).exec():
            if self.config.save_history and not was_persisting: self.store = TranscriptStore()
            elif was_persisting and not self.config.save_history:
                if self.store: self.store.close()
                self.store = None
            set_windows_autostart(self.config.autostart)
            current_hotkeys = (self.config.hotkey_toggle, self.config.hotkey_copy)
            if current_hotkeys != previous_hotkeys:
                self._install_hotkeys()
            self._apply_theme()
            self.statusBar().showMessage("Einstellungen übernommen; Audio-/Modelländerungen gelten ab der nächsten Aufnahme.", 6000)

    def _state(self, active: bool, status: str) -> None:
        self.start_button.setEnabled(not active); self.stop_button.setEnabled(active)
        self.start_button.setText("●  Aufnahme läuft" if active else "●  Aufnahme starten")
        self.tray_toggle.setText("Aufnahme stoppen" if active else "Aufnahme starten")
        self.status.setText(status); self.tray.setToolTip(f"FunkRecoder – {status}")

    def _set_preview(self, text: str) -> None:
        self.preview.setText(text or "Noch kein vorläufiger Text")

    def _elapsed(self, seconds: int) -> None:
        self.elapsed.setText(f"{seconds // 3600:02d}:{seconds // 60 % 60:02d}:{seconds % 60:02d}")

    def show_and_raise(self) -> None:
        self.showNormal(); self.raise_(); self.activateWindow()

    def _apply_theme(self) -> None:
        app = QApplication.instance()
        if self.config.theme == "dark":
            palette = QPalette(); palette.setColor(QPalette.Window, QColor("#17191d")); palette.setColor(QPalette.WindowText, Qt.white)
            palette.setColor(QPalette.Base, QColor("#202329")); palette.setColor(QPalette.AlternateBase, QColor("#282c33"))
            palette.setColor(QPalette.Text, Qt.white); palette.setColor(QPalette.Button, QColor("#292d34")); palette.setColor(QPalette.ButtonText, Qt.white)
            palette.setColor(QPalette.Highlight, QColor("#3978f6")); app.setPalette(palette)
        else: app.setPalette(app.style().standardPalette())
        self.setStyleSheet("#primary { background:#3978f6; color:white; border:0; border-radius:6px; padding:6px 14px; } #previewBox { border:1px solid palette(mid); border-radius:8px; }")

    def closeEvent(self, event: QCloseEvent) -> None:
        if self.config.close_to_tray and not self._quitting:
            event.ignore(); self.hide(); self.tray.showMessage("FunkRecoder", "FunkRecoder läuft im Infobereich weiter.", QSystemTrayIcon.Information, 2500)
        else: event.accept()

    def quit_application(self) -> None:
        self._quitting = True
        self.controller.shutdown()
        self.hotkeys.stop()
        if self.store: self.store.close()
        self.tray.hide(); QApplication.quit()
