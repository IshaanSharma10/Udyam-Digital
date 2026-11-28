from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)


def test_advisor_walks_to_done():
    answers = {}
    for _ in range(20):
        r = client.post("/api/advisor/next", json={"answers": answers})
        body = r.json()
        if body["done"]:
            assert body["profile"]["segment"] == "prof"
            return
        key = body["question"]["key"]
        defaults = {
            "business_type": "clinic_office", "employees": "6", "sites": "1",
            "city": "Delhi|1", "has_gstin": "y", "current_internet": "broadband",
            "needs": ["billing"], "budget_inr": "",
        }
        answers[key] = defaults[key]
    assert False, "advisor never finished"
