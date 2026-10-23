from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from ..database import Base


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
