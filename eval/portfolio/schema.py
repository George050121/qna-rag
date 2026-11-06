"""Strict, versioned interchange formats; generated labels are never human reviews."""

from __future__ import annotations

import math
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Nonempty = Annotated[str, Field(min_length=1)]
Digest = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Review(Record):
    status: Literal["draft", "approved"] = "draft"
    reviewer: str | None = None
    reviewed_at: str | None = None
    note: str = ""
    subject_sha256: Digest | None = None

    @model_validator(mode="after")
    def approval_has_attribution(self) -> Review:
        if self.status == "approved" and not (
            self.reviewer and self.reviewer.strip() and self.reviewed_at
        ):
            raise ValueError("human approval requires reviewer and reviewed_at")
        if self.status == "draft" and (self.reviewer or self.reviewed_at):
            raise ValueError("draft review cannot claim an approver")
        if self.reviewed_at:
            stamp = datetime.fromisoformat(self.reviewed_at.replace("Z", "+00:00"))
            if stamp.tzinfo is None:
                raise ValueError("reviewed_at must include a timezone")
        return self


class Document(Record):
    id: Nonempty
    pack: Nonempty
    path: Nonempty
    sha256: Digest
    format: Literal["html", "markdown", "pdf", "historical_qa"]
    title: Nonempty
    authority: Literal["current", "superseded", "untrusted"] = "current"


class Span(Record):
    id: Nonempty
    document_id: Nonempty
    version_sha256: Digest
    text: Nonempty
    locator: Nonempty


class Corpus(Record):
    schema_version: Literal["1.0"] = "1.0"
    documents: list[Document] = Field(min_length=1)
    spans: list[Span] = Field(min_length=1)


class Evidence(Record):
    span_id: Nonempty
    grade: Literal[1, 2]


class ExpectedFact(Record):
    id: Nonempty
    text: Nonempty
    supporting_span_ids: list[Nonempty] = Field(min_length=1)


class Case(Record):
    schema_version: Literal["1.0"] = "1.0"
    id: Nonempty
    pack: Nonempty
    split: Literal["dev", "test"]
    group_id: Nonempty
    question: Nonempty
    answerable: bool
    tags: list[Nonempty]
    evidence: list[Evidence]
    expected_facts: list[ExpectedFact]
    review: Review = Field(default_factory=Review)

    @model_validator(mode="after")
    def labels_are_consistent(self) -> Case:
        if self.answerable != bool(self.evidence and self.expected_facts):
            raise ValueError("answerable cases require evidence and expected facts")
        if not self.answerable and (self.evidence or self.expected_facts):
            raise ValueError("unanswerable cases must not contain positive labels")
        ids = [e.span_id for e in self.evidence]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate relevance labels")
        fact_ids = [f.id for f in self.expected_facts]
        if len(fact_ids) != len(set(fact_ids)):
            raise ValueError("duplicate expected-fact IDs")
        for fact in self.expected_facts:
            if not set(fact.supporting_span_ids) <= set(ids):
                raise ValueError("fact support must reference labeled evidence")
        return self


class RankedPassage(Record):
    # None means an adapter could not establish exact span identity. Keep rank.
    span_id: Nonempty | None
    score: float | None = None
    text: str = ""
    source_url: str = ""


class CompareChunk(Record):
    resource_type: str
    source_url: str
    similarity_score: float
    text: str


class CompareReply(Record):
    matched: bool
    retrieved_chunks: list[CompareChunk]
    answer: str | None
    metrics: dict[str, object]


class Observation(Record):
    schema_version: Literal["1.0"] = "1.0"
    case_id: Nonempty
    repeat: int = Field(default=1, ge=1)
    phase: Literal["cold", "warm", "uncontrolled", "replay"]
    outcome: Literal["answered", "abstained", "error"]
    answer: str | None = None
    retrieved: list[RankedPassage] = Field(default_factory=list)
    latency_ms: dict[str, float] = Field(default_factory=dict)
    error_code: str | None = None

    @model_validator(mode="after")
    def outcome_is_consistent(self) -> Observation:
        has_answer = bool(self.answer and self.answer.strip())
        if (self.outcome == "answered") != has_answer:
            raise ValueError("only answered observations have nonempty answers")
        if (self.outcome == "error") != bool(self.error_code):
            raise ValueError("only errors require an error_code")
        if any(not math.isfinite(v) or v < 0 for v in self.latency_ms.values()):
            raise ValueError("latencies must be finite nonnegative milliseconds")
        if any(
            p.score is not None and not math.isfinite(p.score) for p in self.retrieved
        ):
            raise ValueError("scores must be finite")
        return self


class Judgment(Record):
    """A person's assessment of one exact answer; not a substring/LLM proxy."""

    case_id: Nonempty
    dataset_sha256: Digest
    repeat: int = Field(ge=1)
    answer_sha256: Digest
    review: Review
    facts: dict[str, bool]
    all_claims_supported: bool
    citation_resolves: bool | None = None
    citation_exact_span: bool | None = None
    citation_supports_answer: bool | None = None
    note: str = ""


class RunConfig(Record):
    schema_version: Literal["1.0"] = "1.0"
    label: Nonempty
    ingestion_profile: Nonempty
    similarity_threshold: float = Field(ge=0, le=1)
    system_prompt: Nonempty
    generation_model: Nonempty
    embedding_model: Nonempty
    # Revisions/digests are explicit declarations, never inferred from a name.
    generation_revision: str | None = None
    embedding_revision: str | None = None
    hardware: Nonempty
    concurrency: Literal[1] = 1
    timeout_seconds: float = Field(gt=0, le=1800)
