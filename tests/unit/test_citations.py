"""
Unit tests for Text Fragment terms (docs/design-rag.md, C.5).

Each test reproduces a row of the C.5 table, which records what Chrome did
with fragments for eval/sample_data/web/syllabus.html. The "naive" rows are
the mistakes the chooser exists to avoid; the other rows are the fragments
Chrome highlighted exactly, and the chooser must produce them byte for byte.
"""

from __future__ import annotations

from pathlib import Path

import pytest

SAMPLE = Path(__file__).resolve().parents[2] / "eval" / "sample_data" / "web"


@pytest.fixture(scope="module")
def syllabus():
    from app.services.html_extract import parse_page

    return parse_page((SAMPLE / "syllabus.html").read_bytes())


@pytest.fixture(scope="module")
def doc(syllabus):
    from app.services.citations import document

    return document(syllabus)


def _unit_chunk(page, section_path):
    """The whole unit as one chunk, as the baseline chunker leaves it."""
    from app.services.chunking import Chunk, Span

    unit = next(u for u in page.units if u.section_path == section_path)
    spans = [Span(b, 0, len(page.blocks[b].words)) for b in unit.block_ids]
    return Chunk(section_path, spans, "")


def _block(page, needle):
    return next(i for i, b in enumerate(page.blocks) if needle in b.text)


def _url_part(fragment) -> str:
    from app.services.citations import fragment_suffix

    return fragment_suffix(
        {
            "frag_status": fragment.status,
            "frag_prefix": fragment.prefix,
            "frag_start": fragment.start,
            "frag_end": fragment.end,
            "frag_suffix": fragment.suffix,
        }
    )


def test_rows_1_2_late_policy(syllabus, doc):
    from app.services.citations import choose_fragment

    path = "Graded Component Details > Projects > Late Policy — Slip Days"
    chunk = _unit_chunk(syllabus, path)
    # Row 1: "…Slip Days: Each" spans two list items, so it can never match.
    first, second = chunk.spans[0].block_id, chunk.spans[1].block_id
    assert syllabus.blocks[first].text == "Late Policy — Slip Days:"
    assert syllabus.blocks[second].text.startswith("Each student")
    assert doc.first("late policy — slip days: each") is None

    # Row 2: start kept inside one block
    fragment = choose_fragment(syllabus, chunk, doc)
    assert fragment.status == "exact"
    assert _url_part(fragment) == (
        "#:~:text=Late%20Policy%20%E2%80%94%20Slip%20Days%3A,"
        "no%20exceptions%20to%20its%20due%20date."
    )


def test_rows_3_4_heading_and_list(syllabus, doc):
    from app.services.citations import choose_fragment

    chunk = _unit_chunk(syllabus, "Computer & Tool Expectations")
    # Row 3: the naive start runs from the heading into the first list item.
    assert doc.first("computer & tool expectations students need") is None
    # Row 4
    fragment = choose_fragment(syllabus, chunk, doc)
    assert _url_part(fragment) == (
        "#:~:text=Computer%20%26%20Tool%20Expectations,"
        "all%20students%20starting%20in%20Unit%202."
    )


def test_row_5_sliding_window_mid_paragraph(syllabus, doc):
    from app.services.chunking import Chunk, Span
    from app.services.citations import choose_fragment

    first = _block(syllabus, "fresh AI session with no context")
    last = _block(syllabus, "reasoning behind; using AI on quizzes")
    start = syllabus.blocks[first].words.index("fresh")
    end = syllabus.blocks[last].words.index("quizzes") + 1
    spans = [Span(first, start, len(syllabus.blocks[first].words))]
    spans += [Span(b, 0, len(syllabus.blocks[b].words)) for b in range(first + 1, last)]
    spans.append(Span(last, 0, end))

    fragment = choose_fragment(syllabus, Chunk("AI Use Policy", spans, ""), doc)
    assert _url_part(fragment) == (
        "#:~:text=fresh%20AI%20session%20with%20no%20context,"
        "reasoning%20behind%3B%20using%20AI%20on%20quizzes"
    )


def test_rows_6_7_repeated_start_grows(syllabus, doc):
    from app.services.chunking import Chunk, Span
    from app.services.citations import choose_fragment

    block = _block(syllabus, "Please see the course schedule for exam dates")
    ours = doc.pos(block, 0)
    # Row 6: the 6-word start first matches the Projects bullet, not ours.
    naive = doc.first("please see the course schedule for")
    assert naive is not None and naive[0] < ours

    span = Span(block, 0, len(syllabus.blocks[block].words))
    fragment = choose_fragment(syllabus, Chunk("Exams", [span], ""), doc)
    # Row 7: grown to 7 words within the block
    assert fragment.start == "Please see the course schedule for exam"
    assert fragment.prefix == ""
    assert fragment.status == "exact"


def test_row_8_prefix_from_an_earlier_block(syllabus, doc):
    block = _block(syllabus, "Please see the course schedule for exam dates")
    match = doc.first_after_prefix(
        "exams, closed-book, closed-laptop.", "please see the course schedule for"
    )
    assert match is not None and match[0] == doc.pos(block, 0)


def test_rows_9_10_one_word_heading_trims(syllabus, doc):
    from app.services.chunking import Chunk, Span
    from app.services.citations import choose_fragment

    title = next(
        i for i, b in enumerate(syllabus.blocks) if b.kind == "heading" and b.level == 1
    )
    last = _block(syllabus, "the activity before the next lecture.")
    spans = [Span(b, 0, len(syllabus.blocks[b].words)) for b in range(title, last + 1)]
    # Row 9: "Syllabus" first matches the nav bar's link.
    assert doc.first("syllabus")[0] < doc.pos(title, 0)

    fragment = choose_fragment(syllabus, Chunk("Syllabus", spans, ""), doc)
    # Row 10: the start moves to the next block. No prefix comes from the nav,
    # which the browser may hide.
    assert fragment.status == "trimmed"
    assert _url_part(fragment) == (
        "#:~:text=Common%20Questions,the%20activity%20before%20the%20next%20lecture."
    )


def test_rows_11_12_13_check_text(syllabus):
    # Row 11: inline display:none text isn't searchable, so it isn't checked.
    assert "Loading" not in syllabus.check_text
    # Row 12: CSS-hidden menu text stays in, since the parser can't see CSS
    # and checking against more text is always safe; it is never chunked.
    assert "Gradescope" in syllabus.check_text
    assert not any("Gradescope" in b.text for b in syllabus.blocks if b.in_main)
    # Row 13: entities are decoded, as the browser shows them.
    assert "&mdash;" not in syllabus.check_text
    assert "Late Policy — Slip Days:" in syllabus.check_text


def test_row_14_hyphen_is_encoded():
    from app.services.citations import enc

    assert enc("closed-book") == "closed%2Dbook"
    assert (
        enc("Late Policy — Slip Days:") == "Late%20Policy%20%E2%80%94%20Slip%20Days%3A"
    )


def test_matching_ignores_case_and_takes_the_first(syllabus, doc):
    # "Hard cutoff" first matches the lowercase "hard cutoff" in Common Questions.
    common = _block(syllabus, "hard cutoff")
    late = _block(syllabus, "Hard cutoff:")
    assert common < late
    assert doc.first("hard cutoff")[0] < doc.pos(late, 0)


def test_every_baseline_chunk_gets_a_checked_fragment():
    """Every chunk of both sample pages gets a fragment whose first match is its own."""
    from app.services.chunking import chunk_page
    from app.services.citations import choose_fragment, document
    from app.services.html_extract import parse_page

    for name in ("syllabus.html", "schedule.html"):
        page = parse_page((SAMPLE / name).read_bytes())
        doc = document(page)
        # One "token" per word keeps this test offline; the window logic is the same.
        chunks = chunk_page(
            page, {"kind": "sliding_window", "size": 150, "overlap": 30}, lambda w: 1
        )
        for chunk in chunks:
            fragment = choose_fragment(page, chunk, doc)
            assert fragment.status != "none", (name, chunk.section_path, fragment.note)


def test_citation_url_for_fetched_and_uploaded_pages():
    from app.services.citations import citation_url

    meta = {
        "resource_type": "syllabus",
        "resource_id": 7,
        "source_kind": "upload",
        "source_base": "eval/sample_data/web/syllabus.html",
        "rel_path": "",
        "frag_status": "exact",
        "frag_prefix": "",
        "frag_start": "Late Policy — Slip Days:",
        "frag_end": "no exceptions to its due date.",
        "frag_suffix": "",
    }
    assert citation_url(meta, 1, "https://host/") == (
        "https://host/api/files/1/7/eval/sample_data/web/syllabus.html"
        "#:~:text=Late%20Policy%20%E2%80%94%20Slip%20Days%3A,"
        "no%20exceptions%20to%20its%20due%20date."
    )
    fetched = meta | {"source_kind": "url", "source_base": "https://x.edu/s.html"}
    assert citation_url(fetched, 1, "https://host").startswith(
        "https://x.edu/s.html#:~:text=Late"
    )
    assert citation_url(meta | {"frag_status": "none"}, 1, "https://host").endswith(
        "syllabus.html"
    )
