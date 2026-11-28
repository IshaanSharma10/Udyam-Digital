# Architecture

This is a structural reference: what each piece is, how a request flows through it, and why the
boundaries are drawn where they are. `README.md` covers what's built and how to run it;
`DECISIONS.md` is the running log of specific choices and trade-offs. This document is the map
between them.

## The one rule everything else follows

**`backend/core/` (`engine.py`, `kyc.py`, `insights.py`) is untouched, tested logic, and it is the
only place a price, an eligibility decision, or a KYC verdict is ever computed.** Every layer above
it — services, API routes, the GenAI advisor, the frontend — reads what `core/` produced; none of
them recompute or override it. Where a GenAI model is involved (the advisor's free-text
understanding, slot validation, quote explanations, translations, language detection), its output
is validated against `core/`'s own numbers or the question's own allowed values before being
trusted, and silently falls back to a deterministic path if it doesn't pass. That single rule is
why features like "One Number, Full Story," the slot-validated advisor, or the multi-language UI
could all be added without ever touching `core/`.

## System overview

```
┌─────────────────────────────┐        HTTP/JSON        ┌──────────────────────────────┐
│  Frontend (React + Vite)    │ ───────────────────────▶ │  Backend (FastAPI)           │
│  customer journey + staff   │ ◀─────────────────────── │  app/api → app/services       │
└─────────────────────────────┘                          └──────────────┬───────────────┘
                                                                          │
                                   ┌──────────────────────────────────────┼───────────────────────┐
                                   ▼                                      ▼                        ▼
                         ┌──────────────────┐                  ┌──────────────────┐      ┌──────────────────┐
                         │ backend/core/     │                  │ SQLite (udyam.db) │      │ Gemini (optional) │
                         │ engine / kyc /     │                  │ consents, orders, │      │ LLM adapter       │
                         │ insights           │                  │ events            │      │ app/adapters/llm  │
                         │ (pricing, OCR,     │                  └──────────────────┘      └──────────────────┘
                         │  eligibility -     │
                         │  pure, unmodified) │
                         └──────────────────┘
                                   ▲
                                   │
                         ┌──────────────────┐
                         │ data/*.csv         │   product catalogue, synthetic smb_leads,
                         │ kyc_documents/*.png│   mock GST/Udyam registries, specimen KYC docs
                         └──────────────────┘
```

## Backend: three layers

`backend/app/api/*.py` → `backend/app/services/*.py` → `backend/core/*.py`

- **`app/api/`** — FastAPI routers, one file per domain: `advisor.py`, `quote.py`, `consent.py`,
  `kyc.py`, `orders.py`, `staff.py`, `full_story.py`, `public.py`. Routes validate the request shape
  (`app/schemas.py`, Pydantic), call a service function, and return its result. No business logic
  lives here.
- **`app/services/`** — the orchestration layer: `advisor.py` (question loop + offline heuristics),
  `advisor_slots.py` (slot validation - see below), `advisor_i18n.py` (static translations),
  `quotes.py`, `consents.py`, `orders.py`, `kyc_service.py`, `full_story.py`, `emi.py`,
  `seasonal.py`, `insights_service.py`, `leads_service.py`, `simulate.py`, `masking.py`. Turns
  API-shaped requests into calls against `core/`, holds the small amount of state the demo needs,
  and composes `core/` output with things `core/` doesn't know about (translation, masking,
  retention offers, installment splits).
- **`app/adapters/llm.py`** — the single Gemini integration point (see "GenAI" section below). No
  other file calls Gemini directly.
- **`backend/core/`** — the engine, copied in unmodified. `engine.py` is pricing/eligibility/bundle
  construction (pure Python + pandas, no I/O beyond reading the catalogue CSV once, and reading
  `TODAY` from an env var with a frozen `2026-07-15` fallback — see "Dates" below). `kyc.py` is
  OCR + registry lookups + cross-document checks. `insights.py` reproduces the analytics deck's
  numbers from `smb_leads.csv`. Nothing outside `core/` is allowed to import pandas-free shortcuts
  around it — every price shown anywhere in the app traces back to `engine.price_position` /
  `build_bundle`.

Three app-wide pieces wrap every request in `app/main.py`:
- **CORS**, restricted to the Vite dev origin plus whatever `ALLOWED_ORIGINS` names in production.
- **A rate-limit middleware** — a simple per-IP sliding window (300 requests/60s), exempting
  Starlette's `TestClient` (host `"testclient"`) so the test suite is unaffected.
- **A masking middleware** that runs on every JSON response and redacts any GSTIN/Udyam-shaped
  string it finds (`app/services/masking.py`) — defense in depth, independent of whichever route
  produced the data, so a new endpoint can't accidentally leak an unmasked registry number.
- **A generic exception handler** — any unhandled exception is logged server-side only (full
  traceback, to `app/errors.log`) and the client gets a generic message plus a short `error_id` to
  quote when reporting it, never the exception text itself.

### Security

- **Staff routes** (`app/security.py`) are behind HTTP Basic auth (`STAFF_USERNAME`/
  `STAFF_PASSWORD` env vars, constant-time comparison via `secrets.compare_digest`). The frontend
  stores entered credentials in `sessionStorage` (`frontend/src/api/staffAuth.ts`) and attaches them
  automatically to any `/api/staff/*` request.
- **`/api/public/stats`** is a deliberately narrow, unauthenticated endpoint exposing only four
  aggregate numbers for the landing page — added specifically so locking down the full
  `/api/staff/insights` payload didn't also silently break the public stats bar.
- GST/Udyam numbers are masked in every API response (see above), never logged in full, and never
  sent to Gemini unmasked (`app/services/masking.py` is applied before any LLM call that might see
  owner-provided text containing one).

### Data stores

- **SQLite (`backend/udyam.db`)** — `consents`, `orders`, `events` (see `app/store.py`). Orders
  carry a pre-activation `stage` (`Placed → KYC verified → Site survey → Installation →
  Activation`), a post-activation `status` (`Active / Paused / Cancelled`), and columns for the
  setup-fee EMI plan, add-site mutations, seasonal boosts, and the owning business's `gstin` (see
  "Recent features" below) — all added as additive `ALTER TABLE` migrations guarded by a
  `PRAGMA table_info` check, so an existing `udyam.db` from before a feature keeps working.
- **In-memory quote store (`app/services/quotes.py`)** — `quote_id → quote dict` and
  `quote_id → Profile`, built when a quote is requested. Intentionally not persisted: a quote is a
  priced draft, not a commitment, and once an order is placed the full quote is snapshotted into the
  order's `quote_json` column, which *is* durable (this is also what lets the Business Dashboard
  show a customer's own historical quote from any browser session, not just the one that placed it).
- **CSV data (`backend/data/`)** — the product catalogue, synthetic `smb_leads.csv` (segment
  medians, peer insights, staff analytics), and the mock GST/Udyam registries. Read-only, loaded
  once and cached per-process.
- **KYC uploads** — written to a per-consent folder only for the duration of verification, then
  deleted (`kyc_service.forget_uploads`, called once an order is placed). The combined verdict is
  computed by the real `core.kyc.validate_applicant()` against those files — not a separate, weaker
  per-document check — and is idempotent.

### Dates: a frozen clock, deliberately

`core.engine.TODAY` reads an env var with a hardcoded fallback: `TODAY = dt.date.fromisoformat(
os.getenv("TODAY", "2026-07-15"))`. **The app is run without ever setting `TODAY`**, so every
date-sensitive calculation (install-day countdowns, activation dates, address-proof/ID staleness
checks) is computed against that one frozen date, every time, forever. This was switched to track
the real calendar date earlier in the project and switched back after it caused the same class of
bug twice: a few KYC specimens have a fixed, authored document date baked into their image, and a
moving `TODAY` eventually pushed them past `core.kyc`'s 90-day staleness limit, silently breaking
the "pick a specimen, re-run live, watch it pass" demo path. Tests (`conftest.py`) never set
`TODAY` either, for the same determinism reason.

`scripts/refresh_specimen_address_proofs.py` keeps the 12 KYC specimens' address-proof bill dates
aligned to whatever `TODAY` currently resolves to (currently `2026-06-15`, 30 days before the
frozen date) and is re-run manually whenever that frozen date is ever changed. Its
`ensure_specimens_fresh()` function also runs automatically on every backend startup
(`app/main.py`) as a no-op-when-already-fresh safety net, in case `TODAY` tracking the real date is
ever turned back on.

## Frontend: journey-driven, not page-driven

`frontend/src/journey/JourneyContext.tsx` is the single source of client-side state (profile,
quote, consent id, KYC results, order id, chosen language, GSTIN), persisted to `sessionStorage` so
a reload doesn't lose progress. Pages never fetch into local-only state that another page can't
see; they read and write through this context. Setters use functional updates so that calling
several setters synchronously in one handler doesn't have one overwrite the other with a stale
snapshot.

The one exception to "persist everything indefinitely": KYC results are stamped with
`kycCheckedAt` and expire after 30 minutes on reload (`KYC_TTL_MS`). A couple of `core.kyc`'s own
checks are genuinely time-sensitive (address-proof/ID expiry), so their verdict can silently go
stale purely from real wall-clock time passing while a browser tab stays open across a long
development/demo session — expiring just that slice of persisted state avoids resurfacing a
meaningless old rejection, without discarding the answers/quote/profile, which never go stale.

- **Customer journey** (`pages/customer/`): `Start → Advisor → Quote → ConsentKyc → Checkout →
  Tracker`, plus `FullStory` (collapses the advisor into a single GST-number lookup) and
  `BusinessLogin`/`BusinessDashboard` (GSTIN-based login into a dashboard of that business's own
  past orders — see "Recent features").
- **Staff suite** (`pages/staff/`): `BackOffice` (stalled leads), `InsightsPage` (the analytics
  deck), `Simulator` (what-if sliders), `PausedOrders` (retention-flow ops view) — read-only
  analytics/ops views, no customer PII flows here beyond what's already masked.
- **`api/endpoints.ts`** is the only place that calls `fetch`; every page goes through it, so a
  backend contract change has exactly one call site to update per endpoint.

## GenAI: Gemini as an optional enhancement, never a dependency

`app/adapters/llm.py` is the only file that calls Gemini (`GEMINI_API_KEY` / `GEMINI_MODEL` env
vars, default `gemini-3.5-flash-lite` — chosen after live-testing showed it to be the most reliably
available model for this key, where several newer-numbered models were either decommissioned or
returning `503 overloaded`). Five functions, all guarded the same way — parse the model's JSON
output, validate it, and return `None` on *any* failure (unreachable, timeout, bad JSON, missing
field, or internally inconsistent), which every caller treats identically to "Gemini isn't
configured at all," falling back to a deterministic path:

- **`extract_answer`** — maps free text onto the advisor's current question. Requires a
  self-reported `confidence`; "low" is rejected even if the value would otherwise parse as valid,
  so a vague/off-topic message (e.g. "main pagal hu") can't be silently guessed into an answer.
- **`judge_slot`** — the "open" slot's free-text judge (see "Slot-validated advisor" below):
  judges specificity, extracts a short English fact, and detects the message's language, all in one
  call. Rejects its own output if `is_specific_enough: true` but `extracted_value` is null — an
  internally inconsistent response is treated as a failed call, not a negative judgment.
- **`detect_language`** — per-message language detection (not just once at conversation start), so
  an owner can start in English and switch to Hindi mid-way and have the advisor follow them.
  Falls back to `detect_language_by_script` (a deterministic Unicode-script-range check, zero
  network) when Gemini is unavailable or unsure.
- **`explain_bundle`** — a plain-language quote explanation. Validated against the quote's own
  item names and figures (`_validate_explanation`) before being trusted; a template sentence is the
  fallback.
- **`translate_question` / `translate_text`** — dynamic-content translation only (see below);
  `translate_text` additionally verifies every digit sequence from the original still appears
  unchanged in the translation, so a mistranslation can shift wording but never a number.

**Static-first translation split**: the advisor's question bank is small and fixed (8 questions),
so its translations are a hand-authored static table (`app/services/advisor_i18n.py`) across 10
languages — reliable, instant, offline, tried first. Gemini is the fallback only for a language not
yet in that table, and the *only* path for genuinely dynamic text (the quote explanation, a slot's
clarifying follow-up). The frontend mirrors this split (`i18n/advisorUi.ts` for static UI chrome
vs. server-translated question content).

## Slot-validated advisor (`app/services/advisor_slots.py`)

A later addition on top of the original fixed-question-order advisor: three of the eight
questions (`employees`, `sites`, `has_gstin`) are now validated before the answer is accepted,
instead of advancing on whatever free text came back.

- **`Slot`** declares a question's validation strategy (`structured` or `open`), retry budget
  (`max_retries`), and what happens once retries are exhausted (`on_exhausted`:
  `use_default` / `skip` / `escalate`).
- **Structured slots** (`employee_count`, `num_sites`, `has_gstin`) are validated with pure,
  offline code — no network, instant: `extract_number_or_range` resolves a plain number, a range
  (lower bound used), or a number word in English/Hindi/Punjabi, and rejects a deny-list of vague
  quantity phrases ("not too many," "a handful," "depends on the season") unless a real number is
  also present.
- **The one declared `open` slot** (`business_description`) is judged by Gemini's `judge_slot`,
  falling back to a keyword-presence/filler-phrase heuristic on any failure.
- **`evaluate_slot_turn`** is the single-turn equivalent of a retry loop: this app's advisor is a
  stateless request/response API (no server-held session to block inside while waiting for the
  next message), so the retry *count* round-trips between client and server exactly the way
  `answers` already does — not a blocking `async` loop or a session object.
- **Voice input was removed from the Advisor UI** (the Web Speech API mic button, interim
  transcript, and review-before-send box) — typed free text is the only input path now.
  `evaluate_slot_turn` still accepts an optional `transcript_confidence` parameter (below a
  threshold, or an empty transcript, the slot's validator is skipped and the turn is treated
  exactly like a vague typed answer) — this is dead code from the frontend's perspective today,
  kept only because it's generic, already tested, and harmless if some future input path (a
  server-side STT call, say) ever wants to report a confidence score again.
- **Live wiring** (`app/api/advisor.py`): only the three questions above go through this
  retry/follow-up/exhaustion pipeline; `business_type`, `city`, `current_internet`, `needs`, and
  `budget_inr` still use the original `parse_freeform` (Gemini `extract_answer` + offline
  `heuristic_parse`) path, since no `Slot` is declared for them.

## Recent customer-facing features

- **Setup-fee EMI (`app/services/emi.py`)** — splits a quote's one-time setup fee (never the
  recurring monthly charge) into 1/3/6 equal 0%-interest installments, pure division of
  `core.engine`'s own `setup_total`. Only offered once `setup_total >= MIN_SETUP_FOR_EMI` (Rs 5,000)
  — below that, a split isn't a real cash-flow problem, so only "pay upfront" is offered, enforced
  both where options are listed (`emi_options`) and again in `create_order` (never trusts a
  client-submitted `setup_emi_months` alone).
- **Add-a-site (`orders.py`'s `preview_add_site`/`apply_add_site`)** — lets a multi-site "Chain
  Connect" order add another location, re-priced via the exact same `quotes_service._reprice` the
  Quote page's own item-removal control uses. Gated to `template == "Chain Connect"` specifically
  (not inferred structurally, which would incorrectly match single-site templates too).
- **Pre-activation bill-shock message** — an order event is logged automatically the moment an
  order reaches the "Installation" stage, stating the real first bill total the engine already
  computed, so the number is never a surprise at activation.
- **Business Dashboard (`BusinessLogin`/`BusinessDashboard`, `orders_for_gstin`)** — a GSTIN acts as
  the organization's identity: logging in with a GSTIN (+ demo OTP) shows every order ever placed
  under that normalized GSTIN, each with its own stage/EMI progress, by reading the order's own
  durable `quote_json` snapshot — not a re-fetched, possibly-different quote. This is also why
  `Tracker.tsx` falls back to `order?.quote` when no in-session `state.quote` exists: the dashboard
  can deep-link into a tracker page in a browser session that never ran the original advisor flow.
- **KYC specimen picker, hidden by default** — the "Try a specimen (cached results)" demo tool on
  the KYC page is now behind a "Demo tools" toggle (off by default, persisted per-session), so a
  judge evaluating the live flow doesn't see a shortcut to fake data before they ask for it.

## Testing

- **Backend** (`backend/tests/`, pytest, 111 tests): pricing/eligibility totals, KYC verdicts
  against both the specimen cache and synthetic documents engineered to prove no specimen ID is
  special-cased, the order lifecycle (pause/resume/cancel/downgrade, add-site, EMI, bill-shock,
  GSTIN linkage), masking, advisor edge cases (contradictory/vague/Hinglish/Punjabi input, a
  prompt-injection attempt), the slot-validation layer (structured validators across three
  languages, the Gemini judge call mocked for both reachable and unreachable/malformed cases, every
  `on_exhausted` policy, voice-confidence equivalence), and the full-story flow across
  active/cancelled/invalid/not-found GSTINs.
- **Frontend** (`frontend/e2e/`, Playwright): the full customer journey and both full-story
  outcomes, run against the real backend (not mocked), so a contract break between frontend and
  backend fails a test rather than shipping silently.

## Known limitations (by design, for a prototype)

- SQLite + in-memory quote cache means this runs as a single process; a horizontally-scaled
  deployment would need the quote store moved into the same durable store as orders (already mostly
  done — the order's `quote_json` snapshot is durable; only the pre-order draft quote is not).
- The Gemini-backed LLM is an optional enhancement everywhere it appears, never a dependency —
  every code path that touches it has a deterministic fallback that's exercised by the test suite
  with `GEMINI_API_KEY` deliberately unset (`conftest.py`).
- Only three of the advisor's eight questions are slot-validated with a retry/follow-up loop; the
  rest still use the original single-pass free-text understanding.
- Payment, e-signature, OTP, and installation progress are explicitly simulated and labelled as such
  in the UI; pricing, eligibility, and KYC verdicts never are.
