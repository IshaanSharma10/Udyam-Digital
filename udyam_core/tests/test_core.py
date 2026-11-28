import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import pytest, engine, kyc
from engine import Profile, build_bundle, load_catalogue
cat = load_catalogue()

def tot(p, t=None): return build_bundle(p, t, cat=cat)

def test_office_pro_matches_deck():
    r = tot(Profile(segment="prof", employees=5)); assert r["catalogue_range"] == (4715, 6290) and r["contract_months"] == 12
def test_chain_connect_matches_deck():
    r = tot(Profile(segment="multi", employees=40, sites=3)); assert r["catalogue_range"] == (18279, 24579) and r["setup_total"] == 37800 and r["contract_months"] == 24
def test_dukaan_starter_needs_no_gstin():
    r = tot(Profile(segment="micro", employees=2, city_tier=2, has_gstin=False)); assert r["catalogue_range"] == (1797, 2397) and r["setup_total"] == 2500 and not r["excluded"]
def test_plant_connect_matches_deck():
    r = tot(Profile(segment="mfg", employees=15, devices=10)); assert r["catalogue_range"] == (16359, 23734) and r["setup_total"] == 44000
def test_no_gstin_excludes_whatsapp_with_unlock_hint():
    r = tot(Profile(segment="prof", employees=5, has_gstin=False)); e = [x for x in r["excluded"] if x["id"] == "P15"]
    assert e and "GSTIN" in e[0]["reasons"][0] and e[0]["unlock"]
def test_budget_fit_drops_and_stays_within():
    r = tot(Profile(segment="prof", employees=6, budget_inr=4500)); assert r["within_budget"] and r["dropped_for_budget"]
def test_fibre_infeasible_swaps_to_airfiber():
    r = tot(Profile(segment="prof", employees=5, fibre_feasible=False)); ids = [i["id"] for i in r["items"]]; assert "P04" in ids and "P02" not in ids
def test_price_rule():
    assert engine.price_position(4, 100, 200) == 100 and engine.price_position(2, 100, 200) == 125 and engine.price_position(1, 100, 200) == 150
def test_gstin_checksum():
    assert kyc.gst_valid("32TZAXB5481U1Z1") and not kyc.gst_valid("08YKZXS8189L1ZO") and kyc.gst_valid("08YKZXS5189L1ZO")
def test_registry_status_counts():
    r = kyc.Registries().g.status.value_counts(); assert r["Cancelled"] == 167 and r["Suspended"] == 101

@pytest.fixture(scope="module")
def reg(): return kyc.Registries()
FOLDER = os.path.join(engine.DATA_DIR, "kyc_documents")
@pytest.mark.parametrize("app,verdict,code", [("K01", "REJECT", "gstin_status"), ("K05", "NEEDS REVIEW", "missing_doc"), ("K06", "NEEDS REVIEW", "gstin_mismatch"),
                                              ("K07", "NEEDS REVIEW", "name_conflict"), ("K11", "REJECT", "stale_address_proof"), ("K03", "PASS", None)])
def test_kyc_regression(reg, app, verdict, code):
    r = kyc.validate_applicant(FOLDER, app, reg); assert r["verdict"] == verdict
    if code: assert code in [c for _, c, _ in r["findings"]]

def test_deck_numbers():
    import insights as I; out, _ = I.insights()
    assert out["I1 funnel"]["Activated"] == 368 and out["I3 ineligible asks"][0] == 769 and out["blended cost per activation"] == 15053
    assert I.impact()["activations"] == 576 and I.impact(0.5)["activations"] == 463
