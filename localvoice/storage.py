from __future__ import annotations

import csv
import json
import sqlite3
from pathlib import Path
from threading import Lock

from .config import data_dir
from .models import RadioTransmission, SystemType, TranscriptSegment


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
        self._connection.execute(
            """CREATE TABLE IF NOT EXISTS transmissions (
            id INTEGER PRIMARY KEY, number INTEGER NOT NULL,
            started_at TEXT NOT NULL, duration REAL NOT NULL, sender TEXT NOT NULL,
            recipient TEXT NOT NULL, content TEXT NOT NULL, original_text TEXT NOT NULL,
            system_type TEXT NOT NULL DEFAULT 'radio', special_forms TEXT NOT NULL DEFAULT '',
            organization TEXT NOT NULL DEFAULT '', confidence REAL NOT NULL, source TEXT NOT NULL,
            sender_locked INTEGER NOT NULL DEFAULT 0, recipient_locked INTEGER NOT NULL DEFAULT 0,
            content_locked INTEGER NOT NULL DEFAULT 0)"""
        )
        columns = {row[1] for row in self._connection.execute("PRAGMA table_info(transmissions)")}
        if "dialog_id" in columns:
            self._connection.execute(
                """CREATE TABLE transmissions_v2 (
                id INTEGER PRIMARY KEY, number INTEGER NOT NULL, started_at TEXT NOT NULL,
                duration REAL NOT NULL, sender TEXT NOT NULL, recipient TEXT NOT NULL,
                content TEXT NOT NULL, original_text TEXT NOT NULL,
                system_type TEXT NOT NULL DEFAULT 'radio', special_forms TEXT NOT NULL DEFAULT '',
                organization TEXT NOT NULL DEFAULT '', confidence REAL NOT NULL, source TEXT NOT NULL,
                sender_locked INTEGER NOT NULL DEFAULT 0, recipient_locked INTEGER NOT NULL DEFAULT 0,
                content_locked INTEGER NOT NULL DEFAULT 0)"""
            )
            self._connection.execute(
                """INSERT INTO transmissions_v2(
                id,number,started_at,duration,sender,recipient,content,original_text,system_type,
                confidence,source,sender_locked,recipient_locked,content_locked)
                SELECT id,number,started_at,duration,sender,recipient,content,original_text,
                CASE WHEN dialog_id=0 THEN 'comment' ELSE 'radio' END,
                confidence,source,sender_locked,recipient_locked,content_locked FROM transmissions"""
            )
            self._connection.execute("DROP TABLE transmissions")
            self._connection.execute("ALTER TABLE transmissions_v2 RENAME TO transmissions")
            columns = {row[1] for row in self._connection.execute("PRAGMA table_info(transmissions)")}
        additions = {"system_type": "TEXT NOT NULL DEFAULT 'radio'", "special_forms": "TEXT NOT NULL DEFAULT ''",
                     "organization": "TEXT NOT NULL DEFAULT ''"}
        for name, declaration in additions.items():
            if name not in columns:
                self._connection.execute(f"ALTER TABLE transmissions ADD COLUMN {name} {declaration}")
        self._connection.commit()

    def add(self, segment: TranscriptSegment | RadioTransmission) -> int:
        with self._lock:
            if isinstance(segment, RadioTransmission):
                cur = self._connection.execute(
                    """INSERT INTO transmissions(number,started_at,duration,sender,
                    recipient,content,original_text,system_type,special_forms,organization,confidence,source,
                    sender_locked,recipient_locked,content_locked) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (segment.number, segment.started_at.isoformat(), segment.duration,
                     segment.sender, segment.recipient, segment.content, segment.original_text,
                     segment.system_type.value, ",".join(form.value for form in segment.special_forms),
                     segment.organization, segment.confidence, segment.source,
                     segment.sender_locked, segment.recipient_locked, segment.content_locked),
                )
                self._connection.commit()
                return int(cur.lastrowid)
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

    def update_transmission(self, item: RadioTransmission) -> None:
        if item.id is None:
            return
        with self._lock:
            self._connection.execute(
                """UPDATE transmissions SET sender=?,recipient=?,content=?,system_type=?,special_forms=?,
                organization=?,confidence=?,source=?,sender_locked=?,recipient_locked=?,content_locked=? WHERE id=?""",
                (item.sender, item.recipient, item.content, item.system_type.value,
                 ",".join(form.value for form in item.special_forms), item.organization,
                 item.confidence, item.source, item.sender_locked, item.recipient_locked,
                 item.content_locked, item.id),
            )
            self._connection.commit()

    def delete(self, segment_id: int) -> None:
        with self._lock:
            self._connection.execute("DELETE FROM segments WHERE id=?", (segment_id,))
            self._connection.execute("DELETE FROM transmissions WHERE id=?", (segment_id,))
            self._connection.commit()

    def delete_transmission(self, item_id: int) -> None:
        with self._lock:
            self._connection.execute("DELETE FROM transmissions WHERE id=?", (item_id,))
            self._connection.commit()

    def close(self) -> None:
        with self._lock:
            self._connection.close()


def export_segments(path: Path, segments: list[TranscriptSegment | RadioTransmission],
                    text_mode: str = "both") -> None:
    if segments and isinstance(segments[0], RadioTransmission):
        _export_transmissions(path, segments, text_mode)  # type: ignore[arg-type]
        return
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


def _export_transmissions(path: Path, items: list[RadioTransmission], text_mode: str) -> None:
    suffix = path.suffix.lower()
    if suffix == ".csv":
        with path.open("w", newline="", encoding="utf-8-sig") as handle:
            writer = csv.writer(handle)
            columns = ["System", "Uhrzeit", "Sender", "Empfänger", "Besondere Formen"]
            if text_mode in ("processed", "both"): columns.append("Aufbereiteter Text")
            if text_mode in ("original", "both"): columns.append("Originaltranskript")
            writer.writerow(columns)
            for item in items:
                is_comment = item.system_type == SystemType.COMMENT
                row = ["Mündlicher Kommentar" if is_comment else "Allgemeiner Funk", item.time_text,
                       "" if is_comment else item.sender, "" if is_comment else item.recipient,
                       ", ".join(form.value for form in item.special_forms)]
                if text_mode in ("processed", "both"): row.append(item.content)
                if text_mode in ("original", "both"): row.append(item.original_text)
                writer.writerow(row)
    elif suffix == ".json":
        payload = []
        for item in items:
            is_comment = item.system_type == SystemType.COMMENT
            row = {"type": item.system_type.value,
                   "sender": "" if is_comment else item.sender,
                   "recipient": "" if is_comment else item.recipient,
                   "special_forms": [form.value for form in item.special_forms],
                   "organization": item.organization,
                   "started_at": item.started_at.isoformat()}
            if text_mode in ("processed", "both"): row["content"] = item.content
            if text_mode in ("original", "both"): row["original_text"] = item.original_text
            payload.append(row)
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    elif suffix == ".txt":
        lines: list[str] = []
        for item in items:
            if item.system_type == SystemType.COMMENT:
                text = item.content if text_mode != "original" else item.original_text
                lines.append(f"[{item.time_text}] Mündlicher Kommentar: {text}")
                if text_mode == "both" and item.original_text != item.content:
                    lines.append(f"Original: {item.original_text}")
                lines.append("")
                continue
            forms = f" [{', '.join(form.value for form in item.special_forms)}]" if item.special_forms else ""
            head = f"[{item.time_text}] {item.sender} → {item.recipient}{forms}"
            lines.append(head)
            if text_mode in ("processed", "both"): lines.append(f"Aufbereitet: {item.content}")
            if text_mode in ("original", "both"): lines.append(f"Original: {item.original_text}")
            lines.append("")
        path.write_text("\n".join(lines), encoding="utf-8")
    else:
        raise ValueError(f"Nicht unterstütztes Exportformat: {suffix}")
