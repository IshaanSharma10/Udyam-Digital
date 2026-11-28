# Udyam Digital

A working prototype of an end-to-end SMB connectivity sign-up journey: a rule-based advisor, a
live-priced quote, document KYC with registry checks, a simulated checkout, an order tracker, and
a staff back office with real analytics and a what-if simulator.

The pricing, eligibility and KYC logic are the same tested modules from `udyam_core/`
(`engine.py`, `kyc.py`, `insights.py`), copied unchanged into `backend/core/`. The frontend never
computes a price, an eligibility decision or a KYC verdict itself — it only displays what the API
returns.

## Project layout

```
backend/   FastAPI app (app/), the unchanged core logic (core/), data (data/), tests (tests/)
frontend/  React 18 + TypeScript + Vite, customer journey + staff views, Playwright e2e
data/      original synthetic data pack (also copied into backend/data)
Makefile   setup / dev / test
```

## Running it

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

The advisor works fully offline out of the box (rule-based). To let it also understand free text
in English/Hindi/Hinglish/Punjabi and write a plain-language quote explanation, set a
[Gemini API key](https://ai.google.dev/) as an environment variable:

```bash
export GEMINI_API_KEY=your-key-here   # or set it in backend/.env (copy from .env.example)
```

If `GEMINI_API_KEY` isn't set, or any call to Gemini fails for any reason, the backend falls back
to the rule-based/offline-heuristic advisor automatically - the UI shows an
**"Offline advisor (rule-based)"** badge instead of **"Online advisor (local AI)"**. Nothing else
changes: prices, eligibility and KYC verdicts never come from the LLM either way.

**Guardrails against vague owner text:** the model must return a `confidence` alongside every
answer; anything it isn't sure about (vague, off-topic, or ambiguous free text) is rejected here
even if it technically returned a validly-shaped answer, which then falls through to the offline
keyword heuristic and, failing that, to a clarification question shown to the owner. Every
accepted value is also independently re-validated against the current question's own allowed
options/type (`_validate_answer` in `app/adapters/llm.py`) and every generated quote explanation
is checked against the quote's own figures (`_validate_explanation`) - the model can never
introduce a price, product or option that didn't already come from `core.engine`.

## Running the tests

```bash
cd backend && python -m pytest -q          # 58 tests
cd frontend && npx playwright test         # 3 end-to-end tests
```

`make test` runs both (starts the backend for the duration of the Playwright run).

## Deploying (free tier, no credit card)

The backend needs Tesseract OCR and OpenCV's native libs installed on the OS, so it needs a
Docker-capable host rather than a plain Python buildpack. `GEMINI_API_KEY` is not set in
production by default - the advisor already falls back to "Offline advisor (rule-based)" automatically when it's not configured,
which is exactly the mode it runs in here. Multi-language support is unaffected (it's a static
table, not LLM-generated); only free-text understanding and the plain-language quote explanation
lose their optional AI enhancement.

(Fly.io was considered but is no longer genuinely free - it requires a credit card and bills $5/mo
after a short trial. Render's free web service tier needs no card and still supports Docker.)

**Backend -> [Render](https://render.com) (free, no card):**

1. Sign up at render.com (GitHub login is fine, no card required for the free tier).
2. New -> Web Service -> connect this repo -> set the **root directory to `backend`** (Render then
   picks up `backend/render.yaml` and `backend/Dockerfile` automatically).
3. In the service's Environment tab, set `STAFF_USERNAME` and `STAFF_PASSWORD` to real values
   (`render.yaml` deliberately leaves them blank/`sync: false` so they're never committed).
4. Deploy. Note the resulting URL (`https://<your-service>.onrender.com`). The free tier spins
   down after 15 minutes idle - the first request after a quiet period takes ~30-60s to wake up.

**Frontend -> [Vercel](https://vercel.com) (free tier, no card for a personal project):**

```bash
cd frontend
npx vercel          # first run links/creates the project
```

In the Vercel project's dashboard, set the environment variable `VITE_API_BASE` to the Render URL
above, then redeploy (`npx vercel --prod`) so the build picks it up.

**Then point the backend's CORS at the deployed frontend** - back in Render's Environment tab, set
`ALLOWED_ORIGINS` to `https://<your-vercel-app>.vercel.app` and redeploy.

Order/consent data is not persisted across restarts on the free tier (ephemeral filesystem) - fine
for a demo; see `ARCHITECTURE.md` if you later want to add a small free Postgres instead.

## A 3-minute demo walkthrough

1. **Start** (`/`) — pick the "Clinic (tier 1, with GSTIN)" persona. This pre-fills the advisor.
2. **Advisor** — watch it jump straight to a finished profile (persona answers are already
   complete); click "See my quote".
3. **Quote** — the Office Pro bundle: items with reasons, the GST-inclusive monthly total counting
   up, setup fee, contract length, and expected activation date. Click "Show why this price" to
   see the engine's trace. Try adjusting the budget field and watch the total requote.
4. **Consent & KYC** — accept the consent notice, then either upload your own PNG/JPEG photos, or
   use the specimen picker: pick `K06` and "Preview cached result" (a NEEDS REVIEW — GSTIN digit
   mismatch), then pick `K02` and "Re-run live" to watch all four documents actually get OCR'd and
   checked against the mock registries in real time, ending in a combined PASS verdict.
5. **Checkout** — type a name to "sign", leave UPI autopay on, enter the on-screen demo OTP
   (`123456`), and confirm. Every one of these three steps is labelled **Simulated**.
6. **Tracker** — a five-stage timeline. Click "Time fast-forwarded" (labelled **Demo**) repeatedly
   to walk the order from Placed to Activation.

**Or, from the Start page, click "Start with your GST number"** — the owner can enter just a GST
number and see their entire digital story: business details, digital readiness, what similar
businesses chose, the recommended bundle, pre-filled KYC, and a message to share with their
partner. All from one number.

Then open **Staff view** (link on the Start page): the **Back office** lists stalled leads with a
next action and an owner; **Insights** reproduces the deck's funnel, GST effect, segments and cost
analytics straight from `smb_leads.csv`; the **Simulator** has sliders for each recovery stage and
reproduces the deck's reference numbers (576 activations / 11.5% at the defaults; 463 / 9.3% at
half the recovery rates).

## What is simulated

Payment, e-signature and OTP (checkout), installation progress (the tracker's "Time
fast-forwarded" button), and address/fibre feasibility (shown on the quote page). Each is labelled
**Simulated** or **Demo** on screen. Nothing about pricing, eligibility, or KYC verdicts is
simulated — those come from the real rules engine and the real OCR/registry checks.

## What is built

- A FastAPI backend wrapping the tested rules engine, KYC checker and analytics module, with
  SQLite-backed consents/orders/events, GST/Udyam masking on every response, and routes for the
  advisor, quote, consent, KYC (live upload + cached specimens), orders, and staff analytics.
- A React customer journey (advisor → quote → KYC → checkout → tracker) and a staff suite (back
  office, insights, simulator), built with React Router, Framer Motion and Recharts.
- An optional GenAI layer on the advisor (`backend/app/adapters/llm.py`, Gemini-backed): free
  text understanding in English/Hindi/Hinglish/Punjabi, and a plain-language explanation of a quote.
  Both validate the model's output against the engine's own figures before trusting it, require a
  self-reported confidence and reject anything the model flags as unsure, and both fall back
  automatically - to an offline multilingual keyword parser and a template sentence, respectively -
  the moment `GEMINI_API_KEY` isn't configured or a call fails.
- A voice input (browser `SpeechRecognition`, en-IN/hi-IN/pa-IN) and "read replies aloud"
  (`speechSynthesis`) on the advisor, with typed text always available as a fallback; a "Simulated
  WhatsApp view" toggle that re-skins the same chat in green/white bubbles with read ticks; and a
  language selector that machine-translates question text into Hindi/Punjabi when the local AI is
  available (shows "showing English" when it isn't).
- **One Number, Full Story** (`/api/full-story`, the "Start with your GST number" page): enter a
  GST number and get business details pulled from the registry, a digital-readiness score (today
  vs. with the recommended bundle), what similar activated businesses in the same segment and city
  tier chose, the same live-priced bundle as the regular flow (with the same remove/add-back
  controls), a KYC prefill, and a shareable WhatsApp-style summary - all from one number, no
  advisor questions needed. A cancelled or suspended GSTIN still shows the business details and a
  clear next step, instead of the rest of the story.
- 43 backend tests (pytest) covering pricing totals, KYC verdicts, masking, the order lifecycle,
  advisor edge cases (tier/GSTIN/site exclusions, a too-small budget, contradictory and vague
  answers, Hinglish/Punjabi input, a discount request, and a prompt-injection attempt), and the
  full-story flow (active/cancelled/invalid/not-found GSTINs, bundle-price consistency, peer-insight
  percentages, readiness scoring, the share message) - plus 3 Playwright end-to-end tests covering
  the full customer journey and both full-story outcomes.

The advisor uses a local language model for understanding and explanation. Prices and eligibility
come only from the rules engine. Voice uses the browser's speech services. The WhatsApp view is a
simulation.

The owner can enter just a GST number and see their entire digital story: business details,
digital readiness, what similar businesses chose, the recommended bundle, pre-filled KYC, and a
message to share with their partner. All from one number.

See `DECISIONS.md` for the choices made while wiring the API and UI around the existing core
logic, and the places where the spec's "add-on switch" and "application id" concepts had to be
mapped onto what the core engine actually exposes.
