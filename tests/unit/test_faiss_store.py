"""FaissChunkReader against an in-memory stand-in for a Chroma collection."""

import asyncio
import threading
import time
from types import SimpleNamespace

import faiss
import numpy as np
import pytest
from chromadb.errors import NotFoundError

from app.config import settings
from app.services import faiss_store, rag_sources, vector_store
from app.services.vector_store import ChromaChunkReader, CollectionWriter


class FakeCollection:
    """Enough of Chroma's collection API, with an exact cosine query."""

    def __init__(self):
        self.rows = {}
        self.copies = 0
        self.on_get = lambda: None

    def add(self, ids, documents, embeddings, metadatas):
        self.rows.update(zip(ids, zip(documents, metadatas, embeddings)))

    def delete(self, ids):
        for i in ids:
            del self.rows[i]

    def get(self, limit, offset, include):
        self.copies += offset == 0
        page = list(self.rows.items())[offset : offset + limit]
        self.on_get()
        return {
            "ids": [i for i, _ in page],
            "documents": [r[0] for _, r in page],
            "metadatas": [r[1] for _, r in page],
            "embeddings": np.array([r[2] for _, r in page]),
        }

    def query(self, query_embeddings, n_results, include, where=None):
        q = np.array(query_embeddings[0])
        scored = []
        for text, meta, v in self.rows.values():
            v = np.array(v)
            cosine = q @ v / (np.linalg.norm(q) * np.linalg.norm(v))
            scored.append((1 - cosine, text, meta))
        scored = sorted(scored, key=lambda s: s[0])[:n_results]
        return {
            "distances": [[s[0] for s in scored]],
            "documents": [[s[1] for s in scored]],
            "metadatas": [[s[2] for s in scored]],
        }


def meta(resource_type="syllabus", question_id=-1):
    return {
        "resource_id": 1,
        "resource_type": resource_type,
        "source_kind": "upload",
        "source_base": "eval/syllabus.html",
        "source_title": "Syllabus",
        "section_path": "Late policy",
        "rel_path": "syllabus.html",
        "frag_start": "",
        "question_id": question_id,
    }


@pytest.fixture
def chroma(monkeypatch):
    collections = {"c1-p1": FakeCollection()}

    def get(name, **_):
        if name not in collections:
            raise NotFoundError(name)
        return collections[name]

    fake = SimpleNamespace(get_collection=get, get_or_create_collection=get)
    monkeypatch.setattr(vector_store, "client", lambda: fake)
    monkeypatch.setattr(faiss_store, "_snapshots", {})
    return collections["c1-p1"]


def write(n, dim=16, seed=0, prefix="t", metadatas=None):
    # Deliberately not unit length: cosine must not depend on it.
    vectors = np.random.default_rng(seed).normal(size=(n, dim)) * 3
    ids = [f"{prefix}{i}" for i in range(n)]
    CollectionWriter("c1-p1").add(
        ids, ids, vectors.tolist(), metadatas or [meta() for _ in ids]
    )
    return vectors


async def test_same_chunks_scores_and_links_as_chroma(chroma, monkeypatch):
    monkeypatch.setattr(faiss_store, "PAGE", 7)  # 50 rows need several pages
    write(50)
    for query in np.random.default_rng(9).normal(size=(10, 16)).tolist():
        want = await ChromaChunkReader().query(1, 1, query, 5)
        got = await faiss_store.FaissChunkReader().query(1, 1, query, 5)
        assert len(got) == 5
        assert [(c.text, c.source_url, c.metadata) for c in got] == [
            (c.text, c.source_url, c.metadata) for c in want
        ]
        assert [c.similarity for c in got] == pytest.approx(
            [c.similarity for c in want], abs=1e-5
        )


async def until(condition):
    for _ in range(200):
        if await condition():
            return
        await asyncio.sleep(0.01)
    raise AssertionError("timed out")


async def test_rebuilds_after_writes_and_only_then(chroma):
    reader = faiss_store.FaissChunkReader()
    query = write(5)[2].tolist()

    async def texts():
        return [c.text for c in await reader.query(1, 1, query, 5)]

    assert (await texts())[0] == "t2"
    await texts()
    assert chroma.copies == 1

    async def deleted():
        return "t2" not in await texts()

    async def added():
        return (await texts())[0] == "new"

    CollectionWriter("c1-p1").delete(["t2"])
    await until(deleted)
    CollectionWriter("c1-p1").add(["new"], ["new"], [query], [meta()])
    await until(added)
    assert chroma.copies == 3


async def test_queries_get_the_old_copy_while_a_new_one_is_built(chroma):
    reader = faiss_store.FaissChunkReader()
    query = write(3)[0].tolist()
    assert len(await reader.query(1, 1, query, 5)) == 3
    release = threading.Event()
    chroma.on_get = lambda: release.wait(5)
    write(1, seed=5, prefix="more")
    assert len(await reader.query(1, 1, query, 5)) == 3  # did not wait
    release.set()

    async def refreshed():
        return len(await reader.query(1, 1, query, 5)) == 4

    await until(refreshed)


async def test_a_write_during_the_copy_is_picked_up(chroma):
    vectors = write(3)

    def write_late():
        chroma.on_get = lambda: None
        write(1, seed=5, prefix="late")

    chroma.on_get = write_late
    reader = faiss_store.FaissChunkReader()
    query = vectors[0].tolist()
    assert len(await reader.query(1, 1, query, 5)) == 3

    async def caught_up():
        return len(await reader.query(1, 1, query, 5)) == 4

    await until(caught_up)


async def test_a_failed_refresh_keeps_the_old_copy_and_is_retried(chroma):
    reader = faiss_store.FaissChunkReader()
    query = write(3)[0].tolist()
    await reader.query(1, 1, query, 5)
    failures = []

    def fail():
        failures.append(1)
        raise RuntimeError("Chroma offline")

    chroma.on_get = fail
    write(1, seed=5, prefix="more")

    async def failed():
        assert len(await reader.query(1, 1, query, 5)) == 3
        return bool(failures)

    await until(failed)
    chroma.on_get = lambda: None

    async def recovered():
        return len(await reader.query(1, 1, query, 5)) == 4

    await until(recovered)


def test_concurrent_first_queries_build_once(chroma):
    query = write(20)[0].tolist()
    chroma.on_get = lambda: time.sleep(0.05)
    results = []
    threads = [
        threading.Thread(
            target=lambda: results.append(
                faiss_store.FaissChunkReader()._query(1, 1, query, 3)
            )
        )
        for _ in range(6)
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(results) == 6 and all(r[0].text == "t0" for r in results)
    assert chroma.copies == 1


async def test_windows_of_one_thread_count_once(chroma):
    metadatas = [meta("historical_qa", question_id=7) for _ in range(3)] + [meta()]
    query = write(4, metadatas=metadatas)[0].tolist()
    got = await faiss_store.FaissChunkReader().query(1, 1, query, 4)
    assert sorted(c.resource_type for c in got) == ["historical_qa", "syllabus"]


async def test_missing_and_empty_collections_return_nothing(chroma):
    reader = faiss_store.FaissChunkReader()
    assert await reader.query(1, 99, [1.0] * 16, 5) == []
    assert await reader.query(1, 1, [1.0] * 16, 5) == []


def test_large_collections_use_hnsw_with_high_recall(monkeypatch):
    monkeypatch.setattr(settings, "FAISS_EXACT_MAX_CHUNKS", 1000)
    vectors = np.random.default_rng(0).normal(size=(3000, 32)).astype(np.float32)
    exact = faiss_store.build_index(vectors[:1000].copy())
    assert isinstance(exact, faiss.IndexFlatIP)
    index = faiss_store.build_index(vectors)
    assert isinstance(index, faiss.IndexHNSWFlat)
    assert index.hnsw.efSearch == settings.FAISS_HNSW_EF_SEARCH

    queries = vectors[:100]
    truth = np.argsort(-(queries @ vectors.T), axis=1)[:, :5]
    _, found = index.search(queries, 5)
    recall = np.mean([len(set(a) & set(b)) / 5 for a, b in zip(truth, found)])
    assert recall >= 0.95


@pytest.mark.parametrize(
    "setting,reader",
    [("chroma", ChromaChunkReader), ("faiss", faiss_store.FaissChunkReader)],
)
def test_setting_chooses_the_reader(monkeypatch, setting, reader):
    monkeypatch.setattr(settings, "RAG_RETRIEVER", setting)
    assert isinstance(rag_sources.chunk_reader(), reader)
