"""
Cut structural units into chunks (docs/design-rag.md, D.5).

The structural split is fixed by resource type (html_extract.py for syllabus
and schedule pages). The profile only chooses the fallback chunker used inside
a unit that is still too long. A chunk is a list of spans, one per block it
touches, so citations.py can keep each Text Fragment term inside one block.

Two fallbacks (T6 axis 1):
- `sliding_window`: windows of `size` tokens sharing `overlap`.
- `semantic`: sentence units (lines, for markdown) embedded with MiniLM,
  whatever the profile's own model (D.5); neighbours merge while their cosine
  similarity stays at or above `similarity_threshold`. A merged span over
  `max_size` is cut by a sliding window with the `overflow` settings, never
  truncated.
"""

from __future__ import annotations

import io
import math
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


# Embeds sentence units for semantic chunking; supplied by ingestion.py.
EmbedUnits = Callable[[list[str]], list[list[float]]]

_SENTENCE_END = re.compile(r"[.!?:][\"'”’)\]]*$")


def _split(
    texts: list[str],
    counts: list[int],
    ends: set[int],
    fallback: dict,
    embed_units: EmbedUnits | None,
) -> list[tuple[int, int]]:
    """[start, end) ranges over `texts` (words or lines) for one structural unit.

    `ends` holds the indices after which a sentence (a semantic unit) ends.
    """
    kind = fallback.get("kind")
    if kind == "sliding_window":
        return _windows(counts, int(fallback["size"]), int(fallback["overlap"]))
    if kind != "semantic":
        raise UnsupportedChunkingError(f"Unsupported fallback chunker: {kind!r}")

    n = len(texts)
    max_size = int(fallback["max_size"])
    if sum(counts) <= max_size:
        return [(0, n)] if n else []
    if embed_units is None:
        raise UnsupportedChunkingError("Semantic chunking needs an embedder")

    units: list[tuple[int, int]] = []
    start = 0
    for i in range(n):
        if i in ends or i == n - 1:
            if units and not "".join(texts[start : i + 1]).strip():
                units[-1] = (units[-1][0], i + 1)  # a blank line joins the unit before
            else:
                units.append((start, i + 1))
            start = i + 1
    vectors = embed_units([" ".join(texts[a:b]) for a, b in units])

    threshold = float(fallback["similarity_threshold"])
    spans: list[tuple[int, int]] = []
    span_start = units[0][0]
    for k in range(1, len(units)):
        if _cosine(vectors[k - 1], vectors[k]) < threshold:
            spans.append((span_start, units[k][0]))
            span_start = units[k][0]
    spans.append((span_start, n))

    overflow = fallback["overflow"]
    ranges: list[tuple[int, int]] = []
    for a, b in spans:
        if sum(counts[a:b]) <= max_size:
            ranges.append((a, b))
            continue
        # Too long before a natural boundary: cut this span only (T6).
        windows = _windows(counts[a:b], int(overflow["size"]), int(overflow["overlap"]))
        ranges += [(a + x, a + y) for x, y in windows]
    return ranges


def _cosine(u: list[float], v: list[float]) -> float:
    dot = sum(x * y for x, y in zip(u, v))
    norm = math.sqrt(sum(x * x for x in u)) * math.sqrt(sum(y * y for y in v))
    return dot / norm if norm else 0.0


def chunk_page(
    page: Page,
    fallback: dict,
    count_tokens: Callable[[str], int],
    embed_units: EmbedUnits | None = None,
) -> list[Chunk]:
    """Chunk every unit of the page with the profile's fallback for its type."""
    chunks: list[Chunk] = []
    for unit in page.units:
        words = [
            (block_id, i, word)
            for block_id in unit.block_ids
            for i, word in enumerate(page.blocks[block_id].words)
        ]
        texts = [w for _, _, w in words]
        counts = [count_tokens(w) for w in texts]
        # A sentence ends at end punctuation, and always at a block's end.
        ends = {
            k
            for k, (block_id, i, word) in enumerate(words)
            if _SENTENCE_END.search(word) or i == len(page.blocks[block_id].words) - 1
        }
        for start, end in _split(texts, counts, ends, fallback, embed_units):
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
    text: str,
    default_path: str,
    fallback: dict,
    count_tokens: Callable[[str], int],
    embed_units: EmbedUnits | None = None,
) -> list[LocatedChunk]:
    # A line longer than any chunk is cut into word runs first.
    size = int(fallback.get("size") or fallback.get("overflow", {}).get("size", 0))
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
        # Semantic units in markdown are lines: list items, table rows and
        # paragraphs are each one line.
        ends = set(range(len(pieces)))
        texts = [p for _, p in pieces]
        for start, end in _split(texts, counts, ends, fallback, embed_units):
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
    pages: list[str],
    fallback: dict,
    count_tokens: Callable[[str], int],
    embed_units: EmbedUnits | None = None,
) -> list[LocatedChunk]:
    """Pages are the structural units: a chunk never spans two pages."""
    chunks: list[LocatedChunk] = []
    for number, page in enumerate(pages, start=1):
        words: list[str] = []
        ends: set[int] = set()
        for line in page.splitlines():
            line_words = line.split()
            for word in line_words:
                if _SENTENCE_END.search(word):
                    ends.add(len(words))
                words.append(word)
            if line_words:
                ends.add(len(words) - 1)  # a slide's lines are its units
        counts = [count_tokens(w) for w in words]
        for start, end in _split(words, counts, ends, fallback, embed_units):
            chunks.append(
                LocatedChunk(
                    f"Page {number}",
                    " ".join(words[start:end]),
                    page_start=number,
                    page_end=number,
                )
            )
    return _number(chunks)


def _number(chunks: list[LocatedChunk]) -> list[LocatedChunk]:
    for i, chunk in enumerate(chunks):
        chunk.chunk_index = i
    return chunks
