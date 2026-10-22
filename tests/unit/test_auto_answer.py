"""
Unit tests for the citations auto-answering stores (docs/design-rag.md, A.2,
D.8). The task itself needs MySQL and runs in the integration tests.

Run with:
    cd tests/unit && pytest test_auto_answer.py -v
"""

from __future__ import annotations

from app.services.auto_answer import build_citations, citation_label
from app.services.pipeline import RetrievedChunk


def chunk(resource_type: str, url: str, similarity: float = 0.5, **meta) -> RetrievedChunk:
    return RetrievedChunk(
        text="text",
        similarity=similarity,
        source_url=url,
        metadata={"resource_type": resource_type, "resource_id": 4, **meta},
    )


def test_labels_name_the_page_file_or_thread():
    web = chunk("syllabus", "u", source_title="Syllabus", section_path="Late Policy")
    md = chunk("repo_markdown", "u", rel_path="p2/instructions.md", section_path="CI")
    pdf = chunk("repo_pdf", "u", rel_path="lecture-10/slides.pdf", page_start=6)
    qa = chunk("historical_qa", "u", resource_id=-1, question_id=3, section_path="Slip days?")
    assert citation_label(web) == "Syllabus › Late Policy"
    assert citation_label(md) == "p2/instructions.md › CI"
    assert citation_label(pdf) == "lecture-10/slides.pdf, page 6"
    assert citation_label(qa) == "Slip days?"


def test_missing_metadata_still_gives_a_label():
    assert citation_label(chunk("schedule", "u")) == "schedule"
    assert citation_label(chunk("historical_qa", "u", question_id=9)) == "Question 9"


def test_citations_keep_order_and_drop_duplicate_links():
    retrieved = [
        chunk("syllabus", "a", 0.6),
        chunk("syllabus", "a", 0.55),
        chunk("historical_qa", "b", 0.5, resource_id=-1, question_id=3),
    ]
    citations = build_citations(retrieved, profile_id=2)
    assert [(c.ordinal, c.url, c.similarity) for c in citations] == [(0, "a", 0.6), (1, "b", 0.5)]
    # Historical Q&A cites a thread, not a resources row (A.2).
    assert (citations[0].resource_id, citations[0].cited_question_id) == (4, None)
    assert (citations[1].resource_id, citations[1].cited_question_id) == (None, 3)
    assert all(c.profile_id == 2 for c in citations)
