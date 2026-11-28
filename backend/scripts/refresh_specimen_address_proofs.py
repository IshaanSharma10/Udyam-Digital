"""Regenerates the K01-K12 specimens' address_proof.png with a fresh bill date, keeping the exact
same "billed to" business name each one already had (read back via the real OCR pipeline, so this
never introduces a new name_across_docs mismatch).

Why this exists: core.kyc.validate_applicant() rejects an address proof older than 90 days - a
real, correct check - but these specimen images were authored with a fixed bill date, and
core.engine.TODAY now tracks the real calendar date (see DECISIONS.md) instead of a frozen one.
Every day that passes brings every specimen closer to (and eventually past) that 90-day limit,
which would silently break the "pick K02, Re-run live, watch it PASS" demo path. This regenerates
each one dated 30 days before the real TODAY at generation time - comfortably fresh, with about
two months of margin before this needs to be re-run again.

The regenerated image is a plain, unrotated render (core.kyc only cares about the OCR'd text, not
pixel-perfect fidelity to the original scan) - the other three documents per specimen (which this
script never touches) keep whatever skew/style they originally had. Run this again whenever the
specimens next go stale: `python scripts/refresh_specimen_address_proofs.py`.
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
TITLE_FONT = ImageFont.truetype(FONT_PATH, 36)
LABEL_FONT = ImageFont.truetype(FONT_PATH, 30)

DOC_DIR = os.path.join(DATA_DIR, "kyc_documents")
BACKUP_DIR = os.path.join(DATA_DIR, "kyc_documents_address_proof_backup")
FRESH_BILL_DATE = (TODAY - dt.timedelta(days=30)).isoformat()


def render_bill(billed_to: str, bill_date: str, path: str):
    img = Image.new("RGB", (1400, 290), "white")
    d = ImageDraw.Draw(img)
    d.text((60, 40), "Utility Bill", font=TITLE_FONT, fill="black")
    d.text((60, 140), f"Billed to   {billed_to}", font=LABEL_FONT, fill="black")
    d.text((60, 210), f"Bill date   {bill_date}", font=LABEL_FONT, fill="black")
    img.save(path)


def main():
    os.makedirs(BACKUP_DIR, exist_ok=True)
    for i in range(1, 13):
        specimen = f"K{i:02d}"
        path = os.path.join(DOC_DIR, f"{specimen}_address_proof.png")
        info = kyc.read_document(path)
        billed_to = kyc.parse_bill(info["lines"])["billed_to"]
        if not billed_to:
            print(f"{specimen}: could not read 'Billed to' - skipping, check manually")
            continue
        backup_path = os.path.join(BACKUP_DIR, f"{specimen}_address_proof.png")
        if not os.path.exists(backup_path):
            shutil.copy2(path, backup_path)
        render_bill(billed_to, FRESH_BILL_DATE, path)
        print(f"{specimen}: '{billed_to}' dated {FRESH_BILL_DATE}")


if __name__ == "__main__":
    main()
