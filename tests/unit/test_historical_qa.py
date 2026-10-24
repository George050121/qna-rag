"""
Unit tests for which threads become historical Q&A, and what goes into a
pair (docs/design-rag.md, E.4), plus input truncation (C.7).
"""

from __future__ import annotations

from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

T0 = datetime(2026, 10, 1)


def _q(status="OPEN"):
    return SimpleNamespace(title="How many slip days?", body="Asking for P2.", status=status)


def _post(i, role, body, accepted=False, kind="ANSWER"):
    return SimpleNamespace(
        id=i,
        kind=kind,
        author_role=role,
        body=body,
        is_accepted=accepted,
        created_at=T0 + timedelta(minutes=i),
    )


def test_open_thread_without_accepted_answer_is_not_ingested():
    from app.services.historical_qa import pair_text

    assert pair_text(_q("OPEN"), [_post(1, "STAFF", "Five.")]) is None


def test_accepted_answer_alone_even_from_a_student_or_the_ai():
    from app.services.historical_qa import pair_text

    posts = [
        _post(1, "STAFF", "Staff answer."),
        _post(2, "STUDENT", "Student answer.", accepted=True),
        _post(3, "STUDENT", "Follow-up?", kind="FOLLOWUP"),
    ]
    assert pair_text(_q("OPEN"), posts) == (
        "Question: How many slip days?\nAsking for P2.\nAnswer: Student answer."
    )
    ai = [_post(1, "AI", "AI answer.", accepted=True)]
    assert pair_text(_q("CLOSED"), ai).endswith("Answer: AI answer.")


def test_closed_thread_takes_only_staff_answers():
    from app.services.historical_qa import pair_text

    posts = [
        _post(1, "STUDENT", "Wrong student answer."),
        _post(2, "STAFF", "First staff answer."),
        _post(3, "AI", "Unaccepted AI answer."),
        _post(4, "STAFF", "Second staff answer."),
    ]
    text = pair_text(_q("CLOSED"), posts)
    assert "Wrong student answer" not in text
    assert "Unaccepted AI answer" not in text
    assert text.index("First staff") < text.index("Second staff")


def test_closed_thread_without_staff_answer_is_not_ingested():
    from app.services.historical_qa import pair_text

    assert pair_text(_q("CLOSED"), [_post(1, "STUDENT", "Guess.")]) is None


def test_pair_metadata_has_every_c3_field():
    from app.services.historical_qa import ThreadPair, pair_metadata
    from app.services.ingestion import _base_metadata, _Document

    meta = pair_metadata(ThreadPair(7, "Title", "Question: …"))
    assert meta["resource_id"] == -1
    assert meta["question_id"] == 7
    assert meta["resource_type"] == "historical_qa"
    resource = SimpleNamespace(
        id=1, provided_via="URL", source_base="x", title="t", resource_type="SYLLABUS"
    )
    assert set(meta) == set(_base_metadata(resource, _Document("syllabus", ""), "", ""))


def test_truncation_cuts_only_over_the_limit():
    from app.services import tokens

    try:
        tokens._reference_tokenizer()
    except Exception:
        pytest.skip("MiniLM tokenizer not downloadable here")
    short = "How many slip days do I get?"
    assert tokens.truncate_for_model(short, tokens.REFERENCE_MODEL, 256) == short
    long = " ".join(["slip"] * 400)
    cut = tokens.truncate_for_model(long, tokens.REFERENCE_MODEL, 256)
    assert tokens.count_tokens(cut) == 254
    assert long.startswith(cut)
    assert tokens.truncate_for_model(long, "unknown/model", 10) == long
