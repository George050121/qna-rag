"""Resources, resource files and ingestion profiles (T4)

Revision ID: 002
Revises: 001
Create Date: 2026-10-18

docs/design-rag.md, C.2 and D.5. The AI-answer tables (A.1, A.2, D.7, E.2)
come in a later revision.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "002"
down_revision: Union[str, None] = "001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "ingestion_profiles",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column(
            "course_id",
            sa.Integer,
            sa.ForeignKey("courses.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("embedding_model", sa.String(255), nullable=False),
        sa.Column("query_prefix", sa.String(255), nullable=False, server_default=""),
        sa.Column("document_prefix", sa.String(255), nullable=False, server_default=""),
        sa.Column("max_embed_tokens", sa.Integer, nullable=False),
        sa.Column("chunking", sa.JSON, nullable=False),
        sa.Column("frozen", sa.Boolean, nullable=False, server_default="0"),
        sa.Column("frozen_at", sa.DateTime, nullable=True),
        sa.Column(
            "frozen_by_user_id", sa.String(36), sa.ForeignKey("users.id"), nullable=True
        ),
        sa.Column(
            "created_by_user_id",
            sa.String(36),
            sa.ForeignKey("users.id"),
            nullable=False,
        ),
        sa.Column(
            "created_at", sa.DateTime, nullable=False, server_default=sa.func.now()
        ),
        sa.UniqueConstraint(
            "course_id", "name", name="uq_ingestion_profile_course_name"
        ),
    )

    op.create_table(
        "resources",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column(
            "course_id",
            sa.Integer,
            sa.ForeignKey("courses.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "resource_type",
            sa.Enum("SYLLABUS", "SCHEDULE", "REPOSITORY", name="resource_type"),
            nullable=False,
        ),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column(
            "provided_via",
            sa.Enum("URL", "UPLOAD", name="resource_provided_via"),
            nullable=False,
        ),
        sa.Column("source_base", sa.String(1024), nullable=False),
        sa.Column(
            "sync_status",
            sa.Enum("QUEUED", "RUNNING", "DONE", "FAILED", name="resource_sync_status"),
            nullable=False,
            server_default="QUEUED",
        ),
        sa.Column("sync_error", sa.Text, nullable=True),
        sa.Column("last_synced_hash", sa.String(64), nullable=True),
        sa.Column("last_synced_at", sa.DateTime, nullable=True),
        sa.Column(
            "created_by_user_id",
            sa.String(36),
            sa.ForeignKey("users.id"),
            nullable=False,
        ),
        sa.Column(
            "created_at", sa.DateTime, nullable=False, server_default=sa.func.now()
        ),
    )
    op.create_index(
        "ix_resources_course_status", "resources", ["course_id", "sync_status"]
    )

    op.create_table(
        "resource_files",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column(
            "resource_id",
            sa.Integer,
            sa.ForeignKey("resources.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("rel_path", sa.String(1024), nullable=False, server_default=""),
        sa.Column("storage_key", sa.String(255), nullable=False),
        sa.Column("content_hash", sa.String(64), nullable=False),
        sa.Column("content_type", sa.String(100), nullable=False),
        sa.Column("size_bytes", sa.Integer, nullable=False),
    )
    op.create_index("ix_resource_files_resource_id", "resource_files", ["resource_id"])


def downgrade() -> None:
    op.drop_table("resource_files")
    op.drop_table("resources")
    op.drop_table("ingestion_profiles")
