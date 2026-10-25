from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from ..database import Base


class CourseRagSettings(Base):
    """
    A course's live auto-answer settings (docs/design-rag.md, D.7). No row, or
    no live profile, means auto-answering records `skipped_disabled`.
    """

    __tablename__ = "course_rag_settings"

    course_id: Mapped[int] = mapped_column(
        ForeignKey("courses.id", ondelete="CASCADE"), primary_key=True
    )
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    live_profile_id: Mapped[int | None] = mapped_column(
        ForeignKey("ingestion_profiles.id", ondelete="SET NULL"), nullable=True
    )
    similarity_threshold: Mapped[float] = mapped_column(Float, nullable=False)
    system_prompt: Mapped[str] = mapped_column(Text, nullable=False)
    generation_model: Mapped[str] = mapped_column(String(100), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )
    updated_by_user_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id"), nullable=True
    )


class RagRun(Base):
    """
    One auto-answer attempt (docs/design-rag.md, E.2). The unique
    `question_id` is what limits each question to one AI answer.
    """

    __tablename__ = "rag_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    course_id: Mapped[int] = mapped_column(
        ForeignKey("courses.id", ondelete="CASCADE"), nullable=False
    )
    question_id: Mapped[int] = mapped_column(
        ForeignKey("questions.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    profile_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    similarity_threshold: Mapped[float | None] = mapped_column(Float, nullable=True)
    generation_model: Mapped[str | None] = mapped_column(String(100), nullable=True)
    system_prompt: Mapped[str | None] = mapped_column(Text, nullable=True)
    top_k: Mapped[list[dict[str, Any]] | None] = mapped_column(JSON, nullable=True)
    matched: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    answer: Mapped[str | None] = mapped_column(Text, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    post_id: Mapped[int | None] = mapped_column(
        ForeignKey("posts.id", ondelete="SET NULL"), nullable=True
    )
    metrics: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class IngestionProfile(Base):
    """A named chunking + embedding configuration in one course
    (docs/design-rag.md, D.5).

    Its chunks live in the ChromaDB collection `c{course_id}-p{id}`. Settings
    never change once created: a different configuration is a new profile.
    """

    __tablename__ = "ingestion_profiles"

    __table_args__ = (
        UniqueConstraint("course_id", "name", name="uq_ingestion_profile_course_name"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    course_id: Mapped[int] = mapped_column(
        ForeignKey("courses.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    # An Infinity model id; a key of settings.INFINITY_ENDPOINTS
    embedding_model: Mapped[str] = mapped_column(String(255), nullable=False)
    query_prefix: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    document_prefix: Mapped[str] = mapped_column(
        String(255), nullable=False, default=""
    )
    max_embed_tokens: Mapped[int] = mapped_column(Integer, nullable=False)
    # A fallback chunker per resource type, e.g.
    # {"syllabus": {"kind": "sliding_window", "size": 200, "overlap": 40}, ...}
    chunking: Mapped[dict] = mapped_column(JSON, nullable=False)
    frozen: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    frozen_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    frozen_by_user_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id"), nullable=True
    )
    created_by_user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    @property
    def collection_name(self) -> str:
        return f"c{self.course_id}-p{self.id}"
