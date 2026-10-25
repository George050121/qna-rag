from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal, Union

from pydantic import BaseModel, ConfigDict, Field, model_validator

# ---------------------------------------------------------------------------
# Ingestion profiles (docs/design-rag.md, D.5)
# ---------------------------------------------------------------------------


class SlidingWindow(BaseModel):
    """Sizes are counted in the reference (MiniLM) tokenizer's tokens."""

    model_config = ConfigDict(extra="forbid")
    kind: Literal["sliding_window"]
    size: int = Field(..., gt=0, le=8192)
    overlap: int = Field(..., ge=0)

    @model_validator(mode="after")
    def check_overlap(self) -> SlidingWindow:
        if self.overlap >= self.size:
            raise ValueError("overlap must be smaller than size")
        return self


class Overflow(BaseModel):
    """The sliding window for a semantic span longer than `max_size`."""

    model_config = ConfigDict(extra="forbid")
    size: int = Field(..., gt=0, le=8192)
    overlap: int = Field(..., ge=0)

    @model_validator(mode="after")
    def check_overlap(self) -> Overflow:
        if self.overlap >= self.size:
            raise ValueError("overflow.overlap must be smaller than overflow.size")
        return self


class Semantic(BaseModel):
    """Sentence units embedded with MiniLM; neighbours merge while their cosine
    similarity stays at or above the threshold (T6 axis 1, D.5)."""

    model_config = ConfigDict(extra="forbid")
    kind: Literal["semantic"]
    unit: Literal["sentence"] = "sentence"
    similarity_threshold: float = Field(..., ge=0.0, le=1.0)
    max_size: int = Field(..., gt=0, le=8192)
    overflow: Overflow


Fallback = Annotated[Union[SlidingWindow, Semantic], Field(discriminator="kind")]


class ChunkingConfig(BaseModel):
    """The fallback chunker per resource type. Historical Q&A has no entry:
    a pair is never chunked (C.7)."""

    model_config = ConfigDict(extra="forbid")
    syllabus: Fallback
    schedule: Fallback
    repo_markdown: Fallback
    repo_pdf: Fallback


class ProfileCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(..., min_length=1, max_length=100)
    embedding_model: str = Field(..., min_length=1, max_length=255)
    query_prefix: str = Field("", max_length=255)
    document_prefix: str = Field("", max_length=255)
    max_embed_tokens: int = Field(..., gt=0)
    chunking: ChunkingConfig


class ProfileFreezeUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    frozen: bool


class ProfileResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    course_id: int
    name: str
    embedding_model: str
    query_prefix: str
    document_prefix: str
    max_embed_tokens: int
    chunking: dict
    frozen: bool
    collection_name: str
    created_at: datetime


# ---------------------------------------------------------------------------
# Resources (C.2, C.4)
# ---------------------------------------------------------------------------


class UrlResourceCreate(BaseModel):
    """A page or a repository registered by URL (T4's primary path). A
    repository URL is shallow-cloned with GITLAB_TOKEN."""

    model_config = ConfigDict(extra="forbid")
    resource_type: Literal["SYLLABUS", "SCHEDULE", "REPOSITORY"]
    title: str = Field(..., min_length=1, max_length=255)
    url: str = Field(..., min_length=1, max_length=1024)


class ResourceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    course_id: int
    resource_type: str
    title: str
    provided_via: str
    source_base: str
    sync_status: str
    sync_error: str | None
    last_synced_hash: str | None
    last_synced_at: datetime | None
    created_at: datetime


class ChunkResponse(BaseModel):
    id: str
    chunk_index: int
    section_path: str
    rel_path: str
    frag_status: str
    frag_note: str
    citation_url: str
    text: str


class PreviewFile(BaseModel):
    rel_path: str
    # What every citation link to this file will contain (C.4)
    link_path: str


class SkippedFile(BaseModel):
    name: str
    reason: str


class UploadPreview(BaseModel):
    source_base: str
    files: list[PreviewFile]
    skipped: list[SkippedFile]


# ---------------------------------------------------------------------------
# POST /rag/compare: the T6 contract (D.6), field names fixed by the harness
# ---------------------------------------------------------------------------


class CompareRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: str = Field(..., min_length=1, max_length=4000)
    ingestion_profile: str = Field(..., min_length=1, max_length=100)
    similarity_threshold: float = Field(..., ge=0.0, le=1.0)
    system_prompt: str = Field(..., min_length=1, max_length=8000)
    generation_model: str = Field(..., min_length=1, max_length=100)


class CompareChunk(BaseModel):
    resource_type: str
    source_url: str
    similarity_score: float
    text: str


class CompareResponse(BaseModel):
    matched: bool
    retrieved_chunks: list[CompareChunk]
    answer: str | None
    # embedding_time_ms, retrieval_time_ms, generation_time_ms and cpu_percent
    # always, as numbers (D.3); D.3's wait, load and token fields as well.
    metrics: dict
