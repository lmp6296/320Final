"""SQLAlchemy tables for the five classes in the class diagram (Figure 5)."""
from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def _now():
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class RequirementInput(Base):
    __tablename__ = "requirement_input"
    id: Mapped[int] = mapped_column(primary_key=True)
    raw_text: Mapped[str] = mapped_column(Text)
    source_id: Mapped[str] = mapped_column(String(100), default="developer")
    submitted_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    hosted_llm_opt_in: Mapped[bool] = mapped_column(Boolean, default=False)
    requirements: Mapped[list["RequirementRecord"]] = relationship(back_populates="input")


class RequirementRecord(Base):
    __tablename__ = "requirement_record"
    id: Mapped[int] = mapped_column(primary_key=True)
    input_id: Mapped[int] = mapped_column(ForeignKey("requirement_input.id"))
    text: Mapped[str] = mapped_column(Text)
    category: Mapped[str | None] = mapped_column(String(30), nullable=True)  # functional / non-functional
    rationale: Mapped[str | None] = mapped_column(Text, nullable=True)
    acceptance_criteria: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(30), default="extracted")  # extracted/validated/approved/...
    revision: Mapped[int] = mapped_column(Integer, default=1)
    input: Mapped[RequirementInput] = relationship(back_populates="requirements")
    findings: Mapped[list["ValidationFinding"]] = relationship(back_populates="requirement")


class ValidationFinding(Base):
    __tablename__ = "validation_finding"
    id: Mapped[int] = mapped_column(primary_key=True)
    requirement_id: Mapped[int] = mapped_column(ForeignKey("requirement_record.id"))
    rule_id: Mapped[str | None] = mapped_column(ForeignKey("validation_rule.rule_id"), nullable=True)
    kind: Mapped[str] = mapped_column(String(30))  # ambiguity / conflict / missing / rule / semantic
    severity: Mapped[str] = mapped_column(String(20), default="medium")
    evidence: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="requires_review")  # passed/failed/requires_review
    requirement: Mapped[RequirementRecord] = relationship(back_populates="findings")


class ValidationRule(Base):
    __tablename__ = "validation_rule"
    rule_id: Mapped[str] = mapped_column(String(50), primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    rule_definition: Mapped[str] = mapped_column(Text)


class ApprovalRecord(Base):
    __tablename__ = "approval_record"
    id: Mapped[int] = mapped_column(primary_key=True)
    input_id: Mapped[int] = mapped_column(ForeignKey("requirement_input.id"))
    reviewer: Mapped[str] = mapped_column(String(100))
    decision: Mapped[str] = mapped_column(String(30))  # approved / changes_requested
    revision: Mapped[int] = mapped_column(Integer, default=1)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    revised_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    acknowledged_findings: Mapped[str | None] = mapped_column(Text, nullable=True)
    hosted_llm_opt_in: Mapped[bool] = mapped_column(Boolean, default=False)
    timestamp: Mapped[datetime] = mapped_column(DateTime, default=_now)
