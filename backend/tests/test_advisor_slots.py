from app.adapters import llm
from app.services.advisor_slots import (
    SLOTS,
    Slot,
    evaluate_slot_turn,
    extract_number_or_range,
    generate_followup_message,
    handle_exhausted,
    validate_business_description,
    validate_employee_count,
    validate_has_gstin,
    validate_num_sites,
)

_SLOTS_BY_ID = {s.id: s for s in SLOTS}


# --- extract_number_or_range -------------------------------------------------------------------

def test_extract_plain_digit():
    assert extract_number_or_range("5") == 5
    assert extract_number_or_range("12 people") == 12


def test_extract_range_uses_lower_bound():
    assert extract_number_or_range("5-6 staff") == 5
    assert extract_number_or_range("8 to 10 people") == 8


def test_extract_english_number_word():
    assert extract_number_or_range("five") == 5
    assert extract_number_or_range("we have twelve employees") == 12


def test_extract_hindi_number_word_devanagari_and_romanized():
    assert extract_number_or_range("पांच कर्मचारी हैं") == 5
    assert extract_number_or_range("paanch karamchari hain") == 5


def test_extract_punjabi_number_word_gurmukhi_and_romanized():
    assert extract_number_or_range("ਪੰਜ ਕਰਮਚਾਰੀ") == 5
    assert extract_number_or_range("panj karamchari") == 5


def test_extract_rejects_vague_quantity_phrases():
    assert extract_number_or_range("not too many") is None
    assert extract_number_or_range("a handful") is None
    assert extract_number_or_range("depends on the season") is None
    assert extract_number_or_range("a couple of places maybe") is None
    assert extract_number_or_range("kuch bhi") is None
    assert extract_number_or_range("pata nahi") is None


def test_extract_vague_phrase_with_a_real_number_still_resolves():
    # A number word/digit anywhere in the text should still be found, even alongside filler -
    # only a phrase that is PURELY vague (no resolvable number at all) is rejected outright.
    assert extract_number_or_range("not too many, maybe 5 only") == 5


def test_extract_empty_or_gibberish_returns_none():
    assert extract_number_or_range("") is None
    assert extract_number_or_range("main pagal hu") is None


# --- validate_employee_count --------------------------------------------------------------------

def test_employee_count_accepts_specific_answers():
    assert validate_employee_count("5-6 staff").satisfied
    assert validate_employee_count("5-6 staff").value == 5
    assert validate_employee_count("12").satisfied
    assert validate_employee_count("0").satisfied  # a sole owner with no staff is valid
    assert validate_employee_count("0").value == 0


def test_employee_count_rejects_vague_answers():
    for bad in ["not too many", "a handful", "depends on the season"]:
        result = validate_employee_count(bad)
        assert not result.satisfied
        assert result.value is None
        assert result.reason


# --- validate_num_sites ---------------------------------------------------------------------------

def test_num_sites_accepts_specific_answers():
    r = validate_num_sites("3 branches, one more opening next month")
    assert r.satisfied
    assert r.value == 3


def test_num_sites_rejects_vague_and_zero():
    assert not validate_num_sites("a couple of places maybe").satisfied
    assert not validate_num_sites("0").satisfied  # a business always has at least one site


# --- validate_has_gstin ----------------------------------------------------------------------------

def test_has_gstin_accepts_clear_yes_no():
    r_yes = validate_has_gstin("haan hai")
    assert r_yes.satisfied and r_yes.value is True

    r_yes2 = validate_has_gstin("yes I have one")
    assert r_yes2.satisfied and r_yes2.value is True

    r_no = validate_has_gstin("nahi nahi")
    assert r_no.satisfied and r_no.value is False


def test_has_gstin_rejects_ambiguous_answers():
    r = validate_has_gstin("I think so")
    assert not r.satisfied
    assert r.reason == "ambiguous_yes_no"


# --- validate_business_description (open slot, Gemini-judged) ------------------------------------

def test_open_slot_gemini_reachable_specific_answer_accepted(monkeypatch):
    monkeypatch.setattr(llm, "is_available", lambda: True)
    monkeypatch.setattr(
        llm, "judge_slot",
        lambda q, a: {
            "detected_language": "en", "is_specific_enough": True,
            "extracted_value": "pharmacy / retail medicine with home delivery",
            "reason": "clear business type and activity",
        },
    )
    r = validate_business_description("we run a small pharmacy, mostly medicine sales and some home delivery")
    assert r.satisfied
    assert r.value == "pharmacy / retail medicine with home delivery"
    assert "(gemini)" in r.reason


def test_open_slot_gemini_reachable_vague_answer_rejected(monkeypatch):
    monkeypatch.setattr(llm, "is_available", lambda: True)
    monkeypatch.setattr(
        llm, "judge_slot",
        lambda q, a: {
            "detected_language": "hi", "is_specific_enough": False,
            "extracted_value": None, "reason": "no business type stated",
        },
    )
    r = validate_business_description("bas kaam chalta rehta hai")
    assert not r.satisfied
    assert r.value is None
    assert "(gemini)" in r.reason


def test_open_slot_gemini_unreachable_falls_back_to_heuristic():
    # The test environment's conftest.py already forces GEMINI_API_KEY="" (llm.is_available() is
    # False), mirroring the original Ollama-unreachable test pattern - no monkeypatching needed to
    # exercise the "Gemini isn't configured at all" path.
    assert not llm.is_available()
    r_specific = validate_business_description("we run a small pharmacy with home delivery")
    assert r_specific.satisfied
    assert "(heuristic)" in r_specific.reason

    r_vague = validate_business_description("not sure")
    assert not r_vague.satisfied
    assert "(heuristic)" in r_vague.reason


def test_open_slot_gemini_malformed_response_is_treated_as_failed_call_not_a_rejection(monkeypatch):
    # judge_slot itself must return None (not {"is_specific_enough": False, ...}) for malformed
    # JSON - verified directly at the adapter level first.
    monkeypatch.setattr(llm, "is_available", lambda: True)
    monkeypatch.setattr(llm, "_chat", lambda prompt, system: "not json at all")
    assert llm.judge_slot("What does your business do day to day?", "we sell groceries") is None

    # And the slot validator must fall back to the offline heuristic in that case, rather than
    # rejecting the answer outright as if Gemini had confidently judged it insufficient.
    r = validate_business_description("we sell groceries and household items")
    assert r.satisfied
    assert "(heuristic)" in r.reason


def test_open_slot_gemini_inconsistent_response_is_treated_as_failed_call(monkeypatch):
    # is_specific_enough=true with a null extracted_value is internally inconsistent - must also
    # be treated as a failed call, never trusted.
    monkeypatch.setattr(llm, "is_available", lambda: True)
    monkeypatch.setattr(
        llm, "_chat",
        lambda prompt, system: '{"detected_language": "en", "is_specific_enough": true, "extracted_value": null, "reason": "oops"}',
    )
    assert llm.judge_slot("What does your business do day to day?", "we sell groceries") is None


def test_open_slot_gemini_missing_required_key_is_treated_as_failed_call(monkeypatch):
    monkeypatch.setattr(llm, "is_available", lambda: True)
    monkeypatch.setattr(
        llm, "_chat",
        lambda prompt, system: '{"detected_language": "en", "is_specific_enough": true}',
    )
    assert llm.judge_slot("What does your business do day to day?", "we sell groceries") is None


# --- Retry loop + on_exhausted (Stage 3) -----------------------------------------------------------

def test_satisfied_answer_returns_immediately_without_incrementing_attempts():
    slot = _SLOTS_BY_ID["employee_count"]
    outcome = evaluate_slot_turn(slot, "5", attempts_so_far=0)
    assert outcome.satisfied
    assert outcome.value == 5
    assert outcome.attempts == 0
    assert not outcome.exhausted
    assert outcome.followup is None


def test_vague_answer_within_retry_budget_asks_narrower_followup_not_a_repeat():
    slot = _SLOTS_BY_ID["employee_count"]  # max_retries=2
    outcome = evaluate_slot_turn(slot, "not too many", attempts_so_far=0)
    assert not outcome.satisfied
    assert not outcome.exhausted
    assert outcome.attempts == 1
    assert outcome.followup is not None
    assert outcome.followup != "How many people work with you?"  # never a verbatim repeat

    outcome2 = evaluate_slot_turn(slot, "a handful", attempts_so_far=1)
    assert not outcome2.satisfied
    assert not outcome2.exhausted
    assert outcome2.attempts == 2
    # Second retry's follow-up narrows further / differs from the first, not an identical repeat.
    assert outcome2.followup != outcome.followup


def test_retry_exhaustion_use_default_employee_count():
    slot = _SLOTS_BY_ID["employee_count"]  # max_retries=2, on_exhausted=use_default, default=1
    outcome = evaluate_slot_turn(slot, "depends on the season", attempts_so_far=2)
    assert outcome.exhausted
    assert outcome.satisfied
    assert outcome.value == 1
    assert outcome.reason == "used_default"


def test_retry_exhaustion_use_default_num_sites_with_only_one_retry():
    slot = _SLOTS_BY_ID["num_sites"]  # max_retries=1, on_exhausted=use_default, default=1
    first = evaluate_slot_turn(slot, "a couple of places maybe", attempts_so_far=0)
    assert not first.satisfied and not first.exhausted and first.attempts == 1

    second = evaluate_slot_turn(slot, "a couple of places maybe", attempts_so_far=1)
    assert second.exhausted
    assert second.satisfied
    assert second.value == 1
    assert second.reason == "used_default"


def test_retry_exhaustion_skip_has_gstin():
    slot = _SLOTS_BY_ID["has_gstin"]  # max_retries=2, on_exhausted=skip
    outcome = evaluate_slot_turn(slot, "I think so", attempts_so_far=2)
    assert outcome.exhausted
    assert not outcome.satisfied
    assert outcome.value is None
    assert outcome.reason == "skipped_after_retries"


def test_retry_exhaustion_escalate_policy():
    escalating_slot = Slot(
        id="some_slot", kind="structured", prompt_key="ask_something",
        validator=validate_has_gstin, max_retries=0, on_exhausted="escalate",
    )
    outcome = evaluate_slot_turn(escalating_slot, "I think so", attempts_so_far=0)
    assert outcome.exhausted
    assert not outcome.satisfied
    assert outcome.reason == "escalated"


def test_handle_exhausted_rejects_unknown_policy():
    import pytest
    bad_slot = Slot(
        id="x", kind="structured", prompt_key="x", validator=validate_has_gstin,
        on_exhausted="bogus",  # type: ignore[arg-type]
    )
    with pytest.raises(ValueError):
        handle_exhausted(bad_slot)


def test_generate_followup_message_never_repeats_prompt_key_verbatim_and_has_a_fallback():
    slot = _SLOTS_BY_ID["business_description"]
    msg1 = generate_followup_message(slot, 1)
    msg2 = generate_followup_message(slot, 2)
    assert msg1 and msg2 and msg1 != msg2

    unknown_slot = Slot(id="not_in_table", kind="structured", prompt_key="ask_unknown_thing", validator=validate_has_gstin)
    assert "ask_unknown_thing" in generate_followup_message(unknown_slot, 1)


# --- Voice input through the same pipeline (Stage 4) -----------------------------------------------

def test_low_confidence_transcript_behaves_exactly_like_a_vague_typed_answer():
    slot = _SLOTS_BY_ID["employee_count"]

    typed_vague = evaluate_slot_turn(slot, "not too many", attempts_so_far=0)
    voice_low_confidence = evaluate_slot_turn(
        slot, "sum garbled nonsense", attempts_so_far=0, transcript_confidence=0.2,
    )

    assert not voice_low_confidence.satisfied
    assert not voice_low_confidence.exhausted
    assert voice_low_confidence.attempts == typed_vague.attempts
    # The identical clarifying follow-up - not a different "voice failed" message.
    assert voice_low_confidence.followup == typed_vague.followup


def test_empty_transcript_behaves_exactly_like_a_vague_typed_answer():
    slot = _SLOTS_BY_ID["employee_count"]

    typed_vague = evaluate_slot_turn(slot, "not too many", attempts_so_far=0)
    voice_empty = evaluate_slot_turn(slot, "", attempts_so_far=0)
    voice_whitespace_only = evaluate_slot_turn(slot, "   ", attempts_so_far=0)

    for outcome in (voice_empty, voice_whitespace_only):
        assert not outcome.satisfied
        assert not outcome.exhausted
        assert outcome.followup == typed_vague.followup


def test_high_confidence_transcript_is_validated_normally():
    slot = _SLOTS_BY_ID["employee_count"]
    outcome = evaluate_slot_turn(slot, "5", attempts_so_far=0, transcript_confidence=0.95)
    assert outcome.satisfied
    assert outcome.value == 5


def test_low_confidence_transcript_still_exhausts_and_applies_on_exhausted_policy():
    slot = _SLOTS_BY_ID["num_sites"]  # max_retries=1, on_exhausted=use_default, default=1
    first = evaluate_slot_turn(slot, "mumble mumble", attempts_so_far=0, transcript_confidence=0.1)
    assert not first.satisfied and not first.exhausted

    second = evaluate_slot_turn(slot, "mumble mumble", attempts_so_far=1, transcript_confidence=0.1)
    assert second.exhausted
    assert second.satisfied
    assert second.value == 1
    assert second.reason == "used_default"


def test_typed_text_path_is_unaffected_by_the_confidence_parameter():
    # transcript_confidence defaults to None for typed text - no behavior change from before.
    slot = _SLOTS_BY_ID["employee_count"]
    outcome = evaluate_slot_turn(slot, "5")
    assert outcome.satisfied
    assert outcome.value == 5
