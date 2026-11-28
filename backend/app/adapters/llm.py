"""Optional Gemini-backed GenAI adapter for the advisor.

Four uses only, all guarded:
  1. extract_answer(...)  - turn the owner's free text (English/Hindi/Hinglish/Punjabi) into a
     structured answer for the question currently being asked.
  2. explain_bundle(...)  - write a plain-language explanation of a quote the rules engine already
     produced, using only the figures and reasons in that quote.
  3. translate_question(...) - translate a question's text/option labels for display in one of
     LANGUAGE_NAMES. Option *values* are never translated (they are what the rules engine reads).
  4. translate_text(...) - translate a plain string (an explanation, a clarification message) for
     display, preserving any figures in it exactly as-is.

If no GEMINI_API_KEY is configured, the API call fails, or its output does not pass validation,
every function returns None and the caller falls back to the rule-based/heuristic path. Nothing
here ever invents a price, a product or an eligibility verdict - those always come from
core.engine / core.kyc, never from this adapter.

Guardrails against vague/ambiguous owner text:
  - The model is instructed to output {"value": null, "confidence": "low"} rather than guess
    whenever the message doesn't clearly answer the question (see extract_answer's system prompt).
  - A "confidence" field is required in the response; "low" confidence is treated exactly like a
    null value (rejected), even if the model also returned a syntactically valid option - this
    catches a model that technically emits an allowed code but flags its own guess as unsure.
  - _validate_answer() then independently re-checks the value against the question's own allowed
    options/type, so a hallucinated or malformed value can never reach core.engine even if the
    model ignores the confidence instruction entirely.
  - Any exception, timeout, non-200 response, or JSON parse failure is treated as "no answer",
    never as an error surfaced to the owner - the caller silently falls back to the offline
    keyword heuristic, and ultimately to a clarification question if even that fails.
"""
import json
import logging
import os
import re
import time

import httpx

from app.services.masking import mask_text

LANGUAGE_NAMES = {
    "hi": "Hindi",
    "pa": "Punjabi",
    "mr": "Marathi",
    "gu": "Gujarati",
    "bn": "Bengali",
    "ta": "Tamil",
    "te": "Telugu",
    "kn": "Kannada",
    "ml": "Malayalam",
    "or": "Odia",
}

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
GEMINI_URL = os.getenv(
    "GEMINI_URL", "https://generativelanguage.googleapis.com/v1beta/models"
)
CONNECT_TIMEOUT = 3.0
GENERATE_TIMEOUT = 20.0

logger = logging.getLogger("udyam.llm")
if not logger.handlers:
    handler = logging.FileHandler(os.path.join(os.path.dirname(__file__), "..", "llm.log"), encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)


def _log(event: str, payload: dict):
    try:
        safe = {k: mask_text(str(v)) for k, v in payload.items()}
        logger.info("%s %s", event, json.dumps(safe, ensure_ascii=False))
    except Exception:
        pass


def is_available() -> bool:
    """An API key being configured is all we check - unlike a local Ollama daemon, there is no
    cheap reachability ping worth making for a hosted API, and every call already fails closed
    (returns None) on any network/HTTP error."""
    return bool(GEMINI_API_KEY)


def _chat(prompt: str, system: str) -> str | None:
    if not GEMINI_API_KEY:
        return None
    try:
        r = httpx.post(
            f"{GEMINI_URL}/{GEMINI_MODEL}:generateContent",
            params={"key": GEMINI_API_KEY},
            json={
                "system_instruction": {"parts": [{"text": system}]},
                "contents": [{"role": "user", "parts": [{"text": prompt}]}],
                "generationConfig": {
                    "temperature": 0.1,
                    "responseMimeType": "application/json",
                },
            },
            timeout=httpx.Timeout(GENERATE_TIMEOUT, connect=CONNECT_TIMEOUT),
        )
        if r.status_code != 200:
            _log("llm_error", {"error": f"status {r.status_code}", "body": r.text[:300]})
            return None
        data = r.json()
        candidates = data.get("candidates") or []
        if not candidates:
            return None
        parts = candidates[0].get("content", {}).get("parts") or []
        if not parts:
            return None
        return parts[0].get("text")
    except Exception as e:
        _log("llm_error", {"error": str(e)})
        return None


def extract_answer(question: dict, text: str, answers: dict) -> dict | None:
    """Ask the model to map free text onto the current question. Returns {"value": ...} or None.

    Vagueness guardrail: the model must also return a "confidence" ("high"/"low"). Anything it
    marks "low" is treated the same as a null value - rejected here, triggering the caller's
    offline heuristic and, failing that, a clarification question - rather than letting a guess
    the model itself is unsure about reach the pricing engine."""
    if not is_available():
        return None
    _log("extract_request", {"question_key": question["key"], "text": text})
    # Give the model the human-readable label for each code, not just the bare code - a small
    # model reasons much better from "clinic_office" (= Clinic or office) than from the code alone.
    options = (
        ", ".join(f'"{o["value"]}" (meaning: {o["label"]})' for o in question["options"])
        if question["options"] else "(free text, no fixed options)"
    )
    system = (
        "You convert a small business owner's message (English, Hindi, Hinglish or Punjabi) into one "
        "JSON object answering a single form question. Output strictly JSON: "
        "{\"value\": <answer or null>, \"confidence\": \"high\" or \"low\"} and nothing else. "
        "If the message does not clearly answer this question, is vague, off-topic, a question "
        "back to you, or you are not confident, output {\"value\": null, \"confidence\": \"low\"}. "
        "Never add commentary, never invent information not in the message. When the question has a "
        "fixed list of option codes, you MUST output exactly one of those codes - never the label, "
        "never a code that isn't listed - picking whichever one its meaning best matches, and only "
        "mark \"confidence\": \"high\" when the message genuinely and unambiguously matches one code."
    )
    prompt = (
        "Example: question key \"business_type\", codes "
        '"shop" (meaning: Shop), "clinic_office" (meaning: Clinic or office). '
        "Message: \"I run a small clinic\" -> {\"value\": \"clinic_office\", \"confidence\": \"high\"}\n"
        "Example of a vague message: \"not sure, maybe something\" -> "
        "{\"value\": null, \"confidence\": \"low\"}\n\n"
        f"Question: {question['text']}\n"
        f"Question key: {question['key']}\n"
        f"Valid option codes and what each one means: {options}\n"
        f"Owner's message: {text}\n"
        "Respond with {\"value\": ..., \"confidence\": ...} using exactly one of the option codes "
        "above (by meaning, not spelling) when this is a choice question, or a plain string/number "
        "otherwise. If the message gives no real information for this question, respond "
        "{\"value\": null, \"confidence\": \"low\"} - never guess a number or code that isn't "
        "actually supported by the message."
    )
    raw = _chat(prompt, system)
    if not raw:
        return None
    try:
        data = json.loads(raw)
        value = data.get("value")
        confidence = data.get("confidence")
    except Exception:
        return None
    if value in (None, "") or confidence != "high":
        _log("extract_low_confidence", {"question_key": question["key"], "value": value, "confidence": confidence})
        return None
    if not _validate_answer(question, value):
        _log("extract_rejected", {"question_key": question["key"], "value": value})
        return None
    result = {"value": value}
    _log("extract_response", {"question_key": question["key"], "value": value})
    return result


def _validate_answer(question: dict, value) -> bool:
    """The model is only ever allowed to pick one of the question's own valid values, or - for
    free-form question types - a plausible value of the right shape. It can never invent a new
    option, a different key or a value outside what core.engine.Profile actually accepts here."""
    qtype = question["type"]
    valid_values = {o["value"] for o in question["options"]}

    if qtype == "single":
        return isinstance(value, str) and value in valid_values
    if qtype == "multi":
        if not isinstance(value, list):
            return False
        return all(isinstance(v, str) and v in valid_values for v in value)
    if qtype in ("number",):
        try:
            return float(value) == int(float(value))
        except (TypeError, ValueError):
            return False
    if qtype == "budget":
        if value == "":
            return True
        try:
            float(value)
            return True
        except (TypeError, ValueError):
            return False
    if qtype == "city":
        return isinstance(value, str) and len(value.strip()) > 0
    return False


ALLOWED_NUMBER_RE = re.compile(r"\d[\d,]*")


def _allowed_numbers(quote: dict) -> set[str]:
    nums: set[str] = set()

    def add(n):
        if n is None:
            return
        nums.add(str(int(round(n))))
        nums.add(f"{int(round(n)):,}")

    add(quote.get("monthly_before_gst"))
    add(quote.get("gst"))
    add(quote.get("monthly_incl_gst"))
    add(quote.get("setup_total"))
    add(quote.get("contract_months"))
    add(quote.get("install_days"))
    add(quote.get("first_month_total"))
    lo, hi = quote.get("catalogue_range", (None, None))
    add(lo)
    add(hi)
    for it in quote.get("items", []):
        add(it.get("unit_price"))
        add(it.get("line_monthly"))
        add(it.get("qty"))
        add(it.get("setup"))
        add(it.get("min_contract"))
    return nums


def _allowed_product_names(quote: dict) -> set[str]:
    names = {it["name"] for it in quote.get("items", [])}
    names |= {e["name"] for e in quote.get("excluded", [])}
    return names


def _validate_explanation(quote: dict, text: str) -> bool:
    allowed_numbers = _allowed_numbers(quote)
    for match in ALLOWED_NUMBER_RE.findall(text):
        bare = match.replace(",", "")
        if len(bare) <= 1:
            continue  # ignore stray single digits (e.g. "a" bullet, "2 months")
        if bare not in allowed_numbers and match not in allowed_numbers:
            return False
    return True


def explain_bundle(quote: dict) -> str | None:
    """Plain-language explanation of a quote the engine already produced. Validated against the
    quote's own figures before being trusted; returns None (triggering a template fallback) on any
    mismatch or if Gemini isn't configured/reachable."""
    if not is_available():
        return None
    facts = {
        "template": quote.get("template"),
        "items": [{"name": i["name"], "qty": i["qty"], "monthly": i["line_monthly"], "reason": i["reason"]} for i in quote.get("items", [])],
        "excluded": [{"name": e["name"], "reasons": e["reasons"]} for e in quote.get("excluded", [])],
        "monthly_incl_gst": quote.get("monthly_incl_gst"),
        "setup_total": quote.get("setup_total"),
        "contract_months": quote.get("contract_months"),
    }
    system = (
        "You explain a connectivity bundle to a small business owner in plain, friendly language. "
        "Use ONLY the facts given in the JSON below - never state a different price, a different "
        "product, or invent an eligibility reason. Output strictly JSON: {\"text\": <2-4 sentences>}."
    )
    prompt = f"Facts:\n{json.dumps(facts, ensure_ascii=False)}\nWrite the explanation now."
    _log("explain_request", {"template": quote.get("template")})
    raw = _chat(prompt, system)
    if not raw:
        return None
    try:
        text = json.loads(raw).get("text")
    except Exception:
        return None
    if not text or not _validate_explanation(quote, text):
        _log("explain_rejected", {"text": text or ""})
        return None
    _log("explain_response", {"text": text})
    return text


SUPPORTED_LANG_CODES = {"en", *LANGUAGE_NAMES.keys()}


def detect_language(text: str) -> str | None:
    """Best-effort spoken/typed-language detection for the advisor's free-text box and voice
    input. Returns one of SUPPORTED_LANG_CODES, or None if Gemini isn't configured, the call
    fails, or the model isn't confident - callers must fall back to a deterministic heuristic
    (script-range detection) rather than leave the user stuck, and must never switch language on
    a None result (safer to keep showing the current language than guess wrong).

    Guardrail: like extract_answer, the model must return a "confidence" alongside the language
    code; "low" is treated the same as not detecting anything. The returned code is also
    independently re-checked against SUPPORTED_LANG_CODES - a hallucinated code (e.g. a language
    we don't have a translation table for) is rejected here, never passed on to the caller."""
    if not is_available() or not text or not text.strip():
        return None
    codes = ", ".join(f'"{c}" ({LANGUAGE_NAMES.get(c, "English")})' for c in sorted(SUPPORTED_LANG_CODES))
    system = (
        "You detect which language a short message is written in, for a small business owner "
        "filling a form in India. The message may be in English, a native Indian script, or "
        "Romanized ('Hinglish'-style) spelling of an Indian language. Output strictly JSON: "
        "{\"lang\": <code>, \"confidence\": \"high\" or \"low\"}. The code MUST be exactly one of: "
        f"{codes}. If the message is too short, is just a number, or you are not confident, output "
        "{\"lang\": \"en\", \"confidence\": \"low\"}."
    )
    prompt = f"Message: {text}\nRespond with {{\"lang\": ..., \"confidence\": ...}} now."
    raw = _chat(prompt, system)
    if not raw:
        return None
    try:
        data = json.loads(raw)
        lang = data.get("lang")
        confidence = data.get("confidence")
    except Exception:
        return None
    if confidence != "high" or lang not in SUPPORTED_LANG_CODES:
        return None
    _log("detect_language", {"text": text, "lang": lang})
    return lang


def judge_slot(question_text: str, answer_text: str) -> dict | None:
    """Judge whether a free-text answer gives an "open" advisor slot enough information to
    proceed - e.g. "what does your business do day to day?". This call only judges and extracts a
    short descriptive fact; it never touches price or eligibility, and nothing downstream treats
    its output as anything more than a slot value, same as every other adapter function here.

    Returns a dict {"detected_language", "is_specific_enough", "extracted_value", "reason"} on a
    well-formed response, or None on ANY failure - Gemini unreachable, a timeout, a JSON parse
    failure, a missing required key, or an internally inconsistent response (is_specific_enough
    true but extracted_value null/empty). A failed call is NOT the same as "not specific enough" -
    the caller (app.services.advisor_slots) must fall back to its own offline heuristic in every
    one of these cases, never treat a failed call as a negative judgment."""
    if not is_available() or not answer_text or not answer_text.strip():
        return None
    system = (
        "You are checking whether a customer's answer gives enough information to proceed, for a "
        "specific question in a business-onboarding flow. You are not deciding anything about "
        "price, eligibility, or products - only whether the answer is specific enough to use. "
        "Respond with ONLY this JSON, nothing else: "
        '{"detected_language": <ISO 639-1 code, e.g. "hi", "pa", "en">, '
        '"is_specific_enough": <true or false>, '
        '"extracted_value": <the key fact, in English, or null if not specific enough>, '
        '"reason": <one short phrase, for logs only>}. '
        "If is_specific_enough is true, extracted_value must never be null."
    )
    prompt = (
        f"Question asked: {question_text}\n"
        f"Customer's answer: {answer_text}\n\n"
        "Example:\n"
        'Q: "What does your business do day to day?"\n'
        'A: "bas kaam chalta rehta hai" (vague, no actual business type)\n'
        '-> {"detected_language": "hi", "is_specific_enough": false, "extracted_value": null, '
        '"reason": "no business type stated"}\n\n'
        'Q: "What does your business do day to day?"\n'
        'A: "we run a small pharmacy, mostly medicine sales and some home delivery"\n'
        '-> {"detected_language": "en", "is_specific_enough": true, '
        '"extracted_value": "pharmacy / retail medicine with home delivery", '
        '"reason": "clear business type and activity"}\n\n'
        "Respond with the JSON now."
    )
    _log("judge_slot_request", {"question": question_text, "answer": answer_text})
    raw = _chat(prompt, system)
    if not raw:
        return None
    try:
        data = json.loads(raw)
    except Exception:
        _log("judge_slot_parse_failed", {"raw": raw})
        return None
    required = {"detected_language", "is_specific_enough", "extracted_value", "reason"}
    if not required.issubset(data.keys()):
        _log("judge_slot_missing_key", {"data": data})
        return None
    is_specific = data.get("is_specific_enough")
    extracted = data.get("extracted_value")
    if not isinstance(is_specific, bool):
        _log("judge_slot_bad_type", {"data": data})
        return None
    if is_specific and not extracted:
        # Internally inconsistent - the model claims this is specific enough but gave nothing to
        # use. Treat the whole call as failed, never as a negative judgment.
        _log("judge_slot_inconsistent", {"data": data})
        return None
    lang = data.get("detected_language")
    result = {
        "detected_language": lang if lang in SUPPORTED_LANG_CODES else None,
        "is_specific_enough": is_specific,
        "extracted_value": extracted if is_specific else None,
        "reason": str(data.get("reason", "")),
    }
    _log("judge_slot_response", result)
    return result


def translate_question(question: dict, lang: str) -> dict | None:
    """Translate a question's display text and option labels into one of LANGUAGE_NAMES. Option
    VALUES are never translated - the engine only ever sees the original English-coded values."""
    name = LANGUAGE_NAMES.get(lang)
    if not name or not is_available():
        return None
    system = (
        f"Translate the given question text and option labels into {name} ({lang}). Keep the same "
        "number of options, in the same order. Output strictly JSON: "
        "{\"text\": <translated question>, \"labels\": [<translated label>, ...]}."
    )
    prompt = json.dumps({
        "language": name,
        "text": question["text"],
        "labels": [o["label"] for o in question["options"]],
    }, ensure_ascii=False)
    raw = _chat(prompt, system)
    if not raw:
        return None
    try:
        data = json.loads(raw)
        labels = data.get("labels")
        text = data.get("text")
        if not text or not isinstance(labels, list) or len(labels) != len(question["options"]):
            return None
    except Exception:
        return None
    translated = {
        **question,
        "text": text,
        "options": [{"value": o["value"], "label": lbl} for o, lbl in zip(question["options"], labels)],
    }
    return translated


def translate_text(text: str, lang: str) -> str | None:
    """Translate a plain string (an explanation, a clarification message) into one of
    LANGUAGE_NAMES, keeping every number/figure in it exactly unchanged. Returns None (caller falls
    back to the English original) if translation isn't available or looks unsafe."""
    name = LANGUAGE_NAMES.get(lang)
    if not name or not is_available() or not text:
        return None
    system = (
        f"Translate the given text into {name} ({lang}) for a small business owner. Keep every "
        "number, currency figure and digit exactly as written in the original - never spell out, "
        "round or change a number. Output strictly JSON: {\"text\": <translated text>}."
    )
    raw = _chat(text, system)
    if not raw:
        return None
    try:
        translated = json.loads(raw).get("text")
    except Exception:
        return None
    if not translated or not isinstance(translated, str):
        return None
    # Every digit sequence in the original must still appear in the translation, unchanged -
    # translation must never be allowed to alter a price, a count or a date.
    original_numbers = set(ALLOWED_NUMBER_RE.findall(text))
    translated_numbers = set(ALLOWED_NUMBER_RE.findall(translated))
    if original_numbers and not original_numbers.issubset(translated_numbers):
        return None
    return translated
