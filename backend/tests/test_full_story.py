import pandas as pd
from fastapi.testclient import TestClient

from app.main import app
from app.services.quotes import make_quote
from core import kyc
from core.engine import DATA_DIR, Profile

client = TestClient(app)
REG_DF = pd.read_csv(f"{DATA_DIR}/mock_gstin_registry.csv")


def post(gstin):
    r = client.post("/api/full-story", json={"gstin": gstin})
    assert r.status_code == 200
    return r.json()


def test_known_active_gstin_returns_all_panels():
    active = REG_DF[REG_DF.status == "Active"].iloc[0]
    body = post(active.gstin)
    assert "error" not in body
    assert body["step2_registry"]["status"] == "Active"
    assert body["step3_profile"]["trade_name"] == active.trade_name
    assert body["step4_bundle"]["items"]
    assert body["step5_readiness"]["current"]["total"] >= 0
    assert "top_products" in body["step6_peer_insights"]
    assert body["step7_kyc_prefill"]["prefilled"]["legal_name"]["value"] == active.legal_name
    assert body["step7_kyc_prefill"]["needed"] == [
        {"document": "udyam_certificate", "status": "needed"},
        {"document": "signatory_id", "status": "needed"},
        {"document": "address_proof", "status": "needed"},
    ]
    assert active.trade_name in body["step8_share_message"]


def test_cancelled_gstin_returns_status_and_fallback_but_continues():
    cancelled = REG_DF[REG_DF.status == "Cancelled"].iloc[0]
    body = post(cancelled.gstin)
    assert body["step2_registry"]["status"] == "Cancelled"
    assert "reactivate" in body["step2_registry"]["next_step_message"].lower() or \
           "cancelled" in body["step2_registry"]["next_step_message"].lower()
    # remaining panels still present
    assert body["step4_bundle"]["items"]
    assert body["step3_profile"]["trade_name"] == cancelled.trade_name


def test_invalid_checksum_returns_error_and_nearest_match():
    active = REG_DF[REG_DF.status == "Active"].iloc[0]
    bad = active.gstin[:-1] + ("X" if active.gstin[-1] != "X" else "Y")
    body = post(bad)
    assert body["error"]["code"] == "invalid_checksum"
    assert body["error"]["nearest_match"] == kyc.mask(active.gstin)


def test_not_found_gstin():
    base = "27ZZPZZ9999Z1Z"
    candidate = base + kyc.gst_checksum(base)
    assert candidate not in set(REG_DF.gstin)
    body = post(candidate)
    assert body["error"]["code"] == "not_found"


def test_bundle_price_matches_build_bundle_for_same_profile():
    active = REG_DF[REG_DF.status == "Active"].iloc[0]
    body = post(active.gstin)
    p = body["step3_profile"]
    profile = Profile(
        business_type=active.trade_name, segment=p["segment"], employees=p["employees"], sites=p["sites"],
        city=p["city"], city_tier=p["city_tier"], has_gstin=True, budget_inr=None,
        fibre_feasible=body["step4_bundle"]["items"][0] is not None,  # feasibility already baked into the quote
        devices=10 if p["segment"] == "mfg" else 0,
    )
    # fibre_feasible must match exactly what full_story used - read it back from the trace instead
    # of recomputing, since the hash-based simulation must be identical for this to be meaningful.
    from app.services.advisor import fibre_feasible_for
    profile.fibre_feasible = fibre_feasible_for(p["city"], p["city_tier"])
    expected = make_quote(profile)
    assert body["step4_bundle"]["monthly_incl_gst"] == expected["monthly_incl_gst"]
    assert tuple(body["step4_bundle"]["catalogue_range"]) == expected["catalogue_range"]
    assert body["step4_bundle"]["template"] == expected["template"]


def test_peer_insights_percentages_add_up_correctly():
    active = REG_DF[REG_DF.status == "Active"].iloc[0]
    body = post(active.gstin)
    peers = body["step6_peer_insights"]
    for p in peers["top_products"]:
        assert p["total"] == peers["matched_count"]
        if p["total"]:
            assert abs(p["percentage"] - round(p["count"] / p["total"] * 100, 1)) < 0.05


def test_readiness_score_increases_with_bundle():
    active = REG_DF[REG_DF.status == "Active"].iloc[0]
    body = post(active.gstin)
    r = body["step5_readiness"]
    assert r["bundle"]["total"] > r["current"]["total"]
    for cat in ("connectivity", "communication", "security", "operations", "compliance"):
        assert r["bundle"][cat] >= r["current"][cat]


def test_share_message_has_business_name_and_price():
    active = REG_DF[REG_DF.status == "Active"].iloc[0]
    body = post(active.gstin)
    msg = body["step8_share_message"]
    assert active.trade_name in msg
    price_str = f"{body['step4_bundle']['monthly_incl_gst']:,}"
    assert price_str in msg


def test_full_gstin_never_appears_unmasked():
    import re
    active = REG_DF[REG_DF.status == "Active"].iloc[0]
    body = post(active.gstin)
    text = str(body)
    pattern = re.compile(r"\b\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]\b")
    assert not pattern.search(text)
