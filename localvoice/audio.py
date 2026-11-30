from __future__ import annotations

import logging
import queue
import threading
import time
from collections import deque
from dataclasses import dataclass
from datetime import datetime
from typing import Callable

import numpy as np

log = logging.getLogger(__name__)
SAMPLE_RATE = 16_000
BLOCK_SIZE = 512


@dataclass(slots=True)
class AudioBlock:
    samples: np.ndarray
    captured_at: float


class AudioCapture:
    """SoundDevice callback with a bounded queue; never blocks PortAudio."""

    def __init__(self, device: str | int | None, on_level: Callable[[float], None]) -> None:
        self.device = device if device not in (None, "") else None
        self.on_level = on_level
        self.queue: queue.Queue[AudioBlock | None] = queue.Queue(maxsize=600)
        self.stream: object | None = None
        self.dropped_blocks = 0

    def start(self) -> None:
        import sounddevice as sd

        self.dropped_blocks = 0
        self.stream = sd.InputStream(
            device=self.device, samplerate=SAMPLE_RATE, channels=1, dtype="float32",
            blocksize=BLOCK_SIZE, callback=self._callback,
        )
        self.stream.start()

    def _callback(self, indata: np.ndarray, frames: int, time_info: object, status: object) -> None:
        if status:
            log.warning("Audio-Status: %s", status)
        samples = indata[:, 0].copy()
        rms = float(np.sqrt(np.mean(np.square(samples), dtype=np.float64)))
        self.on_level(min(1.0, rms * 8.0))
        try:
            self.queue.put_nowait(AudioBlock(samples, time.monotonic()))
        except queue.Full:
            self.dropped_blocks += 1
            log.error("Audiopuffer voll; Block verworfen (%d)", self.dropped_blocks)

    def stop(self) -> None:
        if self.stream is not None:
            self.stream.stop()  # type: ignore[attr-defined]
            self.stream.close()  # type: ignore[attr-defined]
            self.stream = None
        # Sentinel is queued after PortAudio stopped: all preceding audio is processed first.
        self.queue.put(None)


class SileroDetector:
    def __init__(self) -> None:
        from silero_vad import load_silero_vad

        self.model = load_silero_vad(onnx=True)

    def probability(self, samples: np.ndarray) -> float:
        import torch

        tensor = torch.from_numpy(samples)
        return float(self.model(tensor, SAMPLE_RATE).item())

    def reset(self) -> None:
        self.model.reset_states()


@dataclass(slots=True)
class InferenceTask:
    kind: str
    audio: np.ndarray
    started_at: datetime
    sequence: int


class SpeechSegmenter(threading.Thread):
    """Consumes audio, applies VAD and sends previews/finals to inference."""

    def __init__(self, source: queue.Queue[AudioBlock | None], output: queue.Queue[InferenceTask],
                 pause_seconds: float, threshold: float, min_speech_ms: int,
                 preview_interval: float, detector_factory: Callable[[], SileroDetector] = SileroDetector) -> None:
        super().__init__(name="vad-segmenter", daemon=True)
        self.source, self.output = source, output
        self.pause_seconds, self.threshold = pause_seconds, threshold
        self.min_speech_samples = int(min_speech_ms * SAMPLE_RATE / 1000)
        self.preview_interval = preview_interval
        self.detector_factory = detector_factory
        self.error: Exception | None = None

    def run(self) -> None:
        try:
            detector = self.detector_factory()
            pre_roll: deque[np.ndarray] = deque(maxlen=max(1, int(0.3 * SAMPLE_RATE / BLOCK_SIZE)))
            utterance: list[np.ndarray] = []
            speaking = False
            silence_samples = 0
            speech_samples = 0
            sequence = 0
            started_at = datetime.now()
            last_preview = time.monotonic()
            while True:
                block = self.source.get()
                if block is None:
                    if utterance and speech_samples >= self.min_speech_samples:
                        self._put_final(utterance, started_at, sequence)
                    detector.reset()
                    break
                probability = detector.probability(block.samples)
                if not speaking:
                    pre_roll.append(block.samples)
                    if probability >= self.threshold:
                        speaking = True
                        sequence += 1
                        started_at = datetime.now()
                        utterance = list(pre_roll)
                        speech_samples = len(utterance) * BLOCK_SIZE
                        silence_samples = 0
                        last_preview = time.monotonic()
                else:
                    utterance.append(block.samples)
                    if probability >= self.threshold:
                        speech_samples += len(block.samples)
                        silence_samples = 0
                    else:
                        silence_samples += len(block.samples)
                    now = time.monotonic()
                    if now - last_preview >= self.preview_interval:
                        audio = np.concatenate(utterance)
                        self._put_preview(InferenceTask("preview", audio, started_at, sequence))
                        last_preview = now
                    if silence_samples >= int(self.pause_seconds * SAMPLE_RATE):
                        if speech_samples >= self.min_speech_samples:
                            self._put_final(utterance, started_at, sequence)
                        utterance, speaking, silence_samples, speech_samples = [], False, 0, 0
                        pre_roll.clear()
                        detector.reset()
        except Exception as exc:
            self.error = exc
            log.exception("VAD-Verarbeitung fehlgeschlagen")
            self.output.put(InferenceTask("error", np.empty(0, np.float32), datetime.now(), 0))

    def _put_preview(self, task: InferenceTask) -> None:
        # Keep at most one pending preview. Growing utterances are increasingly
        # expensive to transcribe and must not build a backlog behind inference.
        if not self.output.empty():
            return
        try:
            self.output.put_nowait(task)
        except queue.Full:
            pass

    def _put_final(self, parts: list[np.ndarray], started: datetime, sequence: int) -> None:
        audio = np.concatenate(parts)
        # A final result supersedes every queued preview. Preserve already
        # finalized utterances but discard expendable preview work.
        retained: list[InferenceTask] = []
        while True:
            try:
                queued = self.output.get_nowait()
                if queued.kind == "final":
                    retained.append(queued)
            except queue.Empty:
                break
        for queued in retained:
            self.output.put(queued)
        while True:
            try:
                self.output.put(InferenceTask("final", audio, started, sequence), timeout=0.2)
                return
            except queue.Full:
                try:
                    old = self.output.get_nowait()
                    if old.kind == "final":
                        self.output.put(old)
                except queue.Empty:
                    pass
