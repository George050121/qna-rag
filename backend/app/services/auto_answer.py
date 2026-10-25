"""
Auto-answering a new question (docs/design-rag.md, E.1-E.3).

`create_question` queues `auto_answer(course_id, question_id)` after its
commit. The task runs the same `run_pipeline` as `/rag/compare` with the
course's live settings (D.7). A match whose answer isn't a refusal is posted
as an ANSWER by the AI system user, with its citations (A.1, A.2). Every
attempt leaves one `rag_runs` row; its unique `question_id` is what limits a
question to one AI answer. Nothing here raises: a failure leaves the question
for a human, the board's normal behavior.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import structlog
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..common.exceptions import ConflictError
from ..config import settings
from ..database import AsyncSessionLocal
from ..models.qa import Post, PostCitation
from ..models.rag import CourseRagSettings, RagRun
from ..models.user import AI_USER_ID, User
from ..schemas.qa import PostCreate
from . import qa_service, rag_sources
from .pipeline import QueryConfig, RetrievedChunk, run_pipeline
from .prompting import is_refusal, question_text

logger = structlog.get_logger()

# Tasks started and not yet finished, including those waiting for the
# generation lock. Beyond RAG_MAX_PENDING_ANSWERS a run is `skipped_busy`, so
# a flood of questions can't push /rag/compare past the harness's timeout.
_pending = 0


def citation_label(chunk: RetrievedChunk) -> str:
    """
    The link text for one citation: the page and section for web pages, the
    file (and section or page) for repository files, the thread title for
    historical Q&A. The location within a file is in the URL itself (C.4).
    """
    m = chunk.metadata
    section = m.get("section_path", "")
    t = chunk.resource_type
    if t in ("syllabus", "schedule"):
        parts = [m.get("source_title", ""), section]
    elif t == "repo_markdown":
        parts = [m.get("rel_path", ""), section]
    elif t == "repo_pdf":
        page = m.get("page_start", -1)
        rel_path = m.get("rel_path", "")
        parts = [f"{rel_path}, page {page}" if page > 0 else rel_path]
    else:
        parts = [section or f"Question {m.get('question_id', '?')}"]
    label = " › ".join(p for p in parts if p) or t
    return label[:500]


def build_citations(
    retrieved: list[RetrievedChunk], profile_id: int
) -> list[PostCitation]:
    """
    Every chunk the model was given, in order, with duplicates (the same
    link) removed (D.8).
    """
    citations: list[PostCitation] = []
    seen: set[str] = set()
    for chunk in retrieved:
        if chunk.source_url in seen:
            continue
        seen.add(chunk.source_url)
        m = chunk.metadata
        resource_id = m.get("resource_id", -1)
        cited_question_id = m.get("question_id", -1)
        citations.append(
            PostCitation(
                ordinal=len(citations),
                resource_type=chunk.resource_type,
                resource_id=resource_id if resource_id > 0 else None,
                cited_question_id=cited_question_id if cited_question_id > 0 else None,
                profile_id=profile_id,
                label=citation_label(chunk),
                url=chunk.source_url,
                similarity=chunk.similarity,
            )
        )
    return citations


def _top_k(candidates: list[RetrievedChunk]) -> list[dict[str, Any]]:
    """Every candidate with its score, below the threshold too (E.2)."""
    return [
        {
            "resource_type": c.resource_type,
            "source_url": c.source_url,
            "similarity": round(c.similarity, 4),
        }
        for c in candidates
    ]


async def _claim(
    db: AsyncSession, course_id: int, question_id: int, status: str
) -> RagRun | None:
    """
    Insert this question's run and commit at once. None if the question
    already has one: a retry or a duplicate trigger (E.3).
    """
    run = RagRun(course_id=course_id, question_id=question_id, status=status)
    db.add(run)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        logger.info("auto_answer_duplicate", question_id=question_id)
        return None
    return run


async def _finish(db: AsyncSession, run: RagRun, status: str, **fields: Any) -> None:
    run.status = status
    for name, value in fields.items():
        setattr(run, name, value)
    run.finished_at = datetime.now(timezone.utc)
    await db.commit()
    logger.info(
        "auto_answer_finished",
        question_id=run.question_id,
        status=status,
        post_id=run.post_id,
    )


async def auto_answer(course_id: int, question_id: int) -> None:
    """The background task. Takes ids only: the request's session is closed."""
    global _pending
    async with AsyncSessionLocal() as db:
        if _pending >= settings.RAG_MAX_PENDING_ANSWERS:
            run = await _claim(db, course_id, question_id, "skipped_busy")
            if run is not None:
                await _finish(db, run, "skipped_busy")
            return
        _pending += 1
        try:
            await answer_question(db, course_id, question_id)
        except Exception as exc:  # never let a background task die silently
            logger.exception("auto_answer_crashed", question_id=question_id)
            await _mark_crashed(question_id, exc)
        finally:
            _pending -= 1


async def _mark_crashed(question_id: int, exc: Exception) -> None:
    """
    Record an unexpected error on the run, in a fresh session since the
    task's own may be unusable. The post and its citations are committed
    together, so a failure there leaves no post behind.
    """
    try:
        async with AsyncSessionLocal() as db:
            run = (
                await db.execute(
                    select(RagRun).where(RagRun.question_id == question_id)
                )
            ).scalar_one_or_none()
            if run is not None and run.status == "running":
                await _finish(db, run, "failed", error=f"{type(exc).__name__}: {exc}")
    except Exception:
        logger.exception("auto_answer_mark_failed", question_id=question_id)


async def answer_question(db: AsyncSession, course_id: int, question_id: int) -> None:
    run = await _claim(db, course_id, question_id, "running")
    if run is None:
        return

    rag_settings = await db.get(CourseRagSettings, course_id)
    profile = None
    if (
        rag_settings
        and rag_settings.enabled
        and rag_settings.live_profile_id is not None
    ):
        profile = await rag_sources.load_profile(
            db, course_id, rag_settings.live_profile_id
        )
    if rag_settings is None or profile is None:
        await _finish(db, run, "skipped_disabled")
        return

    config = QueryConfig(
        profile=profile,
        similarity_threshold=rag_settings.similarity_threshold,
        system_prompt=rag_settings.system_prompt,
        generation_model=rag_settings.generation_model,
    )
    run.profile_id = profile.id
    run.similarity_threshold = config.similarity_threshold
    run.generation_model = config.generation_model
    run.system_prompt = config.system_prompt

    question = await qa_service.get_question(db, course_id, question_id)
    if question.status == "CLOSED":
        await _finish(db, run, "skipped_closed")
        return

    try:
        result = await run_pipeline(
            course_id,
            question_text(question.title, question.body),
            config,
            rag_sources.chunk_reader(),
        )
    except (
        Exception
    ) as exc:  # Infinity, ChromaDB or Ollama down, a timeout, a missing model
        await _finish(db, run, "failed", error=f"{type(exc).__name__}: {exc}")
        return

    run.top_k = _top_k(result.candidates)
    run.matched = result.matched
    run.metrics = result.metrics
    if not result.matched:
        await _finish(db, run, "below_threshold")
        return
    run.answer = result.answer
    if not result.answer or is_refusal(result.answer):
        await _finish(db, run, "declined")
        return
    await db.commit()  # keep what the run found even if posting fails below

    ai_user = await db.get(User, AI_USER_ID)
    if ai_user is None:  # bootstrap creates it on every startup (A.1)
        await _finish(db, run, "failed", error="The AI system user is missing")
        return
    try:
        updated = await qa_service.create_post(
            db,
            course_id,
            question_id,
            ai_user,
            "AI",
            PostCreate(kind="ANSWER", body=result.answer),
        )
    except ConflictError:  # staff closed the thread while generating
        await db.rollback()
        await _finish(db, run, "skipped_closed")
        return

    post: Post = max(
        (p for p in updated.posts if p.author_role == "AI"), key=lambda p: p.id
    )
    for citation in build_citations(result.retrieved, profile.id):
        citation.post_id = post.id
        db.add(citation)
    await _finish(db, run, "answered", post_id=post.id)
