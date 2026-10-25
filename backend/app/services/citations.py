"""
Text Fragment terms and citation links (docs/design-rag.md, C.4 and C.5).

The browser matches a fragment against the rendered page: case-insensitively,
on word boundaries, with each term inside one block, taking the FIRST match.
A fragment whose first match is someone else's text highlights the wrong
passage with no error, so every term chosen here is checked against the
whole page's text (`Page.check_text`, a superset of what the browser
searches) before it's stored.
"""

from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import quote

from .chunking import Chunk, Span
from .html_extract import Page

START_WORDS = 6
CONTEXT_WORDS = (3, 4, 5)  # prefix- / -suffix lengths to try


@dataclass
class Fragment:
    prefix: str = ""
    start: str = ""
    end: str = ""
    suffix: str = ""
    status: str = "none"  # exact | trimmed | none
    note: str = ""


class _Doc:
    """The page's blocks as one lowercased string, one block per line."""

    def __init__(self, page: Page):
        self.page = page
        lowered = [b.text.lower() for b in page.blocks]
        self.words = [t.split(" ") for t in lowered]
        self.offsets: list[int] = []
        pos = 0
        for t in lowered:
            self.offsets.append(pos)
            pos += len(t) + 1
        self.text = "\n".join(lowered)

    def pos(self, block_id: int, word: int) -> int:
        """Offset of the start of word `word` in block `block_id`."""
        words = self.words[block_id]
        return self.offsets[block_id] + sum(len(w) + 1 for w in words[:word])

    def end_pos(self, block_id: int, word_end: int) -> int:
        """Offset just after word `word_end - 1` in block `block_id`."""
        # pos() counts a separator after every word before `word_end`
        return self.pos(block_id, word_end) - 1

    def matches(self, term: str, frm: int = 0):
        """(start, end) of each match of `term` at or after `frm`."""
        text = self.text
        i = text.find(term, frm)
        while i != -1:
            j = i + len(term)
            if _boundary(text, i - 1, term[0]) and _boundary(text, j, term[-1]):
                yield i, j
            i = text.find(term, i + 1)

    def skip_space(self, i: int) -> int:
        while i < len(self.text) and self.text[i] in " \n":
            i += 1
        return i

    def first(self, term: str, frm: int = 0) -> tuple[int, int] | None:
        return next(self.matches(term, frm), None)

    def first_after_prefix(self, prefix: str, term: str) -> tuple[int, int] | None:
        """First match of `term` directly after a match of `prefix`."""
        for _, p_end in self.matches(prefix):
            k = self.skip_space(p_end)
            if self.text.startswith(term, k) and _boundary(
                self.text, k + len(term), term[-1]
            ):
                return k, k + len(term)
        return None

    def first_before_suffix(
        self, term: str, suffix: str, frm: int
    ) -> tuple[int, int] | None:
        """First match of `term` (at or after `frm`) directly before `suffix`."""
        for i, j in self.matches(term, frm):
            k = self.skip_space(j)
            if self.text.startswith(suffix, k) and _boundary(
                self.text, k + len(suffix), suffix[-1]
            ):
                return i, j
        return None


def _boundary(text: str, i: int, edge: str) -> bool:
    """Is there a word boundary between the term's `edge` char and text[i]?"""
    if i < 0 or i >= len(text):
        return True
    return not (text[i].isalnum() and edge.isalnum())


def _words(page: Page, block_id: int, start: int, end: int) -> list[str]:
    return page.blocks[block_id].words[start:end]


def _join(words: list[str]) -> str:
    return " ".join(words)


def _prefix_words(doc: _Doc, span: Span, k: int) -> list[str]:
    """The k words before the span: same block, else the previous block.

    Only main-content blocks qualify: text outside it may be hidden by CSS
    (the collapsed nav), and a prefix the browser can't see matches nothing.
    """
    page = doc.page
    if span.start > 0:
        return _words(page, span.block_id, max(0, span.start - k), span.start)
    prev = span.block_id - 1
    if prev < 0 or not page.blocks[prev].in_main:
        return []
    words = page.blocks[prev].words
    return words[-k:]


def _suffix_words(doc: _Doc, span: Span, k: int) -> list[str]:
    page = doc.page
    words = page.blocks[span.block_id].words
    if span.end < len(words):
        return words[span.end : span.end + k]
    nxt = span.block_id + 1
    if nxt >= len(page.blocks) or not page.blocks[nxt].in_main:
        return []
    return page.blocks[nxt].words[:k]


def _start_term(doc: _Doc, span: Span) -> tuple[str, str, int] | None:
    """(prefix, start, end offset of the match) whose first match is ours."""
    length = span.end - span.start
    ours = doc.pos(span.block_id, span.start)
    sizes = range(min(START_WORDS, length), length + 1)
    for n in sizes:  # step 1: grow the term within the block
        term = _join(_words(doc.page, span.block_id, span.start, span.start + n))
        m = doc.first(term.lower())
        if m and m[0] == ours:
            return "", term, m[1]
    for n in sizes:  # step 2: add a prefix- from just before the chunk
        term = _join(_words(doc.page, span.block_id, span.start, span.start + n))
        for k in CONTEXT_WORDS:
            prefix = _join(_prefix_words(doc, span, k))
            if not prefix:
                break
            m = doc.first_after_prefix(prefix.lower(), term.lower())
            if m and m[0] == ours:
                return prefix, term, m[1]
    return None


def _end_term(
    doc: _Doc, span: Span, frm: int, max_words: int
) -> tuple[str, str] | None:
    """(end, suffix) whose first match after `frm` ends where the chunk ends."""
    ours = doc.end_pos(span.block_id, span.end)
    sizes = range(min(START_WORDS, max_words), max_words + 1)
    for n in sizes:
        term = _join(_words(doc.page, span.block_id, span.end - n, span.end))
        m = doc.first(term.lower(), frm)
        if m and m[1] == ours:
            return term, ""
    for n in sizes:
        term = _join(_words(doc.page, span.block_id, span.end - n, span.end))
        for k in CONTEXT_WORDS:
            suffix = _join(_suffix_words(doc, span, k))
            if not suffix:
                break
            m = doc.first_before_suffix(term.lower(), suffix.lower(), frm)
            if m and m[1] == ours:
                return term, suffix
    return None


def choose_fragment(page: Page, chunk: Chunk, doc: _Doc | None = None) -> Fragment:
    """Pick checked Text Fragment terms for a syllabus or schedule chunk (C.5)."""
    doc = doc or _Doc(page)
    spans = chunk.spans
    status, note = "exact", ""
    first = 0
    found = _start_term(doc, spans[0])
    if found is None and len(spans) > 1:  # step 3: start one block later
        first = 1
        found = _start_term(doc, spans[1])
        status = "trimmed"
        note = f"start moved past ambiguous block: {page.blocks[spans[0].block_id].text[:80]}"
    if found is None:
        return Fragment(note="no start term whose first match is this chunk")
    prefix, start, start_end = found

    last = spans[-1]
    room = last.end - last.start
    if first == len(spans) - 1:  # start and end in the same block
        room -= len(start.split(" "))
    if room <= 0:  # the start term already covers the whole chunk
        return Fragment(prefix, start, "", "", status, note)
    end = _end_term(doc, last, start_end, room)
    if end is None:
        return Fragment(note="no end term whose first match ends this chunk")
    return Fragment(prefix, start, end[0], end[1], status, note)


def document(page: Page) -> _Doc:
    """Build the search text once per page, for many choose_fragment calls."""
    return _Doc(page)


# ---------------------------------------------------------------------------
# Links (C.4)
# ---------------------------------------------------------------------------


def enc(term: str) -> str:
    """Percent-encode everything but A–Z a–z 0–9 . _ ~ ('-', ',' and '&' too)."""
    return quote(term, safe="").replace("-", "%2D")


def path_enc(path: str) -> str:
    """Percent-encode a path, leaving '/' and the unreserved characters."""
    return quote(path, safe="/")


def fragment_suffix(meta: dict) -> str:
    if meta.get("frag_status", "none") == "none" or not meta.get("frag_start"):
        return ""
    out = "#:~:text="
    if meta.get("frag_prefix"):
        out += enc(meta["frag_prefix"]) + "-,"
    out += enc(meta["frag_start"])
    if meta.get("frag_end"):
        out += "," + enc(meta["frag_end"])
    if meta.get("frag_suffix"):
        out += ",-" + enc(meta["frag_suffix"])
    return out


def file_url(meta: dict, course_id: int, app_base: str) -> str:
    path = meta["source_base"]
    if meta.get("rel_path"):
        path += "/" + meta["rel_path"]
    return (
        f"{app_base.rstrip('/')}/api/files/{course_id}/{meta['resource_id']}/"
        + path_enc(path)
    )


def citation_url(meta: dict, course_id: int, app_base: str) -> str:
    """The one link builder: post citations and `/rag/compare`'s source_url.

    Built from a chunk's stored metadata alone (C.3), so answering a question
    needs no MySQL lookup (D.6).
    """
    kind = meta["resource_type"]
    if kind in ("syllabus", "schedule"):
        if meta.get("source_kind") == "url":
            base = meta["source_base"]
        else:
            base = file_url(meta, course_id, app_base)
        return base + fragment_suffix(meta)
    if kind == "repo_markdown":
        start, end = meta["line_start"], meta["line_end"]
        return file_url(meta, course_id, app_base) + f"?lines={start}-{end}#L{start}"
    if kind == "repo_pdf":
        return file_url(meta, course_id, app_base) + f"#page={meta['page_start']}"
    if kind == "historical_qa":
        return (
            f"{app_base.rstrip('/')}/student/questions/{meta['question_id']}"
            f"?course={course_id}"
        )
    raise ValueError(f"Unknown resource_type {kind!r}")
