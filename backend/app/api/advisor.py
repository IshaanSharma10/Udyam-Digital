from fastapi import APIRouter, HTTPException

from app.adapters import llm
from app.schemas import AdvisorNextRequest, ExplainRequest
from app.services import advisor_i18n
from app.services.advisor import QUESTIONS, detect_language, next_question, parse_freeform
from app.services.advisor_slots import SLOTS, evaluate_slot_turn
from app.services.quotes import get_quote

router = APIRouter(prefix="/api/advisor", tags=["advisor"])

# Only questions that have a declared Slot (app.services.advisor_slots.SLOTS) go through the
# slot-validation retry/follow-up/exhaustion pipeline; every other question (business_type, city,
# current_internet, needs, budget_inr) keeps using the original parse_freeform path unchanged -
# no Slot is declared for them yet, so there is nothing to validate against beyond today's
# LLM-extraction + offline-heuristic behaviour.
_SLOT_FOR_QUESTION_KEY = {"employees": "employee_count", "sites": "num_sites", "has_gstin": "has_gstin"}
_SLOTS_BY_ID = {s.id: s for s in SLOTS}


@router.post("/next")
def advisor_next(req: AdvisorNextRequest):
    answers = dict(req.answers)
    slot_attempts = dict(req.slot_attempts)
    skipped_slots = list(req.skipped_slots)
    llm_used = False
    clarification = None
    clarification_is_slot_followup = False
    lang = req.lang or "en"

    if req.text:
        detected = detect_language(req.text, lang)
        if detected:
            lang = detected
        pending = next(
            (q for q in QUESTIONS if q["key"] not in skipped_slots and (q["key"] not in answers or answers[q["key"]] in (None, ""))),
            None,
        )
        if pending is None:
            pending = QUESTIONS[-1]

        slot_id = _SLOT_FOR_QUESTION_KEY.get(pending["key"])
        if slot_id:
            slot = _SLOTS_BY_ID[slot_id]
            outcome = evaluate_slot_turn(
                slot, req.text, lang,
                attempts_so_far=slot_attempts.get(slot_id, 0),
                transcript_confidence=req.transcript_confidence,
            )
            if outcome.satisfied:
                # bool -> the engine's existing "y"/"n" string convention for this one field;
                # every other slot value here is already the plain int build_profile expects.
                value = ("y" if outcome.value else "n") if slot_id == "has_gstin" else str(outcome.value)
                answers[pending["key"]] = value
                slot_attempts.pop(slot_id, None)
            elif outcome.exhausted:
                # on_exhausted="skip"/"escalate": stop asking, let the engine's own existing
                # default for this field apply (see build_profile) - never store a guessed value.
                skipped_slots.append(pending["key"])
                slot_attempts.pop(slot_id, None)
            else:
                slot_attempts[slot_id] = outcome.attempts
                clarification = outcome.followup
                clarification_is_slot_followup = True
        else:
            value, llm_used, understood = parse_freeform(pending, req.text, answers)
            if understood:
                answers[pending["key"]] = value
            else:
                clarification = (
                    "Sorry, I couldn't understand that. Please pick one of the options below, "
                    "or try describing it differently."
                )

    result = next_question(answers, skipped_keys=frozenset(skipped_slots))
    result["answers"] = answers
    result["slot_attempts"] = slot_attempts
    result["skipped_slots"] = skipped_slots
    result["llm_used"] = llm_used
    result["advisor_mode"] = "online (local AI)" if llm_used else "offline (rule-based)"
    if clarification:
        result["clarification"] = clarification
    if lang != (req.lang or "en"):
        # The owner's own free text was confidently detected as a different language than the UI
        # is currently showing - report it so the frontend can switch its dropdown and speech
        # recognition language too, instead of silently staying in whatever was picked at the
        # start (which is often just the default).
        result["detected_lang"] = lang

    if not result["done"] and lang and lang != "en":
        # The question bank is small and fixed, so a pre-authored translation (reliable, instant,
        # offline) is tried first; the LLM is only a fallback for a language not yet in that table.
        translated = advisor_i18n.translate_question_static(result["question"], lang)
        if translated is None:
            translated = llm.translate_question(result["question"], lang)
        if translated:
            result["question"] = translated
            result["translated"] = True
        else:
            result["translated"] = False
        if result.get("clarification"):
            if clarification_is_slot_followup:
                # No static table entry exists for a dynamically-generated slot follow-up (unlike
                # the one fixed generic clarification message below) - go straight to the LLM,
                # falling back to the English original if it's unavailable.
                clarification_tr = llm.translate_text(result["clarification"], lang)
            else:
                clarification_tr = advisor_i18n.translate_clarification_static(lang)
                if clarification_tr is None:
                    clarification_tr = llm.translate_text(result["clarification"], lang)
            if clarification_tr:
                result["clarification"] = clarification_tr

    return result


@router.post("/explain")
def explain(req: ExplainRequest):
    quote = get_quote(req.quote_id)
    if not quote:
        raise HTTPException(status_code=400, detail="unknown quote_id")
    text = llm.explain_bundle(quote)
    llm_used = bool(text)
    if not text:
        items = ", ".join(f"{i['name']} ({i['reason']})" for i in quote["items"])
        text = (
            f"Your {quote['template']} plan includes {items}. "
            f"That comes to Rs {quote['monthly_incl_gst']:,} a month including GST, "
            f"over a {quote['contract_months']}-month contract."
        )

    translated_flag = False
    if req.lang and req.lang != "en":
        translated = llm.translate_text(text, req.lang)
        if translated:
            text = translated
            translated_flag = True

    return {"explanation": text, "llm_used": llm_used, "translated": translated_flag}
