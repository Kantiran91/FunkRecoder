from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import Enum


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


class SystemType(str, Enum):
    RADIO = "radio"
    COMMENT = "comment"


class MessageForm(str, Enum):
    SITUATION_REPORT = "Lagemeldung"
    QUESTION = "Frage"
    ORDER = "Auftrag"
    FEEDBACK = "Rückmeldung"
    CONFIRMATION = "Bestätigung"
    URGENCY = "Dringlichkeit"


@dataclass(slots=True)
class RadioTransmission:
    number: int
    started_at: datetime
    duration: float
    sender: str
    recipient: str
    content: str
    original_text: str
    system_type: SystemType
    special_forms: tuple[MessageForm, ...] = ()
    organization: str = ""
    confidence: float = 0.0
    source: str = "rule"
    sender_locked: bool = False
    recipient_locked: bool = False
    content_locked: bool = False
    id: int | None = None

    @property
    def time_text(self) -> str:
        return self.started_at.strftime("%H:%M:%S")

