"""GET /courses/{id}/questions/similar: real permissions, ORM and Faiss reader."""

import numpy as np
import pytest

from app.config import settings
from app.models import CourseRagSettings, IngestionProfile, Post, Question
from app.services import faiss_store, vector_store

# `board` is a fixture: importing it is what makes it available here.
from test_faiss_store import FakeCollection, meta
from test_rag_posting_flow import STUDENT, board  # noqa: F401

PATH = "/api/courses/1/questions/similar"
ASK = {"q": "How do I reset my database?"}


def towards(similarity):
    """A vector whose cosine with the stubbed question vector is `similarity`."""
    return [similarity, float(np.sqrt(1 - similarity**2))]


@pytest.fixture
async def threads(board, monkeypatch):  # noqa: F811
    """Threads 1-4, and a collection holding them plus closer course material."""
    collection = FakeCollection()
    monkeypatch.setattr(
        vector_store,
        "client",
        lambda: type("C", (), {"get_collection": lambda *a, **k: collection})(),
    )
    monkeypatch.setattr(faiss_store, "_snapshots", {})
    monkeypatch.setattr(settings, "RAG_RETRIEVER", "faiss")
    board.embed.return_value.vectors[:] = [[1.0, 0.0]]
    async with board.sessions() as db:
        db.add(
            CourseRagSettings(
                course_id=1,
                live_profile_id=1,
                similarity_threshold=0.45,
                system_prompt="p",
                generation_model="m",
                updated_by_user_id="staff",
            )
        )
        for i, accepted in ((1, True), (2, True), (3, False), (4, True)):
            db.add(
                Question(
                    id=i, course_id=1, author_user_id="student", title=f"T{i}", body="b"
                )
            )
            await db.flush()
            db.add(
                Post(
                    question_id=i,
                    author_user_id="staff",
                    author_role="STAFF",
                    kind="ANSWER",
                    body="a",
                    is_accepted=accepted,
                )
            )
        await db.commit()
    rows = [("syllabus", -1, 0.99)] * 5 + [
        ("historical_qa", 2, 0.70),
        ("historical_qa", 1, 0.90),
        ("historical_qa", 3, 0.95),  # its answer is no longer accepted
        ("historical_qa", 4, 0.60),  # below the threshold
    ]
    collection.add(
        [str(i) for i in range(len(rows))],
        ["text"] * len(rows),
        [towards(s) for _, _, s in rows],
        [meta(t, q) for t, q, _ in rows],
    )
    return board


async def test_only_trusted_threads_above_the_threshold(threads):
    response = await threads.client.get(PATH, headers=STUDENT, params=ASK)
    assert response.status_code == 200, response.text
    assert [(r["id"], r["title"]) for r in response.json()] == [(1, "T1"), (2, "T2")]
    assert response.json()[0]["similarity"] == pytest.approx(0.9, abs=1e-3)
    threads.generate.assert_not_awaited()


@pytest.mark.parametrize(
    "headers,status", [({}, 401), ({"X-Test-User": "outsider"}, 404)]
)
async def test_needs_course_membership(threads, headers, status):
    response = await threads.client.get(PATH, headers=headers, params=ASK)
    assert response.status_code == status


async def test_too_short_a_question_is_refused(threads):
    response = await threads.client.get(PATH, headers=STUDENT, params={"q": "hi"})
    assert response.status_code == 422


async def test_nothing_without_a_minilm_live_profile(threads):
    async with threads.sessions() as db:
        (await db.get(IngestionProfile, 1)).embedding_model = "another-model"
        await db.commit()
    response = await threads.client.get(PATH, headers=STUDENT, params=ASK)
    assert response.json() == []
    async with threads.sessions() as db:
        (await db.get(CourseRagSettings, 1)).live_profile_id = None
        await db.commit()
    response = await threads.client.get(PATH, headers=STUDENT, params=ASK)
    assert response.json() == []
    threads.embed.assert_not_awaited()


def test_filtered_search_is_exact_on_an_hnsw_index(monkeypatch):
    monkeypatch.setattr(settings, "FAISS_EXACT_MAX_CHUNKS", 100)
    vectors = np.random.default_rng(0).normal(size=(2000, 16)).astype(np.float32)
    wanted = [7, 600, 1999]
    metadatas = [
        {"resource_type": "historical_qa" if i in wanted else "syllabus"}
        for i in range(2000)
    ]
    query = vectors[0].tolist()
    snapshot = faiss_store._Snapshot(
        0, faiss_store.build_index(vectors), [str(i) for i in range(2000)], metadatas
    )
    got = snapshot.search(query, 5, "historical_qa")
    assert sorted(int(t) for t, _, _ in got) == wanted
    assert [s for _, _, s in got] == sorted((s for _, _, s in got), reverse=True)
