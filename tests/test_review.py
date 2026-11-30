from fastapi.testclient import TestClient

from app.main import app
from app.repository.repo import init_db

init_db()
client = TestClient(app)
KEY = {"X-API-Key": "dev-reviewer-key"}
GOOD = "Members can search classes by date.\nMembers can book a class."
DUP = "Members can book a class.\nMembers can book a class."


def _submit(text):
    return client.post("/requirements", json={"text": text}).json()


def test_clean_input_passes_validation():
    body = _submit(GOOD)
    assert {r["status"] for r in body["requirements"]} == {"passed"}


def test_unauthorized_approval_denied():
    i = _submit(GOOD)["input_id"]
    assert client.post(f"/requirements/{i}/approve", json={"reviewer": "x"}).status_code == 401
    bad = client.post(f"/requirements/{i}/approve", json={"reviewer": "x"}, headers={"X-API-Key": "nope"})
    assert bad.status_code == 401


def test_package_blocked_until_approved_then_available():
    i = _submit(GOOD)["input_id"]
    assert client.get(f"/requirements/{i}/package").status_code == 409
    ok = client.post(f"/requirements/{i}/approve", json={"reviewer": "Prof"}, headers=KEY)
    assert ok.status_code == 200
    pkg = client.get(f"/requirements/{i}/package")
    assert pkg.status_code == 200 and "Members can book a class" in pkg.text and "Prof" in pkg.text


def test_failed_validation_blocks_approval_then_revision_fixes_it():
    body = _submit(DUP)
    i = body["input_id"]
    assert "failed" in {r["status"] for r in body["requirements"]}
    assert client.post(f"/requirements/{i}/approve", json={"reviewer": "Prof"}, headers=KEY).status_code == 409

    fixed = client.post(f"/requirements/{i}/revise", headers=KEY, json={
        "reviewer": "Prof", "notes": "duplicate removed",
        "revised_text": "Members can book a class.\nMembers can cancel a booking before the class starts."})
    assert fixed.status_code == 200 and fixed.json()["revision"] == 2
    assert len(client.get(f"/requirements/{i}?history=true").json()["requirements"]) == 4  # history kept
    hist = client.get(f"/requirements/{i}/history").json()
    assert hist[0]["decision"] == "changes_requested" and hist[0]["revision"] == 1
    assert client.post(f"/requirements/{i}/approve", json={"reviewer": "Prof"}, headers=KEY).status_code == 200
    assert client.get(f"/requirements/{i}/package").status_code == 200


def test_findings_endpoint_lists_conflict():
    i = _submit("Members can cancel anytime.\nNo cancellations are allowed within 24 hours of the class.")["input_id"]
    kinds = {f["kind"] for f in client.get(f"/requirements/{i}/findings").json()}
    assert "conflict" in kinds
