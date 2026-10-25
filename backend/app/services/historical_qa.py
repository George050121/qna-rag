"""
Historical Q&A: the board's own resolved threads as retrievable chunks
(docs/design-rag.md, C.2, C.7 and E.4).

A thread qualifies when it is CLOSED or has an accepted answer. Its pair is
the question plus the accepted answer (whoever wrote it, an AI answer
included: staff verified it), or, for a closed thread with nothing accepted,
the question plus every staff answer. Never a student's unverified answer,
an unaccepted AI answer or a follow-up, so the AI can't cite its own
unchecked output as course history.

A pair is one unbroken chunk (T4: "don't split historical Q&A pairs").
This module only builds pairs; `ingestion.py` writes them.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

from sqlalchemy import exists, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from ..models.qa import Post, Question


@dataclass(frozen=True)
class ThreadPair:
    question_id: int
    title: str
    text: str


def pair_text(question: Question, posts: list[Post]) -> str | None:
    """The thread's pair, or None if it doesn't qualify (E.4)."""
    answers = sorted(
        (p for p in posts if p.kind == "ANSWER"), key=lambda p: (p.created_at, p.id)
    )
    accepted = [p for p in answers if p.is_accepted]
    if accepted:
        chosen = accepted[:1]
    elif question.status == "CLOSED":
        chosen = [p for p in answers if p.author_role == "STAFF"]
    else:
        return None
    if not chosen:
        return None  # closed, but no staff answer to trust
    parts = [f"Question: {question.title.strip()}\n{question.body.strip()}"]
    parts += [f"Answer: {p.body.strip()}" for p in chosen]
    return "\n".join(parts)


def _pair(question: Question) -> ThreadPair | None:
    text = pair_text(question, list(question.posts))
    if text is None:
        return None
    return ThreadPair(question.id, question.title, text)


async def course_pairs(db: AsyncSession, course_id: int) -> list[ThreadPair]:
    """Every qualifying thread in the course, oldest first."""
    accepted = exists().where(Post.question_id == Question.id, Post.is_accepted)
    result = await db.execute(
        select(Question)
        .where(
            Question.course_id == course_id,
            or_(Question.status == "CLOSED", accepted),
        )
        .options(selectinload(Question.posts))
        .order_by(Question.id)
    )
    return [p for q in result.scalars().all() if (p := _pair(q))]


async def thread_pair(
    db: AsyncSession, course_id: int, question_id: int
) -> ThreadPair | None:
    """One thread's pair, or None if it doesn't (or no longer) qualify."""
    result = await db.execute(
        select(Question)
        .where(Question.id == question_id, Question.course_id == course_id)
        .options(selectinload(Question.posts))
    )
    question = result.scalar_one_or_none()
    return _pair(question) if question else None


def pair_metadata(pair: ThreadPair) -> dict:
    """The C.3 fields for a pair. It has no `resources` row (resource_id -1)."""
    return {
        "resource_id": -1,
        "resource_type": "historical_qa",
        "source_kind": "thread",
        "source_base": "",
        "source_title": "",
        "section_path": pair.title,
        "chunk_index": 0,
        "content_hash": hashlib.sha256(pair.text.encode()).hexdigest(),
        "frag_prefix": "",
        "frag_start": "",
        "frag_end": "",
        "frag_suffix": "",
        "frag_status": "",
        "frag_note": "",
        "rel_path": "",
        "commit_sha": "",
        "line_start": -1,
        "line_end": -1,
        "page_start": -1,
        "page_end": -1,
        "question_id": pair.question_id,
        "window_index": 0,
        "window_count": 1,
    }
