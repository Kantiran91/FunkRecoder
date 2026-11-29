from __future__ import annotations

from pathlib import Path


def download_gguf(repo_id: str, filename: str, target_dir: Path) -> Path:
    """Download one GGUF file from Hugging Face and return its local path."""
    repo_id = repo_id.strip()
    filename = filename.strip()
    if not repo_id or "/" not in repo_id or repo_id.startswith("/") or repo_id.endswith("/"):
        raise ValueError("Bitte ein Hugging-Face-Repository im Format Anbieter/Modell angeben.")
    if not filename.lower().endswith(".gguf") or Path(filename).name != filename:
        raise ValueError("Bitte den exakten Namen einer .gguf-Datei ohne Verzeichnispfad angeben.")
    target_dir.mkdir(parents=True, exist_ok=True)
    from huggingface_hub import hf_hub_download

    downloaded = hf_hub_download(
        repo_id=repo_id,
        filename=filename,
        local_dir=target_dir,
    )
    path = Path(downloaded).resolve()
    if not path.is_file():
        raise RuntimeError("Der Modelldownload wurde nicht vollständig abgeschlossen.")
    return path
