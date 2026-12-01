"""Controller layer: checks input, calls the orchestrator, reports errors honestly."""
import json
import logging
import secrets
from pathlib import Path

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from fastapi.responses import FileResponse, PlainTextResponse

from app import config
from app.llm import LLMError
from app.orchestrator import workflow
from app.package import build_markdown
from app.repository.repo import PersistenceError, Repository, get_session
from app.validation.schemas import ReviewRequest, ReviseRequest, SubmitRequest

log = logging.getLogger("reqassist.audit")
router = APIRouter()


def get_repo():
    s = get_session()
    try:
        yield Repository(s)
    finally:
        s.close()


def require_reviewer(x_api_key: str | None = Header(default=None, alias="X-API-Key")):
    """QA-SE-01: only holders of the reviewer key may approve or request changes."""
    configured_key = config.api_key()
    if not configured_key:
        log.error("Reviewer API key is not configured")
        raise HTTPException(503, "Review actions are unavailable until REVIEWER_API_KEY is configured.")
    ok = x_api_key is not None and secrets.compare_digest(x_api_key.encode(), configured_key.encode())
    if not ok:
        log.warning("Rejected unauthorized review action")
        raise HTTPException(401, "Missing or invalid X-API-Key. Review actions are restricted.")


def _load(repo: Repository, input_id: int):
    try:
        inp = repo.get_input(input_id)
    except PersistenceError as e:
        raise HTTPException(500, str(e))
    if inp is None:
        raise HTTPException(404, "Not found")
    return inp


def _req(r):
    return {
        "id": r.id, "text": r.text, "category": r.category, "rationale": r.rationale,
        "acceptance_criteria": r.acceptance_criteria, "status": r.status, "revision": r.revision,
        "findings": [{"id": f.id, "rule_id": f.rule_id, "kind": f.kind, "severity": f.severity,
                      "evidence": f.evidence, "status": f.status} for f in r.findings],
    }


def _serialize(inp, history: bool = False):
    reqs = inp.requirements if history else Repository.current(inp)
    return {
        "input_id": inp.id, "source_id": inp.source_id,
        "submitted_at": inp.submitted_at.isoformat() if inp.submitted_at else None,
        "hosted_llm_opt_in": inp.hosted_llm_opt_in,
        "revision": max((r.revision for r in reqs), default=1),
        "requirements": [_req(r) for r in reqs],
    }


@router.post("/requirements", status_code=201)
def submit(req: SubmitRequest, repo: Repository = Depends(get_repo)):
    if not req.text.strip():
        raise HTTPException(400, "Stakeholder input is empty. Please describe the desired behavior.")
    if config.hosted_llm_requires_opt_in() and not req.allow_external_llm:
        raise HTTPException(403, "Hosted LLM processing requires allow_external_llm=true.")
    try:
        inp = workflow.analyze(req.text, req.source_id, repo, req.allow_external_llm)
    except workflow.ExternalLLMConsentRequired as e:
        raise HTTPException(403, str(e))
    except LLMError as e:
        raise HTTPException(502, f"Analysis agent failed: {e}")
    except PersistenceError as e:
        raise HTTPException(500, f"Results were NOT saved: {e}")
    return _serialize(inp)


@router.get("/requirements/{input_id}")
def get_one(input_id: int, history: bool = Query(False), repo: Repository = Depends(get_repo)):
    return _serialize(_load(repo, input_id), history)


@router.get("/requirements/{input_id}/findings")
def findings(input_id: int, repo: Repository = Depends(get_repo)):
    inp = _load(repo, input_id)
    return [{"requirement_id": r["id"], "requirement": r["text"], **f}
            for r in map(_req, Repository.current(inp)) for f in r["findings"]]


@router.get("/requirements/{input_id}/history")
def history(input_id: int, repo: Repository = Depends(get_repo)):
    _load(repo, input_id)
    try:
        return [{"reviewer": a.reviewer, "decision": a.decision, "revision": a.revision,
                 "notes": a.notes, "timestamp": a.timestamp.isoformat(),
                 "revised_text": a.revised_text,
                 "acknowledged_findings": json.loads(a.acknowledged_findings or "[]"),
                 "hosted_llm_opt_in": a.hosted_llm_opt_in}
                for a in repo.list_approvals(input_id)]
    except PersistenceError as e:
        raise HTTPException(500, str(e))


@router.post("/requirements/{input_id}/approve", dependencies=[Depends(require_reviewer)])
def approve(input_id: int, body: ReviewRequest, repo: Repository = Depends(get_repo)):
    inp = _load(repo, input_id)
    failed = [r.id for r in Repository.current(inp) if r.status == "failed"]
    if failed:
        raise HTTPException(409, f"Validation failed for requirement(s) {failed}. Request revisions instead.")
    open_findings = [f.id for r in Repository.current(inp) for f in r.findings
                     if f.status == "requires_review"]
    if open_findings and not body.acknowledge_findings:
        raise HTTPException(409, "Unresolved findings require explicit reviewer acknowledgment.")
    try:
        repo.record_decision(inp, body.reviewer, "approved", body.notes, open_findings)
    except PersistenceError as e:
        raise HTTPException(500, f"Approval was NOT saved: {e}")
    return _serialize(inp)


@router.post("/requirements/{input_id}/revise", dependencies=[Depends(require_reviewer)])
def revise(input_id: int, body: ReviseRequest, repo: Repository = Depends(get_repo)):
    inp = _load(repo, input_id)
    try:
        if body.revised_text and body.revised_text.strip():
            if config.hosted_llm_requires_opt_in() and not body.allow_external_llm:
                raise HTTPException(403, "Hosted LLM processing requires allow_external_llm=true.")
            workflow.revise(inp, body.revised_text, body.reviewer, body.notes, repo,
                           body.allow_external_llm)
        else:  # change request only; the revised text can be sent later
            repo.record_decision(inp, body.reviewer, "changes_requested", body.notes)
    except workflow.ExternalLLMConsentRequired as e:
        raise HTTPException(403, str(e))
    except LLMError as e:
        raise HTTPException(502, f"Re-analysis failed; nothing was changed: {e}")
    except PersistenceError as e:
        raise HTTPException(500, f"Revision was NOT saved: {e}")
    return _serialize(inp)


@router.get("/requirements/{input_id}/package", response_class=PlainTextResponse)
def package(input_id: int, repo: Repository = Depends(get_repo)):
    inp = _load(repo, input_id)
    reqs = Repository.current(inp)
    if not reqs or any(r.status != "approved" for r in reqs):
        raise HTTPException(409, "Package unavailable: requirements are not validated and approved.")
    try:
        approvals = repo.list_approvals(input_id)
    except PersistenceError as e:
        raise HTTPException(500, str(e))
    return PlainTextResponse(build_markdown(inp, reqs, approvals), media_type="text/markdown")


@router.get("/", response_class=FileResponse)
def reviewer_ui():
    return FileResponse(Path(__file__).parents[1] / "static" / "index.html", media_type="text/html")
