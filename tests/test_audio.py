import queue

import numpy as np

from localvoice.audio import AudioBlock, SpeechSegmenter, SAMPLE_RATE


class FakeDetector:
    def __init__(self):
        self.calls = 0

    def probability(self, samples):
        self.calls += 1
        return 0.9 if 3 <= self.calls <= 12 else 0.0

    def reset(self):
        pass


def test_segmenter_flushes_final_on_sentinel():
    source, output = queue.Queue(), queue.Queue(maxsize=8)
    worker = SpeechSegmenter(source, output, pause_seconds=1.2, threshold=0.5,
                             min_speech_ms=100, preview_interval=99,
                             detector_factory=FakeDetector)
    worker.start()
    for _ in range(15):
        source.put(AudioBlock(np.ones(512, dtype=np.float32) * 0.1, 0.0))
    source.put(None)
    worker.join(timeout=2)
    task = output.get_nowait()
    assert task.kind == "final"
    assert len(task.audio) >= 10 * 512
    assert worker.error is None
