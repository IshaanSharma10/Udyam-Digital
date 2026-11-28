import json
import os

from fastapi.testclient import TestClient
from app.main import app
from core import kyc as core_kyc

client = TestClient(app)
DOC_DIR = os.path.join(os.path.dirname(__file__), "..", "data", "kyc_documents")


def test_specimens_match_reference():
    assert client.get("/api/kyc/specimen/K01").json()["verdict"] == "REJECT"
    assert client.get("/api/kyc/specimen/K02").json()["verdict"] == "PASS"
    assert client.get("/api/kyc/specimen/K06").json()["verdict"] == "NEEDS REVIEW"


def test_specimen_results_are_cached():
    assert client.get("/api/kyc/specimen/K03").json()["cached"] is True


def test_unknown_specimen_404():
    assert client.get("/api/kyc/specimen/K99").status_code == 404


def test_upload_without_consent_is_refused():
    with open(os.path.join(DOC_DIR, "K01_gst_certificate.png"), "rb") as f:
        r = client.post(
            "/api/kyc/upload",
            data={"consent_id": "does-not-exist", "document_type": "gst_certificate"},
            files={"file": ("doc.png", f, "image/png")},
        )
    assert r.status_code == 400


def _consent():
    r = client.post("/api/consent", json={"purpose": "kyc", "text": "I consent", "text_version": "v1"})
    return r.json()["consent_id"]


def test_upload_and_verdict_for_rejected_specimen():
    consent_id = _consent()
    with open(os.path.join(DOC_DIR, "K01_gst_certificate.png"), "rb") as f:
        r = client.post(
            "/api/kyc/upload",
            data={"consent_id": consent_id, "document_type": "gst_certificate"},
            files={"file": ("doc.png", f, "image/png")},
        )
    assert r.status_code == 200
    assert r.json()["verdict"] == "REJECT"
    v = client.post("/api/kyc/verdict", data={"consent_id": consent_id})
    assert v.status_code == 200 and v.json()["verdict"] == "REJECT"


def test_full_gstin_never_in_response():
    import re
    pattern = re.compile(r"\b\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]\b")
    for sid in ("K01", "K02", "K06"):
        body = json.dumps(client.get(f"/api/kyc/specimen/{sid}").json())
        assert not pattern.search(body), body


def test_specimen_refresh_threshold_mirrors_core_kyc_literal():
    # core/kyc.py is protected (never edited outside its own tests) and has no named constant for
    # its stale_address_proof threshold - scripts/refresh_specimen_address_proofs.py mirrors it as
    # a plain int so it can decide when to rewrite a specimen without importing from core/kyc.py.
    # If that literal ever changes, this must fail loudly rather than silently drift out of sync.
    import inspect

    from scripts.refresh_specimen_address_proofs import ADDRESS_PROOF_MAX_AGE_DAYS

    source = inspect.getsource(core_kyc)
    assert f"age > {ADDRESS_PROOF_MAX_AGE_DAYS}:" in source


def test_specimens_are_never_allowed_to_go_stale_unnoticed():
    # Every real K01-K12 specimen must currently read back as fresh enough that
    # core.kyc.validate_applicant would never reject it for staleness alone - this is what
    # app.main's startup hook (ensure_specimens_fresh) guarantees on every server boot.
    from scripts.refresh_specimen_address_proofs import ADDRESS_PROOF_MAX_AGE_DAYS, DOC_DIR, _days_old

    for i in range(1, 13):
        specimen = f"K{i:02d}"
        path = os.path.join(DOC_DIR, f"{specimen}_address_proof.png")
        info = core_kyc.read_document(path)
        parsed = core_kyc.parse_bill(info["lines"])
        age = _days_old(parsed["date"])
        assert age is not None, f"{specimen}: address proof date unreadable"
        assert age < ADDRESS_PROOF_MAX_AGE_DAYS, f"{specimen}: address proof is {age} days old"
