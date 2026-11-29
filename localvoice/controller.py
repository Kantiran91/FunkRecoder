from __future__ import annotations

import queue
import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor
from datetime import datetime

from PySide6.QtCore import QObject, QTimer, Signal

from .audio import AudioCapture, InferenceTask, SpeechSegmenter
from .analyzer import CallsignDirectory, LocalLlmAnalyzer, RadioAnalyzer
from .config import AppConfig
from .config import data_dir
from .models import TranscriptSegment
from .radio_plan import RadioPlan
from .transcriber import WhisperWorker


class RecordingController(QObject):
    level_changed = Signal(float)
    preview_changed = Signal(str)
    segment_ready = Signal(object)
    state_changed = Signal(bool, str)
    elapsed_changed = Signal(int)
    error = Signal(str)

    def __init__(self, config: AppConfig) -> None:
        super().__init__()
        self.config = config
        self.capture: AudioCapture | None = None
        self.segmenter: SpeechSegmenter | None = None
        self.worker: WhisperWorker | None = None
        self.tasks: queue.Queue[InferenceTask] | None = None
        self.recording = False
        self.stopping = False
        self._started = 0.0
        self._next_number = 1
        self._analyzer = self._build_analyzer()
        self._last_segment_at: datetime | None = None
        self._analysis_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="radio-analysis")
        self._last_analysis: Future[None] | None = None
        self.timer = QTimer(self); self.timer.setInterval(500); self.timer.timeout.connect(self._tick)

    def start(self) -> None:
        if self.recording or self.stopping:
            return
        try:
            self._analyzer = self._build_analyzer()
            self._last_segment_at = None
            device: str | int | None = self.config.microphone
            if isinstance(device, str) and device.isdigit():
                device = int(device)
            self.tasks = queue.Queue(maxsize=8)
            self.capture = AudioCapture(device, self.level_changed.emit)
            self.segmenter = SpeechSegmenter(
                self.capture.queue, self.tasks, self.config.pause_seconds,
                self.config.vad_threshold, self.config.min_speech_ms,
                self.config.preview_interval,
            )
            self.worker = WhisperWorker(
                self.tasks, self.config.model, self.config.device, self.config.compute_type,
                self.preview_changed.emit, self._final, self._status, self.error.emit,
                self._build_hotwords(),
            )
            # Set the state before worker startup so an immediate model-status signal
            # cannot briefly re-enable Start and create a second pipeline.
            self.recording = True
            self.worker.start(); self.segmenter.start(); self.capture.start()
            self._started = time.monotonic(); self.timer.start()
            self.state_changed.emit(True, "Aufnahme läuft")
        except Exception as exc:
            self.error.emit(f"Mikrofon konnte nicht gestartet werden: {exc}")
            self.stop()

    def stop(self) -> None:
        if not self.recording or self.stopping:
            return
        self.stopping = True
        if self.capture:
            self.capture.stop()
        self.recording = False; self.timer.stop(); self.level_changed.emit(0.0)
        # Keep the UI in its active/disabled state until both threads have
        # released the current model.  Starting another pipeline before that
        # can hold two large Whisper models at once and trigger an OS-level OOM.
        self.state_changed.emit(True, "Restpuffer wird verarbeitet …")
        segmenter = self.segmenter
        worker = self.worker

        def finish() -> None:
            if segmenter:
                segmenter.join(timeout=15)
            if worker:
                worker.stop_when_drained(); worker.join(timeout=120)
            if self._last_analysis:
                try:
                    self._last_analysis.result(timeout=120)
                except Exception as exc:
                    self.error.emit(f"Funkanalyse fehlgeschlagen: {exc}")
            if (segmenter and segmenter.is_alive()) or (worker and worker.is_alive()):
                self.error.emit("Die vorherige Aufnahme konnte nicht sauber beendet werden.")
                self.state_changed.emit(True, "Beenden der Aufnahme dauert noch …")
                return
            self.capture = self.segmenter = self.worker = self.tasks = None
            self.stopping = False
            self.state_changed.emit(False, "Bereit")

        threading.Thread(target=finish, name="recording-shutdown", daemon=True).start()

    def shutdown(self) -> None:
        """Stop recording and wait for native inference resources to close."""
        if self.recording:
            self.stop()
        segmenter = self.segmenter
        worker = self.worker
        if segmenter and segmenter is not threading.current_thread():
            segmenter.join(timeout=15)
        if worker and worker is not threading.current_thread():
            worker.join(timeout=120)
        self._analysis_executor.shutdown(wait=True, cancel_futures=False)

    def toggle(self) -> None:
        self.stop() if self.recording else self.start()

    def _final(self, task: InferenceTask, text: str) -> None:
        segment = TranscriptSegment(
            self._next_number, task.started_at, len(task.audio) / 16_000, text
        )
        self._next_number += 1
        self._last_analysis = self._analysis_executor.submit(self._analyze_final, segment)

    def _analyze_final(self, segment: TranscriptSegment) -> None:
        if (self._last_segment_at is not None and
                (segment.started_at - self._last_segment_at).total_seconds() > self.config.context_timeout):
            self._analyzer.close_context()
        transmission = self._analyzer.analyze(segment)
        self._last_segment_at = segment.started_at
        self.segment_ready.emit(transmission)

    def _build_analyzer(self) -> RadioAnalyzer:
        directory = CallsignDirectory.load(data_dir() / "callsigns.json")
        plan = RadioPlan.load(self.config.radio_region, data_dir() / "radio_plans")
        llm = LocalLlmAnalyzer(self.config.analysis_model_path) if self.config.analysis_model_enabled else None
        return RadioAnalyzer(directory, llm, plan)

    def _build_hotwords(self) -> str:
        directory = CallsignDirectory.load(data_dir() / "callsigns.json")
        plan = RadioPlan.load(self.config.radio_region, data_dir() / "radio_plans")
        unique: dict[str, str] = {}
        for term in (*directory.hotwords(), *plan.hotwords()):
            cleaned = " ".join(term.split()).strip(" ,.;")
            if cleaned:
                unique.setdefault(cleaned.casefold(), cleaned)
        # Whisper prompts have a finite token budget. Prefer the longest, most
        # distinctive terms and cap the final hint string conservatively.
        terms = sorted(unique.values(), key=lambda value: (-len(value), value.casefold()))
        selected: list[str] = []
        length = 0
        for term in terms:
            added = len(term) + (2 if selected else 0)
            if len(selected) >= 200 or length + added > 2000:
                continue
            selected.append(term); length += added
        return ", ".join(selected)

    def _status(self, message: str) -> None:
        self.state_changed.emit(self.recording, message)

    def _tick(self) -> None:
        self.elapsed_changed.emit(int(time.monotonic() - self._started))
