"""AI answers: the AI author role, post citations, course RAG settings, rag runs

Revision ID: 003
Revises: 002
Create Date: 2026-10-22

docs/design-rag.md: A.1 (the AI author role), A.2 (post_citations), D.7
(course_rag_settings) and E.2 (rag_runs). The AI system user itself is
created by bootstrap, not here, so a deleted row is recreated on startup.

Depends on 002 (T4) for `resources` and `ingestion_profiles`.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "003"
down_revision: Union[str, None] = "002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.alter_column(
        "posts",
        "author_role",
        existing_type=sa.Enum("STUDENT", "STAFF", name="post_author_role"),
        type_=sa.Enum("STUDENT", "STAFF", "AI", name="post_author_role"),
        existing_nullable=False,
    )

    op.create_table(
        "post_citations",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column(
            "post_id",
            sa.Integer,
            sa.ForeignKey("posts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("ordinal", sa.Integer, nullable=False),
        sa.Column("resource_type", sa.String(32), nullable=False),
        sa.Column(
            "resource_id",
            sa.Integer,
            sa.ForeignKey("resources.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("cited_question_id", sa.Integer, nullable=True),
        sa.Column(
            "profile_id",
            sa.Integer,
            sa.ForeignKey("ingestion_profiles.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("label", sa.String(500), nullable=False),
        sa.Column("url", sa.Text, nullable=False),
        sa.Column("similarity", sa.Float, nullable=False),
    )
    op.create_index("ix_post_citations_post_id", "post_citations", ["post_id"])
    # C.6 counts the AI answers citing a resource with this index.
    op.create_index("ix_post_citations_resource_id", "post_citations", ["resource_id"])

    op.create_table(
        "course_rag_settings",
        sa.Column(
            "course_id",
            sa.Integer,
            sa.ForeignKey("courses.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("enabled", sa.Boolean, nullable=False, server_default="1"),
        sa.Column(
            "live_profile_id",
            sa.Integer,
            sa.ForeignKey("ingestion_profiles.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("similarity_threshold", sa.Float, nullable=False),
        sa.Column("system_prompt", sa.Text, nullable=False),
        sa.Column("generation_model", sa.String(100), nullable=False),
        sa.Column(
            "updated_at", sa.DateTime, nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_by_user_id",
            sa.String(36),
            sa.ForeignKey("users.id"),
            nullable=True,
        ),
    )

    op.create_table(
        "rag_runs",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column(
            "course_id",
            sa.Integer,
            sa.ForeignKey("courses.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "question_id",
            sa.Integer,
            sa.ForeignKey("questions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        # The settings used, copied at the time of the run. No foreign key on
        # profile_id: the row keeps what was used even if the profile goes.
        sa.Column("profile_id", sa.Integer, nullable=True),
        sa.Column("similarity_threshold", sa.Float, nullable=True),
        sa.Column("generation_model", sa.String(100), nullable=True),
        sa.Column("system_prompt", sa.Text, nullable=True),
        sa.Column("top_k", sa.JSON, nullable=True),
        sa.Column("matched", sa.Boolean, nullable=True),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("answer", sa.Text, nullable=True),
        sa.Column("error", sa.Text, nullable=True),
        sa.Column(
            "post_id",
            sa.Integer,
            sa.ForeignKey("posts.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("metrics", sa.JSON, nullable=True),
        sa.Column(
            "created_at", sa.DateTime, nullable=False, server_default=sa.func.now()
        ),
        sa.Column("finished_at", sa.DateTime, nullable=True),
        # One attempt, so at most one AI answer, per question (E.2).
        sa.UniqueConstraint("question_id", name="uq_rag_runs_question_id"),
    )


def downgrade() -> None:
    op.drop_table("rag_runs")
    op.drop_table("course_rag_settings")
    op.drop_table("post_citations")
    # MySQL rejects narrowing the enum while AI rows exist (A.1).
    op.execute("DELETE FROM posts WHERE author_role = 'AI'")
    op.alter_column(
        "posts",
        "author_role",
        existing_type=sa.Enum("STUDENT", "STAFF", "AI", name="post_author_role"),
        type_=sa.Enum("STUDENT", "STAFF", name="post_author_role"),
        existing_nullable=False,
    )
