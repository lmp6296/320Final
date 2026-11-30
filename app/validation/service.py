"""Validation service: (1) Pydantic schema check, (2) deterministic rules loaded from the
ValidationRule table, (3) Validation Agent semantic review, (4) per-requirement status.

To add a rule: write a check function, register it in CHECKS, and add a ValidationRule row whose
rule_definition starts with '<check_name>:'. Disabling a rule = set enabled False in the DB."""
from typing import Literal, Optional

from pydantic import BaseModel, Field, ValidationError

from app.agents import validation_agent


class RecordCheck(BaseModel):
    text: str = Field(min_length=1)
    category: Optional[Literal["functional", "non-functional"]] = None


def _has_category(row, rows, i):
    return None if row.get("category") else "No functional/non-functional category was assigned."


def _functional_has_acceptance(row, rows, i):
    if row.get("category") != "functional" or row.get("acceptance_criteria"):
        return None
    if any(f["kind"] == "ambiguity" for f in row["findings"]):
        return None  # already explained by an ambiguity finding
    return "Functional requirement has no acceptance criteria."


def _min_words(row, rows, i):
    return "Requirement is too short to be meaningful (fewer than 3 words)." if len(row["text"].split()) < 3 else None


def _no_duplicates(row, rows, i):
    me = row["text"].strip().lower()
    if any(rows[j]["text"].strip().lower() == me for j in range(i)):
        return "Duplicate of an earlier requirement."
    return None


CHECKS = {
    "has_category": _has_category,
    "functional_has_acceptance": _functional_has_acceptance,
    "min_words": _min_words,
    "no_duplicates": _no_duplicates,
}

DEFAULT_RULES = [
    ("R001", "has_category: Every requirement must have a functional/non-functional category."),
    ("R002", "functional_has_acceptance: Every functional requirement needs acceptance criteria (unless flagged ambiguous)."),
    ("R003", "min_words: Requirement text must be at least 3 words."),
    ("R004", "no_duplicates: A requirement must not repeat an earlier one."),
]


def validate(rows: list[dict], rules) -> None:
    """Mutates rows: appends findings and sets row['status'] to passed/failed/requires_review."""
    for row in rows:
        try:
            RecordCheck(text=row["text"], category=row.get("category"))
        except ValidationError as e:
            row["findings"].append({"kind": "schema", "severity": "high", "status": "failed",
                                    "evidence": "; ".join(err["msg"] for err in e.errors())})

    for rule in rules:
        if not rule.enabled:
            continue
        check = CHECKS.get(rule.rule_definition.split(":", 1)[0].strip())
        if check is None:
            continue
        for i, row in enumerate(rows):
            evidence = check(row, rows, i)
            if evidence:
                row["findings"].append({"rule_id": rule.rule_id, "kind": "rule", "severity": "medium",
                                        "status": "failed", "evidence": evidence})

    for f in validation_agent.run(rows).findings:
        if 1 <= f.index <= len(rows):
            rows[f.index - 1]["findings"].append({
                "kind": "semantic", "severity": "medium", "status": "requires_review",
                "evidence": f"{f.concern} ({f.evidence})",
            })

    for row in rows:
        statuses = {f["status"] for f in row["findings"]}
        row["status"] = "failed" if "failed" in statuses else "requires_review" if statuses else "passed"
