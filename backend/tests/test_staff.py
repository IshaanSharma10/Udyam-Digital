from fastapi.testclient import TestClient
from app.main import app
from app.security import STAFF_USERNAME, STAFF_PASSWORD

client = TestClient(app)
client.auth = (STAFF_USERNAME, STAFF_PASSWORD)


def test_simulator_defaults():
    r = client.post("/api/staff/simulate", json={})
    assert r.status_code == 200
    body = r.json()
    assert body["activations"] == 576 and body["rate_pct"] == 11.5


def test_simulator_half_recoveries():
    r = client.post("/api/staff/simulate", json={
        "contact": 0.025, "visits": 0.075, "quote": 0.10, "price": 0.015,
        "paperwork": 0.175, "install_and_payment": 0.125,
    })
    body = r.json()
    assert body["activations"] == 463 and body["rate_pct"] == 9.3


def test_leads_endpoint():
    r = client.get("/api/staff/leads")
    assert r.status_code == 200
    leads = r.json()["leads"]
    assert leads and {"reason", "next_action", "owner"} <= leads[0].keys()


def test_insights_segment_column_is_cost_per_lead():
    r = client.get("/api/staff/insights")
    assert r.status_code == 200
    segments = r.json()["segments"]
    assert "cost_per_lead" in segments[0]
    assert "cost_per_activation" not in segments[0]


def test_staff_routes_require_auth():
    unauthenticated = TestClient(app)
    assert unauthenticated.get("/api/staff/leads").status_code == 401
    assert unauthenticated.get("/api/staff/insights").status_code == 401
    assert unauthenticated.get("/api/staff/paused-orders").status_code == 401
    assert unauthenticated.post("/api/staff/simulate", json={}).status_code == 401

    wrong_creds = TestClient(app)
    wrong_creds.auth = (STAFF_USERNAME, "not-the-password")
    assert wrong_creds.get("/api/staff/leads").status_code == 401


def test_public_stats_needs_no_auth():
    # The landing page's vanity stats bar is deliberately public - unlike /api/staff/insights,
    # it exposes only four aggregate numbers, never the segment/cost/propensity breakdown.
    unauthenticated = TestClient(app)
    r = unauthenticated.get("/api/public/stats")
    assert r.status_code == 200
    body = r.json()
    assert {"leads_analysed", "activated_last_quarter", "activation_rate_pct", "blended_cost_per_lead"} == set(body)
