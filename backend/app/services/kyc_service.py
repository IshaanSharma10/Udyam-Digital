"""Wraps core.kyc for the upload/verdict/specimen endpoints.

The combined verdict (/api/kyc/verdict) must reflect the *same* checks the specimen flow does -
cross-document name consistency, address-proof staleness, signatory-vs-proprietor, ID expiry -
not just each document's own quick preview. So every uploaded document is persisted under its
consent_id, and the combined verdict is computed by calling core.kyc.validate_applicant() on that
consent's own folder - the exact same unchanged function the K01-K12 specimens use, just pointed
at real uploads instead of the specimen folder. Nothing here re-implements or special-cases that
logic; an application here is simply identified by its consent_id (see DECISIONS.md)."""
import datetime as dt
import json
import os
import re
import shutil
import tempfile

from core import kyc
from core.engine import DATA_DIR, TODAY

_REGISTRIES = None
_CACHE = None
CACHE_PATH = os.path.join(os.path.dirname(__file__), "..", "kyc_cache.json")

UPLOAD_ROOT = os.path.join(tempfile.gettempdir(), "udyam_kyc_uploads")


def _consent_dir(consent_id: str) -> str:
    safe_id = re.sub(r"[^A-Za-z0-9_-]", "", consent_id)
    path = os.path.join(UPLOAD_ROOT, safe_id)
    os.makedirs(path, exist_ok=True)
    return path


def _consent_has_uploads(consent_id: str) -> bool:
    path = os.path.join(UPLOAD_ROOT, re.sub(r"[^A-Za-z0-9_-]", "", consent_id))
    return os.path.isdir(path) and bool(os.listdir(path))


def _forget_uploads(consent_id: str):
    path = os.path.join(UPLOAD_ROOT, re.sub(r"[^A-Za-z0-9_-]", "", consent_id))
    shutil.rmtree(path, ignore_errors=True)


def registries():
    global _REGISTRIES
    if _REGISTRIES is None:
        _REGISTRIES = kyc.Registries()
    return _REGISTRIES


def specimen_cache():
    global _CACHE
    if _CACHE is None:
        with open(CACHE_PATH) as f:
            _CACHE = json.load(f)
    return _CACHE


def get_specimen(app_id: str):
    cache = specimen_cache()
    for r in cache["results"]:
        if r["app"] == app_id:
            return {**r, "cached": True}
    return None


def check_single_document(consent_id: str, doc_type: str, file_bytes: bytes):
    """Save the uploaded document under its consent_id (for the combined verdict later) and run a
    quick single-document preview check (blur/skew + its own GSTIN/Udyam check where applicable),
    for immediate per-slot feedback in the UI."""
    path = os.path.join(_consent_dir(consent_id), f"{consent_id}_{doc_type}.png")
    with open(path, "wb") as f:
        f.write(file_bytes)
    try:
        info = kyc.read_document(path)
        findings = []
        if info.get("unreadable"):
            findings.append({
                "severity": "review", "code": "unreadable",
                "message": f"{doc_type.replace('_', ' ')} is too blurry to read (sharpness {info['blur']:.0f}); ask the owner to re-upload a clear photo",
            })
        elif info.get("skew"):
            findings.append({
                "severity": "info", "code": "deskewed",
                "message": f"{doc_type.replace('_', ' ')} was tilted {info['skew']:.1f} degrees and straightened before reading",
            })
        reg = registries()
        if doc_type == "gst_certificate" and not info.get("unreadable"):
            r = kyc.gstin_vote(info["gray"], reg)
            gstin = r.get("gstin", "")
            if r["status"] == "match":
                rec = r["record"]
                if rec.status != "Active":
                    findings.append({"severity": "reject", "code": "gstin_status",
                                      "message": f"GSTIN {kyc.mask(gstin)} is {rec.status.upper()} in the registry; cannot be used for KYC"})
                else:
                    findings.append({"severity": "info", "code": "gstin_ok",
                                      "message": f"GSTIN {kyc.mask(gstin)} verified: active ({r['detail']})"})
            elif r["status"] == "discrepancy":
                findings.append({"severity": "review", "code": "gstin_mismatch",
                                  "message": f"GSTIN on the certificate ({kyc.mask(gstin)}) does not match the registry; {r['detail']}"})
            else:
                findings.append({"severity": "review", "code": "gstin_unknown",
                                  "message": f"GSTIN could not be verified: {r['detail']}"})
        elif doc_type == "udyam_certificate" and not info.get("unreadable"):
            lines = info["lines"]
            parsed = kyc.parse_udyam(lines)
            if not parsed["number_raw"]:
                findings.append({"severity": "review", "code": "udyam_blank",
                                  "message": "Udyam certificate has no registration number (blank or illegible)"})
            else:
                num = re.sub(r"\s+", "", parsed["number_raw"]).upper()
                if not kyc.udyam_format_ok(num):
                    findings.append({"severity": "review", "code": "udyam_format",
                                      "message": f"Udyam number '{num}' is not in the expected format"})
                elif num not in reg.u.index:
                    findings.append({"severity": "review", "code": "udyam_unknown",
                                      "message": f"Udyam number {kyc.mask(num)} not found in the registry"})
                else:
                    findings.append({"severity": "info", "code": "udyam_ok",
                                      "message": f"Udyam {kyc.mask(num)} verified"})
        elif doc_type == "address_proof" and not info.get("unreadable"):
            # Staleness only needs this one document's own bill date - mirrors the exact same
            # threshold and message core.kyc.validate_applicant() uses, so this preview can never
            # disagree with the combined verdict about what "too old" means.
            b = kyc.parse_bill(info["lines"])
            if b["date"]:
                try:
                    age = (TODAY - dt.date.fromisoformat(b["date"])).days
                    if age > 90:
                        findings.append({"severity": "reject", "code": "stale_address_proof",
                                          "message": f"Address proof is {age} days old (limit 90 days)"})
                except ValueError:
                    findings.append({"severity": "review", "code": "bill_date",
                                      "message": f"Could not read the bill date '{b['date']}'"})
        elif doc_type == "signatory_id" and not info.get("unreadable"):
            # ID expiry, likewise self-contained - "is this signatory vs. the proprietor" still
            # needs the GST certificate too, so that check stays exclusive to the combined verdict.
            i = kyc.parse_id(info["lines"])
            if i["valid_till"]:
                try:
                    if dt.date.fromisoformat(i["valid_till"]) < TODAY:
                        findings.append({"severity": "reject", "code": "id_expired",
                                          "message": f"Signatory ID expired on {i['valid_till']}"})
                except ValueError:
                    pass
        sev = {f["severity"] for f in findings}
        verdict = "REJECT" if "reject" in sev else "NEEDS REVIEW" if "review" in sev else "PASS"
        return {"doc_type": doc_type, "verdict": verdict, "findings": findings}
    except Exception:
        # don't keep a file we failed to even preview-check
        try:
            os.remove(path)
        except OSError:
            pass
        raise


def combined_verdict(consent_id: str):
    """The authoritative combined verdict for everything uploaded under this consent_id so far -
    computed by core.kyc.validate_applicant() itself (unchanged), not by re-combining each
    document's own quick preview, so cross-document checks (name consistency, address-proof
    staleness, signatory vs proprietor, ID expiry, a missing document) all apply exactly as they
    do for the K01-K12 specimens. Returns None if nothing has been uploaded for this consent_id.
    Deliberately idempotent (the raw images are kept, not deleted here) - the UI may reasonably
    ask for this consent's verdict more than once (e.g. a preview, then the final check before
    checkout); forget_uploads() below is for the caller to invoke once the consent's KYC step is
    truly finished, not on every read."""
    if not _consent_has_uploads(consent_id):
        return None
    folder = _consent_dir(consent_id)
    reg = registries()
    result = kyc.validate_applicant(folder, consent_id, reg)
    findings = [{"severity": sev, "code": code, "message": msg} for sev, code, msg in result["findings"]]
    return {"verdict": result["verdict"], "findings": findings}


def forget_uploads(consent_id: str):
    """Discard this consent's raw uploaded images - call once its KYC step is done with them."""
    _forget_uploads(consent_id)
