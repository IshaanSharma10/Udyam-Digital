"""Smart KYC: GSTIN/Udyam validation, registry lookup, OCR with preprocessing, cross-document checks."""
import os, re, datetime as dt
import cv2, numpy as np, pandas as pd
from rapidfuzz import fuzz
import pytesseract
if os.getenv("TESSERACT_CMD"): pytesseract.pytesseract.tesseract_cmd = os.getenv("TESSERACT_CMD")
elif os.name == "nt" and os.path.exists(r"C:\Program Files\Tesseract-OCR\tesseract.exe"):
    pytesseract.pytesseract.tesseract_cmd = r"C:\Program Files\Tesseract-OCR\tesseract.exe"
from .engine import TODAY, DATA_DIR

CH = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
D2L = {"0": "O", "1": "I", "5": "S", "8": "B", "2": "Z", "6": "G"}
L2D = {"O": "0", "I": "1", "L": "1", "S": "5", "B": "8", "Z": "2", "G": "6", "D": "0", "Q": "0"}

def mask(s): return s if len(s) < 8 else s[:4] + "*" * (len(s) - 7) + s[-3:]
def gst_checksum(s14):
    tot = 0
    for i, c in enumerate(s14):
        v = CH.index(c) * (1 if i % 2 == 0 else 2); tot += v // 36 + v % 36
    return CH[(36 - tot % 36) % 36]
def gst_format_ok(s): return bool(re.fullmatch(r"\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]", s))   # 4th PAN char X accepted
def gst_valid(s): return gst_format_ok(s) and gst_checksum(s[:14]) == s[14]
def udyam_format_ok(s): return bool(re.fullmatch(r"UDYAM-[A-Z]{2}-\d{2}-\d{7}", s))

def structural_fix(raw):
    """Fix OCR letter/digit confusions using the GSTIN structure: dd AAAAA dddd A c Z c."""
    s = re.sub(r"[^0-9A-Za-z]", "", raw).upper()
    if len(s) < 14: return s
    s = s[:15] if len(s) >= 15 else s
    kinds = "DDLLLLLDDDDLXZX"
    out = []
    for i, c in enumerate(s):
        k = kinds[i] if i < 15 else "X"
        if k == "D" and not c.isdigit(): c = L2D.get(c, c)
        elif k == "L" and not c.isalpha(): c = D2L.get(c, c)
        elif k == "Z": c = "Z"
        out.append(c)
    s = "".join(out)
    if len(s) == 15 and not gst_valid(s):          # resolve ambiguous last char via checksum
        s = s[:14] + gst_checksum(s[:14])
        s = s if False else "".join(out)           # keep as read; checksum failure is reported, not hidden
    return s

class Registries:
    def __init__(self, d=None):
        d = d or DATA_DIR
        self.g = pd.read_csv(os.path.join(d, "mock_gstin_registry.csv")).set_index("gstin")
        self.u = pd.read_csv(os.path.join(d, "mock_udyam_registry.csv")).set_index("udyam_number")
    def gstin(self, s): return self.g.loc[s] if s in self.g.index else None
    def nearest_gstin(self, s, maxd=2):
        best = None
        for g in self.g.index:
            if g[:2] != s[:2] and g[2:7] != s[2:7]: continue
            d = sum(a != b for a, b in zip(g, s)) if len(g) == len(s) else 99
            if d <= maxd and (best is None or d < best[1]): best = (g, d)
        return best

# ---------------- image handling ----------------
def blur_score(gray): return float(cv2.Laplacian(gray, cv2.CV_64F).var())
def skew_angle(gray):
    h, w = gray.shape; s = 600 / max(h, w)
    bw = (cv2.resize(gray, (int(w * s), int(h * s))) < 120).astype("uint8") * 255
    best = (0, -1)
    for a in np.arange(-12, 12.1, 0.5):
        r = cv2.warpAffine(bw, cv2.getRotationMatrix2D((bw.shape[1] / 2, bw.shape[0] / 2), a, 1), (bw.shape[1], bw.shape[0]))
        v = float(r.sum(axis=1).astype(float).var())
        if v > best[1]: best = (a, v)
    return best[0]

def read_document(path):
    """Return dict(lines, blur, skew_fixed). Watermark removal = keep only dark pixels."""
    gray = cv2.imread(path, 0)
    info = {"blur": blur_score(gray), "skew": 0.0}
    if info["blur"] < 100:
        info["lines"] = []; info["unreadable"] = True; return info
    a = skew_angle(gray)
    if abs(a) >= 1.0:
        gray = cv2.warpAffine(gray, cv2.getRotationMatrix2D((gray.shape[1] / 2, gray.shape[0] / 2), a, 1), (gray.shape[1], gray.shape[0]),
                              flags=cv2.INTER_CUBIC, borderValue=255)
        info["skew"] = float(a)
    bw = np.where(gray < 120, 0, 255).astype("uint8")
    if bw.shape[1] < 1400: bw = cv2.resize(bw, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
    txt = pytesseract.image_to_string(bw, config="--psm 6")
    info["lines"] = [l.strip() for l in txt.splitlines() if l.strip()]
    info["unreadable"] = False
    info["bw"] = bw
    info["gray"] = gray
    return info

CANON = str.maketrans({"O": "0", "D": "0", "Q": "0", "I": "1", "L": "1", "J": "1", "S": "5", "B": "8", "Z": "2", "G": "6", "V": "U"})
def canon(s): return s.upper().translate(CANON)

def gstin_field_ocr(bw):
    """Second OCR pass cropped to the value next to the GSTIN label, whitelisted to A-Z0-9."""
    h, w = bw.shape
    d = pytesseract.image_to_data(bw, config="--psm 6", output_type=pytesseract.Output.DICT)
    for i, t in enumerate(d["text"]):
        if t.strip().upper().startswith("GSTIN"):
            x, y, ww, hh = d["left"][i], d["top"][i], d["width"][i], d["height"][i]
            crop = bw[max(0, y - int(hh * 0.6)): y + int(hh * 1.8), x + ww + 10: w - 10]
            crop = cv2.copyMakeBorder(crop, 15, 15, 15, 15, cv2.BORDER_CONSTANT, value=255)
            return re.sub(r"[^0-9A-Z]", "", pytesseract.image_to_string(
                crop, config="--psm 7 -c tessedit_char_whitelist=0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ").upper())
    return ""

def gstin_vote(gray, reg):
    """Read the GSTIN with several threshold/scale variants and take a majority vote (robust to scan noise)."""
    from collections import Counter
    res = []
    for th in (140, 170):
        base = np.where(gray < th, 0, 255).astype("uint8")
        for sc in (1, 1.5, 2):
            bw = cv2.resize(base, None, fx=sc, fy=sc, interpolation=cv2.INTER_CUBIC) if sc != 1 else base
            raw = gstin_field_ocr(bw)
            if raw: res.append(reconcile_gstin(raw, reg))
    if not res: return {"status": "unknown", "gstin": "", "detail": "could not read a GSTIN"}
    m = Counter(r["record"].name if r["status"] == "match" else None for r in res if r["status"] == "match")
    d = Counter(r["gstin"] for r in res if r["status"] == "discrepancy")
    n = len(res)
    if m and m.most_common(1)[0][1] >= max(2, (n + 1) // 2):
        g = m.most_common(1)[0][0]; return next(r for r in res if r["status"] == "match" and r["record"].name == g)
    if d and d.most_common(1)[0][1] >= max(2, (n + 1) // 2):
        g = d.most_common(1)[0][0]; return next(r for r in res if r["status"] == "discrepancy" and r["gstin"] == g)
    return {"status": "unknown", "gstin": res[0]["gstin"], "detail": "readings disagree; image quality too low to confirm"}

def reconcile_gstin(ocr, reg):
    """Match an OCR'd GSTIN to the registry tolerating OCR noise. Inserted/dropped chars and look-alike
    characters (0/O, 1/I/J, 5/S, 8/B, 2/Z) are OCR noise; a genuinely different character is a real discrepancy.
    Returns dict(status: match|discrepancy|unknown, gstin, record, detail)."""
    from rapidfuzz.distance import Levenshtein as Lev
    if len(ocr) < 10: return {"status": "unknown", "gstin": ocr, "detail": "could not read a GSTIN"}
    c = canon(ocr)
    best = min(reg.g.index, key=lambda g: Lev.distance(c, canon(g)))
    ops = Lev.opcodes(c, canon(best)).as_list()          # tuples: (tag, src_start, src_end, dest_start, dest_end)
    d = Lev.distance(c, canon(best))
    if d > 3: return {"status": "unknown", "gstin": ocr, "detail": "no similar GSTIN in the registry"}
    reps = [o for o in ops if o[0] == "replace"]
    if not reps:
        return {"status": "match", "gstin": best, "record": reg.gstin(best), "detail": "matched despite OCR noise" if d else "exact"}
    # real discrepancy: rebuild the number as printed (inserted chars dropped, substituted chars kept), then check the checksum
    printed = list(best)
    for _, i1, i2, j1, j2 in reps:
        for k in range(min(i2 - i1, j2 - j1)): printed[j1 + k] = ocr[i1 + k]
    printed = "".join(printed)
    return {"status": "discrepancy", "gstin": printed, "nearest": best, "record": reg.gstin(best),
            "checksum_ok": gst_valid(printed), "detail": f"differs from registry record at {len(reps)} position(s)"}



def _val(lines, label):
    for l in lines:
        if fuzz.ratio(l[:len(label)].lower(), label.lower()) >= 85: return l[len(label):].strip()
    return None
def _after(lines, label):
    for i, l in enumerate(lines):
        if l.strip().lower() == label.lower() and i + 1 < len(lines): return lines[i + 1]
    return ""
def norm(s): return re.sub(r"[^a-z0-9]", "", s.lower())
def same(a, b, th=88): return bool(a and b) and fuzz.ratio(norm(a), norm(b)) >= th

def parse_gst(lines):
    legal = _val(lines, "Legal name") or ""; trade = _val(lines, "Trade name") or ""
    return {"gstin_raw": _val(lines, "GSTIN") or "", "legal": legal, "trade": trade,
            "constitution": _val(lines, "Constitution") or ""}
def parse_udyam(lines):
    raw = _val(lines, "Udyam reg. number")
    return {"number_raw": raw, "name": _val(lines, "Enterprise name") or "", "city": _val(lines, "City") or ""}
def parse_id(lines):
    return {"name": _after(lines, "Name"), "designation": _after(lines, "Designation"),
            "business": _after(lines, "For business"), "valid_till": _after(lines, "Valid till")}
def parse_bill(lines):
    return {"billed_to": _val(lines, "Billed to") or "", "date": _val(lines, "Bill date") or ""}

# ---------------- applicant validation ----------------
def prop_name(legal):
    m = re.search(r"\(Prop\.\s*(.+?)\)", legal); return m.group(1) if m else None
def proprietor(legal):
    m = re.match(r"(.+?)\s*\(Prop\.", legal); return m.group(1).strip() if m else None

def validate_applicant(folder, app_id, reg: Registries):
    F = []   # findings: (severity, code, message)  severity: reject | review | info
    add = lambda sev, code, msg: F.append((sev, code, msg))
    paths = {t: os.path.join(folder, f"{app_id}_{t}.png") for t in ("gst_certificate", "udyam_certificate", "signatory_id", "address_proof")}
    docs, parsed = {}, {}
    for t, p in paths.items():
        if not os.path.exists(p):
            add("review", "missing_doc", f"{t.replace('_', ' ')} not provided"); continue
        d = read_document(p); docs[t] = d
        if d.get("unreadable"):
            add("review", "unreadable", f"{t.replace('_', ' ')} is too blurry to read (sharpness {d['blur']:.0f}); ask the owner to re-upload a clear photo")
        elif d["skew"]:
            add("info", "deskewed", f"{t.replace('_', ' ')} was tilted {d['skew']:.1f} degrees and straightened before reading")
    L = lambda t: docs[t]["lines"] if t in docs and not docs[t].get("unreadable") else None
    g = parse_gst(L("gst_certificate")) if L("gst_certificate") else None
    u = parse_udyam(L("udyam_certificate")) if L("udyam_certificate") else None
    i = parse_id(L("signatory_id")) if L("signatory_id") else None
    b = parse_bill(L("address_proof")) if L("address_proof") else None
    rec, gstin = None, None
    if g:
        r = gstin_vote(docs["gst_certificate"]["gray"], reg)
        gstin, rec = r["gstin"], r.get("record")
        if r["status"] == "match":
            if rec.status != "Active": add("reject", "gstin_status", f"GSTIN {mask(gstin)} is {rec.status.upper()} in the registry; cannot be used for KYC")
            else: add("info", "gstin_ok", f"GSTIN {mask(gstin)} verified: active ({r['detail']})")
        elif r["status"] == "discrepancy":
            cs = "it also fails the checksum" if not r["checksum_ok"] else "checksum is valid but it is not in the registry"
            add("review", "gstin_mismatch", f"GSTIN on the certificate ({mask(gstin)}) does not match the registry; {cs}. Closest record {mask(r['nearest'])} ({rec.status}). Ask the owner to confirm the number")
            rec = None
        else:
            add("review", "gstin_unknown", f"GSTIN could not be verified: {r['detail']}")
        pn = prop_name(g["legal"]) if g["legal"] else None
        if pn and g["trade"] and not same(pn, g["trade"], 85):
            add("review", "name_conflict", f"Legal name says Prop. '{pn}' but trade name is '{g['trade']}'")
    if u is not None:
        if not u["number_raw"]: add("review", "udyam_blank", "Udyam certificate has no registration number (blank or illegible)")
        else:
            num = re.sub(r"\s+", "", u["number_raw"]).upper()
            if not udyam_format_ok(num): add("review", "udyam_format", f"Udyam number '{num}' is not in the expected format")
            elif num not in reg.u.index: add("review", "udyam_unknown", f"Udyam number {mask(num)} not found in the registry")
            else:
                ur = reg.u.loc[num]
                if not same(ur.enterprise_name, u["name"], 85): add("review", "udyam_name", f"Udyam name '{u['name']}' differs from registry '{ur.enterprise_name}'")
                else: add("info", "udyam_ok", f"Udyam {mask(num)} verified")
    names = {k: v for k, v in {"GST trade name": g and g["trade"], "Udyam": u and u["name"], "ID": i and i["business"], "Bill": b and b["billed_to"]}.items() if v}
    if len(names) >= 2:
        base = next(iter(names.values()))
        bad = [k for k, v in names.items() if not same(v, base, 85)]
        if bad: add("review", "name_across_docs", "Business name is not consistent across documents: " + ", ".join(bad))
    if b and b["date"]:
        try:
            age = (TODAY - dt.date.fromisoformat(b["date"])).days
            if age > 90: add("reject", "stale_address_proof", f"Address proof is {age} days old (limit 90 days)")
        except ValueError: add("review", "bill_date", f"Could not read the bill date '{b['date']}'")
    if i and i["valid_till"]:
        try:
            if dt.date.fromisoformat(i["valid_till"]) < TODAY: add("reject", "id_expired", f"Signatory ID expired on {i['valid_till']}")
        except ValueError: pass
    if i and g and proprietor(g["legal"] or "") and i["name"] and not same(proprietor(g["legal"]), i["name"], 85):
        add("review", "signatory_vs_proprietor", f"Signatory '{i['name']}' is not the proprietor '{proprietor(g['legal'])}'")
    sev = {s for s, _, _ in F}
    verdict = "REJECT" if "reject" in sev else "NEEDS REVIEW" if "review" in sev else "PASS"
    return {"app": app_id, "verdict": verdict, "findings": F, "docs_read": list(docs)}
