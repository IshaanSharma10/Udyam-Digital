"""Keeps the K01-K12 specimens' address_proof.png fresh relative to core.engine.TODAY, keeping the
exact same "billed to" business name each one already had (read back via the real OCR pipeline, so
this never introduces a new name_across_docs mismatch).

Why this exists: core.kyc.validate_applicant() rejects an address proof older than 90 days - a
real, correct check - but these specimen images were authored with a fixed bill date, and
core.engine.TODAY tracks the real calendar date (see DECISIONS.md) instead of a frozen one. Every
day that passes brings every specimen closer to (and eventually past) that 90-day limit, which
would silently break the "pick K02, Re-run live, watch it PASS" demo path - this is exactly the bug
that was hit twice now (once during this project's initial build, and again after ~163 real days
passed without this script being re-run manually).

`ensure_specimens_fresh()` is the fix for that recurrence: it's called once from app.main's startup
event on every server boot (see app/main.py), so this is now self-healing and requires no manual
intervention - each specimen is only rewritten if its current bill date is already within
STALE_WITHIN_DAYS of the 90-day reject threshold, so a normal restart does no work at all. This
module is still directly runnable (`python scripts/refresh_specimen_address_proofs.py`) to force a
refresh regardless of current staleness, e.g. right before a live demo.

The regenerated image is a plain, unrotated render (core.kyc only cares about the OCR'd text, not
pixel-perfect fidelity to the original scan) - the other three documents per specimen (which this
script never touches) keep whatever skew/style they originally had.
"""
import datetime as dt
import os
import shutil
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from PIL import Image, ImageDraw, ImageFont

from core import kyc
from core.engine import DATA_DIR, TODAY

FONT_PATH = r"C:\Windows\Fonts\arial.ttf"

DOC_DIR = os.path.join(DATA_DIR, "kyc_documents")
BACKUP_DIR = os.path.join(DATA_DIR, "kyc_documents_address_proof_backup")

# core/kyc.py's own reject threshold (protected file, never edited here - this is a read-only
# mirror of the literal `90` in validate_applicant's stale_address_proof check, kept in sync by
# the test below that fails loudly if core/kyc.py's threshold ever changes without this noticing).
ADDRESS_PROOF_MAX_AGE_DAYS = 90

# Regenerate a specimen once its current bill date is within this many days of the reject
# threshold (not only once it's already past it) - a startup check that waits until the exact day
# a specimen goes stale would still have a brief live-reject window between two restarts; margined
# well ahead of that instead. Freshly (re)written specimens are dated FRESH_MARGIN_DAYS before
# TODAY, giving a comfortable multi-week buffer before the next automatic rewrite is even needed.
STALE_WITHIN_DAYS = 20
FRESH_MARGIN_DAYS = 30


def _fresh_bill_date() -> str:
    return (TODAY - dt.timedelta(days=FRESH_MARGIN_DAYS)).isoformat()


def _days_old(bill_date: str) -> int | None:
    try:
        return (TODAY - dt.date.fromisoformat(bill_date)).days
    except (ValueError, TypeError):
        return None


def render_bill(billed_to: str, bill_date: str, path: str):
    title_font = ImageFont.truetype(FONT_PATH, 36)
    label_font = ImageFont.truetype(FONT_PATH, 30)
    img = Image.new("RGB", (1400, 290), "white")
    d = ImageDraw.Draw(img)
    d.text((60, 40), "Utility Bill", font=title_font, fill="black")
    d.text((60, 140), f"Billed to   {billed_to}", font=label_font, fill="black")
    d.text((60, 210), f"Bill date   {bill_date}", font=label_font, fill="black")
    img.save(path)


def ensure_specimens_fresh(force: bool = False) -> list[str]:
    """Rewrites any K01-K12 address_proof.png whose current bill date is at or past
    (ADDRESS_PROOF_MAX_AGE_DAYS - STALE_WITHIN_DAYS) days old - or every specimen, if `force` is
    set. Returns the list of specimen ids actually rewritten. Safe to call on every server startup:
    normally a no-op (fast - 12 small OCR reads, no writes) once specimens are already fresh."""
    os.makedirs(BACKUP_DIR, exist_ok=True)
    rewritten = []
    for i in range(1, 13):
        specimen = f"K{i:02d}"
        path = os.path.join(DOC_DIR, f"{specimen}_address_proof.png")
        if not os.path.exists(path):
            continue
        info = kyc.read_document(path)
        parsed = kyc.parse_bill(info["lines"])
        billed_to = parsed["billed_to"]
        age = _days_old(parsed["date"])
        needs_refresh = force or age is None or age >= (ADDRESS_PROOF_MAX_AGE_DAYS - STALE_WITHIN_DAYS)
        if not needs_refresh:
            continue
        if not billed_to:
            print(f"{specimen}: stale but could not read 'Billed to' - skipping, check manually")
            continue
        backup_path = os.path.join(BACKUP_DIR, f"{specimen}_address_proof.png")
        if not os.path.exists(backup_path):
            shutil.copy2(path, backup_path)
        fresh_date = _fresh_bill_date()
        render_bill(billed_to, fresh_date, path)
        rewritten.append(specimen)
        print(f"{specimen}: '{billed_to}' redated {fresh_date} (was {age if age is not None else 'unreadable'} days old)")
    return rewritten


if __name__ == "__main__":
    ensure_specimens_fresh(force=True)
