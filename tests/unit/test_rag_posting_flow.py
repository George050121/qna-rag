"""T7: real ORM transactions and HTTP permissions, external AI services stubbed.

SQLite keeps these independent of Docker; MySQL migrations and live retrieval
are covered separately by the deployed-stack integration suite.
"""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest
from fastapi import Depends, FastAPI, Header
from sqlalchemy import event, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.common.dependencies import get_current_user
from app.common.exceptions import UnauthorizedError, register_exception_handlers
from app.config import settings
from app.database import Base, get_db
from app.models import (
    Category,
    Course,
    CourseRagSettings,
    IngestionProfile,
    Post,
    PostCitation,
    RagRun,
    Resource,
    User,
    UserCourseAccess,
)
from app.models.user import AI_USER_ID
from app.routers import qa, rag, rag_settings
from app.services import auto_answer, generation, historical_qa, ingestion, pipeline
from app.services.embeddings import EmbeddingResult
from app.services.generation import GenerationError, GenerationResult

MINILM = "sentence-transformers/all-MiniLM-L6-v2"
PATH = "/api/courses/1/rag/settings"
STAFF = {"X-Test-User": "staff"}
STUDENT = {"X-Test-User": "student"}


@pytest.fixture
async def board(monkeypatch):
    engine = create_async_engine("sqlite+aiosqlite://")

    @event.listens_for(engine.sync_engine, "connect")
    def enforce_foreign_keys(connection, _):
        connection.execute("PRAGMA foreign_keys=ON")

    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    async with sessions() as db:
        db.add_all(
            [
                User(id="staff", role="USER"),
                User(id="student", role="USER"),
                User(id="outsider", role="USER"),
                User(id="admin", role="ADMIN"),
                User(id=AI_USER_ID, role="USER", display_name="Course AI"),
                Course(id=1, name="One", semester="Test"),
                Course(id=2, name="Two", semester="Test"),
            ]
        )
        await db.commit()
        db.add_all(
            [
                UserCourseAccess(user_id="staff", course_id=1, role="STAFF"),
                UserCourseAccess(user_id="student", course_id=1, role="STUDENT"),
                Category(id=1, course_id=1, name="General"),
                IngestionProfile(
                    id=1,
                    course_id=1,
                    name="sliding-window",
                    embedding_model=MINILM,
                    query_prefix="query: ",
                    max_embed_tokens=256,
                    chunking={},
                    created_by_user_id="staff",
                ),
                IngestionProfile(
                    id=2,
                    course_id=2,
                    name="other-course",
                    embedding_model=MINILM,
                    max_embed_tokens=256,
                    chunking={},
                    created_by_user_id="staff",
                ),
                Resource(
                    id=1,
                    course_id=1,
                    resource_type="SYLLABUS",
                    title="Syllabus",
                    provided_via="UPLOAD",
                    source_base="eval/syllabus.html",
                    sync_status="DONE",
                    created_by_user_id="staff",
                ),
            ]
        )
        await db.commit()

    async def database():
        async with sessions() as db:
            try:
                yield db
                await db.commit()
            except Exception:
                await db.rollback()
                raise

    async def identity(db=Depends(get_db), x_test_user: str | None = Header(None)):
        user = await db.get(User, x_test_user) if x_test_user else None
        if user is None:
            raise UnauthorizedError()
        return user

    app = FastAPI()
    register_exception_handlers(app)
    app.include_router(rag_settings.router, prefix="/api")
    app.include_router(qa.router, prefix="/api")
    app.include_router(rag.router, prefix="/api")
    app.dependency_overrides[get_db] = database
    app.dependency_overrides[get_current_user] = identity
    monkeypatch.setattr(auto_answer, "AsyncSessionLocal", sessions)
    monkeypatch.setattr(ingestion, "_lock", asyncio.Lock())
    monkeypatch.setattr(ingestion, "run_thread_reindex", AsyncMock())
    monkeypatch.setattr(
        generation,
        "pulled_models",
        AsyncMock(return_value={settings.RAG_DEFAULT_MODEL}),
    )
    generate = AsyncMock(
        return_value=GenerationResult(
            text="You get five slip days.",
            generation_time_ms=10,
            model_load_ms=0,
            queue_wait_ms=0,
            output_tokens=6,
            prompt_tokens=50,
            prompt_cached_tokens=0,
            done_reason="stop",
        )
    )
    embed = AsyncMock(return_value=EmbeddingResult(vectors=[[0.2]], elapsed_ms=1))
    monkeypatch.setattr(generation, "generate", generate)
    monkeypatch.setattr(pipeline.embeddings, "embed", embed)

    # Exercise the real ChromaChunkReader's query -> citation conversion.
    collection = SimpleNamespace(
        query=lambda **_: {
            "documents": [["Each student gets five slip days."]],
            "distances": [[0.4]],
            "metadatas": [
                [
                    {
                        "resource_id": 1,
                        "resource_type": "syllabus",
                        "source_kind": "uploaded",
                        "source_base": "eval/syllabus.html",
                        "source_title": "Syllabus",
                        "section_path": "Slip days",
                        "rel_path": "syllabus.html",
                        "frag_start": "Each student gets five slip days.",
                    }
                ]
            ],
        }
    )
    from app.services import vector_store

    monkeypatch.setattr(
        vector_store,
        "client",
        lambda: SimpleNamespace(get_collection=lambda *a, **k: collection),
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://board"
    ) as client:
        yield SimpleNamespace(
            client=client, sessions=sessions, generate=generate, embed=embed
        )
    await engine.dispose()


def config(**changes):
    return (
        dict(
            enabled=True,
            live_profile_id=1,
            similarity_threshold=0.45,
            generation_model=settings.RAG_DEFAULT_MODEL,
            system_prompt=settings.RAG_DEFAULT_SYSTEM_PROMPT,
        )
        | changes
    )


async def test_defaults_are_read_only_and_saving_records_staff(board):
    response = await board.client.get(PATH, headers=STAFF)
    assert response.status_code == 200
    assert response.json() == config(enabled=False, live_profile_id=None) | {
        "course_id": 1,
        "updated_at": None,
        "updated_by_user_id": None,
    }
    async with board.sessions() as db:
        assert await db.get(CourseRagSettings, 1) is None
    response = await board.client.put(PATH, headers=STAFF, json=config())
    assert response.status_code == 200, response.text
    assert response.json()["updated_by_user_id"] == "staff"
    assert response.json()["updated_at"]


@pytest.mark.parametrize(
    "method,suffix",
    [("GET", "settings"), ("PUT", "settings"), ("GET", "generation-models")],
)
@pytest.mark.parametrize(
    "headers,expected",
    [
        ({}, 401),
        (STUDENT, 403),
        (STAFF | {"X-App-Surface": "student"}, 403),
        ({"X-Test-User": "outsider"}, 404),
    ],
)
async def test_settings_access_uses_real_course_permissions(
    board, method, suffix, headers, expected
):
    kwargs = {"json": config()} if method == "PUT" else {}
    response = await board.client.request(
        method, f"/api/courses/1/rag/{suffix}", headers=headers, **kwargs
    )
    assert response.status_code == expected


async def test_admin_can_manage_any_existing_course(board):
    assert (
        await board.client.get(PATH, headers={"X-Test-User": "admin"})
    ).status_code == 200
    assert (
        await board.client.get(
            PATH.replace("/1/", "/999/"), headers={"X-Test-User": "admin"}
        )
    ).status_code == 404


@pytest.mark.parametrize(
    "changes,expected",
    [
        ({"live_profile_id": 2}, 404),
        ({"live_profile_id": 999}, 404),
        ({"live_profile_id": None}, 422),
        ({"similarity_threshold": -0.1}, 422),
        ({"similarity_threshold": 1.1}, 422),
        ({"system_prompt": "  "}, 422),
        ({"generation_model": "missing:1b"}, 422),
        ({"unexpected": True}, 422),
    ],
)
async def test_invalid_settings_never_create_a_row(board, changes, expected):
    response = await board.client.put(PATH, headers=STAFF, json=config(**changes))
    assert response.status_code == expected, response.text
    async with board.sessions() as db:
        assert await db.get(CourseRagSettings, 1) is None


async def test_can_disable_answers_while_ollama_is_down(board, monkeypatch):
    assert (
        await board.client.put(PATH, headers=STAFF, json=config())
    ).status_code == 200
    monkeypatch.setattr(
        generation, "pulled_models", AsyncMock(side_effect=GenerationError("offline"))
    )
    response = await board.client.put(PATH, headers=STAFF, json=config(enabled=False))
    assert response.status_code == 200
    response = await board.client.put(PATH, headers=STAFF, json=config())
    assert response.status_code == 503
    assert (await board.client.get(PATH, headers=STAFF)).json()["enabled"] is False


async def ask(board):
    response = await board.client.post(
        "/api/courses/1/questions",
        headers=STUDENT,
        json={
            "title": "Slip days?",
            "body": "How many?",
            "category_ids": [1],
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


async def test_new_question_posts_one_grounded_ai_answer_and_can_be_accepted(board):
    assert (
        await board.client.put(PATH, headers=STAFF, json=config())
    ).status_code == 200
    question_id = await ask(board)
    # A duplicate trigger must leave exactly one run and one answer.
    await auto_answer.auto_answer(1, question_id)
    async with board.sessions() as db:
        posts = list((await db.scalars(select(Post))).all())
        assert len(posts) == 1
        post = posts[0]
        assert (post.author_role, post.author_user_id, post.is_accepted) == (
            "AI",
            AI_USER_ID,
            False,
        )
        run = (await db.scalars(select(RagRun))).one()
        assert (run.status, run.post_id, run.profile_id) == ("answered", post.id, 1)
        citation = (await db.scalars(select(PostCitation))).one()
        assert citation.resource_id == 1 and citation.profile_id == 1
        assert citation.label == "Syllabus › Slip days"
        assert await historical_qa.thread_pair(db, 1, question_id) is None
    assert board.generate.await_count == 1
    assert board.embed.await_args.kwargs["prefix"] == "query: "
    response = await board.client.get(
        f"/api/courses/1/questions/{question_id}", headers=STUDENT
    )
    assert (
        response.json()["posts"][0]["citations"][0]["label"] == "Syllabus › Slip days"
    )
    response = await board.client.patch(
        f"/api/courses/1/questions/{question_id}/posts/{post.id}/accept",
        headers=STAFF,
        json={"is_accepted": True},
    )
    assert response.status_code == 200, response.text
    async with board.sessions() as db:
        pair = await historical_qa.thread_pair(db, 1, question_id)
        assert "five slip days" in pair.text


@pytest.mark.parametrize(
    "threshold,enabled,expected",
    [
        (0.7, True, "below_threshold"),
        (0.45, False, "skipped_disabled"),
    ],
)
async def test_unmatched_or_disabled_questions_post_nothing(
    board, threshold, enabled, expected
):
    await board.client.put(
        PATH,
        headers=STAFF,
        json=config(similarity_threshold=threshold, enabled=enabled),
    )
    await ask(board)
    async with board.sessions() as db:
        assert (await db.scalars(select(RagRun))).one().status == expected
        assert not (await db.scalars(select(Post))).all()
    board.generate.assert_not_awaited()


async def test_corrupt_cross_course_setting_never_reaches_retrieval(board):
    async with board.sessions() as db:
        db.add(CourseRagSettings(course_id=1, **config(live_profile_id=2)))
        await db.commit()
    await ask(board)
    board.embed.assert_not_awaited()
    async with board.sessions() as db:
        assert (await db.scalars(select(RagRun))).one().status == "skipped_disabled"


async def test_deleted_live_profile_can_still_be_read_and_disabled(board):
    await board.client.put(PATH, headers=STAFF, json=config())
    async with board.sessions() as db:
        await db.delete(await db.get(IngestionProfile, 1))
        await db.commit()
    response = await board.client.get(PATH, headers=STAFF)
    assert response.status_code == 200
    assert response.json()["live_profile_id"] is None
    response = await board.client.put(
        PATH, headers=STAFF, json=config(enabled=False, live_profile_id=None)
    )
    assert response.status_code == 200
    assert response.json()["enabled"] is False


async def test_missing_settings_records_disabled_without_contacting_ai(board):
    await ask(board)
    board.embed.assert_not_awaited()
    async with board.sessions() as db:
        assert (await db.scalars(select(RagRun))).one().status == "skipped_disabled"


async def test_chroma_outage_is_recorded_as_failure(board, monkeypatch):
    from app.services import vector_store

    def unreachable():
        raise RuntimeError("Chroma offline")

    monkeypatch.setattr(vector_store, "client", unreachable)
    await board.client.put(PATH, headers=STAFF, json=config())
    await ask(board)
    async with board.sessions() as db:
        run = (await db.scalars(select(RagRun))).one()
        assert run.status == "failed" and "Chroma offline" in run.error
        assert not (await db.scalars(select(Post))).all()


async def test_model_refusal_is_not_posted(board):
    from dataclasses import replace

    board.generate.return_value = replace(
        board.generate.return_value, text="I cannot answer from the materials."
    )
    await board.client.put(PATH, headers=STAFF, json=config())
    await ask(board)
    async with board.sessions() as db:
        assert (await db.scalars(select(RagRun))).one().status == "declined"
        assert not (await db.scalars(select(Post))).all()


async def test_thread_closed_during_generation_gets_no_ai_post(board):
    from app.models import Question

    answer = board.generate.return_value

    async def close_during_generation(*args, **kwargs):
        async with board.sessions() as db:
            question = (await db.scalars(select(Question))).one()
            question.status = "CLOSED"
            await db.commit()
        return answer

    board.generate.side_effect = close_during_generation
    await board.client.put(PATH, headers=STAFF, json=config())
    await ask(board)
    async with board.sessions() as db:
        assert (await db.scalars(select(RagRun))).one().status == "skipped_closed"
        assert not (await db.scalars(select(Post))).all()


async def test_freeze_is_audited_idempotent_and_blocks_backfill(board):
    path = "/api/courses/1/rag/profiles/1/freeze"
    response = await board.client.patch(path, headers=STAFF, json={"frozen": True})
    assert response.status_code == 200, response.text
    assert response.json()["frozen"] is True
    async with board.sessions() as db:
        profile = await db.get(IngestionProfile, 1)
        saved_at = profile.frozen_at
        assert saved_at is not None and profile.frozen_by_user_id == "staff"
        assert await ingestion._unfrozen_profiles(db, 1) == []
    response = await board.client.post(
        "/api/courses/1/rag/profiles/1/backfill", headers=STAFF
    )
    assert response.status_code == 409
    await board.client.patch(path, headers=STAFF, json={"frozen": True})
    async with board.sessions() as db:
        assert (await db.get(IngestionProfile, 1)).frozen_at == saved_at
    response = await board.client.patch(path, headers=STAFF, json={"frozen": False})
    assert response.status_code == 200
    async with board.sessions() as db:
        profile = await db.get(IngestionProfile, 1)
        assert profile.frozen_at is None and profile.frozen_by_user_id is None


@pytest.mark.parametrize(
    "headers,profile_id,expected",
    [
        (STUDENT, 1, 403),
        (STAFF | {"X-App-Surface": "student"}, 1, 403),
        (STAFF, 2, 404),
        (STAFF, 999, 404),
    ],
)
async def test_freeze_obeys_course_permissions(board, headers, profile_id, expected):
    response = await board.client.patch(
        f"/api/courses/1/rag/profiles/{profile_id}/freeze",
        headers=headers,
        json={"frozen": True},
    )
    assert response.status_code == expected


async def test_freeze_waits_for_active_ingestion(board):
    async with ingestion._lock:
        request = asyncio.create_task(
            board.client.patch(
                "/api/courses/1/rag/profiles/1/freeze",
                headers=STAFF,
                json={"frozen": True},
            )
        )
        # Let the request reach the lock while this ingestion still holds it.
        for _ in range(5):
            await asyncio.sleep(0)
        assert not request.done()
    response = await request
    assert response.status_code == 200 and response.json()["frozen"] is True
