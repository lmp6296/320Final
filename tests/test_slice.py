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
