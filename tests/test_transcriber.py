import numpy as np

from localvoice.transcriber import WhisperWorker


class Segment:
    def __init__(self, text): self.text = text


class FakeModel:
    def transcribe(self, audio, **kwargs):
        self.kwargs = kwargs
        return iter([Segment(" Hallo "), Segment("Welt. ")]), object()


def test_transcribe_joins_segments_and_sets_german():
    model = FakeModel()
    text = WhisperWorker._transcribe(model, np.zeros(16000, np.float32), True, "Florian, Rotkreuz")
    assert text == "Hallo Welt."
    assert model.kwargs["language"] == "de"
    assert model.kwargs["beam_size"] == 5
    assert model.kwargs["hotwords"] == "Florian, Rotkreuz"
