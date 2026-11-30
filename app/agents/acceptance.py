"""Acceptance Criteria Agent: testable criteria for suitable requirements."""
from app.agents.common import numbered, parse_numbered
from app.llm import complete_json, register_mock
from app.validation.schemas import AcceptanceOutput

SYSTEM = (
    "You write acceptance criteria for numbered software requirements. For each requirement that "
    "is specific enough to test, return {index, criteria: [..]} with 1-3 testable statements "
    "(Given/When/Then style). SKIP requirements that are too vague to test; do not guess numbers "
    "or details that are not in the requirement."
)

_VAGUE = ("fast", "quick", "easy", "user-friendly", "etc", "some", "many")


@register_mock(AcceptanceOutput)
def _mock(user: str) -> dict:
    items = []
    for i, t in parse_numbered(user):
        if any(v in t.lower() for v in _VAGUE):
            continue
        items.append({"index": i, "criteria": [f"Given the system is running, when this is exercised, then: {t}"]})
    return {"items": items}


def run(texts: list[str]) -> AcceptanceOutput:
    return complete_json(SYSTEM, numbered(texts), AcceptanceOutput)
