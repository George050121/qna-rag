from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..database import Base


class Resource(Base):
    """A registered course source: a page URL, a repository or an upload.

    Its chunks live in ChromaDB, one copy per ingestion profile
    (docs/design-rag.md, C.2).
    """

    __tablename__ = "resources"

    __table_args__ = (Index("ix_resources_course_status", "course_id", "sync_status"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    course_id: Mapped[int] = mapped_column(
        ForeignKey("courses.id", ondelete="CASCADE"), nullable=False
    )
    resource_type: Mapped[str] = mapped_column(
        Enum("SYLLABUS", "SCHEDULE", "REPOSITORY", name="resource_type"),
        nullable=False,
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    # How it was provided: URL (fetched or cloned) or UPLOAD (C.4)
    provided_via: Mapped[str] = mapped_column(
        Enum("URL", "UPLOAD", name="resource_provided_via"), nullable=False
    )
    # The canonical location citations are built from (C.4). Never has a fragment.
    source_base: Mapped[str] = mapped_column(String(1024), nullable=False)
    sync_status: Mapped[str] = mapped_column(
        Enum("QUEUED", "RUNNING", "DONE", "FAILED", name="resource_sync_status"),
        nullable=False,
        server_default="QUEUED",
    )
    sync_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Content hash of a fetched page, or the commit SHA of a clone
    last_synced_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_by_user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    files: Mapped[list[ResourceFile]] = relationship(
        "ResourceFile", back_populates="resource", cascade="all, delete-orphan"
    )


class ResourceFile(Base):
    """One stored file of a resource: an upload, or a file of a clone or zip."""

    __tablename__ = "resource_files"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    resource_id: Mapped[int] = mapped_column(
        ForeignKey("resources.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # Path inside the repository or zip; empty for a single file
    rel_path: Mapped[str] = mapped_column(String(1024), nullable=False, default="")
    # File name under FILES_DIR (the backend_files volume)
    storage_key: Mapped[str] = mapped_column(String(255), nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    content_type: Mapped[str] = mapped_column(String(100), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)

    resource: Mapped[Resource] = relationship("Resource", back_populates="files")
