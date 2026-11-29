import numpy as np

from localvoice.transcriber import GENERAL_RADIO_HOTWORDS, WhisperWorker, select_hotwords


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


def test_hotwords_are_normalized_deduplicated_and_bounded():
    selected = select_hotwords([" Florian ", "florian", "Rotkreuz", "", "Leitstelle"], max_terms=2)
    assert selected == ["Leitstelle", "Rotkreuz"]


def test_general_radio_vocabulary_contains_control_words():
    assert "kommen" in GENERAL_RADIO_HOTWORDS
    assert "Ende" in GENERAL_RADIO_HOTWORDS
    assert "verstanden" in GENERAL_RADIO_HOTWORDS
