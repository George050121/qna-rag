"""
Resolved threads similar to a question a student is still writing
(docs/similar-questions.md).

It searches the historical Q&A chunks ingestion already keeps in the course's
live profile (C.2, E.4), so only threads with an accepted or staff answer can
appear. Nothing is generated: the student gets links to those threads.
"""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from ..config import settings
from ..models.rag import CourseRagSettings
from . import embeddings, historical_qa, rag_sources
from .tokens import REFERENCE_MODEL


async def find(db: AsyncSession, course_id: int, text: str) -> list[dict]:
    """The most similar resolved threads, best first; [] if the course has no
    live profile."""
    saved = await db.get(CourseRagSettings, course_id)
    if saved is None or saved.live_profile_id is None:
        return []
    profile = await rag_sources.load_profile(db, course_id, saved.live_profile_id)
    # Other models score on another scale, so the threshold wouldn't fit.
    if profile is None or profile.embedding_model != REFERENCE_MODEL:
        return []

    embedded = await embeddings.embed(
        profile.embedding_model, [text], prefix=profile.query_prefix
    )
    chunks = await rag_sources.chunk_reader().query(
        course_id,
        profile.id,
        embedded.vectors[0],
        settings.SIMILAR_QUESTIONS_SHOWN,
        resource_type="historical_qa",
    )
    found = []
    for chunk in chunks:
        if chunk.similarity < settings.SIMILAR_QUESTIONS_THRESHOLD:
            break
        # The index can lag behind the board, and a frozen profile's always
        # does: check the thread still has an answer to trust.
        pair = await historical_qa.thread_pair(
            db, course_id, chunk.metadata["question_id"]
        )
        if pair is not None:
            found.append(
                {
                    "id": pair.question_id,
                    "title": pair.title,
                    "similarity": round(chunk.similarity, 4),
                }
            )
    return found
