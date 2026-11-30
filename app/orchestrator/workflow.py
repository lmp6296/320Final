"""Orchestrator: plain Python workflow. Agents run in order; results are merged into rows,
validated, then saved. Indices from agents are checked against the real requirement list, so a
hallucinated index is dropped instead of corrupting data. (Optional later: wrap in LangGraph.)"""
from app.agents import acceptance, ambiguity, analyst, classification, conflict
from app.llm import LLMError
from app.repository.repo import Repository
from app.validation import service


def build_rows(raw_text: str, repo: Repository) -> list[dict]:
    extracted = analyst.run(raw_text)
    texts = [r.text for r in extracted.requirements]
    if not texts:
        raise LLMError("Analyst extracted no requirements from the input")

    rows = [{"text": t, "category": None, "rationale": None, "acceptance_criteria": None, "findings": []}
            for t in texts]
    valid = lambda i: 1 <= i <= len(rows)  # noqa: E731

    for c in classification.run(texts).items:
        if valid(c.index):
            row = rows[c.index - 1]
            row["category"], row["rationale"] = c.category, c.rationale
            if c.uncertain:
                row["findings"].append({"kind": "classification_uncertain", "severity": "low",
                                        "evidence": c.rationale, "status": "requires_review"})

    for f in ambiguity.run(texts).findings:
        if valid(f.index):
            rows[f.index - 1]["findings"].append({
                "kind": "ambiguity", "severity": "medium", "status": "requires_review",
                "evidence": f"'{f.phrase}': {f.explanation} Question: {f.clarification_question}",
            })

    for f in conflict.run(texts).findings:
        idx = [i for i in f.indices if valid(i)]
        if len(idx) >= 2:
            others = ", ".join(f"#{i}" for i in idx)
            for i in idx:
                rows[i - 1]["findings"].append({
                    "kind": "conflict", "severity": "high", "status": "requires_review",
                    "evidence": f"Conflicts among {others}: {f.explanation}",
                })

    for a in acceptance.run(texts).items:
        if valid(a.index) and a.criteria:
            rows[a.index - 1]["acceptance_criteria"] = "\n".join(a.criteria)

    service.validate(rows, repo.get_enabled_rules())
    return rows


def analyze(raw_text: str, source_id: str, repo: Repository):
    rows = build_rows(raw_text, repo)
    return repo.save_analysis(raw_text, source_id, rows)


def revise(inp, revised_text: str, reviewer: str, notes: str | None, repo: Repository):
    """Rerun the full analysis + validation on revised text. Nothing is changed if it fails."""
    rows = build_rows(revised_text, repo)
    repo.add_revision(inp, rows, reviewer, notes)
    return inp
