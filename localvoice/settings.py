from __future__ import annotations

import threading

import sounddevice as sd
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout,
    QLabel, QLineEdit, QMessageBox, QPushButton, QSpinBox, QTabWidget,
    QVBoxLayout, QWidget,
)

from .config import AppConfig


class SettingsDialog(QDialog):
    model_downloaded = Signal(str, object)

    def __init__(self, config: AppConfig, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.config = config
        self.setWindowTitle("Einstellungen")
        self.setMinimumWidth(500)
        tabs = QTabWidget()
        tabs.addTab(self._audio_tab(), "Audio & Erkennung")
        tabs.addTab(self._model_tab(), "Modell")
        tabs.addTab(self._general_tab(), "Allgemein")
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        self.model_downloaded.connect(self._download_finished)
        layout = QVBoxLayout(self)
        layout.addWidget(tabs)
        layout.addWidget(buttons)

    def _audio_tab(self) -> QWidget:
        page, form = QWidget(), QFormLayout()
        page.setLayout(form)
        self.microphone = QComboBox()
        self.microphone.addItem("Systemstandard", "")
        try:
            for index, device in enumerate(sd.query_devices()):
                if device["max_input_channels"] > 0:
                    self.microphone.addItem(f"{device['name']} ({index})", index)
        except Exception:
            self.microphone.addItem("Keine Geräte abrufbar", "")
        wanted = str(self.config.microphone)
        for i in range(self.microphone.count()):
            if str(self.microphone.itemData(i)) == wanted:
                self.microphone.setCurrentIndex(i)
                break
        self.pause = QDoubleSpinBox()
        self.pause.setRange(0.3, 5.0); self.pause.setSingleStep(0.1); self.pause.setSuffix(" s")
        self.pause.setValue(self.config.pause_seconds)
        self.threshold = QDoubleSpinBox()
        self.threshold.setRange(0.1, 0.95); self.threshold.setSingleStep(0.05)
        self.threshold.setValue(self.config.vad_threshold)
        self.min_speech = QSpinBox()
        self.min_speech.setRange(100, 2000); self.min_speech.setSuffix(" ms")
        self.min_speech.setValue(self.config.min_speech_ms)
        form.addRow("Mikrofon", self.microphone)
        form.addRow("Sprechpause", self.pause)
        form.addRow("VAD-Schwelle", self.threshold)
        form.addRow("Mindestsprachdauer", self.min_speech)
        return page

    def _model_tab(self) -> QWidget:
        page, form = QWidget(), QFormLayout(); page.setLayout(form)
        self.model = QComboBox(); self.model.setEditable(True)
        self.model.addItems(["tiny", "base", "small", "medium", "large-v3", "distil-large-v3"])
        self.model.setCurrentText(self.config.model)
        self.device = QComboBox(); self.device.addItems(["auto", "cpu", "cuda"])
        self.device.setCurrentText(self.config.device)
        self.compute = QComboBox(); self.compute.addItems(["auto", "int8", "float16", "float32"])
        self.compute.setCurrentText(self.config.compute_type)
        info = QLabel("Beim ersten Start wird das Modell einmalig geladen. Danach ist es aus dem lokalen Cache offline nutzbar.")
        info.setWordWrap(True); info.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.download_model = QPushButton("Ausgewähltes Modell jetzt herunterladen")
        self.download_model.clicked.connect(self._download_selected_model)
        self.download_status = QLabel("")
        self.download_status.setWordWrap(True)
        form.addRow("Whisper-Modell", self.model)
        form.addRow("Hardware", self.device)
        form.addRow("Rechentyp", self.compute)
        form.addRow(self.download_model)
        form.addRow(self.download_status)
        form.addRow(info)
        return page

    def _download_selected_model(self) -> None:
        model_name = self.model.currentText().strip() or "small"
        self.download_model.setEnabled(False)
        self.download_status.setText(f"{model_name} wird heruntergeladen …")

        def download() -> None:
            error: Exception | None = None
            try:
                from faster_whisper import WhisperModel

                WhisperModel(model_name, device="cpu", compute_type="int8")
            except Exception as exc:
                error = exc
            self.model_downloaded.emit(model_name, error)

        threading.Thread(target=download, name="model-download", daemon=True).start()

    def _download_finished(self, model_name: str, error: object) -> None:
        self.download_model.setEnabled(True)
        if error is None:
            self.download_status.setText(f"{model_name} ist lokal verfügbar.")
            QMessageBox.information(self, "FunkRecoder", f"Modell {model_name!r} wurde vollständig heruntergeladen.")
        else:
            self.download_status.setText(f"Download von {model_name} fehlgeschlagen.")
            QMessageBox.critical(self, "FunkRecoder", f"Modell konnte nicht geladen werden:\n{error}")

    def _general_tab(self) -> QWidget:
        page, form = QWidget(), QFormLayout(); page.setLayout(form)
        self.theme = QComboBox()
        self.theme.addItem("Systemeinstellung", "system")
        self.theme.addItem("Hell", "light")
        self.theme.addItem("Dunkel", "dark")
        theme_index = self.theme.findData(self.config.theme)
        self.theme.setCurrentIndex(max(0, theme_index))
        self.persist = QCheckBox("Finalisierte Abschnitte lokal in SQLite speichern")
        self.persist.setChecked(self.config.save_history)
        self.close_tray = QCheckBox("Schließen minimiert in den Infobereich")
        self.close_tray.setChecked(self.config.close_to_tray)
        self.autostart = QCheckBox("Mit Windows starten")
        self.autostart.setChecked(self.config.autostart)
        self.toggle_key = QLineEdit(self.config.hotkey_toggle)
        self.copy_key = QLineEdit(self.config.hotkey_copy)
        form.addRow("Darstellung", self.theme)
        form.addRow(self.persist); form.addRow(self.close_tray); form.addRow(self.autostart)
        form.addRow("Hotkey Start/Stopp", self.toggle_key)
        form.addRow("Hotkey letzten Text kopieren", self.copy_key)
        return page

    def _save(self) -> None:
        self.config.microphone = str(self.microphone.currentData())
        self.config.pause_seconds = self.pause.value()
        self.config.vad_threshold = self.threshold.value()
        self.config.min_speech_ms = self.min_speech.value()
        self.config.model = self.model.currentText().strip() or "small"
        self.config.device = self.device.currentText()
        self.config.compute_type = self.compute.currentText()
        self.config.theme = str(self.theme.currentData())
        self.config.save_history = self.persist.isChecked()
        self.config.close_to_tray = self.close_tray.isChecked()
        self.config.autostart = self.autostart.isChecked()
        self.config.hotkey_toggle = self.toggle_key.text().strip()
        self.config.hotkey_copy = self.copy_key.text().strip()
        self.config.save()
        self.accept()
