"""Optional Ollama-backed GenAI adapter for the advisor.

Two uses only, both guarded:
  1. extract_answer(...)  - turn the owner's free text (English/Hindi/Hinglish/Punjabi) into a
     structured answer for the question currently being asked.
  2. explain_bundle(...)  - write a plain-language explanation of a quote the rules engine already
     produced, using only the figures and reasons in that quote.
  3. translate_question(...) - translate a question's text/option labels for display in one of
     LANGUAGE_NAMES. Option *values* are never translated (they are what the rules engine reads).
  4. translate_text(...) - translate a plain string (an explanation, a clarification message) for
     display, preserving any figures in it exactly as-is.

If Ollama is not reachable, or its output does not pass validation, every function returns None
and the caller falls back to the rule-based path. Nothing here ever invents a price, a product or
an eligibility verdict - those always come from core.engine / core.kyc, never from this adapter.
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

OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "llama3.2:1b")
CONNECT_TIMEOUT = 1.5   # fast fail if Ollama isn't running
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


_available_cache: tuple[float, bool] | None = None


def is_available() -> bool:
    """Cheap, cached reachability check so a normal request never blocks on a dead Ollama."""
    global _available_cache
    now = time.time()
    if _available_cache and now - _available_cache[0] < 10:
        return _available_cache[1]
    ok = False
    try:
        r = httpx.get(f"{OLLAMA_URL}/api/tags", timeout=CONNECT_TIMEOUT)
        ok = r.status_code == 200
    except Exception:
        ok = False
    _available_cache = (now, ok)
    return ok


def _chat(prompt: str, system: str) -> str | None:
    try:
        r = httpx.post(
            f"{OLLAMA_URL}/api/chat",
            json={
                "model": OLLAMA_MODEL,
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
                "stream": False,
                "format": "json",
                "options": {"temperature": 0.1},
            },
            timeout=GENERATE_TIMEOUT,
        )
        if r.status_code != 200:
            return None
        return r.json().get("message", {}).get("content")
    except Exception as e:
        _log("llm_error", {"error": str(e)})
        return None


def extract_answer(question: dict, text: str, answers: dict) -> dict | None:
    """Ask the model to map free text onto the current question. Returns {"value": ...} or None."""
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
        "JSON object answering a single form question. Output strictly JSON: {\"value\": <answer>} and "
        "nothing else. If the message does not answer this question at all, output {\"value\": null}. "
        "Never add commentary, never invent information not in the message. When the question has a "
        "fixed list of option codes, you MUST output exactly one of those codes - never the label, "
        "never a code that isn't listed - picking whichever one its meaning best matches."
    )
    prompt = (
        "Example: question key \"business_type\", codes "
        '"shop" (meaning: Shop), "clinic_office" (meaning: Clinic or office). '
        "Message: \"I run a small clinic\" -> {\"value\": \"clinic_office\"}\n\n"
        f"Question: {question['text']}\n"
        f"Question key: {question['key']}\n"
        f"Valid option codes and what each one means: {options}\n"
        f"Owner's message: {text}\n"
        "Respond with {\"value\": ...} using exactly one of the option codes above (by meaning, not "
        "spelling) when this is a choice question, or a plain string/number otherwise. If the "
        "message gives no real information for this question, respond {\"value\": null} - never guess "
        "a number or code that isn't actually supported by the message."
    )
    raw = _chat(prompt, system)
    if not raw:
        return None
    try:
        data = json.loads(raw)
        value = data.get("value")
    except Exception:
        return None
    if value in (None, ""):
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
    mismatch or if Ollama is unavailable."""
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
