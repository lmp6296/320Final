"""Conflict Detector Agent: needs ALL requirements in one call (cross-requirement check)."""
import re

from app.agents.common import numbered, parse_numbered
from app.llm import complete_json, register_mock
from app.validation.schemas import ConflictOutput

SYSTEM = (
    "You find contradictions between numbered software requirements: two or more that cannot all "
    "be satisfied as written. Return {indices: [..], explanation} for each conflict, citing the "
    "conflicting requirement numbers. Return an empty list if there are none. Do not report "
    "requirements that merely overlap or are vague."
)

_ANYTIME = re.compile(r"any ?time|at any point", re.I)
_RESTRICT = re.compile(r"no .*cancel|cannot cancel|not .*allowed|within \d+ hours|only .*before", re.I)


@register_mock(ConflictOutput)
def _mock(user: str) -> dict:
    reqs = parse_numbered(user)
    out = []
    for i, a in reqs:
        for j, b in reqs:
            if i < j and "cancel" in a.lower() and "cancel" in b.lower():
                if (_ANYTIME.search(a) and _RESTRICT.search(b)) or (_ANYTIME.search(b) and _RESTRICT.search(a)):
                    out.append({"indices": [i, j],
                                "explanation": "One allows cancelling at any time; the other restricts cancellation."})
    return {"findings": out}


def run(texts: list[str]) -> ConflictOutput:
    return complete_json(SYSTEM, numbered(texts), ConflictOutput)
