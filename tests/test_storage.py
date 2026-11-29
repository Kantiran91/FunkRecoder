from datetime import datetime
import json
import sqlite3

from localvoice.models import MessageForm, RadioTransmission, SystemType, TranscriptSegment
from localvoice.storage import TranscriptStore, export_segments


def sample() -> TranscriptSegment:
    return TranscriptSegment(1, datetime(2026, 1, 2, 12, 3, 4), 2.25, "Guten Tag.")


def test_store_add_update_delete(tmp_path):
    store = TranscriptStore(tmp_path / "test.db")
    segment = sample()
    segment.id = store.add(segment)
    store.update(segment.id, "Geändert.")
    row = store._connection.execute("SELECT text FROM segments WHERE id=?", (segment.id,)).fetchone()
    assert row == ("Geändert.",)
    store.delete(segment.id)
    assert store._connection.execute("SELECT count(*) FROM segments").fetchone()[0] == 0
    store.close()


def test_exports(tmp_path):
    segment = sample()
    txt, csv_path, json_path = tmp_path / "a.txt", tmp_path / "a.csv", tmp_path / "a.json"
    export_segments(txt, [segment]); export_segments(csv_path, [segment]); export_segments(json_path, [segment])
    assert txt.read_text(encoding="utf-8") == "Guten Tag."
    assert "Transkription" in csv_path.read_text(encoding="utf-8-sig")
    assert json.loads(json_path.read_text(encoding="utf-8"))[0]["duration"] == 2.25


def test_unknown_export_rejected(tmp_path):
    try:
        export_segments(tmp_path / "bad.xml", [sample()])
    except ValueError as exc:
        assert "Exportformat" in str(exc)
    else:
        raise AssertionError("ValueError erwartet")


def test_structured_transmission_store_and_export(tmp_path):
    item = RadioTransmission(1, datetime(2026, 1, 2, 12, 3, 4), 2.25,
                             "Florian Y", "Florian X", "Brand bestätigt",
                             "Hier Florian Y - Brand bestätigt - kommen", SystemType.RADIO,
                             (MessageForm.SITUATION_REPORT, MessageForm.CONFIRMATION), "Feuerwehr")
    store = TranscriptStore(tmp_path / "radio.db")
    item.id = store.add(item)
    assert store._connection.execute(
        "SELECT sender,recipient,original_text FROM transmissions WHERE id=?", (item.id,)
    ).fetchone() == ("Florian Y", "Florian X", item.original_text)
    item.content = "Brand ist bestätigt"; item.content_locked = True
    store.update_transmission(item)
    assert store._connection.execute(
        "SELECT content,content_locked FROM transmissions WHERE id=?", (item.id,)
    ).fetchone() == ("Brand ist bestätigt", 1)
    path = tmp_path / "radio.json"
    export_segments(path, [item], "both")
    payload = json.loads(path.read_text(encoding="utf-8"))[0]
    assert payload["content"] == "Brand ist bestätigt"
    assert payload["original_text"] == item.original_text
    assert payload["type"] == "radio"
    assert "Bestätigung" in payload["special_forms"]
    store.close()


def test_legacy_dialog_schema_is_migrated(tmp_path):
    path = tmp_path / "legacy.db"
    connection = sqlite3.connect(path)
    connection.execute(
        """CREATE TABLE transmissions (
        id INTEGER PRIMARY KEY, number INTEGER NOT NULL, dialog_id INTEGER NOT NULL,
        started_at TEXT NOT NULL, duration REAL NOT NULL, sender TEXT NOT NULL,
        recipient TEXT NOT NULL, content TEXT NOT NULL, original_text TEXT NOT NULL,
        radio_mode TEXT NOT NULL, confidence REAL NOT NULL, source TEXT NOT NULL,
        sender_locked INTEGER NOT NULL DEFAULT 0, recipient_locked INTEGER NOT NULL DEFAULT 0,
        content_locked INTEGER NOT NULL DEFAULT 0)"""
    )
    connection.execute(
        """INSERT INTO transmissions(
        id,number,dialog_id,started_at,duration,sender,recipient,content,original_text,
        radio_mode,confidence,source) VALUES(1,1,0,?,?,?,?,?,?,?,?,?)""",
        (datetime(2026, 1, 2, 12, 3, 4).isoformat(), 1.0, "Unbekannt", "Unbekannt",
         "Nebenbemerkung", "Nebenbemerkung", "TMO", 0.3, "rule"),
    )
    connection.commit(); connection.close()

    store = TranscriptStore(path)
    columns = {row[1] for row in store._connection.execute("PRAGMA table_info(transmissions)")}
    assert "dialog_id" not in columns and "radio_mode" not in columns
    assert store._connection.execute("SELECT system_type FROM transmissions").fetchone() == ("comment",)
    item = RadioTransmission(2, datetime(2026, 1, 2, 12, 4), 1.0, "A", "B", "Test", "Test", SystemType.RADIO)
    store.add(item)
    store.close()
