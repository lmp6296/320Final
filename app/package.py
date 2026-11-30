"""Final requirements package (Markdown). Only built after validation + approval."""


def build_markdown(inp, reqs, approvals) -> str:
    last = approvals[-1] if approvals else None
    out = [
        f"# Final Requirements Package (input #{inp.id})",
        "",
        f"- Source: {inp.source_id}",
        f"- Submitted: {inp.submitted_at:%Y-%m-%d %H:%M} UTC",
        f"- Revision: {max(r.revision for r in reqs)}",
    ]
    if last:
        out.append(f"- Approved by: {last.reviewer} at {last.timestamp:%Y-%m-%d %H:%M} UTC")
    out += ["", "## Requirements", ""]
    for n, r in enumerate(reqs, start=1):
        out += [f"### {n}. {r.text}", f"- Category: {r.category}", f"- Rationale: {r.rationale}"]
        if r.acceptance_criteria:
            out.append("- Acceptance criteria:")
            out += [f"  - {line}" for line in r.acceptance_criteria.splitlines()]
        open_f = [f for f in r.findings if f.status == "requires_review"]
        if open_f:
            out.append("- Findings noted at approval:")
            out += [f"  - [{f.kind}] {f.evidence}" for f in open_f]
        out.append("")
    return "\n".join(out)
