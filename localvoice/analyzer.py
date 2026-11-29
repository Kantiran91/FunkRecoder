from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from .models import MessageForm, RadioTransmission, SystemType, TranscriptSegment
from .radio_plan import RadioPlan

UNKNOWN = "Unbekannt"
CALL_RE = re.compile(
    r"^(?:blitz\s*[,.-]?\s*)?(?P<recipient>.+?)\s+von\s+(?P<sender>.+?)"
    r"(?:\s*[-,.]?\s*(?P<content>.*?))?\s*(?:kommen[.!]?)?$",
    re.IGNORECASE,
)
HERE_RE = re.compile(r"^hier\s+(?P<sender>.+?)(?:\s*[-,.]\s*|\s+)(?P<content>.*)$", re.IGNORECASE)
CONTROL_END_RE = re.compile(r"(?:\s*[-,.]?\s*)\b(?:kommen|ende)\b[.!]?\s*$", re.IGNORECASE)
PROTOCOL_PREFIX_RE = re.compile(r"^(?:hier\s+.+?\s*[-,.]\s*|verstanden\s*[-,.]?\s*)", re.IGNORECASE)


@dataclass(slots=True)
class AnalysisResult:
    sender: str = UNKNOWN
    recipient: str = UNKNOWN
    content: str = ""
    confidence: float = 0.0
    source: str = "rule"
    is_radio: bool = False
    closes_context: bool = False


class CallsignDirectory:
    def __init__(self, entries: dict[str, str] | None = None) -> None:
        self.entries = {self._key(k): v for k, v in (entries or {}).items()}

    @staticmethod
    def _key(value: str) -> str:
        return re.sub(r"\s+", " ", value.casefold().strip(" .,-"))

    def resolve(self, value: str) -> str:
        cleaned = value.strip(" .,-")
        spelling = {
            "anton": "A", "berta": "B", "cäsar": "C", "dora": "D", "emil": "E",
            "friedrich": "F", "gustav": "G", "heinrich": "H", "ida": "I", "julius": "J",
            "kaufmann": "K", "ludwig": "L", "martha": "M", "nordpol": "N", "otto": "O",
            "paula": "P", "quelle": "Q", "richard": "R", "siegfried": "S", "theodor": "T",
            "ulrich": "U", "viktor": "V", "wilhelm": "W", "xanthippe": "X", "ypsilon": "Y",
            "zacharias": "Z",
        }
        tokens = [token.casefold().strip(".,-") for token in cleaned.split()]
        if len(tokens) > 1 and all(token in spelling for token in tokens):
            cleaned = "".join(spelling[token] for token in tokens)
        return self.entries.get(self._key(cleaned), cleaned or UNKNOWN)

    def hotwords(self) -> list[str]:
        """Return aliases and canonical callsigns as speech-recognition hints."""
        return [term for pair in self.entries.items() for term in pair if term]

    @classmethod
    def load(cls, path: Path) -> "CallsignDirectory":
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            return cls({alias: item.get("name", alias) for item in raw for alias in item.get("aliases", [])})
        except (OSError, ValueError, TypeError):
            return cls()


class LocalLlmAnalyzer:
    """Optional constrained GGUF fallback. It is inactive without llama-cpp/model."""

    def __init__(self, model_path: str = "") -> None:
        self.model_path = model_path
        self._model: object | None = None

    def analyze(self, text: str, result: AnalysisResult) -> AnalysisResult:
        if not self.model_path or result.confidence >= 0.75:
            return result
        try:
            if self._model is None:
                from llama_cpp import Llama
                self._model = Llama(model_path=self.model_path, n_ctx=1024, verbose=False)
            prompt = (
                "Extrahiere aus deutschem BOS-Funk JSON mit sender, recipient, content. "
                "Nutze 'Unbekannt', wenn nicht sicher. Nur JSON. Text: " + text
            )
            response = self._model.create_chat_completion(  # type: ignore[attr-defined]
                messages=[{"role": "user", "content": prompt}], temperature=0,
                response_format={"type": "json_object"}, max_tokens=180,
            )
            payload = json.loads(response["choices"][0]["message"]["content"])
            for field in ("sender", "recipient", "content"):
                if getattr(result, field) in (UNKNOWN, "") and payload.get(field):
                    setattr(result, field, str(payload[field]).strip())
            result.source = "llm"
            result.confidence = max(result.confidence, 0.55)
        except Exception:
            pass
        return result


class RadioAnalyzer:
    def __init__(self, directory: CallsignDirectory | None = None,
                 llm: LocalLlmAnalyzer | None = None, plan: RadioPlan | None = None) -> None:
        self.directory = directory or CallsignDirectory()
        self.llm = llm
        self.plan = plan or RadioPlan()
        self.current_sender = UNKNOWN
        self.current_recipient = UNKNOWN

    def analyze(self, segment: TranscriptSegment) -> RadioTransmission:
        result = self._rules(segment.text)
        if self.llm:
            result = self.llm.analyze(segment.text, result)
        # Text without a recognizable radio protocol is a spoken comment.
        is_radio = result.is_radio or result.sender != UNKNOWN
        if is_radio and result.sender == UNKNOWN and self.current_recipient != UNKNOWN:
            result.sender, result.recipient = self.current_recipient, self.current_sender
            result.confidence = max(result.confidence, 0.6)
            result.source = "context"
        if is_radio and result.recipient == UNKNOWN and result.sender != UNKNOWN:
            if result.sender == self.current_recipient:
                result.recipient = self.current_sender
            elif result.sender == self.current_sender:
                result.recipient = self.current_recipient
        if is_radio and result.sender != UNKNOWN:
            self.current_sender = result.sender
        if is_radio and result.recipient != UNKNOWN:
            self.current_recipient = result.recipient
        transmission = RadioTransmission(
            segment.number, segment.started_at, segment.duration,
            result.sender, result.recipient, result.content,
            segment.text, SystemType.RADIO if is_radio else SystemType.COMMENT,
            self._special_forms(result.content or segment.text),
            self.plan.detect_organization(result.sender, result.recipient),
            result.confidence, result.source,
        )
        if is_radio and result.closes_context:
            self.current_sender = self.current_recipient = UNKNOWN
        return transmission

    def close_context(self) -> None:
        self.current_sender = self.current_recipient = UNKNOWN

    def _rules(self, text: str) -> AnalysisResult:
        normalized = re.sub(r"\s+", " ", text).strip()
        closes = bool(re.search(r"\bende[.!]?\s*$", normalized, re.IGNORECASE))
        without_control = CONTROL_END_RE.sub("", normalized).strip(" .,-")
        call_parts = re.split(r"\s+von\s+", without_control, maxsplit=1, flags=re.IGNORECASE)
        if len(call_parts) == 2:
            recipient_text, sender_and_content = call_parts
            pieces = re.split(r"\s+[-–—]\s+", sender_and_content, maxsplit=1)
            sender_text = pieces[0]
            content_text = pieces[1] if len(pieces) == 2 else ""
            sender = self.directory.resolve(sender_text)
            recipient = self.directory.resolve(recipient_text)
            content = self._clean(content_text)
            return AnalysisResult(sender, recipient, content, 0.95, "rule", True, closes)
        if without_control.casefold().startswith("hier "):
            pieces = re.split(r"\s+[-–—]\s+", without_control[5:], maxsplit=1)
            sender = self.directory.resolve(pieces[0])
            content = self._clean(pieces[1] if len(pieces) == 2 else "")
            return AnalysisResult(sender, UNKNOWN, content, 0.75,
                                  "rule", False, closes)
        return AnalysisResult(content=self._clean(normalized), confidence=0.35,
                              closes_context=closes)

    @staticmethod
    def _special_forms(text: str) -> tuple[MessageForm, ...]:
        normalized = re.sub(r"\s+", " ", text).casefold().strip()
        rules = (
            (MessageForm.SITUATION_REPORT, r"\b(?:lage|lagebericht|lage vor ort|situation|befinden uns|brand|unfall|verletzte?)\b"),
            (MessageForm.QUESTION, r"\?|\b(?:wer|wie|was|wann|wo|warum|wieso|welche|kannst|können sie|frage)\b"),
            (MessageForm.ORDER, r"\b(?:auftrag|befehl|fahren sie|kommen sie|übernehmen sie|stellen sie|erkunden|nachfordern|rücken sie)\b"),
            (MessageForm.FEEDBACK, r"\b(?:rückmeldung|melde|eingetroffen|auf anfahrt|einsatzbereit|abgerückt|beendet)\b"),
            (MessageForm.CONFIRMATION, r"\b(?:verstanden|bestätigt|quittiert|richtig|wird ausgeführt|in ordnung)\b"),
            (MessageForm.URGENCY, r"\b(?:blitz|sofort|dringend|notfall|mayday|höchste eile|menschenleben)\b"),
        )
        return tuple(form for form, pattern in rules if re.search(pattern, normalized, re.IGNORECASE))

    @staticmethod
    def _clean(text: str) -> str:
        text = CONTROL_END_RE.sub("", text).strip(" .,-")
        text = PROTOCOL_PREFIX_RE.sub("", text).strip(" .,-")
        return text
