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
understanding, quote explanations, translations), its output is validated against `core/`'s own
numbers before being trusted, and silently falls back to a deterministic path if it doesn't pass.
That single rule is why features like "One Number, Full Story" or the multi-language advisor could
be added without ever touching `core/`.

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
                         │ backend/core/     │                  │ SQLite (udyam.db) │      │ Ollama (optional) │
                         │ engine / kyc /     │                  │ consents, orders, │      │ local LLM adapter │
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

- **`app/api/`** — FastAPI routers. One file per domain: `advisor.py`, `quote.py`, `consent.py`,
  `kyc.py`, `orders.py`, `staff.py`, `full_story.py`. Routes validate the request shape
  (`app/schemas.py`, Pydantic), call a service function, and return its result. No business logic
  lives here.
- **`app/services/`** — the orchestration layer. Turns API-shaped requests into calls against
  `core/`, holds the small amount of state the demo needs (quotes, orders, consents), and composes
  `core/` output with things `core/` doesn't know about (translation, masking, retention offers).
- **`backend/core/`** — the engine, copied in unmodified. `engine.py` is pricing/eligibility/bundle
  construction (pure Python + pandas, no I/O beyond reading the catalogue CSV once). `kyc.py` is
  OCR + registry lookups + cross-document checks. `insights.py` reproduces the analytics deck's
  numbers from `smb_leads.csv`. Nothing outside `core/` is allowed to import pandas-free shortcuts
  around it — every price shown anywhere in the app traces back to `engine.price_position` /
  `build_bundle`.

Two app-wide pieces wrap every request in `app/main.py`:
- **CORS** restricted to the Vite dev origin.
- **A masking middleware** that runs on every JSON response and redacts any GSTIN/Udyam-shaped
  string it finds (`app/services/masking.py`) — defense in depth, independent of whichever route
  produced the data, so a new endpoint can't accidentally leak an unmasked registry number.

### Data stores

- **SQLite (`backend/udyam.db`)** — `consents`, `orders`, `events` (see `app/store.py`). Orders
  carry both a pre-activation `stage` (`Placed → KYC verified → Site survey → Installation →
  Activation`) and a post-activation `status` (`Active / Paused / Cancelled`, added for the
  retention flow) — deliberately separate columns, since an order reaches `Activation` once but can
  be paused and resumed many times after. Schema changes are additive `ALTER TABLE` migrations
  guarded by a `PRAGMA table_info` check, so an existing `udyam.db` from before a feature keeps
  working.
- **In-memory quote store (`app/services/quotes.py`)** — `quote_id → quote dict` and
  `quote_id → Profile`, built when a quote is requested. This is intentionally not persisted: a
  quote is a priced draft, not a commitment, and once an order is placed the full quote is
  snapshotted into the order's `quote_json` column, which *is* durable. The trade-off: a server
  restart invalidates in-flight (not-yet-ordered) quotes, and some post-order features that want to
  recompute a fresh quote from the original profile (e.g. the retention flow's downgrade offer)
  degrade gracefully to "pause only" if the quote has aged out of memory.
- **CSV data (`backend/data/`)** — the product catalogue, synthetic `smb_leads.csv` (used for
  segment medians, peer insights, and the staff analytics deck), and the mock GST/Udyam registries.
  Read-only, loaded once and cached per-process.
- **KYC uploads** — written to a per-consent folder only for the duration of verification, then
  deleted (`kyc_service.forget_uploads`, called once an order is placed). The combined verdict is
  computed by the real `core.kyc.validate_applicant()` against those files — not a separate,
  weaker per-document check — and is idempotent (doesn't delete on its own), so re-fetching it
  doesn't race with cleanup.

## Frontend: journey-driven, not page-driven

`frontend/src/journey/JourneyContext.tsx` is the single source of client-side state (profile,
quote, consent id, KYC results, order id, chosen language), persisted to `sessionStorage` so a
reload doesn't lose progress. Pages never fetch into local-only state that another page can't see;
they read and write through this context. Setters use functional updates
(`setState(s => ({...s, ...}))`) specifically so that calling several setters synchronously in one
handler (e.g. `setProfile` then `setQuote`) doesn't have one overwrite the other with a stale
snapshot.

- **Customer journey** (`pages/customer/`): `Start → Advisor → Quote → ConsentKyc → Checkout →
  Tracker`, plus the parallel `FullStory` entry point that collapses `Advisor` into a single GST
  number lookup.
- **Staff suite** (`pages/staff/`): `BackOffice` (stalled leads), `InsightsPage` (the analytics
  deck), `Simulator` (what-if sliders), `PausedOrders` (retention-flow ops view) — all read-only
  analytics/ops views, no customer PII flows here beyond what's already masked.
- **`api/endpoints.ts`** is the only place that calls `fetch`; every page goes through it, so a
  backend contract change has exactly one call site to update per endpoint.

### Why a few features are structured the way they are

- **GenAI advisor (`app/adapters/llm.py`)** — every LLM call is paired with a validator
  (`_validate_answer`, `_validate_explanation`) that checks the model's output against the
  question's own valid values or the quote's own figures. A rejected or unreachable-Ollama result
  falls back to a deterministic path (`heuristic_parse` for free text, a template sentence for
  explanations) — the UI badge ("Online advisor (local AI)" vs "Offline advisor (rule-based)")
  reflects which path actually ran.
- **Multi-language advisor** — the question bank is small and fixed (8 questions), so its
  translations are a hand-authored static table (`app/services/advisor_i18n.py`), not generated
  live by the LLM. A small local model (`llama3.2:1b`) was observed to be unreliable at native-script
  output for a fixed, bounded set of strings — exactly the kind of content that should be gotten
  right once and served instantly rather than re-guessed per request. The LLM remains the
  (appropriately best-effort) path only for genuinely dynamic text: the per-quote explanation and
  the clarification message. The frontend mirrors this split (`i18n/advisorUi.ts` for static UI
  chrome vs. server-translated question content).
- **One Number, Full Story (`app/services/full_story.py`)** — infers a `Profile` from a GSTIN
  registry record (segment from trade-name keywords, size from a deterministic sample of a matching
  real lead, hashed by GSTIN so the same number always gets the same profile) and feeds it through
  the exact same `make_quote` the regular advisor flow uses. It's a different front door onto the
  same engine, not a parallel pricing path.
- **Post-activation retention flow (`app/services/orders.py`)** — before a customer can cancel, the
  API offers a pause (a fixed, documented hold-fee rule — deliberately *not* routed through
  `core.engine`, since a pause is a servicing decision this app makes on top of pricing, not a
  product `core.engine` prices) and, when the original quote is still known, a genuine re-priced
  downgrade computed the same way the Quote page's "remove item" control works. Staff get a
  `paused-orders` view so this is a real ops tool, not just a customer-facing UI trick.

## Testing

- **Backend** (`backend/tests/`, pytest): pricing/eligibility totals, KYC verdicts against both the
  specimen cache and synthetic documents engineered to prove no specimen ID is special-cased, the
  order lifecycle (including the pause/resume/cancel/downgrade-request flow), masking, advisor edge
  cases (contradictory/vague/Hinglish/Punjabi input, a prompt-injection attempt), and the full-story
  flow across active/cancelled/invalid/not-found GSTINs.
- **Frontend** (`frontend/e2e/`, Playwright): the full customer journey and both full-story
  outcomes, run against the real backend (not mocked), so a contract break between frontend and
  backend fails a test rather than shipping silently.

## Known limitations (by design, for a prototype)

- SQLite + in-memory quote cache means this runs as a single process; a horizontally-scaled
  deployment would need the quote store moved into the same durable store as orders (already mostly
  done — the order's `quote_json` snapshot is durable; only the pre-order draft quote is not).
- The local LLM is an optional enhancement everywhere it appears, never a dependency — every code
  path that touches it has a deterministic fallback that's exercised by the test suite with Ollama
  deliberately unreachable (`conftest.py` points `OLLAMA_URL` at a port nothing listens on).
- Payment, e-signature, OTP, and installation progress are explicitly simulated and labelled as such
  in the UI; pricing, eligibility, and KYC verdicts never are.
