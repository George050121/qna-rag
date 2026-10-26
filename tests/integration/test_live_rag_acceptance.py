"""Opt-in production-compatible RAG acceptance on the real Docker stack.

Run inside the backend environment with PYTHONPATH=/app, normal runtime
credentials and --live-rag. HTTP performs all writes; direct MySQL/Chroma
access is SELECT/get only, to observe completion and verify dry-run/history.
Every test creates an isolated course and local staff/student test users.
No service is mocked and explicit runs fail rather than skip on outages.
"""

from __future__ import annotations

import asyncio
import json
import math
import secrets
import time
import uuid
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit

import httpx
import pytest

from .conftest import admin_headers

MINILM = "sentence-transformers/all-MiniLM-L6-v2"
GUARDRAIL = (
    "Only use the information provided in the tagged context to answer questions. "
    "If the context does not contain enough information to answer, say so rather "
    "than guessing."
)
SAMPLE = Path(__file__).resolve().parents[2] / "eval/sample_data/web/syllabus.html"


def _ok(response: httpx.Response, status: int = 200):
    assert response.status_code == status, response.text
    return response.json() if response.content else None


def _profile_body(name="sliding-window"):
    return {
        "name": name,
        "embedding_model": MINILM,
        "max_embed_tokens": 256,
        "chunking": {
            kind: {"kind": "sliding_window", "size": 200, "overlap": 40}
            for kind in ("syllabus", "schedule", "repo_markdown", "repo_pdf")
        },
    }


@pytest.fixture(scope="module")
def live_rag_enabled(request):
    if not request.config.getoption("--live-rag"):
        pytest.skip(
            "Pass --live-rag inside the backend runtime for live RAG acceptance"
        )


@pytest.fixture(scope="module")
def live_admin_token(live_rag_enabled, request):
    # Check opt-in before admin_token can start/login to a Docker stack.
    return request.getfixturevalue("admin_token")


@pytest.fixture
async def live_db(live_rag_enabled):
    from app.database import AsyncSessionLocal, engine

    try:
        yield AsyncSessionLocal
    finally:
        await engine.dispose()


@pytest.fixture(scope="module")
def live_actors(live_admin_token, base_url):
    # Three logins for the module, within production's 5-per-15-minute cap.
    with ExitStack() as stack:
        admin = stack.enter_context(
            httpx.Client(
                base_url=base_url,
                headers=admin_headers(live_admin_token),
                timeout=180,
            )
        )
        actors = {}
        for role in ("STAFF", "STUDENT"):
            username = f"audit_{role.lower()}_{uuid.uuid4().hex[:10]}"
            password = secrets.token_urlsafe(24)
            user = _ok(
                admin.post(
                    "/api/admin/users",
                    json={
                        "username": username,
                        "display_name": f"Audit {role}",
                        "password": password,
                    },
                ),
                201,
            )
            client = stack.enter_context(httpx.Client(base_url=base_url, timeout=180))
            login = _ok(
                client.post(
                    "/api/auth/login", json={"username": username, "password": password}
                )
            )
            client.headers.update(admin_headers(login["access_token"]))
            actors[role] = (user["id"], client)
        yield admin, actors


@pytest.fixture
def live_board(live_actors):
    admin, actors = live_actors
    course = _ok(
        admin.post(
            "/api/admin/courses",
            json={
                "name": f"RAG acceptance {uuid.uuid4().hex[:8]}",
                "semester": "Test",
            },
        ),
        201,
    )["id"]
    for role, (user_id, _) in actors.items():
        _ok(
            admin.post(
                f"/api/admin/users/{user_id}/course-access",
                json={
                    "course_id": course,
                    "role": role,
                },
            ),
            204,
        )
    staff, student = actors["STAFF"][1], actors["STUDENT"][1]
    root = f"/api/courses/{course}"
    profile = _ok(staff.post(f"{root}/rag/profiles", json=_profile_body()), 201)
    category = _ok(staff.post(f"{root}/categories", json={"name": "General"}), 201)
    settings = {
        "enabled": False,
        "live_profile_id": profile["id"],
        "similarity_threshold": 0.45,
        "system_prompt": GUARDRAIL,
        "generation_model": "qwen2.5:1.5b",
    }
    try:
        yield SimpleNamespace(
            admin=admin,
            staff=staff,
            student=student,
            course=course,
            root=root,
            profile=profile,
            category=category["id"],
            settings=settings,
        )
    finally:
        # Even a failed assertion must not leave automatic answers enabled.
        _ok(staff.put(f"{root}/rag/settings", json=settings | {"enabled": False}))


async def _resource_done(board, resource_id):
    deadline = time.monotonic() + 180
    while time.monotonic() < deadline:
        resource = _ok(board.staff.get(f"{board.root}/rag/resources/{resource_id}"))
        if resource["sync_status"] in ("DONE", "FAILED"):
            assert resource["sync_status"] == "DONE", resource["sync_error"]
            return resource
        await asyncio.sleep(0.5)
    pytest.fail("Resource did not finish ingesting in 180 seconds")


async def _syllabus(board):
    resource = _ok(
        board.staff.post(
            f"{board.root}/rag/resources/upload",
            files={"file": ("syllabus.html", SAMPLE.read_bytes(), "text/html")},
            data={
                "resource_type": "SYLLABUS",
                "source_base": "audit/syllabus.html",
                "title": "Syllabus",
            },
        ),
        202,
    )
    return await _resource_done(board, resource["id"])


async def _run_done(sessions, course_id, question_id):
    from sqlalchemy import select
    from app.models.rag import RagRun

    deadline = time.monotonic() + 180
    while time.monotonic() < deadline:
        async with sessions() as db:
            row = await db.scalar(
                select(RagRun).where(
                    RagRun.course_id == course_id, RagRun.question_id == question_id
                )
            )
            if row and row.status != "running":
                return {
                    "status": row.status,
                    "matched": row.matched,
                    "error": row.error,
                }
        await asyncio.sleep(0.5)
    pytest.fail(f"Background RAG run for question {question_id} did not finish")


def _ask(board, title, body):
    return _ok(
        board.student.post(
            f"{board.root}/questions",
            json={"title": title, "body": body, "category_ids": [board.category]},
        ),
        201,
    )["id"]


def _detail(board, question_id):
    return _ok(board.student.get(f"{board.root}/questions/{question_id}"))


def _history(board, question_id):
    from app.services.vector_store import client

    return (
        client()
        .get_collection(board.profile["collection_name"], embedding_function=None)
        .get(
            where={"question_id": question_id},
            include=["documents", "metadatas"],
        )
    )


@pytest.mark.asyncio
async def test_live_posting_acceptance_threshold_and_history(live_board, live_db):
    b = live_board
    await _syllabus(b)
    _ok(b.staff.put(f"{b.root}/rag/settings", json=b.settings | {"enabled": True}))
    question = _ask(
        b,
        "How many slip days does each student get?",
        "What is the course slip-day allowance?",
    )
    answered = await _run_done(live_db, b.course, question)
    assert answered["status"] == "answered", answered
    ai = [post for post in _detail(b, question)["posts"] if post["author_role"] == "AI"]
    assert len(ai) == 1 and not ai[0]["is_accepted"]
    post = ai[0]
    assert post["kind"] == "ANSWER" and post["body"].strip()
    assert "5" in post["body"] or "five" in post["body"].lower()
    assert post["citations"] and all(c["similarity"] >= 0.45 for c in post["citations"])
    citation = next(c for c in post["citations"] if "audit/syllabus.html" in c["url"])
    assert ":~:text=" in citation["url"]
    # The normal login cookie, rather than the Bearer header, authorizes file links.
    parts = urlsplit(citation["url"])
    file_path = parts.path + ("?" + parts.query if parts.query else "")
    assert b.student.get(file_path).status_code == 200
    assert _history(b, question)["ids"] == []
    accepted = _ok(
        b.staff.patch(
            f"{b.root}/questions/{question}/posts/{post['id']}/accept",
            json={"is_accepted": True},
        )
    )
    assert next(p for p in accepted["posts"] if p["id"] == post["id"])["accepted_by"]
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        history = _history(b, question)
        if history["ids"]:
            break
        await asyncio.sleep(0.5)
    assert len(history["ids"]) == 1
    assert history["metadatas"][0]["resource_type"] == "historical_qa"
    assert post["body"] in history["documents"][0]

    pizza = _ask(b, "What's the best pizza topping?", "Which topping should I choose?")
    unmatched = await _run_done(live_db, b.course, pizza)
    assert unmatched["status"] == "below_threshold" and not unmatched["matched"], (
        unmatched
    )
    assert _detail(b, pizza)["posts"] == []
    _ok(
        b.staff.put(
            f"{b.root}/rag/settings",
            json=b.settings | {"enabled": True, "similarity_threshold": 1.0},
        )
    )
    strict = _ask(
        b,
        "How many slip days does each student get?",
        "What is the course slip-day allowance?",
    )
    assert (await _run_done(live_db, b.course, strict))["status"] == "below_threshold"
    assert _detail(b, strict)["posts"] == []
    _ok(b.staff.put(f"{b.root}/rag/settings", json=b.settings))
    disabled = _ask(
        b,
        "How many slip days does each student get?",
        "What is the course slip-day allowance?",
    )
    assert (await _run_done(live_db, b.course, disabled))[
        "status"
    ] == "skipped_disabled"
    assert _detail(b, disabled)["posts"] == []
    print(
        json.dumps(
            {
                "check": "posting",
                "course_id": b.course,
                "question_id": question,
                "ai_post_id": post["id"],
                "accepted": True,
                "history_chunks": 1,
                "unmatched_at_045": True,
                "strict_threshold": True,
                "disabled": True,
            }
        )
    )


async def _snapshot(board, sessions):
    from sqlalchemy import func, select
    from app.models.qa import Post, Question
    from app.models.rag import RagRun
    from app.services.vector_store import client

    async with sessions() as db:
        counts = [
            await db.scalar(
                select(func.count())
                .select_from(Question)
                .where(Question.course_id == board.course)
            ),
            await db.scalar(
                select(func.count())
                .select_from(Post)
                .join(Question, Post.question_id == Question.id)
                .where(Question.course_id == board.course)
            ),
            await db.scalar(
                select(func.count())
                .select_from(RagRun)
                .where(RagRun.course_id == board.course)
            ),
        ]
    chunks = (
        client()
        .get_collection(board.profile["collection_name"], embedding_function=None)
        .get(include=["documents", "metadatas"])
    )
    return counts, sorted(
        (i, d, json.dumps(m, sort_keys=True))
        for i, d, m in zip(chunks["ids"], chunks["documents"], chunks["metadatas"])
    )


@pytest.mark.asyncio
async def test_live_compare_contract_dry_run_and_permissions(live_board, live_db):
    b = live_board
    await _syllabus(b)
    payload = {
        "question": "How many slip days does each student get?",
        "ingestion_profile": b.profile["name"],
        "similarity_threshold": 0.45,
        "system_prompt": GUARDRAIL,
        "generation_model": "qwen2.5:1.5b",
    }
    path = f"{b.root}/rag/compare"
    before = await _snapshot(b, live_db)
    matched = _ok(b.staff.post(path, json=payload))
    assert set(matched) == {"matched", "retrieved_chunks", "answer", "metrics"}
    assert matched["matched"] and matched["answer"]
    assert any(
        "audit/syllabus.html" in row["source_url"]
        for row in matched["retrieved_chunks"]
    )
    for row in matched["retrieved_chunks"]:
        assert set(row) == {"resource_type", "source_url", "similarity_score", "text"}
        assert row["similarity_score"] >= 0.45 and row["text"]
    for key in (
        "embedding_time_ms",
        "retrieval_time_ms",
        "generation_time_ms",
        "cpu_percent",
    ):
        value = matched["metrics"][key]
        assert isinstance(value, (float, int)) and math.isfinite(value) and value >= 0
    assert matched["metrics"]["cpu_percent"] <= 100
    unmatched = _ok(b.staff.post(path, json=payload | {"similarity_threshold": 1.0}))
    assert unmatched["matched"] is False and unmatched["answer"] is None
    assert (
        unmatched["retrieved_chunks"] == []
        and unmatched["metrics"]["generation_time_ms"] == 0
    )
    assert b.student.post(path, json=payload).status_code == 403
    assert b.student.get(f"{b.root}/rag/settings").status_code == 403
    assert b.student.put(f"{b.root}/rag/settings", json=b.settings).status_code == 403
    assert (
        b.student.post(
            f"{b.root}/rag/profiles", json=_profile_body("forbidden")
        ).status_code
        == 403
    )
    assert (
        b.staff.post(path, json=payload | {"ingestion_profile": "absent"}).status_code
        == 404
    )
    assert (
        b.staff.post(
            path, json=payload | {"generation_model": "not-a-model:0b"}
        ).status_code
        == 422
    )
    assert (
        b.staff.post(path, json=payload | {"similarity_threshold": 1.1}).status_code
        == 422
    )
    assert b.staff.post(path, json=payload | {"unexpected": True}).status_code == 422
    assert await _snapshot(b, live_db) == before
    print(
        json.dumps(
            {
                "check": "compare",
                "course_id": b.course,
                "matched": True,
                "unmatched": True,
                "dry_run_counts": before[0],
                "permissions": True,
                "missing_model": 422,
            }
        )
    )


@pytest.mark.asyncio
async def test_live_web_urls_resync_and_coexisting_profiles(live_board, live_db):
    b = live_board
    resources = []
    for kind in ("SYLLABUS", "SCHEDULE"):
        resource = _ok(
            b.staff.post(
                f"{b.root}/rag/resources",
                json={
                    "resource_type": kind,
                    "title": f"URL acceptance {kind}",
                    "url": "https://example.com/",
                },
            ),
            202,
        )
        resources.append(await _resource_done(b, resource["id"]))
    first = resources[0]
    chunk_path = (
        f"{b.root}/rag/profiles/{b.profile['id']}/resources/{first['id']}/chunks"
    )
    original = _ok(b.staff.get(chunk_path))
    assert original and all(row["text"].strip() for row in original)
    assert any(":~:text=" in row["citation_url"] for row in original)
    assert all(
        urlsplit(row["citation_url"]).hostname == "example.com" for row in original
    )
    second = _ok(
        b.staff.post(f"{b.root}/rag/profiles", json=_profile_body("coexisting-copy")),
        201,
    )
    second_path = f"{b.root}/rag/profiles/{second['id']}/resources/{first['id']}/chunks"
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline:
        copied = _ok(b.staff.get(second_path))
        if copied:
            break
        await asyncio.sleep(0.5)
    assert {row["text"] for row in copied} == {row["text"] for row in original}
    _ok(b.staff.post(f"{b.root}/rag/resources/{first['id']}/resync"), 202)
    resynced = await _resource_done(b, first["id"])
    current = _ok(b.staff.get(chunk_path))
    assert (
        resynced["id"] == first["id"]
        and resynced["source_base"] == first["source_base"]
    )
    assert resynced["last_synced_at"] >= first["last_synced_at"]
    assert len(current) == len(original)
    assert not ({row["id"] for row in current} & {row["id"] for row in original})
    assert {row["text"] for row in _ok(b.staff.get(second_path))} == {
        row["text"] for row in current
    }
    print(
        json.dumps(
            {
                "check": "web_urls",
                "course_id": b.course,
                "resource_ids": [r["id"] for r in resources],
                "profiles": [b.profile["id"], second["id"]],
                "citation_fragments": True,
                "resync": True,
            }
        )
    )
