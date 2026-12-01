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
_BOOK_WHEN_FULL = re.compile(r"\b(book|booking)\b.*\b(full|at capacity)\b", re.I)
_CAPACITY_LIMIT = re.compile(r"\b(capacity|attendance limit|class is full)\b", re.I)
_WEEKDAY_ONLY = re.compile(r"\bonly\b.*\bweekdays?\b|\bweekdays?\b.*\bonly\b", re.I)
_WEEKEND_DAY = re.compile(r"\b(saturday|sunday|weekend)\b", re.I)
_FREE = re.compile(r"\bfree\b", re.I)
_PAYMENT = re.compile(r"\b(pay|payment|costs?|\$\s*\d+)\b", re.I)


def _conflict(a: str, b: str) -> bool:
    if "cancel" in a.lower() and "cancel" in b.lower():
        if (_ANYTIME.search(a) and _RESTRICT.search(b)) or (_ANYTIME.search(b) and _RESTRICT.search(a)):
            return True
    if ((_CAPACITY_LIMIT.search(a) and _BOOK_WHEN_FULL.search(b))
            or (_CAPACITY_LIMIT.search(b) and _BOOK_WHEN_FULL.search(a))):
        return True
    if ((_WEEKDAY_ONLY.search(a) and _WEEKEND_DAY.search(b))
            or (_WEEKDAY_ONLY.search(b) and _WEEKEND_DAY.search(a))):
        return True
    return bool((_FREE.search(a) and _PAYMENT.search(b)) or (_FREE.search(b) and _PAYMENT.search(a)))


@register_mock(ConflictOutput)
def _mock(user: str) -> dict:
    reqs = parse_numbered(user)
    out = []
    for i, a in reqs:
        for j, b in reqs:
            if i < j and _conflict(a, b):
                out.append({"indices": [i, j],
                            "explanation": f"Requirements {i} and {j} impose incompatible rules: '{a}' vs '{b}'."})
    return {"findings": out}


def run(texts: list[str]) -> ConflictOutput:
    return complete_json(SYSTEM, numbered(texts), ConflictOutput)
