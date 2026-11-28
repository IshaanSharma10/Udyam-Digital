from fastapi import APIRouter, HTTPException

from app.adapters import llm
from app.schemas import AdvisorNextRequest, ExplainRequest
from app.services import advisor_i18n
from app.services.advisor import QUESTIONS, next_question, parse_freeform
from app.services.quotes import get_quote

router = APIRouter(prefix="/api/advisor", tags=["advisor"])


@router.post("/next")
def advisor_next(req: AdvisorNextRequest):
    answers = dict(req.answers)
    llm_used = False
    understood = True
    clarification = None

    if req.text:
        pending = next((q for q in QUESTIONS if q["key"] not in answers or answers[q["key"]] in (None, "")), None)
        if pending is None:
            pending = QUESTIONS[-1]
        value, llm_used, understood = parse_freeform(pending, req.text, answers)
        if understood:
            answers[pending["key"]] = value
        else:
            clarification = (
                "Sorry, I couldn't understand that. Please pick one of the options below, "
                "or try describing it differently."
            )

    result = next_question(answers)
    result["answers"] = answers
    result["llm_used"] = llm_used
    result["advisor_mode"] = "online (local AI)" if llm_used else "offline (rule-based)"
    if clarification:
        result["clarification"] = clarification

    if not result["done"] and req.lang and req.lang != "en":
        # The question bank is small and fixed, so a pre-authored translation (reliable, instant,
        # offline) is tried first; the LLM is only a fallback for a language not yet in that table.
        translated = advisor_i18n.translate_question_static(result["question"], req.lang)
        if translated is None:
            translated = llm.translate_question(result["question"], req.lang)
        if translated:
            result["question"] = translated
            result["translated"] = True
        else:
            result["translated"] = False
        if result.get("clarification"):
            clarification_tr = advisor_i18n.translate_clarification_static(req.lang)
            if clarification_tr is None:
                clarification_tr = llm.translate_text(result["clarification"], req.lang)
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
