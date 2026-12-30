"""
ChromaDB access (docs/design-rag.md, C.3, D.5 and D.6).

One collection per (course, ingestion profile), named `c{course_id}-p{id}`,
with cosine distance. Only ingestion writes: `CollectionWriter` adds and
deletes. The retrieval pipeline gets `ChromaChunkReader`, which can only
query (T5, D.6).

The chromadb client is synchronous; callers run these in a worker thread.
"""

from __future__ import annotations

import asyncio
from collections import Counter
from collections.abc import Iterable
from functools import lru_cache
from urllib.parse import urlsplit

import chromadb
from chromadb.api import ClientAPI
from chromadb.errors import NotFoundError

from ..config import settings
from .citations import citation_url
from .pipeline import RetrievedChunk

# Writes seen by this process, per collection. The Faiss reader compares this
# with the count its index was built at, to know when to rebuild.
_write_counts: Counter[str] = Counter()


@lru_cache(maxsize=1)
def client() -> ClientAPI:
    parts = urlsplit(settings.CHROMA_URL)
    return chromadb.HttpClient(
        host=parts.hostname or "chromadb",
        port=parts.port or 8000,
        ssl=parts.scheme == "https",
    )


def collection_name(course_id: int, profile_id: int) -> str:
    return f"c{course_id}-p{profile_id}"


def write_count(name: str) -> int:
    return _write_counts[name]


def resource_chunks(name: str, resource_id: int) -> list[dict]:
    """A resource's chunks in one collection, in order, for the staff view."""
    try:
        collection = client().get_collection(name, embedding_function=None)
    except NotFoundError:  # not created yet: nothing ingested into this profile
        return []
    got = collection.get(
        where={"resource_id": resource_id}, include=["metadatas", "documents"]
    )
    rows = [
        {"id": i, "text": d, "metadata": m}
        for i, d, m in zip(got["ids"], got["documents"], got["metadatas"])
    ]
    return sorted(rows, key=lambda r: r["metadata"]["chunk_index"])


class CollectionWriter:
    """Add and delete chunks in one profile's collection."""

    def __init__(self, name: str):
        self._name = name
        self._collection = client().get_or_create_collection(
            name,
            configuration={"hnsw": {"space": "cosine"}},
            embedding_function=None,
        )

    def entries(self, where: dict) -> dict:
        """Ids, metadata and vectors of the entries matching `where`."""
        return self._collection.get(where=where, include=["metadatas", "embeddings"])

    def resource_entries(self, resource_id: int) -> dict:
        """A resource's current chunks."""
        return self.entries({"resource_id": resource_id})

    def add(
        self,
        ids: list[str],
        documents: list[str],
        embeddings: list[list[float]],
        metadatas: list[dict],
    ) -> None:
        if ids:
            try:
                self._collection.add(
                    ids=ids,
                    documents=documents,
                    embeddings=embeddings,
                    metadatas=metadatas,
                )
            finally:  # a failed request may still have written something
                _write_counts[self._name] += 1

    def delete(self, ids: list[str]) -> None:
        if ids:
            try:
                self._collection.delete(ids=ids)
            finally:
                _write_counts[self._name] += 1

    def count(self) -> int:
        return self._collection.count()


def to_chunks(
    hits: Iterable[tuple[str, dict, float]], course_id: int
) -> list[RetrievedChunk]:
    """(text, metadata, cosine similarity) hits, best first, as pipeline chunks."""
    chunks: list[RetrievedChunk] = []
    seen_threads: set[int] = set()
    for text, meta, similarity in hits:
        # Historical Q&A search windows of one thread count once (C.7);
        # results arrive best first, so the first window is the best.
        if meta["resource_type"] == "historical_qa":
            if meta["question_id"] in seen_threads:
                continue
            seen_threads.add(meta["question_id"])
        chunks.append(
            RetrievedChunk(
                text=text,
                similarity=similarity,
                source_url=citation_url(meta, course_id, settings.FRONTEND_URL),
                metadata=dict(meta),
            )
        )
    return chunks


class ChromaChunkReader:
    """The pipeline's read-only `ChunkReader` (D.6, layer 2). It can only query."""

    async def query(
        self,
        course_id: int,
        profile_id: int,
        vector: list[float],
        k: int,
        resource_type: str | None = None,
    ) -> list[RetrievedChunk]:
        return await asyncio.to_thread(
            self._query, course_id, profile_id, vector, k, resource_type
        )

    def _query(
        self,
        course_id: int,
        profile_id: int,
        vector: list[float],
        k: int,
        resource_type: str | None = None,
    ) -> list[RetrievedChunk]:
        try:
            collection = client().get_collection(
                collection_name(course_id, profile_id), embedding_function=None
            )
        except NotFoundError:  # nothing ingested into this profile yet
            return []
        got = collection.query(
            query_embeddings=[vector],
            n_results=k,
            where={"resource_type": resource_type} if resource_type else None,
            include=["documents", "metadatas", "distances"],
        )
        return to_chunks(
            (
                (text, meta, 1.0 - distance)  # cosine collections (D.2)
                for text, meta, distance in zip(
                    got["documents"][0], got["metadatas"][0], got["distances"][0]
                )
            ),
            course_id,
        )
