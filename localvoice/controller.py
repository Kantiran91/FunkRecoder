from __future__ import annotations

import queue
import threading
import time
from datetime import datetime

from PySide6.QtCore import QObject, QTimer, Signal

from .audio import AudioCapture, InferenceTask, SpeechSegmenter
from .config import AppConfig
from .models import TranscriptSegment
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
        self.timer = QTimer(self); self.timer.setInterval(500); self.timer.timeout.connect(self._tick)

    def start(self) -> None:
        if self.recording or self.stopping:
            return
        try:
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

    def toggle(self) -> None:
        self.stop() if self.recording else self.start()

    def _final(self, task: InferenceTask, text: str) -> None:
        segment = TranscriptSegment(
            self._next_number, task.started_at, len(task.audio) / 16_000, text
        )
        self._next_number += 1
        self.segment_ready.emit(segment)

    def _status(self, message: str) -> None:
        self.state_changed.emit(self.recording, message)

    def _tick(self) -> None:
        self.elapsed_changed.emit(int(time.monotonic() - self._started))
