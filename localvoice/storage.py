from __future__ import annotations

import csv
import json
import sqlite3
from pathlib import Path
from threading import Lock

from .config import data_dir
from .models import TranscriptSegment


class TranscriptStore:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path or data_dir() / "transcripts.db"
        self._lock = Lock()
        self._connection = sqlite3.connect(self.path, check_same_thread=False)
        self._connection.execute("PRAGMA journal_mode=WAL")
        self._connection.execute(
            """CREATE TABLE IF NOT EXISTS segments (
            id INTEGER PRIMARY KEY, number INTEGER NOT NULL, started_at TEXT NOT NULL,
            duration REAL NOT NULL, text TEXT NOT NULL)"""
        )
        self._connection.commit()

    def add(self, segment: TranscriptSegment) -> int:
        with self._lock:
            cur = self._connection.execute(
                "INSERT INTO segments(number, started_at, duration, text) VALUES(?,?,?,?)",
                (segment.number, segment.started_at.isoformat(), segment.duration, segment.text),
            )
            self._connection.commit()
            return int(cur.lastrowid)

    def update(self, segment_id: int, text: str) -> None:
        with self._lock:
            self._connection.execute("UPDATE segments SET text=? WHERE id=?", (text, segment_id))
            self._connection.commit()

    def delete(self, segment_id: int) -> None:
        with self._lock:
            self._connection.execute("DELETE FROM segments WHERE id=?", (segment_id,))
            self._connection.commit()

    def close(self) -> None:
        with self._lock:
            self._connection.close()


def export_segments(path: Path, segments: list[TranscriptSegment]) -> None:
    suffix = path.suffix.lower()
    if suffix == ".txt":
        path.write_text("\n".join(s.text for s in segments), encoding="utf-8")
    elif suffix == ".csv":
        with path.open("w", newline="", encoding="utf-8-sig") as handle:
            writer = csv.writer(handle)
            writer.writerow(["Abschnitt", "Uhrzeit", "Dauer (s)", "Transkription"])
            writer.writerows((s.number, s.time_text, f"{s.duration:.2f}", s.text) for s in segments)
    elif suffix == ".json":
        payload = [
            {"section": s.number, "started_at": s.started_at.isoformat(),
             "duration": round(s.duration, 3), "text": s.text}
            for s in segments
        ]
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    else:
        raise ValueError(f"Nicht unterstütztes Exportformat: {suffix}")
