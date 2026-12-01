from fastapi.testclient import TestClient

from app.main import app
from app.llm import LLMError
from app.repository.repo import PersistenceError, init_db

init_db()
client = TestClient(app)

TEXT = (
    "Members can cancel a booking anytime.\n"
    "No cancellations are allowed within 24 hours of the class.\n"
    "The class search should be fast.\n"
    "Members can book a class."
)


def _kinds(req):
    return {f["kind"] for f in req["findings"]}


def test_full_analysis_and_persistence():
    r = client.post("/requirements", json={"text": TEXT})
    assert r.status_code == 201
    reqs = r.json()["requirements"]
    assert len(reqs) == 4
    assert all(q["category"] for q in reqs)
    assert reqs[2]["category"] == "non-functional"
    assert "conflict" in _kinds(reqs[0]) and "conflict" in _kinds(reqs[1])
    assert "ambiguity" in _kinds(reqs[2])
    assert reqs[3]["acceptance_criteria"]            # testable -> has criteria
    assert not reqs[2]["acceptance_criteria"]        # vague -> skipped
    again = client.get(f"/requirements/{r.json()['input_id']}").json()
    assert len(again["requirements"][0]["findings"]) >= 1


def test_empty_input_rejected():
    assert client.post("/requirements", json={"text": "   "}).status_code == 400


def test_agent_failure_is_reported(monkeypatch):
    from app.agents import analyst
    monkeypatch.setattr(analyst, "run", lambda t: (_ for _ in ()).throw(LLMError("boom")))
    assert client.post("/requirements", json={"text": TEXT}).status_code == 502


def test_hallucinated_index_is_ignored(monkeypatch):
    from app.agents import ambiguity
    from app.validation.schemas import AmbiguityOutput
    bad = AmbiguityOutput(findings=[{"index": 99, "phrase": "x", "explanation": "y", "clarification_question": "z"}])
    monkeypatch.setattr(ambiguity, "run", lambda t: bad)
    assert client.post("/requirements", json={"text": TEXT}).status_code == 201


def test_db_failure_is_not_reported_as_success(monkeypatch):
    from app.repository.repo import Repository
    def bad(*a, **k): raise PersistenceError("disk full")
    monkeypatch.setattr(Repository, "save_analysis", bad)
    assert client.post("/requirements", json={"text": TEXT}).status_code == 500


def test_analysis_handles_one_hundred_requirements():
    text = "\n".join(f"Members can book class {i}." for i in range(100))
    response = client.post("/requirements", json={"text": text})
    assert response.status_code == 201
    assert len(response.json()["requirements"]) == 100


def test_mock_agents_detect_representative_non_cancellation_conflicts():
    text = (
        "Each class has a maximum capacity of 20 members.\n"
        "Members can always book any class, even when it is full.\n"
        "Classes are held only on weekdays.\n"
        "The yoga class runs every Saturday at 9 AM.\n"
        "Booking a class is free for all members.\n"
        "Members must pay $15 to book a class."
    )
    result = client.post("/requirements", json={"text": text})
    assert result.status_code == 201
    findings = result.json()["requirements"]
    assert sum(f["kind"] == "conflict" for r in findings for f in r["findings"]) == 6


def test_ambiguity_agent_flags_unspecified_reminder_channel():
    result = client.post("/requirements", json={"text": "Members receive a reminder before class."})
    assert result.status_code == 201
    assert "ambiguity" in {f["kind"] for f in result.json()["requirements"][0]["findings"]}
