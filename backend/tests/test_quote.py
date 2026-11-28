from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)


def quote_for(**profile_overrides):
    profile = {"segment": "prof", "employees": 5, "sites": 1, "city": "Delhi", "city_tier": 1, "has_gstin": True}
    profile.update(profile_overrides)
    r = client.post("/api/quote", json={"profile": profile})
    assert r.status_code == 200
    return r.json()


def test_office_pro_matches_deck():
    r = quote_for(segment="prof", employees=5)
    assert tuple(r["catalogue_range"]) == (4715, 6290) and r["contract_months"] == 12


def test_chain_connect_matches_deck():
    r = quote_for(segment="multi", employees=40, sites=3)
    assert tuple(r["catalogue_range"]) == (18279, 24579) and r["setup_total"] == 37800 and r["contract_months"] == 24


def test_dukaan_starter_matches_deck():
    r = quote_for(segment="micro", employees=2, city_tier=2, has_gstin=False)
    assert tuple(r["catalogue_range"]) == (1797, 2397) and r["setup_total"] == 2500


def test_plant_connect_matches_deck():
    r = quote_for(segment="mfg", employees=15, devices=10)
    assert tuple(r["catalogue_range"]) == (16359, 23734) and r["setup_total"] == 44000


def test_quote_has_id():
    r = quote_for()
    assert r["quote_id"].startswith("Q-")
