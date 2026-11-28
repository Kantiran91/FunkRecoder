from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


@dataclass(slots=True)
class TranscriptSegment:
    number: int
    started_at: datetime
    duration: float
    text: str
    id: int | None = None

    @property
    def time_text(self) -> str:
        return self.started_at.strftime("%H:%M:%S")

