from __future__ import annotations

import logging
import queue
import threading
from collections.abc import Callable

import numpy as np

from .audio import InferenceTask, SAMPLE_RATE

log = logging.getLogger(__name__)

GENERAL_RADIO_HOTWORDS = (
    "kommen",
    "Ende",
    "von",
    "hier",
    "verstanden",
    "wiederholen",
    "ich wiederhole",
    "berichtigen",
    "ich berichtige",
    "warten",
    "Frage",
    "buchstabieren",
    "positiv",
    "negativ",
    "Blitz",
    "Mayday",
    "Lagemeldung",
    "Rückmeldung",
)


def select_hotwords(terms: list[str], max_terms: int = 80,
                    max_characters: int = 800) -> list[str]:
    """Normalize, deduplicate and bound speech-recognition hint terms."""
    unique: dict[str, str] = {}
    for term in terms:
        cleaned = " ".join(term.split()).strip(" ,.;")
        if cleaned:
            unique.setdefault(cleaned.casefold(), cleaned)
    candidates = sorted(unique.values(), key=lambda value: (-len(value), value.casefold()))
    selected: list[str] = []
    length = 0
    for term in candidates:
        added = len(term) + (2 if selected else 0)
        if len(selected) >= max_terms or length + added > max_characters:
            continue
        selected.append(term); length += added
    return selected


def resolve_device(requested: str) -> tuple[str, str]:
    if requested in ("cpu", "cuda"):
        return requested, "int8" if requested == "cpu" else "float16"
    try:
        import ctranslate2

        if ctranslate2.get_cuda_device_count() > 0:
            return "cuda", "float16"
    except Exception:
        pass
    return "cpu", "int8"


class WhisperWorker(threading.Thread):
    def __init__(self, tasks: queue.Queue[InferenceTask], model_name: str, device: str,
                 compute_type: str, on_preview: Callable[[str], None],
                 on_final: Callable[[InferenceTask, str], None],
                 on_status: Callable[[str], None], on_error: Callable[[str], None],
                 hotwords: str = "") -> None:
        super().__init__(name="whisper-inference", daemon=True)
        self.tasks, self.model_name = tasks, model_name
        self.requested_device, self.compute_type = device, compute_type
        self.on_preview, self.on_final = on_preview, on_final
        self.on_status, self.on_error = on_status, on_error
        self.hotwords = hotwords
        self._stop_event = threading.Event()

    def stop_when_drained(self) -> None:
        self.tasks.put(InferenceTask("stop", np.empty(0, np.float32), __import__("datetime").datetime.now(), 0))

    def run(self) -> None:
        try:
            from faster_whisper import WhisperModel

            device, default_compute = resolve_device(self.requested_device)
            compute = default_compute if self.compute_type == "auto" else self.compute_type
            self.on_status(f"Modell {self.model_name} wird geladen ({device}/{compute}) …")
            try:
                model = WhisperModel(self.model_name, device=device, compute_type=compute)
            except Exception as exc:
                if device != "cuda":
                    raise
                log.warning("CUDA nicht verfügbar, CPU-Fallback: %s", exc)
                self.on_status("GPU nicht verfügbar – CPU-Fallback wird geladen …")
                model = WhisperModel(self.model_name, device="cpu", compute_type="int8")
            self.on_status("Bereit")
            while not self._stop_event.is_set():
                task = self.tasks.get()
                if task.kind == "stop":
                    break
                if task.kind == "error":
                    self.on_error("Die Sprachaktivitätserkennung ist fehlgeschlagen.")
                    continue
                # Drop stale previews if a newer task for the same utterance is waiting.
                if task.kind == "preview" and any(
                    queued.sequence == task.sequence for queued in list(self.tasks.queue)
                ):
                    continue
                text = self._transcribe(model, task.audio, task.kind == "final", self.hotwords)
                if task.kind == "preview":
                    self.on_preview(text)
                elif text:
                    self.on_final(task, text)
                    self.on_preview("")
        except Exception as exc:
            log.exception("Whisper-Verarbeitung fehlgeschlagen")
            self.on_error(f"Transkription fehlgeschlagen: {exc}")

    @staticmethod
    def _transcribe(model: object, audio: np.ndarray, final: bool, hotwords: str = "") -> str:
        segments, _info = model.transcribe(
            audio, language="de", task="transcribe", beam_size=5 if final else 1,
            best_of=5 if final else 1, temperature=0.0, vad_filter=False,
            condition_on_previous_text=False, word_timestamps=False,
            hotwords=hotwords or None,
        )
        return " ".join(segment.text.strip() for segment in segments if segment.text.strip()).strip()
