from fastapi.testclient import TestClient
from app.main import app
from app.security import STAFF_USERNAME, STAFF_PASSWORD

client = TestClient(app)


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


def _activated_order():
    quote_id, consent_id = _quote(), _consent()
    order_id = client.post(
        "/api/orders", json={"quote_id": quote_id, "consent_id": consent_id, "kyc_verdict": "PASS"}
    ).json()["order_id"]
    for _ in range(4):
        client.post(f"/api/orders/{order_id}/advance")
    return order_id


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
