"""Generates 3 standalone demo specimens (D1-D3) - a full, internally-consistent set of 4 KYC
documents each (GST certificate, Udyam certificate, signatory ID, address proof) - that PASS the
real core.kyc.validate_applicant() pipeline end to end: real registry rows (added to
data/mock_gstin_registry.csv / data/mock_udyam_registry.csv, with a genuinely checksum-valid
GSTIN), real OCR, real cross-document name/date checks.

Why these exist (as distinct from K01-K12 or T01-T06): K01-K12 are served through the "Demo tools"
cached specimen picker, and T01-T06 (scripts/generate_t_documents.py) are regression-test fixtures
not meant to be handed to anyone. These are plain files in data/demo_specimens/ meant to be
uploaded through the REAL "Upload photo" buttons on the KYC page - something a judge (bringing
"their own data" expectations) can be handed directly, to see the genuine OCR + registry pipeline
pass on documents that were never specimen-cached.

Run: python scripts/generate_demo_specimens.py
Output: data/demo_specimens/D1_*.png, D2_*.png, D3_*.png (4 files each)
        + one new Active row per business appended to each mock registry CSV (idempotent - skips
          a business already present, so re-running this is always safe).
"""
import csv
import datetime as dt
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from PIL import Image, ImageDraw, ImageFont

from core.engine import DATA_DIR, TODAY
from core.kyc import CH, gst_checksum

FONT_PATH = r"C:\Windows\Fonts\arial.ttf"
TITLE_FONT = ImageFont.truetype(FONT_PATH, 36)
LABEL_FONT = ImageFont.truetype(FONT_PATH, 30)

OUT_DIR = os.path.join(DATA_DIR, "demo_specimens")
GSTIN_CSV = os.path.join(DATA_DIR, "mock_gstin_registry.csv")
UDYAM_CSV = os.path.join(DATA_DIR, "mock_udyam_registry.csv")

FRESH_BILL_DATE = (TODAY - dt.timedelta(days=30)).isoformat()
SIGNATORY_VALID_TILL = "2028-01-01"


def make_gstin(state_code: str, pan10: str, entity_code: str) -> str:
    """Builds a format-valid GSTIN with a genuinely correct checksum - the same algorithm
    core.kyc.gst_valid() itself checks, so this is not just registry-matched but checksum-valid
    too (one less thing that could ever go wrong for a judge testing it). `pan10` must be exactly
    10 characters: 5 letters, 4 digits, 1 letter (the PAN-shaped block of a real GSTIN)."""
    assert len(pan10) == 10 and pan10[:5].isalpha() and pan10[5:9].isdigit() and pan10[9].isalpha(), pan10
    s14 = f"{state_code}{pan10}{entity_code}Z"
    assert len(s14) == 14, s14
    return s14 + gst_checksum(s14)


SPECIMENS = [
    {
        "id": "D1",
        "legal": "Sunrise Diagnostics Pvt Ltd",
        "trade": "Sunrise Diagnostics",
        "constitution": "Private Limited Company",
        "gstin": make_gstin("27", "DNRXS4821K", "1"),
        "gstin_city": "Mumbai, Maharashtra", "state": "Maharashtra",
        "udyam": "UDYAM-MH-00-7712048",
        "udyam_city": "Mumbai",
        "signatory_name": "Rhea Kapoor", "designation": "Director",
    },
    {
        "id": "D2",
        "legal": "IronPeak Auto Components LLP",
        "trade": "IronPeak Auto Components",
        "constitution": "Limited Liability Partnership",
        "gstin": make_gstin("24", "IPKXA6093P", "1"),
        "gstin_city": "Ahmedabad, Gujarat", "state": "Gujarat",
        "udyam": "UDYAM-GJ-00-4458821",
        "udyam_city": "Ahmedabad",
        "signatory_name": "Devansh Patel", "designation": "Partner",
    },
    {
        "id": "D3",
        "legal": "Kavya Reddy (Prop. Spice Route Restaurants)",
        "trade": "Spice Route Restaurants",
        "constitution": "Proprietorship",
        "gstin": make_gstin("29", "SPRXK3357R", "1"),
        "gstin_city": "Bengaluru, Karnataka", "state": "Karnataka",
        "udyam": "UDYAM-KA-00-6625190",
        "udyam_city": "Bengaluru",
        "signatory_name": "Kavya Reddy", "designation": "Proprietor",
    },
]


def same_row_doc(title, rows, path):
    img = Image.new("RGB", (1400, 150 + 70 * len(rows)), "white")
    d = ImageDraw.Draw(img)
    d.text((60, 40), title, font=TITLE_FONT, fill="black")
    y = 140
    for label, value in rows:
        d.text((60, y), f"{label}   {value}", font=LABEL_FONT, fill="black")
        y += 70
    img.save(path)


def stacked_doc(title, pairs, path):
    img = Image.new("RGB", (1400, 150 + 140 * len(pairs)), "white")
    d = ImageDraw.Draw(img)
    d.text((60, 40), title, font=TITLE_FONT, fill="black")
    y = 140
    for label, value in pairs:
        d.text((60, y), label, font=LABEL_FONT, fill="black")
        d.text((60, y + 55), value, font=LABEL_FONT, fill="black")
        y += 140
    img.save(path)


def append_if_missing(csv_path, key_col, key_val, row):
    with open(csv_path, newline="", encoding="utf-8") as f:
        existing = list(csv.DictReader(f))
    if any(r[key_col] == key_val for r in existing):
        print(f"  (registry already has {key_val}, leaving it as-is)")
        return
    with open(csv_path, "a", newline="", encoding="utf-8") as f:
        csv.writer(f).writerow(row)


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    for s in SPECIMENS:
        append_if_missing(
            GSTIN_CSV, "gstin", s["gstin"],
            [s["gstin"], s["legal"], s["trade"], s["constitution"],
             f"Shop/Unit 1, Business Park, {s['gstin_city']} - 100001", s["state"],
             "2022-01-01", "Active"],
        )
        append_if_missing(
            UDYAM_CSV, "udyam_number", s["udyam"],
            [s["udyam"], s["trade"], "Micro", "Services/Trading", s["trade"], s["state"],
             s["udyam_city"], "2022-01-01"],
        )

        same_row_doc(
            "GST Registration Certificate",
            [("GSTIN", s["gstin"]), ("Legal name", s["legal"]), ("Trade name", s["trade"]),
             ("Constitution", s["constitution"])],
            os.path.join(OUT_DIR, f"{s['id']}_gst_certificate.png"),
        )
        same_row_doc(
            "Udyam Registration Certificate",
            [("Udyam reg. number", s["udyam"]), ("Enterprise name", s["trade"]),
             ("City", s["udyam_city"])],
            os.path.join(OUT_DIR, f"{s['id']}_udyam_certificate.png"),
        )
        stacked_doc(
            "Authorised Signatory ID",
            [("Name", s["signatory_name"]), ("Designation", s["designation"]),
             ("For business", s["trade"]), ("Valid till", SIGNATORY_VALID_TILL)],
            os.path.join(OUT_DIR, f"{s['id']}_signatory_id.png"),
        )
        same_row_doc(
            "Utility Bill",
            [("Billed to", s["trade"]), ("Bill date", FRESH_BILL_DATE)],
            os.path.join(OUT_DIR, f"{s['id']}_address_proof.png"),
        )
        print(f"{s['id']}: '{s['trade']}' - GSTIN {s['gstin']}, Udyam {s['udyam']}")

    print(f"\nwrote 4 files per specimen to {OUT_DIR}")


if __name__ == "__main__":
    main()
