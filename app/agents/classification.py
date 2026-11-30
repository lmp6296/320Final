"""Classification Agent: functional vs non-functional, with rationale; flags uncertainty."""
import re

from app.agents.common import numbered, parse_numbered
from app.llm import complete_json, register_mock
from app.validation.schemas import ClassificationOutput

SYSTEM = (
    "You classify software requirements for a fitness class booking system. "
    "For EVERY numbered requirement return {index, category, rationale, uncertain}. "
    "category is 'functional' (what the system does) or 'non-functional' (quality: speed, "
    "security, privacy, availability, usability, capacity). Give a one-sentence rationale. "
    "Set uncertain=true if the requirement could reasonably be either or is too vague to tell. "
    "Use the index numbers given. Do not skip or invent requirements."
)

_NFR = re.compile(r"\b(fast|quick|quickly|secure|security|privacy|private|available|availability|"
                  r"uptime|usable|user-friendly|easy|scal|performance|within \d+ ?(ms|seconds?)|"
                  r"at least \d+ (users|concurrent)|encrypt)", re.I)
_VAGUE = re.compile(r"\b(fast|quick|quickly|easy|user-friendly|good|nice)\b", re.I)


@register_mock(ClassificationOutput)
def _mock(user: str) -> dict:
    items = []
    for i, t in parse_numbered(user):
        nfr = bool(_NFR.search(t))
        items.append({
            "index": i,
            "category": "non-functional" if nfr else "functional",
            "rationale": "Describes a quality of the system." if nfr else "Describes a system behavior.",
            "uncertain": bool(_VAGUE.search(t)),
        })
    return {"items": items}


def run(texts: list[str]) -> ClassificationOutput:
    return complete_json(SYSTEM, numbered(texts), ClassificationOutput)
