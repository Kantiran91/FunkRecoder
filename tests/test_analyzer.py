from datetime import datetime, timedelta

from localvoice.analyzer import CallsignDirectory, RadioAnalyzer, UNKNOWN
from localvoice.models import MessageForm, SystemType, TranscriptSegment
from localvoice.radio_plan import RadioPlan


def segment(number: int, text: str, seconds: int = 0) -> TranscriptSegment:
    return TranscriptSegment(number, datetime(2026, 11, 28, 12, 0) + timedelta(seconds=seconds), 1.0, text)


def test_fwdv_call_and_context_are_assigned():
    analyzer = RadioAnalyzer()
    call = analyzer.analyze(segment(1, "Florian X von Florian Y - kommen"))
    answer = analyzer.analyze(segment(2, "Hier Florian X - kommen"))
    message = analyzer.analyze(segment(3, "Hier Florian Y - Wohnungsbrand Rosenstraße 10 - kommen"))
    assert (call.sender, call.recipient, call.content) == ("Florian Y", "Florian X", "")
    assert (answer.sender, answer.recipient) == ("Florian X", "Florian Y")
    assert message.content == "Wohnungsbrand Rosenstraße 10"
    assert all(item.system_type == SystemType.RADIO for item in (call, answer, message))


def test_ende_closes_context_and_next_transmission_is_comment():
    analyzer = RadioAnalyzer()
    first = analyzer.analyze(segment(1, "Florian X von Florian Y - kommen"))
    end = analyzer.analyze(segment(2, "Hier Florian Y - Ende"))
    next_item = analyzer.analyze(segment(3, "Unverständliche Meldung"))
    assert next_item.system_type == SystemType.COMMENT
    assert next_item.sender == UNKNOWN


def test_comment_between_radio_messages_is_classified_separately():
    analyzer = RadioAnalyzer()
    first = analyzer.analyze(segment(1, "Florian X von Florian Y - kommen"))
    comment = analyzer.analyze(segment(2, "Im Hintergrund fällt eine Tür zu"))
    answer = analyzer.analyze(segment(3, "Hier Florian X - verstanden"))
    assert comment.system_type == SystemType.COMMENT
    assert answer.system_type == first.system_type == SystemType.RADIO


def test_repeated_call_remains_radio():
    analyzer = RadioAnalyzer()
    first = analyzer.analyze(segment(1, "Florian X von Florian Y - kommen"))
    repeated_call = analyzer.analyze(segment(2, "Florian X von Florian Y - kommen"))
    assert repeated_call.system_type == first.system_type == SystemType.RADIO


def test_original_is_preserved_while_content_is_cleaned():
    analyzer = RadioAnalyzer()
    original = "Hier Florian Y - Einsatz beendet - Ende"
    item = analyzer.analyze(segment(1, original))
    assert item.original_text == original
    assert item.content == "Einsatz beendet"


def test_fwdv_spelling_alphabet_is_joined():
    directory = CallsignDirectory()
    assert directory.resolve("Berta Emil Richard Ludwig Ida Nordpol") == "BERLIN"


def test_organization_is_inferred_from_baden_wuerttemberg_callsign():
    plan = RadioPlan.load("baden_wuerttemberg")
    analyzer = RadioAnalyzer(plan=plan)
    first = analyzer.analyze(segment(1, "Leitstelle von Florian Stuttgart - kommen"))
    analyzer.close_context()
    second = analyzer.analyze(segment(2, "Florentine Stuttgart von Florentine Mitte - kommen"))
    assert first.organization == "Integrierte Leitstelle"
    assert second.organization == "Feuerwehr"


def test_special_forms_are_multi_labelled():
    item = RadioAnalyzer().analyze(segment(
        1, "Leitstelle von Florian 1 - Blitz - Lagemeldung: zwei Verletzte, brauchen wir sofort einen RTW? - kommen"
    ))
    assert MessageForm.SITUATION_REPORT in item.special_forms
    assert MessageForm.QUESTION in item.special_forms
    assert MessageForm.URGENCY in item.special_forms
