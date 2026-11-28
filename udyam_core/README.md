# Udyam Digital: working core (rules engine + Smart KYC + analytics)

What this is: the real logic behind the pitch, runnable on the synthetic data pack. It is **not** the full app (no web UI yet).
Everything is free to run: Python, pandas, scikit-learn, rapidfuzz, OpenCV, Tesseract. No API keys.

## Setup (Windows PowerShell, once)
Folder layout (put these files next to your `data` folder):
```
udyam-digital/
  data/                 <- the unzipped data pack (CSVs + kyc_documents/)
  engine.py kyc.py insights.py demo.py requirements.txt tests/
```
```
python --version            # needs 3.10 or newer
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
tesseract --version         # if not found, run:  $env:TESSERACT_CMD="C:\Program Files\Tesseract-OCR\tesseract.exe"
```
If PowerShell blocks the activate script, run `Set-ExecutionPolicy -Scope Process Bypass` first.

## Run
| Command | What it shows |
|---|---|
| `python demo.py bundles` | Four personas plus edge cases: budget fit, fibre not feasible (AirFiber swap), no GSTIN (product excluded, unlock hint) |
| `python demo.py advisor` | Interactive rule-based advisor in the terminal |
| `python demo.py kyc K06` | Smart KYC on one applicant (about 8 seconds) |
| `python demo.py kyc` | All 12 applicants (about 90 seconds); saves `kyc_cache.json` |
| `python demo.py insights` | Reproduces the deck's numbers, propensity model and impact simulator |
| `python demo.py report` | Runs everything live and writes `report.html` (open it in Chrome) |
| `python demo.py report --cached` | Same page in seconds, using the saved KYC results (labelled CACHED) |
| `python -m pytest -q tests` | 17 tests, about 50 seconds |

## What is real and what is mocked
Real: the rules engine (eligibility, dependencies, pricing, budget fit), GSTIN/Udyam validation and registry lookups against the mock files, OCR with preprocessing (watermark removal, deskew, blur detection), cross-document checks, and all analytics.
Mocked: registry APIs (CSV files), payments, e-sign, install progress. The advisor is rule-based; an optional LLM layer is not built. Prices never come from a model.

## KYC results on the 12 specimens (matches the manual review)
K01 REJECT (GSTIN cancelled; Udyam number blank) | K02 PASS (tilted scan, straightened) | K03 PASS | K04 NEEDS REVIEW (too blurry) | K05 NEEDS REVIEW (no Udyam certificate)
K06 NEEDS REVIEW (GSTIN differs from the registry by one digit and fails the checksum) | K07 NEEDS REVIEW (legal name says "Shri Physio Clinic", trade name Neelgiri) | K08-K10, K12 PASS | K11 REJECT (address proof 257 days old).
These came from our own manual review, not an official answer key.
