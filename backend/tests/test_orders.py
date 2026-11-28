import os
import uuid

from fastapi.testclient import TestClient
from app.main import app
from app.security import STAFF_USERNAME, STAFF_PASSWORD
from app.services.quotes import get_quote

client = TestClient(app)
KYC_DOC_DIR = os.path.join(os.path.dirname(__file__), "..", "data", "kyc_documents")


def _quote():
    r = client.post("/api/quote", json={"profile": {"segment": "micro", "employees": 2, "has_gstin": False}})
    return r.json()["quote_id"]


def _consent():
    r = client.post("/api/consent", json={"purpose": "order", "text": "consent", "text_version": "v1"})
    return r.json()["consent_id"]


def test_order_lifecycle_and_advance_order():
    quote_id, consent_id = _quote(), _consent()
    r = client.post("/api/orders", json={"quote_id": quote_id, "consent_id": consent_id, "kyc_verdict": "PASS"})
    assert r.status_code == 200
    order = r.json()
    order_id = order["order_id"]
    assert order["stage"] == "Placed"

    stages = ["Placed", "KYC verified", "Site survey", "Installation", "Activation"]
    for expected_next in stages[1:]:
        r = client.post(f"/api/orders/{order_id}/advance")
        assert r.json()["stage"] == expected_next

    # stays at Activation, does not walk past it
    r = client.post(f"/api/orders/{order_id}/advance")
    assert r.json()["stage"] == "Activation"


def test_order_requires_known_quote_and_consent():
    r = client.post("/api/orders", json={"quote_id": "bogus", "consent_id": "bogus", "kyc_verdict": "PASS"})
    assert r.status_code == 400


def test_order_refused_when_kyc_actually_rejected_even_if_client_claims_pass():
    # K01 is a known REJECT specimen (cancelled GSTIN). Upload its real documents under a fresh
    # consent, then try to place an order claiming kyc_verdict="PASS" anyway - the server must
    # re-check against what was actually uploaded, not trust the client's own claimed string.
    quote_id, consent_id = _quote(), _consent()
    for doc_type in ("gst_certificate", "udyam_certificate", "signatory_id", "address_proof"):
        with open(os.path.join(KYC_DOC_DIR, f"K01_{doc_type}.png"), "rb") as f:
            r = client.post(
                "/api/kyc/upload",
                data={"consent_id": consent_id, "document_type": doc_type},
                files={"file": (f"K01_{doc_type}.png", f, "image/png")},
            )
            assert r.status_code == 200

    r = client.post(
        "/api/orders",
        json={"quote_id": quote_id, "consent_id": consent_id, "kyc_verdict": "PASS"},
    )
    assert r.status_code == 400
    assert "rejected" in r.json()["detail"].lower()


def _activated_order():
    quote_id, consent_id = _quote(), _consent()
    order_id = client.post(
        "/api/orders", json={"quote_id": quote_id, "consent_id": consent_id, "kyc_verdict": "PASS"}
    ).json()["order_id"]
    for _ in range(4):
        client.post(f"/api/orders/{order_id}/advance")
    return order_id


def _multi_quote():
    r = client.post(
        "/api/quote",
        json={"profile": {"segment": "multi", "employees": 40, "sites": 5, "has_gstin": True, "city_tier": 1}},
    )
    return r.json()["quote_id"]


def test_cancel_requires_an_activated_order():
    quote_id, consent_id = _quote(), _consent()
    order_id = client.post(
        "/api/orders", json={"quote_id": quote_id, "consent_id": consent_id, "kyc_verdict": "PASS"}
    ).json()["order_id"]
    # Not yet activated - the retention offer still works (it only reads the quote), but pausing
    # a service that was never switched on doesn't make sense.
    assert client.post(f"/api/orders/{order_id}/request-cancel").status_code == 200
    assert client.post(f"/api/orders/{order_id}/pause", json={"months": 1}).status_code == 400


def test_pause_resume_cancel_lifecycle():
    order_id = _activated_order()

    offer = client.post(f"/api/orders/{order_id}/request-cancel").json()
    assert offer["pause_offer"]["monthly_hold_fee"] < offer["current_monthly_incl_gst"]
    assert offer["pause_offer"]["max_months"] == 3

    r = client.post(f"/api/orders/{order_id}/pause", json={"months": 1, "reason": "seasonal lull"})
    assert r.status_code == 200
    paused = r.json()
    assert paused["status"] == "Paused"
    assert paused["paused_until"]

    staff_view = client.get(
        "/api/staff/paused-orders", auth=(STAFF_USERNAME, STAFF_PASSWORD),
    ).json()["orders"]
    assert any(o["order_id"] == order_id for o in staff_view)

    # can't pause an already-paused order
    assert client.post(f"/api/orders/{order_id}/pause", json={"months": 1}).status_code == 400

    r = client.post(f"/api/orders/{order_id}/resume")
    assert r.status_code == 200
    assert r.json()["status"] == "Active"

    r = client.post(f"/api/orders/{order_id}/cancel", json={"reason": "closing the shop"})
    assert r.status_code == 200
    assert r.json()["status"] == "Cancelled"

    # can't cancel twice
    assert client.post(f"/api/orders/{order_id}/cancel", json={}).status_code == 400


def test_seasonal_boost_lifecycle():
    # July (TODAY's default month) falls in the monsoon window for every segment.
    order_id = _activated_order()

    r = client.get(f"/api/orders/{order_id}/seasonal-boost")
    assert r.status_code == 200
    offer = r.json()["offer"]
    assert offer is not None
    assert offer["window_key"] == "monsoon_enquiries"
    assert offer["added_monthly_incl_gst"] > 0
    assert offer["boosted_monthly_incl_gst"] > offer["current_monthly_incl_gst"]

    r = client.post(f"/api/orders/{order_id}/seasonal-boost/apply")
    assert r.status_code == 200
    order = r.json()
    assert order["active_boost"]["window_key"] == "monsoon_enquiries"
    assert order["active_boost"]["until"]

    # applying again just re-applies the same (idempotent) offer rather than erroring
    assert client.post(f"/api/orders/{order_id}/seasonal-boost/apply").status_code == 200

    r = client.post(f"/api/orders/{order_id}/seasonal-boost/end")
    assert r.status_code == 200
    assert r.json()["active_boost"] is None

    # nothing left to end
    assert client.post(f"/api/orders/{order_id}/seasonal-boost/end").status_code == 400


def test_seasonal_window_selection_is_segment_and_month_aware():
    from app.services.seasonal import _active_window_for_segment
    import datetime as dt

    # September: no window covers "prof" (monsoon ends in August, tax season is Jan-Mar).
    assert _active_window_for_segment("prof", dt.date(2026, 9, 1)) is None
    # October: festive_rush covers "micro" and "multi" but not "prof" or "mfg".
    assert _active_window_for_segment("micro", dt.date(2026, 10, 15))["key"] == "festive_rush"
    assert _active_window_for_segment("prof", dt.date(2026, 10, 15)) is None
    # February: tax_season for "prof", dispatch_push for "mfg".
    assert _active_window_for_segment("prof", dt.date(2026, 2, 1))["key"] == "tax_season"
    assert _active_window_for_segment("mfg", dt.date(2026, 2, 1))["key"] == "dispatch_push"


def test_bill_shock_message_logged_at_installation_stage():
    quote_id, consent_id = _quote(), _consent()
    order_id = client.post(
        "/api/orders", json={"quote_id": quote_id, "consent_id": consent_id, "kyc_verdict": "PASS"}
    ).json()["order_id"]
    client.post(f"/api/orders/{order_id}/advance")  # KYC verified
    client.post(f"/api/orders/{order_id}/advance")  # Site survey
    r = client.post(f"/api/orders/{order_id}/advance")  # Installation - bill-shock message fires here
    assert r.json()["stage"] == "Installation"
    messages = [e["message"] for e in r.json()["events"]]
    assert any("first bill" in m for m in messages)


def test_setup_emi_split_and_pay_installments():
    # Chain Connect's setup fee is well above MIN_SETUP_FOR_EMI, so 3/6-month plans are offered.
    quote_id, consent_id = _multi_quote(), _consent()
    quote = client.get(f"/api/quote/{quote_id}/emi-options").json()
    assert set(quote.keys()) == {"1", "3", "6"}
    three_month_plan = quote["3"]["installments_incl_gst"]
    assert len(three_month_plan) == 3

    order = client.post(
        "/api/orders",
        json={"quote_id": quote_id, "consent_id": consent_id, "kyc_verdict": "PASS", "setup_emi_months": 3},
    ).json()
    order_id = order["order_id"]
    assert order["setup_emi_months"] == 3
    assert order["setup_emi_plan"] == three_month_plan
    assert order["setup_emi_paid_count"] == 0

    for i in range(3):
        r = client.post(f"/api/orders/{order_id}/pay-installment")
        assert r.status_code == 200
        assert r.json()["setup_emi_paid_count"] == i + 1

    # nothing left to pay
    assert client.post(f"/api/orders/{order_id}/pay-installment").status_code == 400


def test_setup_emi_not_offered_below_minimum_setup_fee():
    # Dukaan Starter's setup fee is well under MIN_SETUP_FOR_EMI - only "pay upfront" is offered,
    # and asking for a 3-month split directly is silently ignored rather than honoured.
    quote_id, consent_id = _quote(), _consent()
    assert 0 < get_quote(quote_id)["setup_total"] < 5000

    options = client.get(f"/api/quote/{quote_id}/emi-options").json()
    assert set(options.keys()) == {"1"}

    order = client.post(
        "/api/orders",
        json={"quote_id": quote_id, "consent_id": consent_id, "kyc_verdict": "PASS", "setup_emi_months": 3},
    ).json()
    assert order["setup_emi_months"] == 1
    assert len(order["setup_emi_plan"]) == 1


def test_add_site_for_chain_connect_order():
    quote_id, consent_id = _multi_quote(), _consent()
    order_id = client.post(
        "/api/orders", json={"quote_id": quote_id, "consent_id": consent_id, "kyc_verdict": "PASS"}
    ).json()["order_id"]
    for _ in range(4):
        client.post(f"/api/orders/{order_id}/advance")

    offer = client.get(f"/api/orders/{order_id}/add-site").json()["offer"]
    assert offer is not None
    assert offer["new_sites"] == offer["current_sites"] + 1
    assert offer["added_monthly_incl_gst"] > 0

    order = client.post(f"/api/orders/{order_id}/add-site", json={}).json()
    assert any("Added 1 site" in e["message"] for e in order["events"])

    # The mutation is persisted on the order's own stored quote - a fresh preview now reads
    # current_sites as the post-mutation count, confirming the change actually took effect.
    after = client.get(f"/api/orders/{order_id}/add-site").json()["offer"]
    assert after["current_sites"] == offer["new_sites"]


def test_add_site_rejected_for_non_multi_site_order():
    order_id = _activated_order()  # micro segment, Dukaan Starter - not a Chain Connect bundle
    assert client.get(f"/api/orders/{order_id}/add-site").json()["offer"] is None
    assert client.post(f"/api/orders/{order_id}/add-site", json={}).status_code == 400


def test_orders_linked_and_looked_up_by_gstin():
    # A fresh, random-but-validly-shaped GSTIN per run - the shared SQLite file isn't reset between
    # test runs, so a fixed constant here would accumulate matches across repeated runs instead of
    # exercising a clean lookup.
    gstin = "27" + uuid.uuid4().hex[:10].upper() + "1Z5"
    quote_id, consent_id = _quote(), _consent()
    order_id = client.post(
        "/api/orders",
        json={"quote_id": quote_id, "consent_id": consent_id, "kyc_verdict": "PASS", "gstin": gstin},
    ).json()["order_id"]

    # Looking it up with stray spaces/lowercase still matches - same normalization as elsewhere.
    found = client.get(f"/api/orders/by-gstin/{gstin.lower()}").json()["orders"]
    assert len(found) == 1
    assert found[0]["order_id"] == order_id
    assert found[0]["quote"]["quote_id"] == quote_id  # the order's own priced snapshot, not re-fetched

    # An order placed without a GSTIN (the plain advisor flow, no number ever entered) never shows
    # up under any GSTIN lookup.
    other_quote_id, other_consent_id = _quote(), _consent()
    client.post(
        "/api/orders",
        json={"quote_id": other_quote_id, "consent_id": other_consent_id, "kyc_verdict": "PASS"},
    )
    assert len(client.get(f"/api/orders/by-gstin/{gstin}").json()["orders"]) == 1

    assert client.get("/api/orders/by-gstin/00NOTAREALGSTIN").json()["orders"] == []
