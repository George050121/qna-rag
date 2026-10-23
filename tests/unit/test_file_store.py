"""
Unit tests for the upload fallback (docs/design-rag.md, C.4): source_base
validation, the zip cleanup rules, and the repository chunkers.
"""

from __future__ import annotations

import io
import stat
import zipfile
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2] / "eval" / "sample_data" / "repo"


def _zip(entries: dict[str, bytes], symlinks: tuple[str, ...] = ()) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, data in entries.items():
            info = zipfile.ZipInfo(name)
            if name in symlinks:
                info.external_attr = (stat.S_IFLNK | 0o777) << 16
            zf.writestr(info, data)
    return buf.getvalue()


SAMPLE = {
    "lecture-10/slides.pdf": b"%PDF-1.4",
    "p2-buzzer/instructions.md": b"# P2",
    "p2-buzzer/docs/realtime.md": b"# RT",
    "p2-buzzer/logo.png": b"\x89PNG",
}


@pytest.mark.parametrize(
    "layout",
    [
        # macOS Finder "Compress": a top folder plus __MACOSX/ and ._ files
        {
            **{f"repo/{k}": v for k, v in SAMPLE.items()},
            "__MACOSX/repo/lecture-10/._slides.pdf": b"junk",
            "repo/lecture-10/._slides.pdf": b"junk",
        },
        {f"repo/{k}": v for k, v in SAMPLE.items()},  # zip -r of the folder
        SAMPLE,  # zip -r from inside the folder
    ],
)
def test_three_zip_layouts_give_the_same_paths(layout):
    from app.services.file_store import plan_upload

    plan = plan_upload("repo.zip", _zip(layout), "REPOSITORY")
    assert sorted(f.rel_path for f in plan.files) == [
        "lecture-10/slides.pdf",
        "p2-buzzer/docs/realtime.md",
        "p2-buzzer/instructions.md",
    ]
    # Only .md and .pdf are ingested; the rest is listed as skipped.
    assert [name for name, _ in plan.skipped] == ["p2-buzzer/logo.png"]


def test_keep_top_folder():
    from app.services.file_store import plan_upload

    data = _zip({f"repo/{k}": v for k, v in SAMPLE.items()})
    plan = plan_upload("repo.zip", data, "REPOSITORY", keep_top_folder=True)
    assert "repo/lecture-10/slides.pdf" in [f.rel_path for f in plan.files]


@pytest.mark.parametrize(
    "entries,symlinks",
    [
        ({"../evil.md": b"x"}, ()),
        ({"/etc/passwd.md": b"x"}, ()),
        ({"a/link.md": b"/etc/passwd"}, ("a/link.md",)),
        ({"a/logo.png": b"x"}, ()),  # nothing to ingest
    ],
)
def test_unsafe_or_empty_zips_are_refused(entries, symlinks):
    from app.services.file_store import UploadError, plan_upload

    with pytest.raises(UploadError):
        plan_upload("repo.zip", _zip(entries, symlinks), "REPOSITORY")


def test_single_files():
    from app.services.file_store import UploadError, plan_upload

    pdf = plan_upload("slides.pdf", b"%PDF", "REPOSITORY").files[0]
    assert (pdf.rel_path, pdf.content_type) == ("", "application/pdf")
    page = plan_upload("syllabus.html", b"<html>", "SYLLABUS").files[0]
    assert page.content_type == "text/html"
    with pytest.raises(UploadError):
        plan_upload("syllabus.pdf", b"%PDF", "SYLLABUS")


@pytest.mark.parametrize(
    "value,ok",
    [
        ("eval/sample_data/repo", True),
        ("eval/sample_data/web/syllabus.html", True),
        ("/eval/sample_data", False),
        ("eval/sample_data/", False),
        ("eval/../secret", False),
        ("eval/sample data", False),
        ("eval/page.html?x=1", False),
        ("eval/page.html#top", False),
    ],
)
def test_source_base_validation(value, ok):
    from app.services.file_store import UploadError, check_source_base

    if ok:
        assert check_source_base(value) == value
    else:
        with pytest.raises(UploadError):
            check_source_base(value)


def test_save_and_read_round_trip(tmp_path, monkeypatch):
    from app.config import settings
    from app.services import file_store

    monkeypatch.setattr(settings, "FILES_DIR", str(tmp_path))
    key, digest = file_store.save(b"hello")
    assert file_store.read(key) == b"hello"
    assert len(digest) == 64
    with pytest.raises(ValueError):
        file_store.read("../../etc/passwd")


def test_markdown_sections_and_line_ranges():
    from app.services.chunking import chunk_markdown

    text = (REPO / "p2-buzzer" / "instructions.md").read_text()
    chunks = chunk_markdown(
        text,
        "p2-buzzer/instructions.md",
        {"kind": "sliding_window", "size": 200, "overlap": 40},
        lambda w: 1,
    )
    lines = text.splitlines()
    for chunk in chunks:
        # The cited range is real lines of the file, and the chunk starts there.
        assert 1 <= chunk.line_start <= chunk.line_end <= len(lines)
        assert chunk.text.splitlines()[0].strip() == lines[chunk.line_start - 1].strip()
    paths = {c.section_path for c in chunks}
    assert "Project 2: Buzzer — Instructions > Tasks > T1 — Team Git Workflow" in paths
    # "## Tasks" holds only its heading before "### T0"; it isn't a chunk.
    assert "Project 2: Buzzer — Instructions > Tasks" not in paths


def test_markdown_ignores_headings_in_code_fences():
    from app.services.chunking import markdown_units

    text = "# Title\n\nIntro\n\n```bash\n# not a heading\n```\n\n## Next\n\nBody\n"
    paths = [p for p, _ in markdown_units(text, "f.md")]
    assert paths == ["Title", "Title > Next"]


def test_pdf_chunks_stay_on_one_page():
    from app.services.chunking import chunk_pdf, pdf_pages

    pages = pdf_pages((REPO / "lecture-10" / "slides.pdf").read_bytes())
    chunks = chunk_pdf(
        pages, {"kind": "sliding_window", "size": 200, "overlap": 40}, lambda w: 1
    )
    assert len(pages) == 19
    assert all(c.page_start == c.page_end for c in chunks)
    assert chunks[5].section_path == "Page 6"
    assert "Tokenization" in chunks[5].text


def test_markdown_viewer_escapes_and_highlights():
    from app.routers.files import _markdown_viewer

    page = _markdown_viewer("x.md", "a\n<script>alert(1)</script>\nc\nd", "2-3")
    assert "<script>" not in page
    assert '<tr id="L2" class="hit">' in page
    assert '<tr id="L3" class="hit">' in page
    assert '<tr id="L4">' in page
