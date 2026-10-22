"""
Where the RAG pipeline gets its profile and its chunks: the seam between
T5 (pipeline, auto-answering) and T4 (ingestion profiles, vector store).

Until T4's models and `vector_store.py` are merged, no profile can be loaded,
so auto-answering records every run as `skipped_disabled` and posts nothing.
After the merge, these two functions are the only place to wire them in.
"""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from .pipeline import ChunkReader, ProfileRef


async def load_profile(db: AsyncSession, profile_id: int) -> ProfileRef | None:
    """
    The ingestion profile with this id (D.5), or None if it doesn't exist.

    TODO(T4): read T4's ingestion profile row and map it to ProfileRef.
    """
    return None


def chunk_reader() -> ChunkReader:
    """
    The read-only chunk reader (D.6, layer 2).

    TODO(T4): return T4's vector store reader.
    """
    raise NotImplementedError("The vector store arrives with T4")
