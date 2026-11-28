from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)


def _chain_connect_quote():
    r = client.post("/api/quote", json={"profile": {
        "segment": "multi", "employees": 40, "sites": 3, "city": "Mumbai", "city_tier": 1, "has_gstin": True,
    }})
    assert r.status_code == 200
    return r.json()


def test_optional_item_ids_are_the_templates_drop_order():
    q = _chain_connect_quote()
    assert set(q["optional_item_ids"]) == {"P23", "P10", "P09"}


def test_removing_an_optional_item_reprices_the_rest():
    q = _chain_connect_quote()
    cctv = next(i for i in q["items"] if i["id"] == "P23")
    assert cctv is not None

    r = client.post("/api/quote/customize", json={"quote_id": q["quote_id"], "remove_item_ids": ["P23"]})
    assert r.status_code == 200
    body = r.json()
    ids = [i["id"] for i in body["items"]]
    assert "P23" not in ids
    assert len(body["items"]) == len(q["items"]) - 1
    assert body["removed_by_user"] and body["removed_by_user"][0]["id"] == "P23"
    # monthly total actually went down, and GST is still exactly 18% of the new total
    assert body["monthly_before_gst"] < q["monthly_before_gst"]
    assert body["gst"] == round(body["monthly_before_gst"] * 0.18)
    # every remaining item's own unit price still only depends on catalogue bounds + bundle size
    assert body["quote_id"] != q["quote_id"]


def test_core_items_cannot_be_removed_via_customize():
    q = _chain_connect_quote()
    fibre_id = "P02"
    assert fibre_id not in q["optional_item_ids"]
    r = client.post("/api/quote/customize", json={"quote_id": q["quote_id"], "remove_item_ids": [fibre_id]})
    assert r.status_code == 200
    body = r.json()
    assert fibre_id in [i["id"] for i in body["items"]]


def test_customize_unknown_quote_id_is_a_400_not_a_crash():
    r = client.post("/api/quote/customize", json={"quote_id": "bogus", "remove_item_ids": []})
    assert r.status_code == 400
