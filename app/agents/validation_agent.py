"""Validation Agent: semantic second look at the other agents' work."""
from app.llm import complete_json, register_mock
from app.validation.schemas import SemanticOutput

SYSTEM = (
    "You double-check a requirements analysis. Each numbered requirement is shown with its "
    "category and the issue kinds already found. Flag ONLY additional semantic problems the other "
    "agents missed: a requirement that bundles several behaviors, is untestable, or contradicts "
    "another. Return {index, concern, evidence} per problem, quoting evidence from the requirement. "
    "Return an empty list if everything looks sound. Do not repeat existing findings or invent facts."
)


@register_mock(SemanticOutput)
def _mock(user: str) -> dict:
    return {"findings": []}  # semantic review needs a real model


def _render(rows: list[dict]) -> str:
    lines = []
    for i, r in enumerate(rows, start=1):
        kinds = sorted({f["kind"] for f in r["findings"]}) or ["none"]
        lines.append(f"{i}. {r['text']}  [category: {r.get('category')}; existing: {', '.join(kinds)}]")
    return "\n".join(lines)


def run(rows: list[dict]) -> SemanticOutput:
    return complete_json(SYSTEM, _render(rows), SemanticOutput)
