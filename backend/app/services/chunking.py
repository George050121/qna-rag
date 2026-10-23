"""
Cut structural units into chunks (docs/design-rag.md, D.5).

The structural split is fixed by resource type (html_extract.py for syllabus
and schedule pages). The profile only chooses the fallback chunker used inside
a unit that is still too long. A chunk is a list of spans, one per block it
touches, so citations.py can keep each Text Fragment term inside one block.
"""

from __future__ import annotations

import io
import re
from collections.abc import Callable
from dataclasses import dataclass

from pypdf import PdfReader

from .html_extract import Page


@dataclass(frozen=True)
class Span:
    """Words [start, end) of one block."""

    block_id: int
    start: int
    end: int


@dataclass
class Chunk:
    section_path: str
    spans: list[Span]
    text: str
    chunk_index: int = 0


class UnsupportedChunkingError(ValueError):
    pass


def chunk_page(
    page: Page, fallback: dict, count_tokens: Callable[[str], int]
) -> list[Chunk]:
    """Chunk every unit of the page with the profile's fallback for its type."""
    # The semantic fallback arrives with the type-tailored profile (F.2).
    size, overlap = _sliding(fallback)

    chunks: list[Chunk] = []
    for unit in page.units:
        words = [
            (block_id, i, word)
            for block_id in unit.block_ids
            for i, word in enumerate(page.blocks[block_id].words)
        ]
        counts = [count_tokens(w) for _, _, w in words]
        for start, end in _windows(counts, size, overlap):
            spans = _spans(words[start:end])
            text = "\n".join(
                " ".join(page.blocks[s.block_id].words[s.start : s.end]) for s in spans
            )
            chunks.append(Chunk(unit.section_path, spans, text))

    for i, chunk in enumerate(chunks):
        chunk.chunk_index = i
    return chunks


def _windows(counts: list[int], size: int, overlap: int) -> list[tuple[int, int]]:
    """[start, end) word ranges of at most `size` tokens, sharing ~`overlap`."""
    if sum(counts) <= size:
        return [(0, len(counts))] if counts else []
    windows = []
    start = 0
    while True:
        end, total = start, 0
        # Always take at least one word, even one longer than `size`.
        while end < len(counts) and (end == start or total + counts[end] <= size):
            total += counts[end]
            end += 1
        windows.append((start, end))
        if end == len(counts):
            return windows
        # Step back from the end until the shared tail holds `overlap` tokens,
        # but always move forward.
        next_start, tail = end, 0
        while next_start - 1 > start and tail + counts[next_start - 1] <= overlap:
            next_start -= 1
            tail += counts[next_start]
        start = next_start


def _spans(words: list[tuple[int, int, str]]) -> list[Span]:
    spans: list[Span] = []
    for block_id, i, _ in words:
        if spans and spans[-1].block_id == block_id and spans[-1].end == i:
            spans[-1] = Span(block_id, spans[-1].start, i + 1)
        else:
            spans.append(Span(block_id, i, i + 1))
    return spans


# ---------------------------------------------------------------------------
# Repository files: markdown sections and PDF pages (D.5)
# ---------------------------------------------------------------------------

_MD_HEADING = re.compile(r"^(#{1,3})\s+(.*?)\s*#*\s*$")
_MD_FENCE = re.compile(r"^\s*(```|~~~)")


@dataclass
class LocatedChunk:
    """A chunk of a repository file, with the location its citation links to."""

    section_path: str
    text: str
    chunk_index: int = 0
    line_start: int = -1  # markdown: 1-based, inclusive
    line_end: int = -1
    page_start: int = -1  # pdf: 1-based
    page_end: int = -1


def markdown_units(
    text: str, default_path: str
) -> list[tuple[str, list[tuple[int, str]]]]:
    """(section_path, [(line number, line)]) per `#`/`##`/`###` section.

    Deeper headings stay in their section; headings inside fenced code don't
    count. Text before the first heading is its own unit under `default_path`.
    A section that is only its heading line has nothing to retrieve and is
    dropped; its title lives on in its children's path.
    """
    units: list[tuple[str, list[tuple[int, str]]]] = []
    path: list[tuple[int, str]] = []
    in_fence = False
    for number, line in enumerate(text.splitlines(), start=1):
        if _MD_FENCE.match(line):
            in_fence = not in_fence
        heading = None if in_fence else _MD_HEADING.match(line)
        if heading:
            level = len(heading.group(1))
            path = [p for p in path if p[0] < level] + [(level, heading.group(2))]
            units.append((" > ".join(t for _, t in path), []))
        elif not units:
            units.append((default_path, []))
        units[-1][1].append((number, line))
    return [
        (p, lines)
        for p, lines in units
        if sum(1 for _, line in lines if line.strip()) > (1 if p != default_path else 0)
    ]


def chunk_markdown(
    text: str, default_path: str, fallback: dict, count_tokens: Callable[[str], int]
) -> list[LocatedChunk]:
    size, overlap = _sliding(fallback)
    chunks: list[LocatedChunk] = []
    for path, lines in markdown_units(text, default_path):
        # One piece per line; a line longer than `size` is cut into word runs.
        pieces: list[tuple[int, str]] = []
        for number, line in lines:
            words = line.split()
            if not words:
                pieces.append((number, ""))
                continue
            run: list[str] = []
            for word in words:
                if run and count_tokens(" ".join(run + [word])) > size:
                    pieces.append((number, " ".join(run)))
                    run = []
                run.append(word)
            pieces.append((number, " ".join(run)))
        counts = [sum(count_tokens(w) for w in p.split()) for _, p in pieces]
        for start, end in _windows(counts, size, overlap):
            window = pieces[start:end]
            numbers = [n for n, p in window if p]
            if not numbers:
                continue
            body = "\n".join(p for _, p in window).strip()
            chunks.append(
                LocatedChunk(path, body, line_start=numbers[0], line_end=numbers[-1])
            )
    return _number(chunks)


def pdf_pages(data: bytes) -> list[str]:
    """Each page's text, in order."""
    reader = PdfReader(io.BytesIO(data))
    return [page.extract_text() or "" for page in reader.pages]


def chunk_pdf(
    pages: list[str], fallback: dict, count_tokens: Callable[[str], int]
) -> list[LocatedChunk]:
    """Pages are the structural units: a chunk never spans two pages."""
    size, overlap = _sliding(fallback)
    chunks: list[LocatedChunk] = []
    for number, page in enumerate(pages, start=1):
        words = page.split()
        counts = [count_tokens(w) for w in words]
        for start, end in _windows(counts, size, overlap):
            chunks.append(
                LocatedChunk(
                    f"Page {number}",
                    " ".join(words[start:end]),
                    page_start=number,
                    page_end=number,
                )
            )
    return _number(chunks)


def _sliding(fallback: dict) -> tuple[int, int]:
    if fallback.get("kind") != "sliding_window":
        raise UnsupportedChunkingError(
            f"Unsupported fallback chunker: {fallback.get('kind')!r}"
        )
    return int(fallback["size"]), int(fallback["overlap"])


def _number(chunks: list[LocatedChunk]) -> list[LocatedChunk]:
    for i, chunk in enumerate(chunks):
        chunk.chunk_index = i
    return chunks
