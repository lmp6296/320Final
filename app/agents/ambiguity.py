"""Ambiguity Detector Agent: vague, unclear, or underspecified wording."""
import re

from app.agents.common import numbered, parse_numbered
from app.llm import complete_json, register_mock
from app.validation.schemas import AmbiguityOutput

SYSTEM = (
    "You find ambiguity in numbered software requirements. Judge EACH requirement ONLY on its own "
    "wording. Flag vague, unmeasurable, or underspecified wording (e.g. 'fast', 'easy', 'some', "
    "'etc', 'as needed', or a missing detail such as a timing or channel). Do NOT flag "
    "contradictions between requirements; a different agent handles those. Never mention other "
    "requirements in your explanation. For each problem return {index, phrase, explanation, "
    "clarification_question}, where phrase is the exact words from the requirement. Only flag "
    "real problems; return an empty list if none. Never invent details to resolve the ambiguity."
)

_VAGUE = re.compile(r"\b(fast|quick|quickly|easy|easily|user-friendly|simple|soon|flexible|"
                    r"appropriate|reasonable|large|many|few|some|etc|as needed|efficient|"
                    r"good|nice|reliable)\b", re.I)
_COMMUNICATION = re.compile(r"\b(reminder|remind|notify|notified|notification)\b", re.I)
_CHANNEL = re.compile(r"\b(email|text|sms|push|in[- ]app|notification center)\b", re.I)


@register_mock(AmbiguityOutput)
def _mock(user: str) -> dict:
    out = []
    for i, t in parse_numbered(user):
        m = _VAGUE.search(t)
        if m:
            w = m.group(0)
            out.append({
                "index": i, "phrase": w,
                "explanation": f"'{w}' is not measurable.",
                "clarification_question": f"What exact, testable target should replace '{w}'?",
            })
        else:
            communication = _COMMUNICATION.search(t)
            if communication and not _CHANNEL.search(t):
                word = communication.group(0)
                out.append({
                    "index": i, "phrase": word,
                    "explanation": "The delivery channel for this communication is not specified.",
                    "clarification_question": "Which delivery channel should the system use?",
                })
    return {"findings": out}


def run(texts: list[str]) -> AmbiguityOutput:
    return complete_json(SYSTEM, numbered(texts), AmbiguityOutput)
