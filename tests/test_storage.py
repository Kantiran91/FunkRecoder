from datetime import datetime
import json

from localvoice.models import TranscriptSegment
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
