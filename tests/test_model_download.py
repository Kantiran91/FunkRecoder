import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from localvoice.model_download import download_gguf


def test_download_gguf_validates_source(tmp_path):
    with pytest.raises(ValueError):
        download_gguf("invalid", "model.gguf", tmp_path)
    with pytest.raises(ValueError):
        download_gguf("owner/model", "../model.gguf", tmp_path)
    with pytest.raises(ValueError):
        download_gguf("owner/model", "model.bin", tmp_path)


def test_download_gguf_uses_hugging_face_and_returns_file(tmp_path, monkeypatch):
    calls = {}

    def fake_download(**kwargs):
        calls.update(kwargs)
        path = Path(kwargs["local_dir"]) / kwargs["filename"]
        path.write_bytes(b"GGUF")
        return str(path)

    monkeypatch.setitem(sys.modules, "huggingface_hub", SimpleNamespace(hf_hub_download=fake_download))
    result = download_gguf("owner/model", "radio-q4.gguf", tmp_path / "models")
    assert result == (tmp_path / "models" / "radio-q4.gguf").resolve()
    assert calls["repo_id"] == "owner/model"
    assert calls["filename"] == "radio-q4.gguf"
