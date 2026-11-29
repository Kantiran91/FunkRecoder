from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QRect, QSize, Qt, Signal
from PySide6.QtGui import QAction, QColor, QCloseEvent, QIcon, QPalette
from PySide6.QtWidgets import (
    QApplication, QComboBox, QFileDialog, QHBoxLayout, QHeaderView, QInputDialog, QLabel, QLineEdit,
    QMainWindow, QMenu, QMessageBox, QProgressBar, QPushButton, QStyle, QStyledItemDelegate,
    QStyleOptionViewItem, QSystemTrayIcon, QTabWidget, QTreeWidget, QTreeWidgetItem, QToolBar, QVBoxLayout, QWidget,
)

from .autostart import set_windows_autostart
from .config import AppConfig
from .controller import RecordingController
from .hotkeys import GlobalHotkeys
from .models import RadioTransmission, SystemType, TranscriptSegment
from .settings import SettingsDialog
from .storage import TranscriptStore, export_segments


class WrappingTextDelegate(QStyledItemDelegate):
    """Lets long transcript text increase the row height instead of being clipped."""

    def initStyleOption(self, option: QStyleOptionViewItem, index) -> None:  # type: ignore[override]
        super().initStyleOption(option, index)
        option.features |= QStyleOptionViewItem.WrapText
        option.textElideMode = Qt.ElideNone

    def sizeHint(self, option: QStyleOptionViewItem, index) -> QSize:  # type: ignore[override]
        size = super().sizeHint(option, index)
        if index.column() != 3:
            return size
        view = self.parent()
        column_width = view.columnWidth(3) if isinstance(view, QTreeWidget) else option.rect.width()
        width = max(120, column_width - 16)
        bounds = option.fontMetrics.boundingRect(
            0, 0, width, 10_000, Qt.TextWordWrap, str(index.data() or "")
        )
        return QSize(size.width(), max(size.height(), bounds.height() + 10))


class ReadOnlyDelegate(QStyledItemDelegate):
    def createEditor(self, parent, option, index):  # type: ignore[override]
        return None

    def sizeHint(self, option: QStyleOptionViewItem, index) -> QSize:  # type: ignore[override]
        size = super().sizeHint(option, index)
        if index.column() != 0:
            return size
        view = self.parent()
        width = max(120, view.columnWidth(3) - 16) if isinstance(view, QTreeWidget) else 120
        message = str(index.sibling(index.row(), 3).data() or "")
        bounds = option.fontMetrics.boundingRect(
            QRect(0, 0, width, 10_000), Qt.TextWordWrap, message
        )
        return QSize(size.width(), max(size.height(), bounds.height() + 12))


class MainWindow(QMainWindow):
    hotkey_toggle = Signal()
    hotkey_copy = Signal()

    def __init__(self, config: AppConfig) -> None:
        super().__init__()
        self.config = config
        self.segments: list[RadioTransmission] = []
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
        reanalyze_action = QAction("Neu analysieren", self); reanalyze_action.triggered.connect(self.reanalyze)
        settings_action = QAction("Einstellungen", self); settings_action.triggered.connect(self.settings)
        toolbar.addAction(export_action); toolbar.addAction(reanalyze_action); toolbar.addAction(settings_action)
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
        self.system_filter = QComboBox()
        self.system_filter.addItem("Alle", "all")
        self.system_filter.addItem("Allgemeiner Funk", "radio")
        self.system_filter.addItem("Mündliche Kommentare", "comment")
        self.copy_selected_button = QPushButton("Auswahl kopieren"); self.delete_selected_button = QPushButton("Auswahl löschen")
        controls.addWidget(self.search, 1); controls.addWidget(QLabel("System")); controls.addWidget(self.system_filter)
        controls.addWidget(self.copy_selected_button); controls.addWidget(self.delete_selected_button)
        layout.addLayout(controls)
        self.table = QTreeWidget()
        self.table.setColumnCount(6)
        self.table.setHeaderLabels(["Uhrzeit", "Sender", "Empfänger", "Nachricht", "Form", ""])
        self.table.setSelectionMode(QTreeWidget.ExtendedSelection)
        self.table.setAlternatingRowColors(True)
        self.table.setWordWrap(True)
        self.table.setItemDelegateForColumn(3, WrappingTextDelegate(self.table))
        for column in (0, 4, 5):
            self.table.setItemDelegateForColumn(column, ReadOnlyDelegate(self.table))
        header = self.table.header(); header.setStretchLastSection(False)
        header.setSectionResizeMode(3, QHeaderView.Stretch)
        for column in (0, 1, 2): header.setSectionResizeMode(column, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(4, QHeaderView.Fixed); self.table.setColumnWidth(4, 88)
        header.setSectionResizeMode(5, QHeaderView.Fixed); self.table.setColumnWidth(5, 34)
        header.sectionResized.connect(
            lambda column, _old, _new: self._update_message_heights() if column == 3 else None
        )
        self.original_table = QTreeWidget(); self.original_table.setColumnCount(2)
        self.original_table.setHeaderLabels(["Uhrzeit", "Text"]); self.original_table.setWordWrap(True)
        self.original_table.header().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.original_table.header().setSectionResizeMode(1, QHeaderView.Stretch)
        tabs = QTabWidget(); tabs.addTab(self.table, "Auswertung"); tabs.addTab(self.original_table, "Original-Transkription")
        layout.addWidget(tabs, 1)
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
        self.system_filter.currentIndexChanged.connect(lambda: self._filter(self.search.text()))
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

    def add_segment(self, segment: RadioTransmission) -> None:
        if self.store: segment.id = self.store.add(segment)
        self.segments.append(segment)
        self.table.blockSignals(True)
        is_comment = segment.system_type == SystemType.COMMENT
        icons, description = self._special_forms_display(segment)
        item = QTreeWidgetItem([segment.time_text, "" if is_comment else segment.sender,
                                "" if is_comment else segment.recipient, segment.content, icons, ""])
        item.setTextAlignment(4, Qt.AlignCenter)
        item.setToolTip(4, description or "Keine besondere Form")
        item.setData(0, Qt.UserRole, segment)
        item.setFlags(item.flags() | Qt.ItemIsEditable)
        self.table.addTopLevelItem(item)
        self._add_copy_button(item)
        original = QTreeWidgetItem([segment.time_text, segment.original_text])
        original.setData(0, Qt.UserRole, segment); original.setFlags(original.flags() & ~Qt.ItemIsEditable)
        self.original_table.addTopLevelItem(original)
        self.table.blockSignals(False)
        self._update_message_heights()
        self._filter(self.search.text())
        if self.config.auto_scroll: self.table.scrollToBottom()

    def remove_segment(self, segment: RadioTransmission) -> None:
        for widget in (self.table, self.original_table):
            for row in range(widget.topLevelItemCount()):
                if widget.topLevelItem(row).data(0, Qt.UserRole) is segment:
                    widget.takeTopLevelItem(row); break
        if segment in self.segments: self.segments.remove(segment)
        if self.store and segment.id is not None: self.store.delete_transmission(segment.id)

    def copy_selected(self) -> None:
        values = [item.text(3) for item in self.table.selectedItems() if item.data(0, Qt.UserRole)]
        if values: QApplication.clipboard().setText("\n".join(values))

    def delete_selected(self) -> None:
        segments = [item.data(0, Qt.UserRole) for item in self.table.selectedItems() if item.data(0, Qt.UserRole)]
        for segment in segments: self.remove_segment(segment)

    def copy_last(self) -> None:
        if self.segments:
            item = self.segments[-1]
            QApplication.clipboard().setText(item.content)

    def _add_copy_button(self, item: QTreeWidgetItem) -> None:
        button = QPushButton()
        icon = QIcon.fromTheme("edit-copy")
        if icon.isNull():
            button.setText("⧉")
        else:
            button.setIcon(icon)
        button.setToolTip("Text kopieren")
        button.setFlat(True); button.setFixedWidth(28); button.setMinimumHeight(28)
        button.clicked.connect(lambda _checked=False, row=item: QApplication.clipboard().setText(row.text(3)))
        self.table.setItemWidget(item, 5, button)

    @staticmethod
    def _special_forms_display(segment: RadioTransmission) -> tuple[str, str]:
        symbols = {
            "Lagemeldung": "◎",
            "Frage": "?",
            "Auftrag": "→",
            "Rückmeldung": "↩",
            "Bestätigung": "✓",
            "Dringlichkeit": "!",
        }
        labels = [form.value for form in segment.special_forms]
        return "  ".join(symbols.get(label, "•") for label in labels), ", ".join(labels)

    def _update_message_heights(self) -> None:
        if not hasattr(self, "table"):
            return
        width = max(120, self.table.columnWidth(3) - 16)
        metrics = self.table.fontMetrics()
        for row in range(self.table.topLevelItemCount()):
            item = self.table.topLevelItem(row)
            bounds = metrics.boundingRect(
                QRect(0, 0, width, 10_000), Qt.TextWordWrap, item.text(3)
            )
            height = max(28, bounds.height() + 12)
            # QTreeView derives the row height from its first column.
            item.setSizeHint(0, QSize(0, height))
            item.setSizeHint(3, QSize(0, height))
            copy_button = self.table.itemWidget(item, 5)
            if copy_button:
                copy_button.setFixedHeight(height)
        self.table.doItemsLayout()

    def _item_changed(self, item: QTreeWidgetItem, column: int) -> None:
        segment = item.data(0, Qt.UserRole)
        if not segment: return
        if column == 1: segment.sender, segment.sender_locked = item.text(1), True
        elif column == 2: segment.recipient, segment.recipient_locked = item.text(2), True
        elif column == 3:
            segment.content, segment.content_locked = item.text(3), True
            self._update_message_heights()
        else: return
        segment.source = "manual"
        if self.store: self.store.update_transmission(segment)

    def _filter(self, query: str) -> None:
        query = query.casefold().strip()
        selected_type = str(self.system_filter.currentData())
        for i in range(self.table.topLevelItemCount()):
            item = self.table.topLevelItem(i); segment = item.data(0, Qt.UserRole)
            type_match = selected_type == "all" or segment.system_type.value == selected_type
            text_match = any(query in item.text(c).casefold() for c in (1, 2, 3, 4))
            item.setHidden(not (type_match and text_match))

    def export(self) -> None:
        label, ok = QInputDialog.getItem(
            self, "Text für Export", "Zu exportierende Textfassung",
            ["Beide Textfassungen", "Aufbereiteter Text", "Originaltranskript"], 0, False,
        )
        if not ok: return
        text_mode = {"Beide Textfassungen": "both", "Aufbereiteter Text": "processed",
                     "Originaltranskript": "original"}[label]
        filename, chosen = QFileDialog.getSaveFileName(self, "Transkriptionen exportieren", "transkription.txt", "Text (*.txt);;CSV (*.csv);;JSON (*.json)")
        if not filename: return
        path = Path(filename)
        if not path.suffix:
            path = path.with_suffix({"Text (*.txt)": ".txt", "CSV (*.csv)": ".csv", "JSON (*.json)": ".json"}.get(chosen, ".txt"))
        try:
            export_segments(path, self.segments, text_mode); self.statusBar().showMessage(f"Exportiert: {path}", 5000)
        except Exception as exc:
            QMessageBox.critical(self, "Export fehlgeschlagen", str(exc))

    def reanalyze(self) -> None:
        analyzer = self.controller._build_analyzer()
        updated: list[RadioTransmission] = []
        for old in self.segments:
            fresh = analyzer.analyze(TranscriptSegment(
                old.number, old.started_at, old.duration, old.original_text, old.id
            ))
            fresh.id = old.id
            if old.sender_locked: fresh.sender, fresh.sender_locked = old.sender, True
            if old.recipient_locked: fresh.recipient, fresh.recipient_locked = old.recipient, True
            if old.content_locked: fresh.content, fresh.content_locked = old.content, True
            if self.store: self.store.update_transmission(fresh)
            updated.append(fresh)
        self.segments = []
        self.table.clear(); self.original_table.clear()
        for item in updated:
            self.segments.append(item)
            self.table.blockSignals(True)
            is_comment = item.system_type == SystemType.COMMENT
            icons, description = self._special_forms_display(item)
            child = QTreeWidgetItem([item.time_text, "" if is_comment else item.sender,
                                     "" if is_comment else item.recipient, item.content,
                                     icons, ""])
            child.setTextAlignment(4, Qt.AlignCenter)
            child.setToolTip(4, description or "Keine besondere Form")
            child.setData(0, Qt.UserRole, item); child.setFlags(child.flags() | Qt.ItemIsEditable)
            self.table.addTopLevelItem(child)
            self._add_copy_button(child)
            original = QTreeWidgetItem([item.time_text, item.original_text]); original.setData(0, Qt.UserRole, item)
            original.setFlags(original.flags() & ~Qt.ItemIsEditable); self.original_table.addTopLevelItem(original)
            self.table.blockSignals(False)
        self._update_message_heights()
        self._filter(self.search.text())
        self.statusBar().showMessage("Neu analysiert; manuell geschützte Felder wurden beibehalten.", 6000)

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
