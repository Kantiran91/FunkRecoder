import argparse

from faster_whisper import WhisperModel


def main() -> None:
    parser = argparse.ArgumentParser(description="Whisper-Modell für FunkRecoder herunterladen")
    parser.add_argument("model", nargs="?", default="small")
    args = parser.parse_args()
    WhisperModel(args.model, device="cpu", compute_type="int8")
    print(f"Modell {args.model!r} ist im lokalen Hugging-Face-Cache verfügbar.")


if __name__ == "__main__":
    main()
