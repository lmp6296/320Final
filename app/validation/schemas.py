"""Pydantic schemas: agent output contracts + API shapes.
Agents refer to requirements by 1-based index into the numbered list they were given."""
from typing import Literal

from pydantic import BaseModel, Field


class ExtractedRequirement(BaseModel):
    text: str = Field(min_length=1)


class AnalystOutput(BaseModel):
    requirements: list[ExtractedRequirement]


class ClassifiedItem(BaseModel):
    index: int
    category: Literal["functional", "non-functional"]
    rationale: str
    uncertain: bool = False


class ClassificationOutput(BaseModel):
    items: list[ClassifiedItem]


class AmbiguityFinding(BaseModel):
    index: int
    phrase: str
    explanation: str
    clarification_question: str


class AmbiguityOutput(BaseModel):
    findings: list[AmbiguityFinding]


class AcceptanceItem(BaseModel):
    index: int
    criteria: list[str]


class AcceptanceOutput(BaseModel):
    items: list[AcceptanceItem]


class ConflictFinding(BaseModel):
    indices: list[int] = Field(min_length=2)
    explanation: str


class ConflictOutput(BaseModel):
    findings: list[ConflictFinding]


class SubmitRequest(BaseModel):
    text: str
    source_id: str = "developer"
    allow_external_llm: bool = False


class SemanticFinding(BaseModel):
    index: int
    concern: str
    evidence: str


class SemanticOutput(BaseModel):
    findings: list[SemanticFinding]


class ReviewRequest(BaseModel):
    reviewer: str = Field(min_length=1)
    notes: str | None = None
    acknowledge_findings: bool = False


class ReviseRequest(BaseModel):
    reviewer: str = Field(min_length=1)
    notes: str | None = None
    revised_text: str | None = None  # if given, analysis is rerun as a new revision
    allow_external_llm: bool = False
