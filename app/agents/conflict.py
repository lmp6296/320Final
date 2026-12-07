"""Conflict Detector Agent: checks requirements for incompatible rules."""
import re

from app.agents.common import numbered, parse_numbered
from app.llm import complete_json, register_mock
from app.validation.schemas import ConflictOutput

SYSTEM = (
    "You find contradictions between numbered software requirements and incompatible clauses "
    "within a single requirement. Return {indices: [..], explanation} for each conflict: use "
    "both requirement indices for a conflict between requirements, or the one index for "
    "contradictory clauses in one requirement. In particular, permission to cancel a booking "
    "conflicts with an absolute rule never to allow cancellation. Do not flag rules that are "
    "compatible, such as allowing cancellation at least 24 hours before an appointment while "
    "prohibiting it within 24 hours, or allowing up to 5 weekly bookings while also allowing up "
    "to 2. Check that numeric limits refer to the same action, item, and time period. Return an "
    "empty list if there are no contradictions."
)

_ANYTIME = re.compile(r"any ?time|at any point", re.I)
_RESTRICT = re.compile(r"no .*cancel|cannot cancel|not .*allowed|within \d+ hours|only .*before", re.I)
_CANCEL_PERMISSION = re.compile(
    r"\b(?:can|may)\s+(?:still\s+)?cancel(?:s|ed|ing)?\b"
    r"|\ballow(?:s|ed)?\s+(?:\w+\s+){0,3}to\s+cancel\b"
    r"|\bcancellations?\s+(?:are\s+|is\s+)?(?:allowed|permitted)\b",
    re.I,
)
_NEGATION_BEFORE_PERMISSION = re.compile(
    r"\b(?:never|not|no|cannot|can't|don't|doesn't|shouldn't|mustn't)\b"
    r"(?:\W+\w+){0,3}\s*$",
    re.I,
)
_ABSOLUTE_CANCEL_PROHIBITION = re.compile(
    r"\b(?:never|cannot|can't|must not|may not|not allowed to|not permitted to|"
    r"prohibit(?:s|ed)?|prohibited from|disallow(?:s|ed)?)\b.{0,60}"
    r"\b(?:allow|permit|cancel|cancellations?)\b"
    r"|\bno\s+cancellations?\b.{0,30}\b(?:allowed|permitted)\b"
    r"|\bno\s+(?:one|users?|members?)\s+(?:can|may)\s+cancel\b"
    r"|\b(?:cancel|cancellations?)\b.{0,30}\b(?:not allowed|prohibited|forbidden|disabled)\b",
    re.I,
)
_SCOPED_CANCEL_RULE = re.compile(
    r"\b(?:within|during|less than|before|after|until|unless|except|only if|only when)\b",
    re.I,
)
_BOOK_WHEN_FULL = re.compile(r"\b(book|booking)\b.*\b(full|at capacity)\b", re.I)
_CAPACITY_LIMIT = re.compile(r"\b(capacity|attendance limit|class is full)\b", re.I)
_WEEKDAY_ONLY = re.compile(r"\bonly\b.*\bweekdays?\b|\bweekdays?\b.*\bonly\b", re.I)
_WEEKEND_DAY = re.compile(r"\b(saturday|sunday|weekend)\b", re.I)
_FREE = re.compile(r"\bfree\b", re.I)
_PAYMENT = re.compile(r"\b(pay|payment|costs?|\$\s*\d+)\b", re.I)
_SCHEDULE_ACTION = re.compile(r"\b(?:schedule|book|reserve)\b", re.I)
_WEEKLY_PERIOD = re.compile(r"\b(?:per week|a week|each week|every week|weekly)\b", re.I)
_NUMBER_WORD = (
    r"(?:\d+|zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|"
    r"thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty|thirty|"
    r"forty|fifty|sixty|seventy|eighty|ninety)"
)
_CLASS_COUNT = re.compile(
    rf"\b(?P<number>{_NUMBER_WORD})\s+(?:[a-z]+\s+){{0,2}}classes?\b",
    re.I,
)
_UPPER_BOUND = re.compile(r"\b(?:no more than|not more than|at most|up to|maximum of|max)\s*$", re.I)
_LOWER_BOUND = re.compile(r"\b(?:at least|minimum of|min)\s*$", re.I)
_EXACT_BOUND = re.compile(r"\bexactly\s*$", re.I)
_NEGATED_ACTION = re.compile(
    r"\b(?:not|never|cannot|can't|shouldn't|must not|mustn't)\b"
    r"(?:\s+\w+){0,6}\s+\b(?:schedule|book|reserve)\b",
    re.I,
)

_NUMBER_VALUES = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11,
    "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16,
    "seventeen": 17, "eighteen": 18, "nineteen": 19, "twenty": 20, "thirty": 30,
    "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90,
}


def _allows_cancellation(text: str) -> bool:
    for match in _CANCEL_PERMISSION.finditer(text):
        prefix = text[max(0, match.start() - 35):match.start()]
        if not _NEGATION_BEFORE_PERMISSION.search(prefix):
            return True
    return False


def _prohibits_all_cancellation(text: str) -> bool:
    for match in _ABSOLUTE_CANCEL_PROHIBITION.finditer(text):
        tail = text[match.end():]
        tail = re.split(r"[,;.!?]|\b(?:but|however)\b", tail, maxsplit=1, flags=re.I)[0]
        if not _SCOPED_CANCEL_RULE.search(tail[:60]):
            return True
    return False


def _cancellation_conflict(a: str, b: str) -> bool:
    if "cancel" not in a.lower() and "cancellation" not in a.lower():
        return False
    if "cancel" not in b.lower() and "cancellation" not in b.lower():
        return False
    if (_allows_cancellation(a) and _prohibits_all_cancellation(b)
            or _allows_cancellation(b) and _prohibits_all_cancellation(a)):
        return True
    return ((_ANYTIME.search(a) and _RESTRICT.search(b))
            or (_ANYTIME.search(b) and _RESTRICT.search(a)))


def _weekly_class_limits(text: str) -> list[tuple[int | None, int | None]]:
    limits = []
    for match in _CLASS_COUNT.finditer(text):
        context = text[max(0, match.start() - 90):match.end() + 40]
        if not _SCHEDULE_ACTION.search(context) or not _WEEKLY_PERIOD.search(context):
            continue

        raw_number = match.group("number").lower()
        value = int(raw_number) if raw_number.isdigit() else _NUMBER_VALUES[raw_number]
        before = text[max(0, match.start() - 90):match.start()]
        if _EXACT_BOUND.search(before):
            limits.append((value, value))
        elif _UPPER_BOUND.search(before):
            limits.append((None, value))
        elif _LOWER_BOUND.search(before):
            limits.append((value, None))
        elif re.search(r"\bmore than\s*$", before, re.I):
            if _NEGATED_ACTION.search(before):
                limits.append((None, value))
            else:
                limits.append((value + 1, None))
        elif _NEGATED_ACTION.search(before):
            limits.append((None, value - 1))
        else:
            limits.append((value, None))
    return limits


def _limits_conflict(*texts: str) -> bool:
    limits = [limit for text in texts for limit in _weekly_class_limits(text)]
    lower_bounds = [lower for lower, _ in limits if lower is not None]
    upper_bounds = [upper for _, upper in limits if upper is not None]
    return bool(lower_bounds and upper_bounds and max(lower_bounds) > min(upper_bounds))


def _conflict(a: str, b: str) -> bool:
    if _cancellation_conflict(a, b) or _limits_conflict(a, b):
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
    for offset, (i, a) in enumerate(reqs):
        if _allows_cancellation(a) and _prohibits_all_cancellation(a):
            out.append({
                "indices": [i],
                "explanation": f"Requirement {i} both permits cancellation and prohibits it: '{a}'.",
            })
        if _limits_conflict(a):
            out.append({
                "indices": [i],
                "explanation": f"Requirement {i} sets incompatible weekly class scheduling limits: '{a}'.",
            })
        for j, b in reqs[offset + 1:]:
            if _conflict(a, b):
                out.append({
                    "indices": [i, j],
                    "explanation": f"Requirements {i} and {j} impose incompatible rules: '{a}' vs '{b}'.",
                })
    return {"findings": out}


def run(texts: list[str]) -> ConflictOutput:
    return complete_json(SYSTEM, numbered(texts), ConflictOutput)
