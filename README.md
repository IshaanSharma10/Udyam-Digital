# Udyam Digital

A working prototype of an end-to-end SMB connectivity sign-up journey for Accel Business: a
rule-based advisor, a live-priced quote, document KYC with real OCR and registry checks, a
simulated checkout, an order tracker, a GSTIN-based business dashboard, and a staff back office
with real analytics and a what-if simulator.

**The one rule that governs the whole codebase:** `backend/core/` (`engine.py`, `kyc.py`,
`insights.py`) is untouched, tested logic, and it is the *only* place a price, an eligibility
decision, or a KYC verdict is ever computed. Every layer above it — services, API routes, the
optional GenAI advisor, the frontend — only reads what `core/` produced; none of them recompute or
override it. Where an LLM is involved anywhere in this app, its output is validated against
`core/`'s own numbers before being trusted, and silently falls back to a deterministic path if it
doesn't pass. See `ARCHITECTURE.md` for the full structural map.

## Project layout

```
backend/   FastAPI app (app/), the unchanged core logic (core/), data (data/), tests (tests/)
frontend/  React 18 + TypeScript + Vite, customer journey + staff views, Playwright e2e
Makefile   setup / dev / test
```

## Running it locally

### Windows (PowerShell)

```powershell
# backend
cd backend
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
# Tesseract must be installed; if it's not on PATH:
$env:TESSERACT_CMD = "C:\Program Files\Tesseract-OCR\tesseract.exe"
python -m uvicorn app.main:app --reload --port 8000

# in a second terminal: frontend
cd frontend
npm install
npm run dev -- --port 5173
```

Open http://localhost:5173.

### macOS / Linux

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
export TESSERACT_CMD=$(which tesseract)   # only if pytesseract can't find it
python -m uvicorn app.main:app --reload --port 8000

# second terminal
cd frontend
npm install
npm run dev -- --port 5173
```

Or, with `make` installed: `make setup` then `make dev`.

### Optional: a GenAI advisor (Gemini)

The advisor works fully offline out of the box (rule-based, deterministic). To let it also
understand free text in English/Hindi/Hinglish/Punjabi, detect which language the owner is typing
in, and write a plain-language quote explanation, set a [Gemini API key](https://ai.google.dev/):

```bash
export GEMINI_API_KEY=your-key-here   # or set it in backend/.env (copy from .env.example)
```

If `GEMINI_API_KEY` isn't set, or any call to Gemini fails for any reason, the backend falls back
to the rule-based/offline-heuristic advisor automatically — the UI shows an **"Offline advisor
(rule-based)"** indicator instead of **"Online advisor (local AI)"**. Nothing else changes: prices,
eligibility and KYC verdicts never come from the LLM either way.

**Guardrails against vague owner text:** the model must return a `confidence` alongside every
answer; anything it isn't sure about (vague, off-topic, or ambiguous free text — e.g. "main pagal
hu") is rejected here even if it technically returned a validly-shaped answer, which then falls
through to an offline keyword heuristic and, failing that, to a narrower clarifying question shown
to the owner. Every accepted value is also independently re-validated against the current
question's own allowed options/type, and every generated quote explanation is checked against the
quote's own figures before being shown — the model can never introduce a price, product, or option
that didn't already come from `core.engine`.

## Running the tests

```bash
cd backend && python -m pytest -q          # 112 tests
cd frontend && npx playwright test         # 3 end-to-end tests
```

`make test` runs both (starts the backend for the duration of the Playwright run).

## A guided walkthrough

1. **Start** (`/`) — pick the "Clinic (tier 1, with GSTIN)" persona card, or click "Or answer a few
   questions instead" to run the advisor fresh.
2. **Advisor** — a chat-style question flow. Three of its questions (employee count, site count,
   has-GSTIN) are slot-validated: a vague answer ("not too many people") doesn't advance — it gets
   a narrower follow-up instead ("even a rough number helps, like '5' or '8-10'"), with a bounded
   number of retries before falling back to a safe default. Type an answer in Hindi, Punjabi, or
   another supported language and the advisor detects it and switches languages automatically, mid
   conversation, no toggle needed.
3. **Quote** — the recommended bundle: items with reasons, the GST-inclusive monthly total counting
   up, setup fee, contract length, and expected activation date. Click "Show why this price" to see
   the engine's own trace, or "Explain in plain language" for the (validated) AI explanation. Drag
   the what-if sliders to see the real engine re-price live, not a canned preview.
4. **Consent & KYC** — accept the consent notice, then upload your own PNG/JPEG document photos.
   (A "Demo tools" toggle, off by default, reveals a cached specimen picker for a quick canned
   walkthrough — hidden so a judge sees the real upload flow first.) Each document is OCR'd and
   checked individually, then "Get combined verdict" cross-checks all four against each other and
   against the registries (matching business names, address-proof staleness, signatory vs.
   proprietor, GSTIN/Udyam registry status) — the same logic a real compliance check would need to
   be auditable, not an LLM's opinion.
5. **Checkout** — a setup fee above ₹5,000 offers a 0%-interest 3/6-month split; "sign" with a
   typed name, leave UPI autopay on, enter the on-screen demo OTP (`123456`), and confirm. A KYC
   verdict of REJECT blocks checkout outright (both in the UI and re-checked server-side, never
   trusting the client alone). Every simulated step is labelled **Simulated**.
6. **Tracker** — a five-stage timeline. Click "Time fast-forwarded" (labelled **Demo**) repeatedly
   to walk the order from Placed to Activation. A large "Chain Connect" order can add another site
   mid-tracker, re-priced live; a setup-fee EMI order shows its installment progress here too.
7. **"Start with your GST number"** (from the Start page) — enter just a GST number and see the
   business's entire digital story in one shot: registry details, a digital-readiness score (today
   vs. with the recommended bundle), what similar activated businesses chose, the same live-priced
   bundle, a KYC prefill, and a shareable summary message — no advisor questions needed.
8. **"My business"** (from the Start page) — log in with a GSTIN (+ demo OTP) to see every order
   ever placed under that business, each with its own live progress and EMI status, pulled from the
   order's own durable record — works even from a browser that never placed the order itself.
9. **Staff view** (link on the Start page, HTTP Basic auth): **Back office** lists stalled leads
   with a next action and an owner; **Insights** reproduces the analytics deck's funnel, GST effect,
   segments, and cost analytics straight from the synthetic lead data; the **Simulator** has sliders
   for each recovery stage.

## What is simulated

Payment, e-signature, and OTP (checkout); installation progress (the tracker's "Time
fast-forwarded" button); address/fibre feasibility (shown on the quote page). Each is labelled
**Simulated** or **Demo** on screen. **Nothing about pricing, eligibility, or KYC verdicts is
simulated** — those come from the real rules engine and real OCR/registry checks, every time.

## What is built

- **A FastAPI backend** wrapping the tested rules engine, KYC checker, and analytics module, with
  SQLite-backed consents/orders/events, GST/Udyam masking on every single API response, HTTP Basic
  auth on staff routes, a per-IP rate limit, and sanitized error responses (full details logged
  server-side only, never leaked to the client).
- **A React customer journey** (advisor → quote → KYC → checkout → tracker) plus "One Number, Full
  Story" and a GSTIN-based business dashboard, and a staff suite (back office, insights,
  simulator) — built with React Router, Framer Motion, and Recharts.
- **A slot-validated advisor layer** on top of the question flow: three questions get real
  retry/clarify/fallback handling instead of accepting whatever free text comes back, with the same
  guardrails applying whether the answer was typed.
- **An optional GenAI layer** (`backend/app/adapters/llm.py`, Gemini-backed): free-text
  understanding, per-message language detection, and a plain-language quote explanation — all
  validated against the engine's own output and falling back automatically the moment Gemini isn't
  configured or a call fails.
- **A multi-language advisor** (10 Indian languages) via a hand-authored static translation table
  for the fixed question bank (instant, reliable, offline), with Gemini only as a fallback for the
  genuinely dynamic text a static table can't cover.
- **Setup-fee EMI**, **add-a-site** for multi-location chains, and a **pre-activation bill-shock
  message** — all computed via the same pricing engine, never a separate invented number.
- **112 backend tests** (pytest) covering pricing/eligibility totals, KYC verdicts against both
  cached specimens and synthetic documents engineered to prove no specimen ID is special-cased, the
  full order lifecycle (pause/resume/cancel/downgrade, add-site, EMI, bill-shock, GSTIN linkage),
  masking, advisor edge cases (contradictory/vague/Hinglish/Punjabi input, a discount request, a
  prompt-injection attempt), the slot-validation retry/fallback logic, and the full-story flow —
  plus **3 Playwright end-to-end tests** running the full customer journey against the real backend,
  not a mock.

See `ARCHITECTURE.md` for the structural map (how a request flows through the system and why the
boundaries are where they are) and `DECISIONS.md` for the running log of specific trade-offs made
along the way.
