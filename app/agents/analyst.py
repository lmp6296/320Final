"""Requirements Analyst Agent: splits stakeholder text into individual requirements.
Copy this file's pattern for the other agents: SYSTEM prompt + output schema + run()."""
import re

from app.llm import complete_json, register_mock
from app.validation.schemas import AnalystOutput

SYSTEM = (
    "You are a requirements analyst for a fitness class booking system. "
    "Split the stakeholder text into individual, atomic requirements. "
    "Keep the stakeholder's own wording. Do NOT invent requirements that are not stated. "
    "Return each requirement as {\"text\": \"...\"} inside a 'requirements' list."
)


@register_mock(AnalystOutput)
def _mock(user: str) -> dict:
    """Deterministic stand-in: one requirement per line/sentence."""
    parts = re.split(r"[\n]+|(?<=[.!?])\s+", user)
    cleaned = [re.sub(r"^[\-\*\d\.\)\s]+", "", p).strip() for p in parts]
    return {"requirements": [{"text": p} for p in cleaned if p]}


def run(raw_text: str) -> AnalystOutput:
    return complete_json(SYSTEM, raw_text, AnalystOutput)
