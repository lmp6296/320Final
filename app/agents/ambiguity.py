"""Ambiguity Detector Agent: vague, unclear, or underspecified wording."""
import re

from app.agents.common import numbered, parse_numbered
from app.llm import complete_json, register_mock
from app.validation.schemas import AmbiguityOutput

SYSTEM = (
    "You find ambiguity in numbered software requirements. Judge EACH requirement ONLY on its own "
    "wording. Flag vague, unmeasurable, or underspecified wording, including vague quantities such "
    "as many, few, several, numerous, multiple, various, much, little, enough, sufficient, "
    "adequate, minimal, maximum/minimum without a value, substantial, significant, considerable, "
    "extensive, limited, large, small, high, low, reasonable, appropriate, acceptable, excessive, "
    "relatively, mostly, nearly, almost, approximately, about, roughly, 'at least'/'at most' "
    "without a number, 'up to' without a limit, 'as many as', 'a number of', 'a variety of', "
    "'a range of', and 'as well'. Also flag really/very secure without a measurable target, 'etc', "
    "'as needed', and missing details such as a timing or channel. Do NOT flag contradictions "
    "between requirements; a different agent handles those. Never mention other requirements in "
    "your explanation. For each problem return {index, phrase, explanation, clarification_question}, "
    "where phrase is the exact words from the requirement. Only flag real problems; return an "
    "empty list if none. Never invent details to resolve ambiguity."
)

_VAGUE_WORDS = (
    "a number of", "a variety of", "a range of", "as many as", "user-friendly",
    "approximately", "considerable", "substantial", "significant", "extensive",
    "acceptable", "reasonable", "appropriate", "sufficient", "excessive",
    "relatively", "numerous", "multiple", "various", "adequate", "minimal",
    "limited", "several", "almost", "mostly", "nearly", "roughly", "enough",
    "little", "large", "small", "highly", "really", "secure", "reliable",
    "efficient", "quickly", "quick", "fast", "easy", "easily", "simple",
    "flexible", "soon", "many", "few", "some", "much", "high", "low",
    "about", "etc", "as needed", "as well", "very", "good", "nice",
)
_VAGUE = re.compile(
    r"\b(?:" + "|".join(re.escape(term) for term in sorted(_VAGUE_WORDS, key=len, reverse=True))
    + r")\b",
    re.I,
)
_UNBOUNDED_QUANTITY = re.compile(r"\b(?:at least|at most|up to)\b", re.I)
_UNSPECIFIED_EXTREME = re.compile(r"\b(?:maximum|minimum)\b", re.I)
_NUMBER_VALUE = re.compile(
    r"\b(?:\d+(?:[.,]\d+)?|zero|one|two|three|four|five|six|seven|eight|nine|ten|"
    r"eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|"
    r"twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred|thousand|"
    r"million|billion|dozen)\b",
    re.I,
)
_COMMUNICATION = re.compile(r"\b(reminder|remind|notify|notified|notification)\b", re.I)
_CHANNEL = re.compile(r"\b(email|text|sms|push|in[- ]app|notification center)\b", re.I)


def _clause_tail(text: str, end: int) -> str:
    tail = text[end:]
    return re.split(r"[,;.!?]|\b(?:and|but|or|however)\b", tail, maxsplit=1, flags=re.I)[0]


def _vague_phrases(text: str) -> list[str]:
    matches = [(match.start(), match.group(0)) for match in _VAGUE.finditer(text)]
    for pattern, lookahead in ((_UNBOUNDED_QUANTITY, 5), (_UNSPECIFIED_EXTREME, 8)):
        for match in pattern.finditer(text):
            tail = " ".join(_clause_tail(text, match.end()).split()[:lookahead])
            if not _NUMBER_VALUE.search(tail):
                matches.append((match.start(), match.group(0)))
    unique = {}
    for position, phrase in sorted(matches):
        unique.setdefault((position, phrase.lower()), phrase)
    return list(unique.values())


@register_mock(AmbiguityOutput)
def _mock(user: str) -> dict:
    out = []
    for i, text in parse_numbered(user):
        phrases = _vague_phrases(text)
        for phrase in phrases:
            is_unbounded = phrase.lower() in {"maximum", "minimum", "at least", "at most", "up to"}
            out.append({
                "index": i,
                "phrase": phrase,
                "explanation": (
                    f"'{phrase}' does not specify a measurable quantity or limit."
                    if is_unbounded else f"'{phrase}' is not measurable."
                ),
                "clarification_question": (
                    "What exact numeric value or range should replace this wording?"
                    if is_unbounded else f"What exact, testable target should replace '{phrase}'?"
                ),
            })
        if not phrases:
            communication = _COMMUNICATION.search(text)
            if communication and not _CHANNEL.search(text):
                word = communication.group(0)
                out.append({
                    "index": i, "phrase": word,
                    "explanation": "The delivery channel for this communication is not specified.",
                    "clarification_question": "Which delivery channel should the system use?",
                })
    return {"findings": out}


def run(texts: list[str]) -> AmbiguityOutput:
    return complete_json(SYSTEM, numbered(texts), AmbiguityOutput)
