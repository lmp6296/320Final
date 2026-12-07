from fastapi.testclient import TestClient
import pytest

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


@pytest.mark.parametrize("phrase", [
    "many", "few", "several", "numerous", "multiple", "various", "much", "little",
    "enough", "sufficient", "adequate", "minimal", "maximum", "minimum", "substantial",
    "significant", "considerable", "extensive", "limited", "large", "small", "high", "low",
    "reasonable", "appropriate", "acceptable", "excessive", "relatively", "mostly", "nearly",
    "almost", "approximately", "about", "roughly", "at least", "at most", "up to",
    "as many as", "a number of", "a variety of", "a range of", "as well",
])
def test_ambiguity_agent_flags_vague_quantity_phrases(phrase):
    from app.agents.ambiguity import _mock
    from app.agents.common import numbered

    findings = _mock(numbered([f"The system supports {phrase} appointments."]))["findings"]
    assert any(f["phrase"].lower() == phrase.lower() for f in findings)


def test_ambiguity_agent_accepts_explicit_numeric_limits():
    from app.agents.ambiguity import _mock
    from app.agents.common import numbered

    for requirement in (
        "The system supports a maximum of 10 appointments.",
        "The system supports a minimum of 2 appointments.",
        "The system supports at least 3 appointments.",
        "The system supports at most 5 appointments.",
        "The system supports up to 8 appointments.",
    ):
        assert _mock(numbered([requirement]))["findings"] == []


def test_full_prompt_detects_cancellation_conflict():
    prompt = (
        "I want the website to be really really secure. It should have some colors. "
        "It also should allow people to cancel their bookings 24 hours in advance to their appointment. "
        "It also should never allow people to cancel their bookings."
    )
    result = client.post("/requirements", json={"text": prompt})
    assert result.status_code == 201
    requirements = result.json()["requirements"]
    assert any("ambiguity" in _kinds(requirement) and "secure" in requirement["text"].lower()
               for requirement in requirements)
    assert any("ambiguity" in _kinds(requirement) and "some" in requirement["text"].lower()
               for requirement in requirements)
    cancellation_findings = [
        finding
        for requirement in requirements
        if "cancel" in requirement["text"].lower()
        for finding in requirement["findings"]
        if finding["kind"] == "conflict"
    ]
    assert cancellation_findings


def test_conflict_agent_detects_contradictory_clauses_in_one_requirement():
    result = client.post("/requirements", json={
        "text": "Members can cancel 24 hours before class, but the system should never allow cancellations."
    })
    assert result.status_code == 201
    requirement = result.json()["requirements"][0]
    assert any(f["kind"] == "conflict" for f in requirement["findings"])


def test_conflict_agent_does_not_flag_compatible_cancellation_window():
    result = client.post("/requirements", json={
        "text": (
            "Members may cancel a booking at least 24 hours before class starts.\n"
            "Members cannot cancel a booking within 24 hours of class."
        )
    })
    assert result.status_code == 201
    assert not any(
        finding["kind"] == "conflict"
        for requirement in result.json()["requirements"]
        for finding in requirement["findings"]
    )


def test_conflict_agent_detects_incompatible_weekly_class_counts():
    prompt = (
        "I want there to be a variety of colors on the website. "
        "You should be able to log in with 2 factor authentication. "
        "You should be able to schedule 5 classes a week. "
        "The website should have many pages. "
        "You should not be able to schedule more than 2 classes a week."
    )
    result = client.post("/requirements", json={"text": prompt})
    assert result.status_code == 201
    requirements = result.json()["requirements"]
    conflict_requirements = [
        requirement["text"]
        for requirement in requirements
        if any(finding["kind"] == "conflict" for finding in requirement["findings"])
    ]
    assert any("5 classes a week" in text for text in conflict_requirements)
    assert any("more than 2 classes a week" in text for text in conflict_requirements)


def test_conflict_agent_does_not_flag_compatible_weekly_class_limits():
    result = client.post("/requirements", json={
        "text": (
            "Members can schedule up to 5 classes per week.\n"
            "Members cannot schedule more than 2 classes per week."
        )
    })
    assert result.status_code == 201
    assert not any(
        finding["kind"] == "conflict"
        for requirement in result.json()["requirements"]
        for finding in requirement["findings"]
    )
