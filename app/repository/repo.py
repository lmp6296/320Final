"""Repository boundary: agents and controllers never touch tables directly.
Any DB failure raises PersistenceError so we never report a false success."""
from sqlalchemy import create_engine, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, selectinload, sessionmaker

from app import config
from app.repository.models import (ApprovalRecord, Base, RequirementInput, RequirementRecord,
                                   ValidationFinding, ValidationRule)


class PersistenceError(Exception):
    pass


_engine = None
_Session = None


def init_db():
    global _engine, _Session
    _engine = create_engine(config.database_url(), connect_args={"check_same_thread": False})
    _Session = sessionmaker(_engine, expire_on_commit=False)
    Base.metadata.create_all(_engine)
    from app.validation.service import DEFAULT_RULES
    with _Session() as s:
        if s.scalar(select(ValidationRule).limit(1)) is None:
            s.add_all(ValidationRule(rule_id=rid, enabled=True, rule_definition=d) for rid, d in DEFAULT_RULES)
            s.commit()


def get_session() -> Session:
    if _Session is None:
        init_db()
    return _Session()


def _make_record(row: dict, revision: int) -> RequirementRecord:
    rec = RequirementRecord(
        text=row["text"], category=row.get("category"), rationale=row.get("rationale"),
        acceptance_criteria=row.get("acceptance_criteria"), status=row.get("status", "analyzed"),
        revision=revision,
    )
    rec.findings = [ValidationFinding(**f) for f in row.get("findings", [])]
    return rec


class Repository:
    def __init__(self, session: Session):
        self.s = session

    @staticmethod
    def current(inp) -> list:
        return [r for r in inp.requirements if r.status != "superseded"]

    def get_enabled_rules(self):
        try:
            return list(self.s.scalars(select(ValidationRule).where(ValidationRule.enabled.is_(True))))
        except SQLAlchemyError as e:
            raise PersistenceError(f"Could not load rules: {e}") from e

    def save_analysis(self, raw_text: str, source_id: str, rows: list[dict]):
        try:
            inp = RequirementInput(raw_text=raw_text, source_id=source_id)
            for row in rows:
                inp.requirements.append(_make_record(row, 1))
            self.s.add(inp)
            self.s.commit()
            return inp
        except SQLAlchemyError as e:
            self.s.rollback()
            raise PersistenceError(f"Could not save: {e}") from e

    def get_input(self, input_id: int):
        try:
            return self.s.scalar(
                select(RequirementInput)
                .where(RequirementInput.id == input_id)
                .options(selectinload(RequirementInput.requirements).selectinload(RequirementRecord.findings))
            )
        except SQLAlchemyError as e:
            raise PersistenceError(f"Could not read: {e}") from e

    def list_approvals(self, input_id: int):
        try:
            return list(self.s.scalars(
                select(ApprovalRecord).where(ApprovalRecord.input_id == input_id).order_by(ApprovalRecord.id)))
        except SQLAlchemyError as e:
            raise PersistenceError(f"Could not read approvals: {e}") from e

    def record_decision(self, inp, reviewer: str, decision: str, notes: str | None):
        """Approve (marks current requirements approved) or log a change request (no status change)."""
        try:
            cur = self.current(inp)
            rev = max(r.revision for r in cur)
            if decision == "approved":
                for r in cur:
                    r.status = "approved"
            self.s.add(ApprovalRecord(input_id=inp.id, reviewer=reviewer, decision=decision,
                                      revision=rev, notes=notes))
            self.s.commit()
        except SQLAlchemyError as e:
            self.s.rollback()
            raise PersistenceError(f"Could not save decision: {e}") from e

    def add_revision(self, inp, rows: list[dict], reviewer: str, notes: str | None):
        """One transaction: log the change request, supersede old records (kept for history),
        add the re-analyzed records as revision n+1."""
        try:
            cur = self.current(inp)
            old_rev = max(r.revision for r in cur)
            for r in cur:
                r.status = "superseded"
            self.s.add(ApprovalRecord(input_id=inp.id, reviewer=reviewer, decision="changes_requested",
                                      revision=old_rev, notes=notes))
            for row in rows:
                inp.requirements.append(_make_record(row, old_rev + 1))
            self.s.commit()
        except SQLAlchemyError as e:
            self.s.rollback()
            raise PersistenceError(f"Could not save revision: {e}") from e
