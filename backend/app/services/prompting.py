"""
Prompt construction and the refusal check (docs/design-rag.md, D.8).

The system message is the system prompt, verbatim. The user message is the
retrieved context, one tag per resource type, followed by the question.
"""

from __future__ import annotations

from dataclasses import dataclass

# One tag per resource type, the same values as the chunk's `resource_type`
# metadata (C.3).
RESOURCE_TYPES = ("syllabus", "schedule", "repo_markdown", "repo_pdf", "historical_qa")

# Lowercased substrings that mark an answer as a refusal. Auto-answering
# posts nothing for these and records `declined`; /rag/compare returns the
# answer unchanged. A heuristic: extend it from the answers kept in rag_runs.
# "not contain" also covers "do not" and "does not". A partial answer ("the
# materials do not cover where the exam is held") is deliberately not a
# refusal: it still answers the rest of the question.
REFUSAL_PHRASES = (
    "not contain enough information",
    "doesn't contain enough information",
    "don't contain enough information",
    "not enough information",
    "cannot answer",
    "can't answer",
    "i don't know",
    "i do not know",
)


@dataclass(frozen=True)
class PromptChunk:
    """
    One retrieved chunk, as the prompt needs it.

    `source` is the page title for web pages, `rel_path` for repository files.
    Location fields that don't apply to the type are left at their defaults.
    """

    resource_type: str
    text: str
    source: str = ""
    section: str = ""
    line_start: int = -1
    line_end: int = -1
    page_start: int = -1
    thread: str = ""


def escape(text: str) -> str:
    """
    Make `text` unable to close or open a tag (the structural half of the
    prompt-injection defence). Double quotes are swapped too, so an attribute
    value can't end early.
    """
    return text.replace("<", "‹").replace(">", "›").replace('"', "'")


def _attributes(position: int, chunk: PromptChunk) -> list[tuple[str, str]]:
    attrs = [("id", str(position))]
    t = chunk.resource_type
    if t in ("syllabus", "schedule"):
        attrs += [("source", chunk.source), ("section", chunk.section)]
    elif t == "repo_markdown":
        attrs += [("source", chunk.source)]
        if chunk.line_start > 0:
            attrs += [("lines", f"{chunk.line_start}-{chunk.line_end}")]
    elif t == "repo_pdf":
        attrs += [("source", chunk.source)]
        if chunk.page_start > 0:
            attrs += [("page", str(chunk.page_start))]
    elif t == "historical_qa":
        attrs += [("thread", chunk.thread)]
    return [(k, v) for k, v in attrs if v]


def build_context(chunks: list[PromptChunk]) -> str:
    """The <context> block. `chunks` must already be ordered best match first."""
    parts = ["<context>"]
    for position, chunk in enumerate(chunks, start=1):
        if chunk.resource_type not in RESOURCE_TYPES:
            raise ValueError(f"Unknown resource_type {chunk.resource_type!r}")
        tag = chunk.resource_type
        attrs = " ".join(f'{k}="{escape(v)}"' for k, v in _attributes(position, chunk))
        parts.append(f"<{tag} {attrs}>\n{escape(chunk.text.strip())}\n</{tag}>")
    parts.append("</context>")
    return "\n".join(parts)


def build_user_message(chunks: list[PromptChunk], question: str) -> str:
    """
    Context, then the question. For auto-answering `question` is the title and
    body joined by a blank line; for /rag/compare it's the request's string.
    """
    return f"{build_context(chunks)}\n\n<question>\n{escape(question.strip())}\n</question>"


def question_text(title: str, body: str) -> str:
    return f"{title.strip()}\n\n{body.strip()}" if body.strip() else title.strip()


def is_refusal(answer: str) -> bool:
    lowered = answer.lower().replace("’", "'")
    return any(phrase in lowered for phrase in REFUSAL_PHRASES)
