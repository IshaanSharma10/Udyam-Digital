"""Slot-validation layer for the Advisor (Stage 1-3: schema, structured validators, the
Gemini-judged "open" slot with its offline fallback, and the retry loop / on_exhausted policies).

This module is intentionally standalone for now - it is not yet wired into app.api.advisor or
app.services.advisor's live question loop (that's a later stage). It declares the Slot/SlotResult
types the rest of the slot-validation work (voice routing) will build on top of.

Retry loop shape (why there's no `AdvisorSession` class or `await get_answer(...)` here): this
app's advisor is a stateless request/response API - each HTTP call carries the full answers-so-far
and gets one response back, there is no server-held conversation object to block inside while
waiting for the customer's next message. `evaluate_slot_turn()` below is the synchronous,
single-turn equivalent of the spec's `ask_until_satisfied` loop body: it's called once per
incoming message with how many times this slot has already failed, and returns either "still not
satisfied, ask this narrower follow-up next" or the final (possibly exhausted) outcome. The
retry *count* itself is carried the same way `answers` already is today (round-tripped by the
caller between turns) - wiring that into the live request/response payload is a later stage.

Nothing here ever computes a price or an eligibility verdict - a SlotResult only ever carries a
single extracted value (a number, a bool, a short string) that downstream code hands to
core.engine exactly as today. See ARCHITECTURE.md for the one-rule summary: core/ is the only
place a price or eligibility decision is computed.

Range rule (documented once, here, since multiple validators need it): when an answer gives a
range instead of one number ("5-6 staff", "8 to 10 people"), the LOWER bound is used. The rules
engine needs one number, and the lower bound is the conservative (under- rather than over-
provisioning) choice.
"""
import re
from dataclasses import dataclass, field
from typing import Any, Callable, Literal, Optional


@dataclass
class SlotResult:
    satisfied: bool
    value: Any = None
    reason: str = ""


@dataclass
class Slot:
    id: str
    kind: Literal["structured", "open"]
    prompt_key: str
    validator: Callable[[str, str], SlotResult]
    max_retries: int = 2
    on_exhausted: Literal["use_default", "skip", "escalate"] = "use_default"
    default_value: Any = None


# Number words for the three languages the existing offline heuristic already supports
# (English/Hindi/Punjabi free text - see app.services.advisor's BUSINESS_TYPE_KEYWORDS etc. for
# the same scope decision). Deliberately covers 0-20 plus round tens to 100 - enough for
# employee/site counts a small business would actually type or say; anything larger is typed as a
# digit anyway ("200 employees"), which the regex path below already handles.
_NUMBER_WORDS: dict[str, int] = {
    # English
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
    "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14,
    "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19, "twenty": 20,
    "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80,
    "ninety": 90, "hundred": 100,
    # Hindi (Devanagari) + common Romanized spellings
    "शून्य": 0, "एक": 1, "दो": 2, "तीन": 3, "चार": 4, "पांच": 5, "पाँच": 5, "छह": 6, "छः": 6,
    "सात": 7, "आठ": 8, "नौ": 9, "दस": 10, "ग्यारह": 11, "बारह": 12, "तेरह": 13, "चौदह": 14,
    "पंद्रह": 15, "सोलह": 16, "सत्रह": 17, "अठारह": 18, "उन्नीस": 19, "बीस": 20,
    "ek": 1, "do": 2, "teen": 3, "char": 4, "paanch": 5, "panch": 5, "chhah": 6, "che": 6,
    "saat": 7, "aath": 8, "nau": 9, "das": 10, "gyarah": 11, "barah": 12, "terah": 13,
    "chaudah": 14, "pandrah": 15, "solah": 16, "satrah": 17, "atharah": 18, "unnis": 19,
    "bees": 20, "bis": 20,
    # Punjabi (Gurmukhi) + common Romanized spellings
    "ਸਿਫ਼ਰ": 0, "ਇੱਕ": 1, "ਦੋ": 2, "ਤਿੰਨ": 3, "ਚਾਰ": 4, "ਪੰਜ": 5, "ਛੇ": 6, "ਸੱਤ": 7,
    "ਅੱਠ": 8, "ਨੌਂ": 9, "ਦਸ": 10, "ikk": 1, "panj": 5, "chhe": 6, "satt": 7, "noo": 9,
}

# Phrases that must never resolve to a number, even though they sometimes contain a stray digit-
# looking word or a loose quantity word - these are the "vague" side of the slot-validation tables
# (e.g. "a couple of places maybe" deliberately stays ambiguous: "couple" is not in _NUMBER_WORDS,
# so it already falls through to None without needing a deny-list; this set catches the remaining
# phrases that could otherwise look number-ish, like a bare "some" or "depends").
_VAGUE_QUANTITY_PHRASES = {
    "not too many", "a handful", "a few", "some", "many", "a couple", "depends",
    "depends on the season", "not sure", "no idea", "don't know", "dont know",
    "kuch bhi", "jyada nahi", "thoda bahut", "pata nahi", "kuch pata nahi",
    "ਪਤਾ ਨਹੀਂ", "ਕੁਝ ਵੀ",
}

_RANGE_RE = re.compile(r"(\d+)\s*(?:-|to|se|ਤੋਂ)\s*(\d+)")
_DIGIT_RE = re.compile(r"\d+")


def extract_number_or_range(answer: str, lang: str = "en") -> Optional[int]:
    """Extract a single integer count from free text, in English/Hindi/Punjabi (typed or spoken,
    Latin or native script). Returns None for anything vague or where no number can be resolved.

    Resolution order:
      1. An explicit deny-list of vague quantity phrases always loses to any other signal - an
         answer that is ONLY one of these phrases (no real number alongside it) returns None.
      2. A digit range ("5-6", "8 to 10") resolves to its LOWER bound (see module docstring).
      3. A bare digit sequence ("5", "12") is used directly.
      4. A recognised number word (English/Hindi/Punjabi, Devanagari/Gurmukhi or Romanized) is
         used if no digit was found.
      5. Anything else (no number, a pure vague phrase) returns None - the caller must then treat
         this slot as unsatisfied and ask a narrower follow-up, never guess.
    """
    t = answer.strip().lower()
    if not t:
        return None

    # A vague phrase with no number anywhere in it is rejected outright, even before checking for
    # digits - this stops "not too many, maybe 5 only" type answers only if they genuinely carry no
    # usable number; if a real digit/number-word IS present, the checks below still find it.
    stripped_of_digits = _DIGIT_RE.sub("", t)
    if t in _VAGUE_QUANTITY_PHRASES and not _DIGIT_RE.search(t):
        return None

    range_match = _RANGE_RE.search(t)
    if range_match:
        return int(range_match.group(1))

    digit_match = _DIGIT_RE.search(t.replace(",", ""))
    if digit_match:
        return int(digit_match.group(0))

    for word, value in _NUMBER_WORDS.items():
        # Word-boundary match so "ek" doesn't fire inside an unrelated longer word.
        if re.search(rf"(?<![a-zA-Zऀ-ॿ਀-੿]){re.escape(word)}(?![a-zA-Zऀ-ॿ਀-੿])", t):
            return value

    return None


def validate_employee_count(answer: str, lang: str = "en") -> SlotResult:
    """How many people work with you? Accept any clear number or tight range; reject vagueness
    ("not too many", "a handful", "depends on the season") since it gives core.engine nothing it
    can use. 0 is accepted (a sole owner with no staff is a valid, real answer)."""
    n = extract_number_or_range(answer, lang)
    if n is None or n < 0:
        return SlotResult(satisfied=False, reason="no_number_found")
    return SlotResult(satisfied=True, value=n)


def validate_num_sites(answer: str, lang: str = "en") -> SlotResult:
    """How many locations do you run? Must resolve to a real count of at least 1 - a business
    always has at least one site, so 0 is not a valid answer here (unlike employee count)."""
    n = extract_number_or_range(answer, lang)
    if n is None or n < 1:
        return SlotResult(satisfied=False, reason="no_valid_site_count")
    return SlotResult(satisfied=True, value=n)


# Reuse the existing offline yes/no keyword sets (app.services.advisor) rather than maintaining a
# second copy - same words, same languages, same place they're already tested.
def _matches_word_set(t: str, tokens: set[str], words: set[str]) -> bool:
    """True if `t` contains one of `words` as a whole word/phrase - never a bare substring match.
    A single-letter word like "n" or "y" must match a whole token, not fire inside "think" or
    "yesterday"; a multi-word phrase ("ji haan") is checked against the full text instead, since
    tokenizing would split it apart."""
    for w in words:
        if " " in w:
            if w in t:
                return True
        elif w in tokens:
            return True
    return False


def validate_has_gstin(answer: str, lang: str = "en") -> SlotResult:
    """Do you have a GST number? Must resolve to an actual yes/no - "I think so" doesn't commit to
    either and must be rejected rather than guessed."""
    from app.services.advisor import YES_WORDS, NO_WORDS

    t = answer.strip().lower()
    if not t:
        return SlotResult(satisfied=False, reason="empty_answer")
    tokens = set(re.findall(r"[\wऀ-ॿ਀-੿]+", t))
    if _matches_word_set(t, tokens, YES_WORDS):
        return SlotResult(satisfied=True, value=True)
    if _matches_word_set(t, tokens, NO_WORDS):
        return SlotResult(satisfied=True, value=False)
    return SlotResult(satisfied=False, reason="ambiguous_yes_no")


# Deny-list for the offline fallback used by validate_business_description when Gemini is
# unreachable or its judgment can't be trusted (see judge_slot's docstring for what counts as a
# failed call). An answer that, once stripped of punctuation, consists ONLY of one of these filler
# phrases carries no real business description and must be rejected; anything else is accepted -
# this fallback is deliberately permissive (same spirit as heuristic_parse's non-strict mode),
# since without a model there's no way to judge true specificity, only to catch clear non-answers.
_DESCRIPTION_FILLER_PHRASES = {
    "not sure", "idk", "i don't know", "i dont know", "don't know", "dont know", "no idea",
    "whatever works", "whatever", "anything", "nothing special", "nothing much", "not much",
    "kuch bhi", "kuch nahi", "pata nahi", "bas aise hi", "bas kaam chalta rehta hai",
    "ਕੁਝ ਵੀ", "ਪਤਾ ਨਹੀਂ",
}


def _business_description_heuristic(answer: str) -> SlotResult:
    """Offline fallback for validate_business_description: a keyword-presence check, not real
    language understanding. Rejects only answers that are purely filler/non-answers; accepts
    anything else, including business types the fixed keyword list doesn't anticipate - the same
    "don't block the whole advisor on an unrecognised noun" judgment call heuristic_parse already
    makes for the structured business_type question (see app.services.advisor)."""
    t = re.sub(r"[^\w\sऀ-ॿ਀-੿]", "", answer.strip().lower())
    if not t:
        return SlotResult(satisfied=False, reason="empty_answer (heuristic)")
    if t in _DESCRIPTION_FILLER_PHRASES:
        return SlotResult(satisfied=False, reason="filler_phrase (heuristic)")
    if len(t.split()) < 2:
        # A single bare word ("shop", "yes") rarely describes day-to-day business activity -
        # require at least a short phrase, same threshold heuristic_parse uses elsewhere.
        return SlotResult(satisfied=False, reason="too_short (heuristic)")
    return SlotResult(satisfied=True, value=answer.strip(), reason="accepted (heuristic)")


def validate_business_description(answer: str, lang: str = "en") -> SlotResult:
    """What does your business do day to day? An "open" slot: judged by Gemini when available
    (real language understanding, returns a short English extracted fact), falling back to a
    keyword-presence heuristic on any failure - Gemini unreachable, a timeout, malformed/
    inconsistent JSON, all treated identically (see llm.judge_slot's docstring)."""
    from app.adapters import llm

    if llm.is_available():
        question_text = "What does your business do day to day?"
        judged = llm.judge_slot(question_text, answer)
        if judged is not None:
            if judged["is_specific_enough"]:
                return SlotResult(satisfied=True, value=judged["extracted_value"], reason=f"{judged['reason']} (gemini)")
            return SlotResult(satisfied=False, reason=f"{judged['reason']} (gemini)")
        # judged is None: the call itself failed (unreachable/timeout/malformed/inconsistent) -
        # this is NOT the same as Gemini saying "not specific enough", so fall through to the
        # offline heuristic exactly as if Gemini had never been configured.

    return _business_description_heuristic(answer)


SLOTS = [
    Slot(
        id="business_description",
        kind="open",
        prompt_key="ask_business_description",
        validator=validate_business_description,
        max_retries=2,
        on_exhausted="skip",
    ),
    Slot(
        id="employee_count",
        kind="structured",
        prompt_key="ask_employee_count",
        validator=validate_employee_count,
        max_retries=2,
        on_exhausted="use_default",
        default_value=1,
    ),
    Slot(
        id="num_sites",
        kind="structured",
        prompt_key="ask_num_sites",
        validator=validate_num_sites,
        max_retries=1,
        on_exhausted="use_default",
        default_value=1,
    ),
    Slot(
        id="has_gstin",
        kind="structured",
        prompt_key="ask_has_gstin",
        validator=validate_has_gstin,
        max_retries=2,
        on_exhausted="skip",
    ),
]


# --- Retry loop / on_exhausted (Stage 3) ----------------------------------------------------------

@dataclass
class SlotTurnOutcome:
    """The result of feeding one more answer into one slot's retry loop."""
    satisfied: bool
    value: Any = None
    reason: str = ""
    exhausted: bool = False     # True once on_exhausted policy has been applied
    attempts: int = 0           # failed attempts so far, after this turn
    followup: Optional[str] = None   # narrower clarifying question to show next, if not satisfied


# Narrower follow-ups, keyed by slot id - deliberately NOT a repeat of the original question (see
# module docstring / task spec: "the follow-up must not just repeat the question verbatim"). These
# are the English originals; translation into the detected language reuses the existing
# advisor_i18n static table / llm.translate_text split (ARCHITECTURE.md's documented pattern),
# applied by the caller exactly like every other advisor string - not duplicated here.
_FOLLOWUP_MESSAGES: dict[str, list[str]] = {
    "employee_count": [
        "No problem - even a rough number helps, like '3' or '8-10'. About how many people work with you?",
        "Just your best guess is fine - a single number like '5' is enough to move on.",
    ],
    "num_sites": [
        "Roughly how many locations - just a number like '1', '2' or '5' is fine.",
        "Even a rough count works - how many separate locations, about?",
    ],
    "has_gstin": [
        "Just a yes or no works - do you have a GST registration number for this business?",
        "A simple 'yes' or 'no' is all that's needed here - do you have a GST number?",
    ],
    "business_description": [
        "In just a few words - what's the main thing your business sells or does day to day?",
        "For example: 'grocery shop', 'dental clinic', 'auto parts factory' - what's closest to yours?",
    ],
}


def generate_followup_message(slot: Slot, attempt_number: int) -> str:
    """The clarifying follow-up shown after a failed attempt - narrower than the original
    question, never a verbatim repeat. `attempt_number` is 1 for the first retry, 2 for the
    second, etc.; later attempts reuse the last (most concrete) variant available."""
    variants = _FOLLOWUP_MESSAGES.get(slot.id) or [f"Could you be a bit more specific about {slot.prompt_key}?"]
    idx = min(attempt_number - 1, len(variants) - 1)
    return variants[idx]


def handle_exhausted(slot: Slot) -> SlotResult:
    """Applies a slot's on_exhausted policy once its retries are used up. Never silently invents a
    customer-confirmed answer: `use_default` is tagged with reason "used_default" specifically so
    the caller can show it as an editable default on the quote screen rather than final data (per
    the task spec) - it is never returned as a plain, indistinguishable-from-real-answer result."""
    if slot.on_exhausted == "use_default":
        return SlotResult(satisfied=True, value=slot.default_value, reason="used_default")
    if slot.on_exhausted == "skip":
        return SlotResult(satisfied=False, reason="skipped_after_retries")
    if slot.on_exhausted == "escalate":
        return SlotResult(satisfied=False, reason="escalated")
    raise ValueError(f"unknown on_exhausted policy: {slot.on_exhausted!r}")


# Below this, a transcript is treated as too unreliable to even hand to the validator - same
# threshold whether the low number came from a genuine STT confidence score or (defensively) from
# a provider that reports one at all. Chrome's Web Speech API is well known to report a flat,
# uninformative confidence (often exactly 1.0 regardless of actual accuracy), which is exactly why
# the frontend's voice flow ALSO shows the owner the raw transcript for manual review/edit before
# it's ever submitted (see frontend/src/pages/customer/Advisor.tsx) - that review step is the
# primary defence against bad transcription today. This threshold exists for any input path that
# *does* report a trustworthy confidence (a server-side STT call, or a future one), so voice is
# never treated as a special case: it either produces a normal answer_text, or it doesn't produce
# one worth trusting at all, and that second case is indistinguishable from a vague typed answer.
MIN_VOICE_CONFIDENCE = 0.6


def evaluate_slot_turn(
    slot: Slot,
    answer_text: str,
    lang: str = "en",
    attempts_so_far: int = 0,
    transcript_confidence: Optional[float] = None,
) -> SlotTurnOutcome:
    """Single-turn equivalent of the spec's `ask_until_satisfied` loop body (see module docstring
    for why there's no blocking loop/session object here). Call this once per incoming message for
    whichever slot is currently pending, passing back `attempts_so_far` from the previous turn's
    `SlotTurnOutcome.attempts` (0 on the slot's very first question).

    `transcript_confidence` is the ONLY thing that distinguishes a voice-originated turn from a
    typed one - there is no separate voice code path. When it's provided and below
    `MIN_VOICE_CONFIDENCE`, or `answer_text` is empty/whitespace-only (a transcript that came back
    with nothing recognised), the slot's validator is skipped entirely and this turn is treated
    exactly like any other unsatisfying answer - same retry counting, same narrower follow-up, same
    exhaustion handling. Omit `transcript_confidence` (the default, None) for typed text, where no
    such signal exists.

    - Satisfied: returns immediately, attempts unchanged.
    - Not satisfied, retries remain: attempts incremented, `followup` set to the next narrower
      clarifying question - the caller asks this instead of repeating the original question.
    - Not satisfied, retries exhausted (this was the (max_retries + 1)-th failed attempt):
      `handle_exhausted(slot)` is applied and `exhausted=True` is set."""
    if transcript_confidence is not None and transcript_confidence < MIN_VOICE_CONFIDENCE:
        result = SlotResult(satisfied=False, reason="low_confidence_transcript")
    elif not answer_text or not answer_text.strip():
        result = SlotResult(satisfied=False, reason="empty_transcript")
    else:
        result = slot.validator(answer_text, lang)
    if result.satisfied:
        return SlotTurnOutcome(satisfied=True, value=result.value, reason=result.reason, attempts=attempts_so_far)

    new_attempts = attempts_so_far + 1
    if new_attempts > slot.max_retries:
        exhausted_result = handle_exhausted(slot)
        return SlotTurnOutcome(
            satisfied=exhausted_result.satisfied,
            value=exhausted_result.value,
            reason=exhausted_result.reason,
            exhausted=True,
            attempts=new_attempts,
        )

    return SlotTurnOutcome(
        satisfied=False,
        reason=result.reason,
        attempts=new_attempts,
        followup=generate_followup_message(slot, new_attempts),
    )
