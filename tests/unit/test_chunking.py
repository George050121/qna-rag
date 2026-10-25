"""
Unit tests for structural units and the sliding-window fallback
(docs/design-rag.md, D.5).
"""

from __future__ import annotations

from pathlib import Path

import pytest

SAMPLE = Path(__file__).resolve().parents[2] / "eval" / "sample_data" / "web"


@pytest.fixture(scope="module")
def pages():
    from app.services.html_extract import parse_page

    return {
        name: parse_page((SAMPLE / f"{name}.html").read_bytes())
        for name in ("syllabus", "schedule")
    }


def test_syllabus_units_follow_headings_and_bold_labels(pages):
    paths = [u.section_path for u in pages["syllabus"].units]
    assert "Common Questions" in paths
    # <b>Quizzes:</b> before a list, and list items with a bold label and a
    # nested list, are their own units.
    assert "Graded Component Details > Quizzes" in paths
    assert "Graded Component Details > Projects" in paths
    assert "Graded Component Details > Projects > Late Policy — Slip Days" in paths
    # A bold label without a nested list stays in its unit.
    assert not any(p.endswith("Hard cutoff") for p in paths)


def test_schedule_units_are_dated_entries(pages):
    page = pages["schedule"]
    paths = [u.section_path for u in page.units]
    assert (
        "Week 1 > Thu: Lecture 1 — Course Introduction & Claude Code (Sep 03)" in paths
    )
    # A week heading alone has nothing to retrieve.
    assert "Week 1" not in paths
    # The page leaves <li> unclosed; each item is still its own block.
    tue = next(u for u in page.units if u.section_path.startswith("Week 1 > Tue"))
    texts = [page.blocks[b].text for b in tue.block_ids]
    assert "Install Git, VS Code, and the Claude Code VS Code plugin" in texts


def test_nav_header_and_footer_are_not_chunked(pages):
    page = pages["syllabus"]
    chunked = {b for u in page.units for b in u.block_ids}
    assert all(page.blocks[b].in_main for b in chunked)
    assert not any("Copyright" in page.blocks[b].text for b in chunked)
    # The h1 page title is never chunk content.
    assert not any(
        page.blocks[b].kind == "heading" and page.blocks[b].level == 1 for b in chunked
    )


def test_screen_reader_text_and_nbsp_end_blocks(pages):
    """Chrome matched no term that ran into either (C.5, schedule.html)."""
    page = pages["schedule"]
    chunked = [page.blocks[b].text for u in page.units for b in u.block_ids]
    # " (opens in new tab)" is sr-only: searchable, but never in a chunk.
    assert "(opens in new tab)" in page.check_text
    assert not any("opens in new tab" in t for t in chunked)
    # "<strong>Unit 2 — Smart Applications</strong> &nbsp; Weeks 6–10"
    assert "Unit 2 — Smart Applications" in chunked
    assert not any("Applications Weeks" in t for t in chunked)


def test_windows_respect_size_and_overlap():
    from app.services.chunking import _windows

    assert _windows([10] * 15, 200, 40) == [(0, 15)]
    windows = _windows([10] * 30, 200, 40)
    assert windows == [(0, 20), (16, 30)]
    # A single word over the size still makes progress.
    assert _windows([300, 10], 200, 40) == [(0, 1), (1, 2)]


def test_chunks_never_cross_units_and_stay_under_size(pages):
    from app.services.chunking import chunk_page

    page = pages["schedule"]
    chunks = chunk_page(
        page, {"kind": "sliding_window", "size": 40, "overlap": 8}, lambda w: 1
    )
    unit_of = {b: i for i, u in enumerate(page.units) for b in u.block_ids}
    for chunk in chunks:
        assert len({unit_of[s.block_id] for s in chunk.spans}) == 1
        assert sum(s.end - s.start for s in chunk.spans) <= 40
    assert [c.chunk_index for c in chunks] == list(range(len(chunks)))


SEMANTIC = {
    "kind": "semantic",
    "unit": "sentence",
    "similarity_threshold": 0.8,
    "max_size": 12,
    "overflow": {"size": 6, "overlap": 2},
}


def _topic_embedder(calls):
    """Sentences about slip days point one way, about exams the other."""

    def embed(texts):
        calls.append(texts)
        return [[1.0, 0.0] if "slip" in t else [0.0, 1.0] for t in texts]

    return embed


def test_semantic_splits_where_the_topic_changes():
    from app.services.chunking import _split

    words = "Use slip days. Two slip days left. Exams are closed-book. Exams are in May.".split()
    ends = {i for i, w in enumerate(words) if w.endswith(".")}
    calls = []
    ranges = _split(words, [1] * len(words), ends, SEMANTIC, _topic_embedder(calls))
    chunks = [" ".join(words[a:b]) for a, b in ranges]
    assert chunks == [
        "Use slip days. Two slip days left.",
        "Exams are closed-book. Exams are in May.",
    ]
    assert len(calls) == 1 and len(calls[0]) == 4  # one batch, one vector per sentence


def test_semantic_leaves_a_short_unit_whole_without_embedding():
    from app.services.chunking import _split

    calls = []
    words = "Use slip days. Exams are closed-book.".split()
    assert _split(words, [1] * len(words), {2, 5}, SEMANTIC, _topic_embedder(calls)) == [(0, 6)]
    assert calls == []


def test_semantic_span_over_the_cap_falls_back_to_the_overflow_window():
    from app.services.chunking import _split

    words = ("slip " * 20).split()  # one coherent topic, 20 tokens, no boundary
    ends = {9, 19}
    ranges = _split(words, [1] * 20, ends, SEMANTIC, _topic_embedder([]))
    assert all(b - a <= 6 for a, b in ranges)  # overflow size, not truncated
    assert ranges[0][0] == 0 and ranges[-1][1] == 20  # every word still covered


def test_semantic_needs_an_embedder_and_unknown_kinds_are_refused():
    from app.services.chunking import UnsupportedChunkingError, _split

    words = ("word " * 30).split()
    with pytest.raises(UnsupportedChunkingError):
        _split(words, [1] * 30, set(), SEMANTIC, None)
    with pytest.raises(UnsupportedChunkingError):
        _split(words, [1] * 30, set(), {"kind": "paragraph"}, None)


def test_semantic_page_chunks_keep_their_fragments(pages):
    """Semantic chunks are still word ranges over blocks, so every one gets
    a checked Text Fragment."""
    from app.services.chunking import chunk_page
    from app.services.citations import choose_fragment, document

    page = pages["syllabus"]
    fallback = SEMANTIC | {"max_size": 60, "overflow": {"size": 40, "overlap": 8}}
    chunks = chunk_page(page, fallback, lambda w: 1, _topic_embedder([]))
    doc = document(page)
    assert all(choose_fragment(page, c, doc).status != "none" for c in chunks)
