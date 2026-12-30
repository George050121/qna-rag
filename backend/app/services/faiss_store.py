"""
In-process Faiss retrieval (docs/faiss-retrieval.md).

ChromaDB stays the store of record: ingestion writes there and only there.
This module keeps a read-only copy of a collection in memory, as a Faiss index
plus the chunks' text and metadata. After a write it builds a new copy in the
background and swaps it in. Nothing here is persisted, so a restart costs one
rebuild per collection.

Rebuilding relies on `vector_store.write_count`, which only counts writes made
by this process. That matches the deployment (one uvicorn process, which also
runs ingestion). Several workers would need a shared counter instead.
"""

from __future__ import annotations

import asyncio
import threading
import time
from collections import defaultdict
from dataclasses import dataclass

import faiss
import numpy as np
import structlog
from chromadb.errors import NotFoundError

from ..config import settings
from . import vector_store
from .pipeline import RetrievedChunk

logger = structlog.get_logger()

PAGE = 2_000  # chunks per request when copying a collection
HNSW_M = 32  # neighbours per node
HNSW_EF_CONSTRUCTION = 200


def build_index(vectors: np.ndarray) -> faiss.Index:
    """
    An inner-product index over `vectors`, which are normalized in place, so
    scores are cosine similarities like Chroma's (D.2).
    """
    faiss.normalize_L2(vectors)
    count, dim = vectors.shape
    if count <= settings.FAISS_EXACT_MAX_CHUNKS:
        index = faiss.IndexFlatIP(dim)
    else:
        index = faiss.IndexHNSWFlat(dim, HNSW_M, faiss.METRIC_INNER_PRODUCT)
        index.hnsw.efConstruction = HNSW_EF_CONSTRUCTION
        index.hnsw.efSearch = settings.FAISS_HNSW_EF_SEARCH
    index.add(vectors)
    return index


@dataclass(frozen=True)
class _Snapshot:
    """One collection as of `writes`. Row i of the index is texts[i]."""

    writes: int
    index: faiss.Index | None  # None for an empty collection
    texts: list[str]
    metadatas: list[dict]

    def search(
        self, vector: list[float], k: int, resource_type: str | None = None
    ) -> list[tuple[str, dict, float]]:
        if self.index is None:
            return []
        query = np.array([vector], dtype=np.float32)
        faiss.normalize_L2(query)
        k = min(k, len(self.texts))
        if resource_type is None:
            scores, rows = self.index.search(query, k)
        else:
            # Always exact: a graph search that may only return a few of the
            # nodes it visits can miss most of them.
            wanted = [
                i
                for i, m in enumerate(self.metadatas)
                if m["resource_type"] == resource_type
            ]
            exact = self.index
            if isinstance(exact, faiss.IndexHNSWFlat):
                exact = faiss.downcast_index(exact.storage)
            scores, rows = exact.search(
                query,
                k,
                params=faiss.SearchParameters(sel=faiss.IDSelectorBatch(wanted)),
            )
        # Faiss pads with -1 when it finds fewer than k.
        return [
            (self.texts[row], self.metadatas[row], float(score))
            for score, row in zip(scores[0], rows[0])
            if row >= 0
        ]


_snapshots: dict[str, _Snapshot] = {}
_locks: defaultdict[str, threading.Lock] = defaultdict(threading.Lock)


def _load(name: str) -> _Snapshot:
    """Copy a collection out of Chroma and index it."""
    start = time.perf_counter()
    # Read before copying: a write during the copy makes this snapshot stale,
    # so it is rebuilt rather than kept with a partial view.
    writes = vector_store.write_count(name)
    collection = vector_store.client().get_collection(name, embedding_function=None)
    texts: list[str] = []
    metadatas: list[dict] = []
    pages: list[np.ndarray] = []
    while True:
        got = collection.get(
            limit=PAGE,
            offset=len(texts),
            include=["documents", "metadatas", "embeddings"],
        )
        if not got["ids"]:
            break
        texts.extend(got["documents"])
        metadatas.extend(got["metadatas"])
        pages.append(np.asarray(got["embeddings"], dtype=np.float32))
        if len(got["ids"]) < PAGE:
            break
    index = build_index(np.concatenate(pages)) if pages else None
    logger.info(
        "faiss_index_built",
        collection=name,
        chunks=len(texts),
        index=type(index).__name__,
        elapsed_ms=round((time.perf_counter() - start) * 1000, 1),
    )
    return _Snapshot(writes, index, texts, metadatas)


def _is_current(name: str) -> bool:
    snapshot = _snapshots.get(name)
    return snapshot is not None and snapshot.writes == vector_store.write_count(name)


def _refresh(name: str) -> None:
    """Rebuild in the background, unless a rebuild is already running."""
    if not _locks[name].acquire(blocking=False):
        return
    try:
        # Again if a write landed during the copy.
        while not _is_current(name):
            _snapshots[name] = _load(name)
    except Exception:  # keep serving the old copy; the next query retries
        logger.exception("faiss_refresh_failed", collection=name)
    finally:
        _locks[name].release()


def _current(name: str) -> _Snapshot:
    """
    The collection's snapshot. The first query waits for it to be built. After
    a write, queries keep getting the old copy until its replacement is ready:
    copying 10,000 chunks takes seconds, too long to hold up a question.
    """
    if name not in _snapshots:
        with _locks[name]:  # one build at a time; the others wait and reuse it
            if name not in _snapshots:
                _snapshots[name] = _load(name)
    elif not _is_current(name):
        threading.Thread(target=_refresh, args=(name,), daemon=True).start()
    return _snapshots[name]


class FaissChunkReader:
    """The pipeline's read-only `ChunkReader` (D.6), over the Faiss copy."""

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
        name = vector_store.collection_name(course_id, profile_id)
        try:
            snapshot = _current(name)
        except NotFoundError:  # nothing ingested into this profile yet
            return []
        return vector_store.to_chunks(
            snapshot.search(vector, k, resource_type), course_id
        )
