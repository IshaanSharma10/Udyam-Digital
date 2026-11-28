"""Rule-based advisor: walks a fixed question order and maps answers to a core.engine.Profile.
Free text is understood two ways: the optional LLM adapter (app.adapters.llm) when GEMINI_API_KEY
is configured, and - always available, no network required - a small multilingual keyword
heuristic below, so the advisor still understands simple Hindi/Hinglish/Punjabi phrases offline."""
import hashlib
import re

from core.engine import Profile

BUSINESS_TYPE_TO_SEGMENT = {
    "shop": "micro",
    "clinic_office": "prof",
    "multi_chain": "multi",
    "factory": "mfg",
}

QUESTIONS = [
    {
        "key": "business_type",
        "text": "What kind of business are you running?",
        "type": "single",
        "options": [
            {"value": "shop", "label": "Shop"},
            {"value": "clinic_office", "label": "Clinic or office"},
            {"value": "multi_chain", "label": "Multi-site chain"},
            {"value": "factory", "label": "Factory"},
        ],
    },
    {
        "key": "employees",
        "text": "How many employees do you have?",
        "type": "number",
        "options": [
            {"value": "2", "label": "1-5"},
            {"value": "10", "label": "6-20"},
            {"value": "35", "label": "21-50"},
            {"value": "75", "label": "50+"},
        ],
    },
    {
        "key": "sites",
        "text": "How many sites or locations do you operate?",
        "type": "number",
        "options": [
            {"value": "1", "label": "1"},
            {"value": "2", "label": "2-3"},
            {"value": "5", "label": "4-6"},
            {"value": "10", "label": "7+"},
        ],
    },
    {
        "key": "city",
        "text": "Which city are you in, and what tier is it?",
        "type": "city",
        "options": [
            {"value": "Delhi|1", "label": "Metro (tier 1) - e.g. Delhi"},
            {"value": "Ludhiana|2", "label": "Smaller city (tier 2) - e.g. Ludhiana"},
        ],
    },
    {
        "key": "has_gstin",
        "text": "Do you have a GSTIN?",
        "type": "single",
        "options": [
            {"value": "y", "label": "Yes"},
            {"value": "n", "label": "No"},
        ],
    },
    {
        "key": "current_internet",
        "text": "What internet do you use today?",
        "type": "single",
        "options": [
            {"value": "none", "label": "None"},
            {"value": "mobile_data", "label": "Mobile data"},
            {"value": "broadband", "label": "DSL / broadband"},
            {"value": "fibre", "label": "Existing fibre"},
            {"value": "leased_line", "label": "Leased line"},
        ],
    },
    {
        "key": "needs",
        "text": "What do you need help with? (choose any)",
        "type": "multi",
        "options": [
            {"value": "billing", "label": "Billing & UPI"},
            {"value": "email", "label": "Business email & domain"},
            {"value": "security", "label": "Security & backup"},
            {"value": "whatsapp", "label": "WhatsApp customer support"},
            {"value": "cctv", "label": "CCTV"},
            {"value": "monitoring", "label": "Machine / uptime monitoring"},
        ],
    },
    {
        "key": "budget_inr",
        "text": "Do you have a monthly budget in mind (including GST)? You can skip this.",
        "type": "budget",
        "options": [
            {"value": "", "label": "Skip"},
            {"value": "4500", "label": "Around Rs 4,500/mo"},
            {"value": "10000", "label": "Around Rs 10,000/mo"},
            {"value": "25000", "label": "Around Rs 25,000/mo"},
        ],
    },
]

ORDER = [q["key"] for q in QUESTIONS]


YES_WORDS = {"yes", "y", "yeah", "yep", "sure", "haan", "han", "ha", "haanji", "ji haan", "हाँ", "हां", "हा", "ਹਾਂ"}
NO_WORDS = {"no", "n", "nope", "nahi", "nahin", "nhi", "nai", "ना", "नहीं", "ਨਹੀਂ", "ਨਈ"}
SKIP_WORDS = {"skip", "no budget", "koi budget nahi", "kuch nahi", "chhodo", "ਛੱਡੋ", "कोई बजट नहीं"}
BUSINESS_TYPE_KEYWORDS = {
    # "shop" is deliberately the broadest bucket: any single-location retail, food or personal-
    # service business that isn't an office/clinic, a multi-site chain or a factory belongs here
    # (restaurant, cafe, salon, bakery, grocery, ...) - it maps to the "micro" segment, the
    # catalogue's least restrictive one, so it's also the safe generic fallback below.
    "shop": [
        "shop", "store", "kirana", "dukaan", "dukan", "restaurant", "cafe", "coffee shop", "hotel",
        "dhaba", "salon", "parlour", "parlor", "bakery", "grocery", "retail", "boutique", "stall",
        "दुकान", "किराना", "रेस्टोरेंट", "ढाबा", "होटल", "सैलून", "बेकरी", "कैफे",
        "ਦੁਕਾਨ", "ਰੈਸਟੋਰੈਂਟ", "ਢਾਬਾ", "ਹੋਟਲ", "ਸੈਲੂਨ", "ਬੇਕਰੀ",
    ],
    "clinic_office": ["clinic", "office", "doctor", "hospital", "daftar", "consultancy", "agency", "law firm",
                       "क्लिनिक", "दफ्तर", "ऑफिस", "अस्पताल", "ਦਫ਼ਤਰ", "ਕਲੀਨਿਕ"],
    "multi_chain": ["chain", "branches", "multiple stores", "multi-site", "multi site", "franchise", "outlets",
                     "चेन", "शाखा", "फ्रैंचाइज़ी", "ਚੇਨ", "ਸ਼ਾਖਾ"],
    "factory": ["factory", "plant", "manufacturing", "karkhana", "workshop",
                "फैक्ट्री", "कारखाना", "ਫੈਕਟਰੀ"],
}
METRO_KEYWORDS = {"metro", "tier 1", "tier-1", "tier1", "bada shehar", "बड़ा शहर", "ਵੱਡਾ ਸ਼ਹਿਰ"}

# Unicode script ranges for each native script we offer a translation table for. Devanagari is
# shared by Hindi and Marathi, so it can't tell those two apart on script alone - it's treated as
# "hi" (the much more common case for this app's users), which is still far better than not
# detecting a language switch at all. A message in a Latin/Romanized script (English, or
# "Hinglish"-style typed Hindi/Punjabi) is intentionally NOT guessed here - the keyword lists above
# already handle simple Romanized yes/no/skip words inline without needing a language switch, and
# guessing wrong on Latin script would be worse than just not switching.
SCRIPT_RANGES = [
    ("hi", (0x0900, 0x097F)),   # Devanagari (Hindi/Marathi)
    ("pa", (0x0A00, 0x0A7F)),   # Gurmukhi (Punjabi)
    ("gu", (0x0A80, 0x0AFF)),   # Gujarati
    ("bn", (0x0980, 0x09FF)),   # Bengali
    ("ta", (0x0B80, 0x0BFF)),   # Tamil
    ("te", (0x0C00, 0x0C7F)),   # Telugu
    ("kn", (0x0C80, 0x0CFF)),   # Kannada
    ("ml", (0x0D00, 0x0D7F)),   # Malayalam
    ("or", (0x0B00, 0x0B7F)),   # Odia
]


def detect_language_by_script(text: str) -> str | None:
    """Deterministic, offline language detection by Unicode script - the fallback used whenever
    the Gemini adapter isn't configured/available or isn't confident. Only ever returns a code for
    text that actually contains a native Indian script (unambiguous); plain Latin-script text
    returns None rather than a guess, since English vs. Romanized Hindi/Punjabi can't be told apart
    reliably without a model."""
    counts: dict[str, int] = {}
    for ch in text:
        cp = ord(ch)
        for code, (lo, hi) in SCRIPT_RANGES:
            if lo <= cp <= hi:
                counts[code] = counts.get(code, 0) + 1
                break
    if not counts:
        return None
    return max(counts, key=counts.get)


def detect_language(text: str, current_lang: str) -> str | None:
    """Try the LLM adapter first (handles Romanized/Hinglish too), then the offline script
    heuristic. Returns a language code only when it's confident AND different from current_lang -
    the caller should never bother the user with a "detected" switch back to what's already
    showing."""
    from app.adapters import llm

    detected = None
    if llm.is_available():
        detected = llm.detect_language(text)
    if detected is None:
        detected = detect_language_by_script(text)
    if detected and detected != current_lang:
        return detected
    return None


def heuristic_parse(question: dict, text: str, strict: bool = False):
    """Keyword-based free-text understanding that needs no network call. Covers simple English,
    Hindi, Hinglish and Punjabi phrasing for the question types we ask. Returns a value usable for
    this question's key, or None if the text doesn't look like an answer to it at all.

    `strict=True` disables the broad "unrecognised business description -> shop" default below -
    the caller sets this whenever an LLM was actually available and already looked at the message
    and declined to answer (low confidence / not an answer at all), so a blind "2+ words -> shop"
    guess would silently override a model that correctly recognised the text as vague or
    off-topic (e.g. "main pagal hu"). That broad default is only safe as a last resort when no
    smarter check ran at all - i.e. the LLM wasn't configured/reachable in the first place."""
    t = text.strip().lower()
    if not t:
        return None
    key, qtype = question["key"], question["type"]

    if key == "business_type":
        for value, kws in BUSINESS_TYPE_KEYWORDS.items():
            if any(kw in t for kw in kws):
                return value
        # No keyword matched (e.g. a business type we didn't anticipate, like "bookstore" or
        # "tuition centre"). Rather than block the whole advisor on an unrecognised noun, treat any
        # real description as the broadest bucket ("shop" -> "micro", the catalogue's least
        # restrictive segment) instead of forcing a clarification loop. Only genuinely empty or
        # single-word non-answers fall through to a real clarification - and only when nothing
        # smarter (the LLM) already had a chance to judge the message and declined.
        if not strict and len(t.split()) >= 2:
            return "shop"
        return None

    if key == "has_gstin":
        if any(w in t for w in YES_WORDS):
            return "y"
        if any(w in t for w in NO_WORDS):
            return "n"
        return None

    if qtype in ("number",):
        m = re.search(r"\d+", t.replace(",", ""))
        return m.group(0) if m else None

    if qtype == "budget":
        if any(w in t for w in SKIP_WORDS):
            return ""
        m = re.search(r"\d+", t.replace(",", ""))
        return m.group(0) if m else None

    if key == "city":
        tier = "1" if any(w in t for w in METRO_KEYWORDS) else "2"
        name = text.strip().split(",")[0].split()[0] if text.strip() else "Unknown"
        return f"{name}|{tier}"

    if qtype == "single":
        for o in question["options"]:
            if o["value"].lower() in t or o["label"].lower() in t:
                return o["value"]
        return None

    if qtype == "multi":
        selected = [o["value"] for o in question["options"] if o["value"].lower() in t or o["label"].lower() in t]
        return selected or None

    return None


def fibre_feasible_for(city: str, city_tier: int) -> bool:
    """Simulated address feasibility check: deterministic pseudo-random by city name."""
    if city_tier <= 1:
        return True
    h = int(hashlib.sha256(city.encode()).hexdigest(), 16)
    return h % 5 != 0


def parse_freeform(question: dict, text: str, answers: dict):
    """Try the LLM adapter first (if GEMINI_API_KEY is configured), then the offline keyword
    heuristic. Returns (value, llm_used, understood)."""
    from app.adapters import llm

    llm_was_available = llm.is_available()
    if llm_was_available:
        result = llm.extract_answer(question, text, answers)
        if result is not None:
            return result["value"], True, True

    # If the LLM was available and already looked at this message (and declined - vague,
    # off-topic, or not an answer at all), don't let the offline heuristic's broad fallback
    # second-guess that with a loose keyword/word-count guess - see heuristic_parse's docstring.
    value = heuristic_parse(question, text, strict=llm_was_available)
    return value, False, value is not None


def next_question(answers: dict, skipped_keys: frozenset = frozenset()):
    """`skipped_keys` holds question keys whose slot was deliberately skipped (the slot-validation
    layer's on_exhausted="skip"/"escalate" outcome - see app.api.advisor) rather than answered;
    the engine's own existing default for that field (see build_profile below) is used instead,
    exactly as if the question had never been asked."""
    for q in QUESTIONS:
        if q["key"] in skipped_keys:
            continue
        if q["key"] not in answers or answers[q["key"]] in (None, ""):
            if q["key"] == "budget_inr" and "budget_inr" in answers:
                continue
            return {"done": False, "question": q}
    profile, meta = build_profile(answers)
    return {"done": True, "profile": profile.__dict__, "meta": meta}


def _safe_int(value, default):
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return default


def _safe_float(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def build_profile(answers: dict):
    business_type = answers.get("business_type", "clinic_office")
    segment = BUSINESS_TYPE_TO_SEGMENT.get(business_type, "prof")
    # Every business has at least its owner, who counts as 1 for the catalogue's min_employees
    # rules - "0" is a reasonable thing for a sole owner to type, but must not zero out the bundle.
    employees = max(1, _safe_int(answers.get("employees"), 5))
    sites = max(1, _safe_int(answers.get("sites"), 1))
    city_raw = answers.get("city") or "Delhi|1"
    if "|" in str(city_raw):
        city, tier = str(city_raw).split("|", 1)
        city_tier = _safe_int(tier, 1)
    else:
        city, city_tier = str(city_raw), 1
    has_gstin = str(answers.get("has_gstin", "y")).lower().startswith("y")
    budget_inr = _safe_float(answers.get("budget_inr")) or None
    fibre_feasible = fibre_feasible_for(city, city_tier)
    devices = 10 if segment == "mfg" else 0
    profile = Profile(
        business_type=business_type,
        segment=segment,
        employees=employees,
        sites=sites,
        city=city,
        city_tier=city_tier,
        has_gstin=has_gstin,
        budget_inr=budget_inr,
        fibre_feasible=fibre_feasible,
        devices=devices,
    )
    meta = {
        "current_internet": answers.get("current_internet"),
        "needs": answers.get("needs"),
        "fibre_feasible": fibre_feasible,
    }
    return profile, meta
