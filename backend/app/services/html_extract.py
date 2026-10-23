"""
Turn a syllabus or schedule page into blocks and structural units
(docs/design-rag.md, C.5 and D.5).

A **block** is what a Text Fragment term has to fit inside: a paragraph, list
item, heading, table cell, or a run of inline text between block elements.
Every block in the page goes into the check text, because the browser searches
all of it; only blocks inside the main content go into chunks.

A **unit** is a run of main-content blocks under one `section_path`. Headings
`h2`/`h3` start sections. Inside a section, a bold label followed by a list —
either a bold-only line before a list, or a list item that opens with a bold
label and contains a nested list — starts a labelled group, which is its own
unit. The fallback chunker (chunking.py) cuts a long unit further, never
across units.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from bs4 import BeautifulSoup, NavigableString, Tag
from bs4.element import Comment, Doctype, ProcessingInstruction

# Elements that start a new block in the rendered page. Inline elements
# (a, b, strong, span, em, code, ...) are folded into the surrounding block.
_BLOCK_TAGS = {
    "address", "article", "aside", "blockquote", "body", "caption", "dd",
    "details", "dialog", "div", "dl", "dt", "fieldset", "figcaption", "figure",
    "footer", "form", "h1", "h2", "h3", "h4", "h5", "h6", "header", "hr", "li",
    "main", "nav", "ol", "p", "pre", "section", "summary", "table", "tbody",
    "td", "tfoot", "th", "thead", "tr", "ul",
}  # fmt: skip
_SKIP_TAGS = {"head", "script", "style", "template", "noscript", "title"}
_LIST_TAGS = {"ul", "ol"}
_BOLD_TAGS = {"b", "strong"}
_CHROME_TAGS = {"header", "nav", "footer"}
# Visually hidden, screen-reader-only text. Chrome doesn't match a Text
# Fragment term that runs into it (tested on schedule.html, C.5).
_SR_ONLY_CLASSES = {"sr-only", "visually-hidden", "screen-reader-text"}
_DISPLAY_NONE = re.compile(r"display\s*:\s*none", re.IGNORECASE)
_WS = re.compile(r"\s+")


def collapse(text: str) -> str:
    """Collapse whitespace the way the browser does."""
    return _WS.sub(" ", text.replace("\xa0", " ")).strip()


@dataclass
class Block:
    text: str
    in_main: bool
    kind: str  # "heading", "item", "text", or "hidden" for screen-reader text
    level: int = 0  # heading level, 0 for other blocks
    labels: tuple[str, ...] = ()  # enclosing labelled groups, outermost first

    @property
    def words(self) -> list[str]:
        return self.text.split(" ")


@dataclass
class Unit:
    section_path: str
    block_ids: list[int] = field(default_factory=list)


@dataclass
class Page:
    title: str
    blocks: list[Block]
    units: list[Unit]

    @property
    def check_text(self) -> str:
        """Every block's text, one per line: what the browser could search."""
        return "\n".join(b.text for b in self.blocks)


def _is_hidden(tag: Tag) -> bool:
    if tag.has_attr("hidden"):
        return True
    return bool(_DISPLAY_NONE.search(tag.get("style", "")))


def _is_sr_only(tag: Tag) -> bool:
    return bool(_SR_ONLY_CLASSES.intersection(tag.get("class") or ()))


def _first_content(tag: Tag) -> Tag | NavigableString | None:
    for child in tag.children:
        if isinstance(child, Comment):
            continue
        if isinstance(child, NavigableString) and not child.strip():
            continue
        return child
    return None


def _label_of(tag: Tag) -> str | None:
    """The bold label a list item opens with, if it also holds a nested list."""
    first = _first_content(tag)
    if not (isinstance(first, Tag) and first.name in _BOLD_TAGS):
        return None
    if not any(isinstance(c, Tag) and c.name in _LIST_TAGS for c in tag.children):
        return None
    return _clean_label(first.get_text())


def _clean_label(text: str) -> str:
    return collapse(text).rstrip(":").strip()


class _Walker:
    def __init__(self) -> None:
        self.blocks: list[Block] = []
        self._buf: list[str] = []
        # Bold-only content of the current inline run, to spot a label line
        self._buf_bold: list[str] = []
        self._buf_other = False
        self._labels: list[str] = []
        self._pending_label: str | None = None

    def flush(self, in_main: bool, kind: str = "text", level: int = 0) -> None:
        text = collapse("".join(self._buf))
        bold_only = not self._buf_other and collapse("".join(self._buf_bold)) == text
        self._buf, self._buf_bold, self._buf_other = [], [], False
        if not text:
            return
        self.blocks.append(
            Block(text, in_main, kind, level, labels=tuple(self._labels))
        )
        # A bold-only line labels the list that follows it (`<b>Quizzes:</b>`
        # then `<ul>`). Remember it; the next sibling decides.
        self._pending_label = (
            _clean_label(text) if bold_only and kind == "text" else None
        )

    def _text(self, text: str, in_bold: bool) -> None:
        self._buf.append(text)
        if in_bold:
            self._buf_bold.append(text)
        elif text.strip():
            self._buf_other = True

    def walk(self, node: Tag, in_main: bool, in_bold: bool = False) -> None:
        for child in node.children:
            if isinstance(child, (Comment, Doctype, ProcessingInstruction)):
                continue
            if isinstance(child, NavigableString):
                # Chrome doesn't match a term across &nbsp; (tested on
                # schedule.html, C.5), so it ends the block like <br>.
                for k, part in enumerate(str(child).split("\xa0")):
                    if k:
                        self.flush(in_main)
                    self._text(part, in_bold)
                continue
            if child.name in _SKIP_TAGS or _is_hidden(child):
                continue
            if _is_sr_only(child):
                # Its own block outside the main content: still in the check
                # text, never in a chunk or a term.
                self.flush(in_main)
                self.walk(child, False, in_bold)
                self.flush(False, "hidden")
                continue
            child_main = in_main
            if child.name == "main":
                child_main = True
            elif child.name in _CHROME_TAGS:
                child_main = False
            if child.name == "br":
                self.flush(in_main)
                continue
            if child.name not in _BLOCK_TAGS:
                self.walk(child, child_main, in_bold or child.name in _BOLD_TAGS)
                continue
            self._block(child, in_main, child_main)

    def _block(self, tag: Tag, in_main: bool, child_main: bool) -> None:
        self.flush(in_main)
        # Set only by the flush that appended blocks[-1], so it labels that block.
        pending, self._pending_label = self._pending_label, None
        pushed = 0
        # Skip it when it is the label of the list item we are already inside.
        if tag.name in _LIST_TAGS and pending and self._labels[-1:] != [pending]:
            self._labels.append(pending)
            pushed += 1
            # The label line itself belongs to the group it introduces.
            self.blocks[-1].labels = tuple(self._labels)
        if tag.name == "li" and (label := _label_of(tag)):
            self._labels.append(label)
            pushed += 1

        self.walk(tag, child_main)
        for _ in range(pushed):
            self._labels.pop()
        if tag.name in {"h1", "h2", "h3", "h4", "h5", "h6"}:
            self.flush(child_main, "heading", int(tag.name[1]))
        else:
            self.flush(child_main, "item" if tag.name == "li" else "text")


def parse_page(html: bytes | str) -> Page:
    soup = BeautifulSoup(html, "html5lib")
    body = soup.body or soup
    has_main = soup.find("main") is not None
    walker = _Walker()
    walker.walk(body, in_main=not has_main)
    walker.flush(not has_main)
    blocks = walker.blocks

    title = ""
    for b in blocks:
        if b.in_main and b.kind == "heading" and b.level == 1:
            title = b.text
            break
    if not title and soup.title:
        title = collapse(soup.title.get_text())

    return Page(title=title, blocks=blocks, units=_units(blocks, title))


def _units(blocks: list[Block], title: str) -> list[Unit]:
    """Group main-content blocks into units by heading path and label path."""
    units: list[Unit] = []
    headings: list[str] = []  # [h2] or [h2, h3]
    current_key: tuple | None = None
    for i, b in enumerate(blocks):
        if not b.in_main:
            continue
        if b.kind == "heading" and b.level == 1:
            continue  # the page title; never chunk content
        if b.kind == "heading" and b.level in (2, 3):
            headings = [b.text] if b.level == 2 else headings[:1] + [b.text]
        path = list(headings or ([title] if title else [])) + list(b.labels)
        key = (tuple(headings), b.labels)
        if key != current_key:
            units.append(Unit(" > ".join(path)))
            current_key = key
        units[-1].block_ids.append(i)

    # A unit that is only its heading ("Week 1" right before its first h3)
    # has nothing to retrieve; its text lives on in its children's path.
    return [
        u
        for u in units
        if any(blocks[i].kind != "heading" or blocks[i].level > 3 for i in u.block_ids)
    ]
