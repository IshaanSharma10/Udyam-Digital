"""Generates synthetic KYC document images (T01-T06) for regression testing - proving the
verdict pipeline (core.kyc) derives its verdict from real OCR'd content and registry lookups,
with no code path that special-cases a specimen/test ID. These are plain, unrotated, high-contrast
images (no watermark/skew) since the point is to exercise the parsing + business rules, not the
image-preprocessing robustness already covered by the K01-K12 specimens.

Run: python scripts/generate_t_documents.py
"""
import os

from PIL import Image, ImageDraw, ImageFont

OUT_DIR = os.path.join(os.path.dirname(__file__), "..", "tests", "fixtures", "t_documents")
FONT_PATH = r"C:\Windows\Fonts\arial.ttf"
LABEL_FONT = ImageFont.truetype(FONT_PATH, 30)
TITLE_FONT = ImageFont.truetype(FONT_PATH, 36)


def same_row_doc(title: str, rows: list[tuple[str, str]], path: str):
    """label<spaces>value on the same text line, as core.kyc._val() expects."""
    img = Image.new("RGB", (1400, 150 + 70 * len(rows)), "white")
    d = ImageDraw.Draw(img)
    d.text((60, 40), title, font=TITLE_FONT, fill="black")
    y = 140
    for label, value in rows:
        d.text((60, y), f"{label}   {value}", font=LABEL_FONT, fill="black")
        y += 70
    img.save(path)


def stacked_doc(title: str, pairs: list[tuple[str, str]], path: str):
    """label alone on its own line, value on the very next line, as core.kyc._after() expects."""
    img = Image.new("RGB", (1400, 150 + 140 * len(pairs)), "white")
    d = ImageDraw.Draw(img)
    d.text((60, 40), title, font=TITLE_FONT, fill="black")
    y = 140
    for label, value in pairs:
        d.text((60, y), label, font=LABEL_FONT, fill="black")
        d.text((60, y + 55), value, font=LABEL_FONT, fill="black")
        y += 140
    img.save(path)


def gst_certificate(app_id, gstin, legal, trade, constitution):
    same_row_doc(
        "GST Registration Certificate",
        [("GSTIN", gstin), ("Legal name", legal), ("Trade name", trade), ("Constitution", constitution)],
        os.path.join(OUT_DIR, f"{app_id}_gst_certificate.png"),
    )


def udyam_certificate(app_id, number, enterprise_name, city):
    same_row_doc(
        "Udyam Registration Certificate",
        [("Udyam reg. number", number), ("Enterprise name", enterprise_name), ("City", city)],
        os.path.join(OUT_DIR, f"{app_id}_udyam_certificate.png"),
    )


def signatory_id(app_id, name, designation, business, valid_till):
    stacked_doc(
        "Authorised Signatory ID",
        [("Name", name), ("Designation", designation), ("For business", business), ("Valid till", valid_till)],
        os.path.join(OUT_DIR, f"{app_id}_signatory_id.png"),
    )


def address_proof(app_id, billed_to, bill_date):
    same_row_doc(
        "Utility Bill",
        [("Billed to", billed_to), ("Bill date", bill_date)],
        os.path.join(OUT_DIR, f"{app_id}_address_proof.png"),
    )


os.makedirs(OUT_DIR, exist_ok=True)

# T01: clean PASS - active GSTIN, valid matching Udyam, consistent names, recent bill, no expiry.
gst_certificate("T01", "27DGKXS9651J1Z2", "Pearl Medicals Pvt Ltd", "Pearl Medicals", "Private Limited Company")
udyam_certificate("T01", "UDYAM-MH-00-5667782", "Pearl Medicals", "Mumbai")
signatory_id("T01", "Arjun Mehta", "Director", "Pearl Medicals", "2028-01-01")
address_proof("T01", "Pearl Medicals", "2026-05-06")  # 70 days before TODAY (2026-07-15)

# T02: NEEDS REVIEW - business name on the bill doesn't match the other three documents.
gst_certificate("T02", "24DTTXB1771D1ZD", "Om & Associates Pvt Ltd", "Om & Associates Pvt Ltd", "Private Limited Company")
udyam_certificate("T02", "UDYAM-TN-00-8339916", "Om & Associates Pvt Ltd", "Chennai")
signatory_id("T02", "Suresh Iyer", "Partner", "Om & Associates Pvt Ltd", "2028-01-01")
address_proof("T02", "Riverside Traders", "2026-05-16")  # unrelated name -> name_across_docs

# T03: REJECT - GSTIN is Cancelled in the registry; everything else is clean.
gst_certificate("T03", "29PSZXE5591A1ZG", "Blue Lotus Kitchens Pvt Ltd", "Blue Lotus Kitchens Pvt Ltd", "Private Limited Company")
udyam_certificate("T03", "UDYAM-WB-00-1029713", "Blue Lotus Kitchens Pvt Ltd", "Kolkata")
signatory_id("T03", "Neha Verma", "Director", "Blue Lotus Kitchens Pvt Ltd", "2028-01-01")
address_proof("T03", "Blue Lotus Kitchens Pvt Ltd", "2026-06-15")

# T04: REJECT - address proof far older than the 90-day limit; everything else is clean.
gst_certificate("T04", "36KNNXK2611U1ZM", "Classic Unisex Salon", "Classic Unisex Salon", "Proprietorship")
udyam_certificate("T04", "UDYAM-KR-00-3490370", "Classic Unisex Salon", "Kochi")
signatory_id("T04", "Classic Unisex Salon", "Proprietor", "Classic Unisex Salon", "2028-01-01")
address_proof("T04", "Classic Unisex Salon", "2025-10-01")  # ~287 days before TODAY

# T05: NEEDS REVIEW - Udyam certificate simply not provided (missing_doc).
gst_certificate("T05", "29CPSXS6426Z1ZL", "Nair General Store", "Nair General Store", "Proprietorship")
signatory_id("T05", "Nair General Store", "Proprietor", "Nair General Store", "2028-01-01")
address_proof("T05", "Nair General Store", "2026-05-20")

# T06: NEEDS REVIEW - the signatory is not the proprietor named on the GST certificate.
gst_certificate("T06", "27UOIXN0412X1ZA", "Priya Nair (Prop. Moonlight Medicals)", "Moonlight Medicals", "Proprietorship")
udyam_certificate("T06", "UDYAM-MP-00-9974500", "Moonlight Medicals", "Bhopal")
signatory_id("T06", "Rajesh Kumar", "Manager", "Moonlight Medicals", "2028-01-01")
address_proof("T06", "Moonlight Medicals", "2026-05-20")

print("wrote", len(os.listdir(OUT_DIR)), "files to", OUT_DIR)
