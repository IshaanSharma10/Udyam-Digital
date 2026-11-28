"""Integration tests for the slot-validation layer (app.services.advisor_slots) wired into the
live /api/advisor/next endpoint. Gemini is not configured in this test environment (conftest.py
forces GEMINI_API_KEY=""), so these exercise the offline/structured-validator path end to end -
the same path every judge/demo run without a Gemini key will take.
"""
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def advisor_next(answers=None, text=None, lang="en", slot_attempts=None, skipped_slots=None, transcript_confidence=None):
    body = {"answers": answers or {}}
    if text is not None:
        body["text"] = text
    if lang != "en":
        body["lang"] = lang
    if slot_attempts is not None:
        body["slot_attempts"] = slot_attempts
    if skipped_slots is not None:
        body["skipped_slots"] = skipped_slots
    if transcript_confidence is not None:
        body["transcript_confidence"] = transcript_confidence
    r = client.post("/api/advisor/next", json=body)
    assert r.status_code < 500
    return r.json()


def test_vague_employee_count_answer_does_not_advance_and_returns_a_slot_followup():
    body = advisor_next({"business_type": "shop"}, text="not too many")
    assert body["question"]["key"] == "employees"
    assert body["clarification"]
    # Not the old generic "Sorry, I couldn't understand that" message - a narrower, slot-specific
    # follow-up instead.
    assert "Sorry, I couldn't understand" not in body["clarification"]
    assert body["slot_attempts"]["employee_count"] == 1
    assert "employees" not in body["answers"]


def test_specific_employee_count_free_text_advances_past_the_question():
    body = advisor_next({"business_type": "shop"}, text="5-6 staff")
    assert body["answers"]["employees"] == "5"
    assert body["question"]["key"] == "sites"
    assert "employee_count" not in body["slot_attempts"]


def test_employee_count_retry_exhaustion_uses_default_and_still_advances():
    # Already at max_retries (2) for employee_count - one more vague answer exhausts it.
    body = advisor_next(
        {"business_type": "shop"}, text="depends on the season",
        slot_attempts={"employee_count": 2},
    )
    assert body["answers"]["employees"] == "1"  # the slot's documented default
    assert body["question"]["key"] == "sites"  # advanced past employees, not stuck re-asking
    assert "employee_count" not in body["slot_attempts"]


def test_has_gstin_skip_after_exhaustion_lets_the_advisor_proceed_without_a_guessed_value():
    answers = {"business_type": "shop", "employees": "2", "sites": "1", "city": "Delhi|1"}
    body = advisor_next(
        answers, text="I think so",
        slot_attempts={"has_gstin": 2},
    )
    assert "has_gstin" not in body["answers"]  # never stores a guessed value
    assert "has_gstin" in body["skipped_slots"]
    assert body["question"]["key"] == "current_internet"  # advanced past has_gstin, not stuck


def test_low_confidence_voice_transcript_behaves_like_a_vague_typed_answer_through_the_api():
    typed = advisor_next({"business_type": "shop"}, text="not too many")
    voice = advisor_next(
        {"business_type": "shop"}, text="garbled unintelligible audio",
        transcript_confidence=0.1,
    )
    assert voice["question"]["key"] == typed["question"]["key"] == "employees"
    assert voice["clarification"] == typed["clarification"]
    assert voice["slot_attempts"]["employee_count"] == typed["slot_attempts"]["employee_count"] == 1


def test_high_confidence_voice_transcript_is_validated_normally():
    body = advisor_next({"business_type": "shop"}, text="5", transcript_confidence=0.95)
    assert body["answers"]["employees"] == "5"
    assert body["question"]["key"] == "sites"


def test_unmapped_question_still_uses_the_original_parse_freeform_path():
    # business_type has no declared Slot - this must keep working exactly as before.
    body = advisor_next({}, text="mera ek chhota sa dukaan hai")
    assert body["answers"]["business_type"] == "shop"
    assert body["llm_used"] is False  # Gemini unconfigured in this test env - offline heuristic ran
