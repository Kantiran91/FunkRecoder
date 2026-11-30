from __future__ import annotations

import threading
import json

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout, QHBoxLayout,
    QLabel, QLineEdit, QMessageBox, QPlainTextEdit, QPushButton, QSpinBox, QTabWidget, QTableWidget,
    QTableWidgetItem,
    QVBoxLayout, QWidget,
)

from .config import AppConfig, data_dir
from .radio_plan import available_regions
from .radio_plan import RadioPlan
from .transcriber import GENERAL_RADIO_HOTWORDS, select_hotwords


class SettingsDialog(QDialog):
    model_downloaded = Signal(str, object)
    analysis_model_downloaded = Signal(str, object)

    def __init__(self, config: AppConfig, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.config = config
        self.setWindowTitle("Einstellungen")
        self.setMinimumWidth(500)
        tabs = QTabWidget()
        tabs.addTab(self._audio_tab(), "Audio & Erkennung")
        tabs.addTab(self._model_tab(), "Modell")
        tabs.addTab(self._callsign_tab(), "Rufnamen")
        tabs.addTab(self._general_tab(), "Allgemein")
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        self.model_downloaded.connect(self._download_finished)
        self.analysis_model_downloaded.connect(self._analysis_download_finished)
        layout = QVBoxLayout(self)
        layout.addWidget(tabs)
        layout.addWidget(buttons)

    def _audio_tab(self) -> QWidget:
        page, form = QWidget(), QFormLayout()
        page.setLayout(form)
        self.microphone = QComboBox()
        self.microphone.addItem("Systemstandard", "")
        try:
            import sounddevice as sd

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
        self.radio_region = QComboBox()
        for region in available_regions(data_dir() / "radio_plans"):
            label = "Baden-Württemberg" if region == "baden_wuerttemberg" else region.replace("_", " ").title()
            self.radio_region.addItem(label, region)
        region_index = self.radio_region.findData(self.config.radio_region)
        self.radio_region.setCurrentIndex(max(0, region_index))
        self.context_timeout = QSpinBox(); self.context_timeout.setRange(10, 600)
        self.context_timeout.setSuffix(" s"); self.context_timeout.setValue(self.config.context_timeout)
        form.addRow("Bundesland", self.radio_region)
        form.addRow("Funkkontext-Timeout", self.context_timeout)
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
        self.analysis_enabled = QCheckBox("Optionales lokales GGUF-Analysemodell verwenden")
        self.analysis_enabled.setChecked(self.config.analysis_model_enabled)
        self.analysis_path = QLineEdit(self.config.analysis_model_path)
        self.analysis_path.setPlaceholderText("Pfad zur lokalen .gguf-Datei")
        self.analysis_preset = QComboBox()
        self.analysis_preset.addItem("Llama 3.2 1B – Q4_K_M (ca. 0,8 GB)", (
            "bartowski/Llama-3.2-1B-Instruct-GGUF", "Llama-3.2-1B-Instruct-Q4_K_M.gguf"))
        self.analysis_preset.addItem("Benutzerdefiniertes Hugging-Face-Modell", None)
        self.analysis_repo = QLineEdit(self.config.analysis_model_repo)
        self.analysis_repo.setPlaceholderText("Anbieter/Repository")
        self.analysis_file = QLineEdit(self.config.analysis_model_file)
        self.analysis_file.setPlaceholderText("Modelldatei.gguf")
        recommended = self.analysis_preset.itemData(0)
        if (self.config.analysis_model_repo, self.config.analysis_model_file) != recommended:
            self.analysis_preset.setCurrentIndex(1)
        self._apply_analysis_preset()
        self.analysis_download = QPushButton("GGUF-Modell herunterladen und verwenden")
        self.analysis_download.clicked.connect(self._download_analysis_model)
        self.analysis_download_status = QLabel("")
        self.analysis_download_status.setWordWrap(True)
        self.analysis_preset.currentIndexChanged.connect(self._apply_analysis_preset)
        form.addRow(self.analysis_enabled)
        form.addRow("Download-Auswahl", self.analysis_preset)
        form.addRow("Hugging Face", self.analysis_repo)
        form.addRow("GGUF-Datei", self.analysis_file)
        form.addRow(self.analysis_download)
        form.addRow(self.analysis_download_status)
        form.addRow("GGUF-Modell", self.analysis_path)
        form.addRow(info)
        return page

    def _apply_analysis_preset(self) -> None:
        preset = self.analysis_preset.currentData()
        custom = preset is None
        self.analysis_repo.setReadOnly(not custom)
        self.analysis_file.setReadOnly(not custom)
        if preset:
            self.analysis_repo.setText(preset[0])
            self.analysis_file.setText(preset[1])

    def _download_analysis_model(self) -> None:
        repo_id = self.analysis_repo.text().strip()
        filename = self.analysis_file.text().strip()
        self.analysis_download.setEnabled(False)
        self.analysis_download_status.setText(
            "GGUF-Modell wird heruntergeladen … Dies kann je nach Modell mehrere Minuten dauern."
        )

        def download() -> None:
            error: Exception | None = None
            local_path = ""
            try:
                from .model_download import download_gguf
                local_path = str(download_gguf(repo_id, filename, data_dir() / "models"))
            except Exception as exc:
                error = exc
            self.analysis_model_downloaded.emit(local_path, error)

        threading.Thread(target=download, name="gguf-model-download", daemon=True).start()

    def _analysis_download_finished(self, local_path: str, error: object) -> None:
        self.analysis_download.setEnabled(True)
        if error is not None:
            self.analysis_download_status.setText("Download des GGUF-Modells fehlgeschlagen.")
            QMessageBox.critical(self, "FunkRecoder", f"GGUF-Modell konnte nicht geladen werden:\n{error}")
            return
        self.analysis_path.setText(local_path)
        self.analysis_enabled.setChecked(True)
        self.config.analysis_model_enabled = True
        self.config.analysis_model_path = local_path
        self.config.analysis_model_repo = self.analysis_repo.text().strip()
        self.config.analysis_model_file = self.analysis_file.text().strip()
        try:
            self.config.save()
        except OSError as exc:
            self.analysis_download_status.setText(
                "Modell geladen, die Auswahl konnte jedoch nicht dauerhaft gespeichert werden."
            )
            QMessageBox.warning(self, "FunkRecoder", f"Modell geladen, Einstellung nicht gespeichert:\n{exc}")
            return
        self.analysis_download_status.setText("Das GGUF-Modell ist lokal verfügbar und ausgewählt.")
        QMessageBox.information(self, "FunkRecoder", "Das Analysemodell wurde vollständig heruntergeladen.")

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

    def _callsign_tab(self) -> QWidget:
        page = QWidget(); layout = QVBoxLayout(page)
        info = QLabel(
            "Synonyme als Wortpaar speichern: links steht die erkannte Schreibweise, "
            "rechts der Rufname, der in der Auswertung angezeigt werden soll."
        )
        info.setWordWrap(True); layout.addWidget(info)
        self.callsigns = QTableWidget(0, 2)
        self.callsigns.setHorizontalHeaderLabels(["Erkannte Schreibweise / Synonym", "Angezeigter Rufname"])
        self.callsigns.horizontalHeader().setStretchLastSection(True)
        try:
            raw = json.loads((data_dir() / "callsigns.json").read_text(encoding="utf-8"))
            for item in raw:
                name = str(item.get("name", "")).strip()
                for alias in item.get("aliases", []):
                    self._add_callsign_row(str(alias), name)
        except (OSError, ValueError, TypeError):
            pass
        if self.callsigns.rowCount() == 0:
            self._add_callsign_row()
        layout.addWidget(self.callsigns)
        controls = QHBoxLayout()
        add_pair = QPushButton("Wortpaar hinzufügen")
        remove_pair = QPushButton("Ausgewählte entfernen")
        add_pair.clicked.connect(lambda: self._add_callsign_row())
        remove_pair.clicked.connect(self._remove_callsign_rows)
        controls.addWidget(add_pair); controls.addWidget(remove_pair); controls.addStretch()
        layout.addLayout(controls)
        self.hotword_count = QLabel()
        layout.addWidget(self.hotword_count)
        self.active_hotwords = QPlainTextEdit(); self.active_hotwords.setReadOnly(True)
        self.active_hotwords.setMaximumHeight(150)
        self.active_hotwords.setPlaceholderText("Keine aktiven Hotwords")
        layout.addWidget(self.active_hotwords)
        self.callsigns.cellChanged.connect(self._refresh_hotwords)
        self.radio_region.currentIndexChanged.connect(self._refresh_hotwords)
        self._refresh_hotwords()
        return page

    def _add_callsign_row(self, alias: str = "", name: str = "") -> None:
        row = self.callsigns.rowCount()
        self.callsigns.insertRow(row)
        self.callsigns.setItem(row, 0, QTableWidgetItem(alias))
        self.callsigns.setItem(row, 1, QTableWidgetItem(name))
        if not alias and not name:
            self.callsigns.setCurrentCell(row, 0)

    def _remove_callsign_rows(self) -> None:
        rows = sorted({index.row() for index in self.callsigns.selectedIndexes()}, reverse=True)
        for row in rows:
            self.callsigns.removeRow(row)
        if self.callsigns.rowCount() == 0:
            self._add_callsign_row()
        self._refresh_hotwords()

    def _refresh_hotwords(self, *_args) -> None:
        if not hasattr(self, "active_hotwords"):
            return
        terms: list[str] = []
        for row in range(self.callsigns.rowCount()):
            for column in (0, 1):
                item = self.callsigns.item(row, column)
                if item:
                    terms.append(item.text())
        region = str(self.radio_region.currentData() or "")
        plan = RadioPlan.load(region, data_dir() / "radio_plans")
        selected = select_hotwords([*GENERAL_RADIO_HOTWORDS, *terms, *plan.hotwords()])
        self.hotword_count.setText(f"Aktive Hotwords ({len(selected)})")
        self.active_hotwords.setPlainText("\n".join(selected))

    def _save(self) -> None:
        self.config.microphone = str(self.microphone.currentData())
        self.config.pause_seconds = self.pause.value()
        self.config.vad_threshold = self.threshold.value()
        self.config.min_speech_ms = self.min_speech.value()
        self.config.radio_region = str(self.radio_region.currentData())
        self.config.context_timeout = self.context_timeout.value()
        self.config.model = self.model.currentText().strip() or "small"
        self.config.device = self.device.currentText()
        self.config.compute_type = self.compute.currentText()
        self.config.analysis_model_enabled = self.analysis_enabled.isChecked()
        self.config.analysis_model_path = self.analysis_path.text().strip()
        self.config.analysis_model_repo = self.analysis_repo.text().strip()
        self.config.analysis_model_file = self.analysis_file.text().strip()
        self.config.theme = str(self.theme.currentData())
        self.config.save_history = self.persist.isChecked()
        self.config.close_to_tray = self.close_tray.isChecked()
        self.config.autostart = self.autostart.isChecked()
        self.config.hotkey_toggle = self.toggle_key.text().strip()
        self.config.hotkey_copy = self.copy_key.text().strip()
        self.config.save()
        entries = []
        for row in range(self.callsigns.rowCount()):
            alias_item = self.callsigns.item(row, 0)
            name_item = self.callsigns.item(row, 1)
            alias = alias_item.text().strip() if alias_item else ""
            name = name_item.text().strip() if name_item else ""
            if alias and name: entries.append({"name": name, "aliases": [alias]})
        (data_dir() / "callsigns.json").write_text(
            json.dumps(entries, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        self.accept()
