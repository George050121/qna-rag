"""
Cut structural units into chunks (docs/design-rag.md, D.5).

The structural split is fixed by resource type (html_extract.py for syllabus
and schedule pages). The profile only chooses the fallback chunker used inside
a unit that is still too long. A chunk is a list of spans, one per block it
touches, so citations.py can keep each Text Fragment term inside one block.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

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
    if fallback.get("kind") != "sliding_window":
        # The semantic fallback arrives with the type-tailored profile (F.2, Oct 20).
        raise UnsupportedChunkingError(
            f"Unsupported fallback chunker: {fallback.get('kind')!r}"
        )
    size, overlap = int(fallback["size"]), int(fallback["overlap"])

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
