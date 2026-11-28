# Decisions and mismatches

## Backend structure
- Copied `engine.py`, `kyc.py`, `insights.py` unchanged into `backend/core/`, except the two
  `from X import ...` lines were changed to relative imports (`from .engine import ...`) so the
  files work as a package. No calculation, threshold, price or verdict logic was touched.
- `DATA_DIR` (read by `engine.py` from the `DATA_DIR` env var) is set to an absolute path to
  `backend/data` in `backend/app/main.py` and `backend/conftest.py`, before any core module is
  imported, so the app and tests work regardless of the process's current directory.

## Advisor
- The advisor is a stateless endpoint: the client holds the answers-so-far and resends them each
  call. Question order follows the spec exactly. `needs` and `current_internet` are collected and
  returned in `meta` for display, but the rules engine's `Profile` has no field for them, so they
  do not change pricing or eligibility - only `business_type`→`segment`, `employees`, `sites`,
  `city`/`city_tier`, `has_gstin` and `budget_inr` do.
- Address/fibre feasibility is simulated (labelled as such in the UI): tier-1 cities are always
  feasible; tier-2+ cities get a deterministic pseudo-random result seeded on the city name, so
  the same city always gets the same answer. This feeds `Profile.fibre_feasible`, which the real
  engine logic then uses to swap in AirFiber (P04) when infeasible.

## KYC
- `/api/kyc/upload` is a single-document check (OCR + GSTIN/Udyam registry lookup where
  applicable), not the full four-document cross-check that `core.kyc.validate_applicant` does
  (that function needs all four files on disk at once). Cross-document checks (name consistency
  across documents, signatory vs proprietor, bill staleness) only run in the specimen flow
  (`/api/kyc/specimen/{id}`), which replays a cache built once with the existing harness
  (`core.kyc.validate_applicant`) against the real specimen folder. This matches the spec's
  requirement that specimens be cached and single uploads be checked live.
- An "application" for KYC purposes is identified by its `consent_id` - there is no separate
  application id in the spec, and consent must already exist before any upload, so reusing it as
  the grouping key avoids introducing new state. `/api/kyc/verdict` combines all documents
  uploaded so far under that consent_id (PASS < NEEDS REVIEW < REJECT, worst wins).

## Staff simulator
- `core.insights.impact(rec, cost_cut)` only exposes one combined recovery multiplier. To offer
  the six independent sliders the spec asks for (contact, visits, quote, price, paperwork,
  install_and_payment) plus a cost-per-lead reduction, `backend/app/services/simulate.py`
  reimplements the same funnel formula with the same fixed base drop-off counts (1124, 827, 385,
  621, 273, 179) as separate parameters, rather than editing `core/insights.py`. With all rates at
  their spec defaults this reproduces `impact(1.0, 0.25)` exactly (576 customers, 11.5%, ~Rs 7,214
  per customer); halving only the six recovery rates (keeping the cost-per-lead cut at its
  default) reproduces `impact(0.5, 0.25)` exactly (463 customers, 9.3%, ~Rs 8,967 per customer).
- "Added monthly revenue" is computed as (simulated activations - baseline 368 activations) times
  the average monthly bundle value among activated leads in `smb_leads.csv`.

## Staff leads
- "Stalled leads" are dropped leads whose `drop_reason` is one of the eleven reasons
  `core.insights.insights()` already treats as fixable. Each reason maps to a fixed
  (next_action, owner) pair, owner being one of `field`, `inside sales`, `partner`.

## Quote page "add-on switches"
`build_bundle` is template-driven per segment (Office Pro / Chain Connect / Dukaan Starter / Plant
Connect) and only varies by profile fields and a budget-driven drop order - it has no concept of
toggling an arbitrary extra product into an existing bundle. The spec's "add-on switches ... call
`/api/quote` again and animate the new total" is implemented as a monthly-budget field on the quote
page: changing it re-calls `/api/quote` with an updated `budget_inr` and the new total animates in,
which exercises the real drop-for-budget logic rather than a fabricated toggle.

## GenAI advisor, voice, WhatsApp view (stretch round)
- `engine.py`, `kyc.py` and `insights.py` were not touched at all in this round. The LLM adapter
  (`backend/app/adapters/llm.py`) only ever (a) maps free text onto one `Profile` field, validated
  to be one of that question's allowed values before being trusted, or (b) writes an explanation
  whose every number is checked against the quote's own figures and rejected (falling back to a
  template sentence) if anything doesn't match. Neither path can change a price or a verdict.
- Reachability is a cached (10s) 1.5s-timeout check against `OLLAMA_URL`. In this dev environment
  Ollama is not installed/running, so every advisor call here took the automatic offline path -
  this is the spec's required fallback behaviour, not a missing feature.
- Offline free-text understanding is **not** limited to "fall back and ask again": a small
  multilingual keyword heuristic (`heuristic_parse` in `backend/app/services/advisor.py`) handles
  simple English/Hindi/Hinglish/Punjabi phrasing (business type, yes/no, numbers, city tier) with
  no network call at all, so the advisor understands basic free text even with the LLM off. Only
  genuinely unclear input (e.g. "give me a discount") falls through to a clarification re-prompt.
- `/api/advisor/next` now echoes back the merged `answers` dict on every call. The frontend treats
  this as the source of truth and resyncs its local state from it - this also fixed a subtle bug
  where two state-setters called back-to-back in one handler (`setProfile` then `setQuote` on the
  Start page's "See this plan") were silently overwriting each other via a stale closure; both now
  go through `JourneyContext`'s functional `setState` updates instead.
- Hindi/Punjabi UI translation (`translate_question`) only ever translates display text and option
  *labels*, never option *values* - the engine only ever sees the original English-coded values, so
  a mistranslation can change what the owner reads, never what gets priced. Without Ollama running,
  the advisor shows the question in English with a small "showing English" note rather than failing.
- Voice input uses the browser's `SpeechRecognition` API directly (en-IN/hi-IN/pa-IN); there is no
  server-side speech component. If the browser doesn't support it, the mic button disables itself
  and typed text remains the only path - already a requirement for every question type.

## LLM advisor: validation gap found and fixed once Ollama was actually running
With Ollama (`llama3.2:1b`) installed and tested live, `extract_answer` initially only checked
that the model's `value` was non-empty - not that it was actually one of the question's valid
option codes. The model confidently mapped "I run a small clinic" to `"shop"` instead of
`"clinic_office"` (a real reasoning error from a 1B model, not a parsing bug), which would have
gone straight into the `Profile` unvalidated. Fixed with `_validate_answer()`: for `single`/`multi`
questions the value must be one of that question's own option codes; for `number`/`budget` it must
parse as a number; anything else is rejected and falls back to the offline keyword heuristic
(which got "clinic" right immediately). Also added the option labels (not just codes) and a
one-shot example to the prompt, which measurably improved the model's accuracy on this test case.
Tests (`backend/tests/test_advisor_scenarios.py`) were also pinned to always exercise the offline
path (`conftest.py` points `OLLAMA_URL` at a dead port) regardless of whether the machine running
them happens to have Ollama up - otherwise the suite's `llm_used is False` assertions would flip
nondeterministically with the developer's local setup.

## Curated plans: remove/add-back optional items
The original advisor had a "needs" question that didn't actually affect the bundle - every
template is a fixed list in `core.engine.TEMPLATES`, so no per-customer selection was possible
there. Rather than invent pricing logic outside the engine, `/api/quote/customize` lets the
customer remove or re-add only the items each template's own author already marked optional (its
`drop_order`, the same list the engine uses for budget-driven trimming) - core items can't be
removed this way. Removing an item re-prices every remaining item with `core.engine.price_position`
itself (the exact function the engine uses), then re-sums the same way `build_bundle` does; no
price here is invented, only bundle membership is decided outside the engine. The advisor's
"needs" answers now set a sensible *default* (an item matching an unchecked need starts removed,
still visible under "Removed from your plan" with "Add back") via `NEEDS_MAP` in `Quote.tsx` - a
presentation-layer mapping, not a pricing rule, and only for the 6 optional items that have an
obvious need (WhatsApp, security×3, CCTV, email); the rest default to included since we have no
signal either way.

## One Number, Full Story
- `core.engine`, `core.kyc` and `core.insights` are untouched. `/api/full-story` (`backend/app/
  services/full_story.py`) only ever (a) calls `core.kyc`'s existing format/checksum/registry
  functions, (b) builds a `Profile` from the registry record plus aggregates over
  `smb_leads.csv`, and (c) calls the exact same `app.services.quotes.make_quote` the regular quote
  flow uses - so panel 4's bundle is byte-for-byte what `/api/quote` would return for that profile
  (covered by `test_bundle_price_matches_build_bundle_for_same_profile`), and its remove/add-back
  controls reuse `/api/quote/customize` unchanged.
- **City parsing**: `principal_place_of_business` is a free-text address ("Shop/Unit N, Area,
  City, State - PIN"); city is the second-to-last comma-separated segment. This is a format
  assumption about the mock registry's generator, not a parser that would survive a real GSTIN
  database's address formats.
- **Segment inference**: implemented exactly as specified (constitution + trade-name keywords),
  except the "multi_chain ... + multiple known locations" clause - a single GSTIN record has no
  way to express "multiple locations" (one registry row is one registration), so `multi` is
  inferred from constitution + keyword alone (chain/restaurant/retail on an LLP/Pvt Ltd). Flagged
  here rather than silently dropped.
- **Employees/sites**: segment median from `smb_leads.csv`, exactly as specified. `sites` isn't
  mentioned in the spec but Office Pro/Chain Connect/Plant Connect templates all read `p.sites`, so
  it's inferred the same way (segment median) rather than left at a silent default of 1, which
  would have been wrong for every `multi` business (median 8 sites, not 1).
- **Digital readiness scoring**: the "current state" numbers the spec gives (mobile hotspot = 4
  connectivity, personal Gmail = 3 communication, no security = 0, manual billing = 2 operations,
  has GST = 15 compliance) are fixed baseline assumptions, not formulas - `smb_leads.csv` has no
  communication/security/operations columns to derive them from, only `current_internet` varies by
  segment. So connectivity is the only current-state category actually read from data (a lookup
  table covering all five `current_internet` values the dataset has, anchored to the spec's
  "mobile hotspot = 4"); the other four are the spec's literal constants. "Each product in the
  bundle adds to its category" is implemented via the catalogue's own `category` column (mapped to
  the five readiness categories, +6 per distinct product, capped at 20) plus a compliance bonus
  specifically for P19 (GST-ready billing), since that's the one product that visibly improves GST
  compliance posture.
- **Peer insights**: "top 5 products" counts each product once per matching *activated* lead
  (not summed by quantity), matching the "X out of Y businesses chose" framing - a business either
  bought a product or didn't, regardless of how many units.
- **KYC prefill (panel 5)**: shows the pre-filled fields and needed documents as a summary, then
  "Continue to KYC" hands the inferred profile and bundle into the existing journey/quote flow and
  navigates to the real `/kyc` page (consent + live upload + specimens) rather than re-implementing
  upload widgets a second time inside this page.
- **Cancelled/suspended**: the backend still computes all eight steps for a cancelled/suspended
  GSTIN (per spec, "continue with the remaining panels" refers to the *backend* response); the
  *frontend* only renders panel 1 plus the status/fallback card, per the frontend spec's explicit
  instruction for the cancelled case (extended the same way to suspended, since both mean "can't be
  used for KYC right now").

## Full-story "always the same plan" and KYC re-upload fixes
- `infer_segment`'s keyword lists were a literal transcription of the spec's representative
  sample ("shop/store/kirana/salon/pharmacy", etc.). Checked against the mock registry's actual
  fictional trade names (Stationers, Hardware, Opticals, Design Studio, Realty, Diagnostics, ...),
  ~90% matched nothing and fell to the "prof" default - so nearly every GSTIN produced the same
  Office Pro bundle. Broadened all four keyword lists to cover the dataset's actual vocabulary
  (documented inline in `full_story.py`).
- Separately, `employees`/`sites` were the segment's flat median - every business in the *same*
  segment (even after the keyword fix) still got the identical employee/site count and therefore
  byte-identical pricing. Replaced with `_segment_size_estimate`: a real row sampled from that
  segment's actual leads, chosen deterministically by hashing the GSTIN (same GSTIN -> same
  result, different GSTINs -> realistically different sizes) - still "inferred from
  smb_leads.csv" per spec, just sampling the segment's real distribution instead of its midpoint.
- KYC screen: a document slot had no way to be re-uploaded once it reached "done" or "error" -
  the upload control only rendered for the initial "empty" state. Added a "Replace"/"Try again"
  control to both states; replacing a document clears any already-computed overall verdict (it
  was computed from the old file) so "Continue to checkout" correctly re-disables until the
  verdict is recomputed against the new upload.

## No mismatches
All four package totals, the KYC specimen verdicts, the funnel number (368/5,000), and both
simulator reference points reproduced exactly against section 6 of the spec - no deck-number
mismatches to report.
