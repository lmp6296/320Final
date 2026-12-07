from fastapi.testclient import TestClient

from app.main import app
from app.repository.repo import init_db

init_db()
client = TestClient(app)
KEY = {"X-API-Key": "test-reviewer-key"}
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


def test_missing_reviewer_key_disables_review(monkeypatch):
    from app import config
    i = _submit(GOOD)["input_id"]
    monkeypatch.setattr(config, "api_key", lambda: "")
    response = client.post(f"/requirements/{i}/approve", json={"reviewer": "x"}, headers=KEY)
    assert response.status_code == 503


def test_requires_acknowledgment_for_unresolved_findings():
    submitted = _submit("The search should be fast.")
    i = submitted["input_id"]
    open_finding_ids = [
        finding["id"]
        for requirement in submitted["requirements"]
        for finding in requirement["findings"]
        if finding["status"] == "requires_review"
    ]
    denied = client.post(f"/requirements/{i}/approve", json={"reviewer": "Prof"}, headers=KEY)
    assert denied.status_code == 409
    assert "acknowledgment" in denied.json()["detail"]

    approved = client.post(f"/requirements/{i}/approve", headers=KEY, json={
        "reviewer": "Prof", "acknowledge_findings": True
    })
    assert approved.status_code == 200
    history = client.get(f"/requirements/{i}/history").json()
    assert history[0]["acknowledged_findings"] == open_finding_ids


def test_hosted_llm_submission_requires_opt_in(monkeypatch):
    from app import config
    from app.llm import LLMError
    from app.orchestrator import workflow
    existing_id = _submit(GOOD)["input_id"]
    monkeypatch.setattr(config, "llm_provider", lambda: "gemini")
    monkeypatch.setattr(workflow, "analyze",
                        lambda *args: (_ for _ in ()).throw(LLMError("provider reached")))
    monkeypatch.setattr(workflow, "revise",
                        lambda *args: (_ for _ in ()).throw(LLMError("provider reached")))

    denied = client.post("/requirements", json={"text": GOOD})
    assert denied.status_code == 403
    opted_in = client.post("/requirements", json={"text": GOOD, "allow_external_llm": True})
    assert opted_in.status_code == 502
    revision_denied = client.post(f"/requirements/{existing_id}/revise", headers=KEY, json={
        "reviewer": "Prof", "revised_text": GOOD
    })
    assert revision_denied.status_code == 403


def test_workflow_requires_consent_for_direct_hosted_calls(monkeypatch):
    import pytest
    from app import config
    from app.orchestrator import workflow
    monkeypatch.setattr(config, "llm_provider", lambda: "gemini")
    with pytest.raises(workflow.ExternalLLMConsentRequired):
        workflow.build_rows(GOOD, repo=None)


def test_external_llm_opt_in_is_recorded_for_submission_and_revision():
    submitted = client.post("/requirements", json={
        "text": GOOD, "allow_external_llm": True
    }).json()
    assert submitted["hosted_llm_opt_in"] is True
    input_id = submitted["input_id"]
    response = client.post(f"/requirements/{input_id}/revise", headers=KEY, json={
        "reviewer": "Prof", "revised_text": GOOD + "\nMembers can cancel a booking.",
        "allow_external_llm": True
    })
    assert response.status_code == 200
    history = client.get(f"/requirements/{input_id}/history").json()
    assert history[0]["hosted_llm_opt_in"] is True


def test_reviewer_ui_is_available():
    response = client.get("/")
    assert response.status_code == 200 and "Analyze stakeholder input" in response.text
    for label in ("Detected flaws and suggested changes", "Ambiguous", "Incomplete",
                  "Conflicting", "Missing details", "Suggested change:"):
        assert label in response.text


def test_init_db_migrates_existing_database(tmp_path, monkeypatch):
    from sqlalchemy import create_engine, inspect, text
    from app import config
    from app.repository import repo

    database_path = tmp_path / "existing.db"
    old_engine = create_engine(f"sqlite:///{database_path}")
    with old_engine.begin() as connection:
        connection.execute(text(
            "CREATE TABLE requirement_input (id INTEGER PRIMARY KEY, raw_text TEXT NOT NULL, "
            "source_id VARCHAR(100) NOT NULL, submitted_at DATETIME NOT NULL)"
        ))
        connection.execute(text(
            "CREATE TABLE approval_record (id INTEGER PRIMARY KEY, input_id INTEGER NOT NULL, "
            "reviewer VARCHAR(100) NOT NULL, decision VARCHAR(30) NOT NULL, revision INTEGER NOT NULL, "
            "notes TEXT, timestamp DATETIME NOT NULL)"
        ))
    old_engine.dispose()

    original_engine, original_session = repo._engine, repo._Session
    monkeypatch.setattr(repo, "_engine", None)
    monkeypatch.setattr(repo, "_Session", None)
    monkeypatch.setattr(config, "database_url", lambda: f"sqlite:///{database_path}")
    try:
        repo.init_db()
        columns = {
            table: {column["name"] for column in inspect(repo._engine).get_columns(table)}
            for table in ("requirement_input", "approval_record")
        }
        assert "hosted_llm_opt_in" in columns["requirement_input"]
        assert {"revised_text", "acknowledged_findings", "hosted_llm_opt_in"} <= columns["approval_record"]
    finally:
        repo._engine.dispose()
        repo._engine, repo._Session = original_engine, original_session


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
    assert hist[0]["revised_text"].startswith("Members can book a class.")
    assert client.post(f"/requirements/{i}/approve", json={"reviewer": "Prof"}, headers=KEY).status_code == 200
    assert client.get(f"/requirements/{i}/package").status_code == 200


def test_findings_endpoint_lists_conflict():
    i = _submit("Members can cancel anytime.\nNo cancellations are allowed within 24 hours of the class.")["input_id"]
    kinds = {f["kind"] for f in client.get(f"/requirements/{i}/findings").json()}
    assert "conflict" in kinds
