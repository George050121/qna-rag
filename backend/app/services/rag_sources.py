"""
Where the RAG pipeline gets its profile and its chunks: the seam between
T5 (pipeline, auto-answering) and T4 (ingestion profiles, vector store).

Both compare and auto-answering use T4's course-scoped Chroma collections.
"""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from ..models.rag import IngestionProfile
from .pipeline import ChunkReader, ProfileRef
from .vector_store import ChromaChunkReader


async def load_profile(
    db: AsyncSession, course_id: int, profile_id: int
) -> ProfileRef | None:
    """Only load a profile owned by the course asking the question."""
    profile = await db.get(IngestionProfile, profile_id)
    if profile is None or profile.course_id != course_id:
        return None
    return ProfileRef(
        id=profile.id,
        name=profile.name,
        embedding_model=profile.embedding_model,
        query_prefix=profile.query_prefix,
    )


def chunk_reader() -> ChunkReader:
    """The same read-only chunk reader used by /rag/compare (D.6)."""
    return ChromaChunkReader()
