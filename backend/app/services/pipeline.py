"""
The RAG pipeline (docs/design-rag.md, D.2, D.3, D.6 and D.8).

`run_pipeline` embeds the question, queries the profile's collection, applies
the threshold, builds the tagged prompt and generates. `/rag/compare` and
auto-answering both call it, so the configuration the harness measures is the
one that answers students (D.7).

It never writes (D.6, layer 1): it returns a result, and only the auto-answer
task posts. It reads chunks through `ChunkReader`, which can only query
(layer 2).
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any, Protocol

from ..config import settings
from . import embeddings, generation
from .prompting import PromptChunk, build_user_message

PROC_STAT = "/proc/stat"


@dataclass(frozen=True)
class ProfileRef:
    """What the pipeline needs from an ingestion profile (D.5)."""

    id: int
    name: str
    embedding_model: str
    query_prefix: str = ""


@dataclass(frozen=True)
class QueryConfig:
    """The four query-time settings: from the request, or the course's row (D.7)."""

    profile: ProfileRef
    similarity_threshold: float
    system_prompt: str
    generation_model: str


@dataclass(frozen=True)
class RetrievedChunk:
    """
    One chunk from ChromaDB. `metadata` holds the C.3 fields; `source_url` is
    the citation link (C.4), built by the reader.
    """

    text: str
    similarity: float  # 1 - cosine distance (D.2)
    source_url: str
    metadata: dict[str, Any]

    @property
    def resource_type(self) -> str:
        return self.metadata["resource_type"]


class ChunkReader(Protocol):
    """
    Read-only access to one course's collections (D.6, layer 2). The vector
    store module implements it.

    `query` returns at most `k` chunks, highest similarity first, with
    historical Q&A windows already merged by `question_id` (C.7). It doesn't
    apply a threshold. `resource_type` limits the search to one type.
    """

    async def query(
        self,
        course_id: int,
        profile_id: int,
        vector: list[float],
        k: int,
        resource_type: str | None = None,
    ) -> list[RetrievedChunk]: ...


@dataclass
class PipelineResult:
    matched: bool
    retrieved: list[RetrievedChunk]  # top k at or above the threshold (D.2)
    candidates: list[RetrievedChunk]  # the unfiltered top k, for the call log
    answer: str | None
    metrics: dict[str, Any]
    done_reason: str = ""


# ---------------------------------------------------------------------------
# Host CPU (D.3)
# ---------------------------------------------------------------------------


def read_proc_stat(path: str = PROC_STAT) -> tuple[int, int, int] | None:
    """
    (busy, total, cpu_count) from the aggregate `cpu` line, or None where
    there's no /proc/stat (the backend run outside Docker on a Mac).

    Busy is everything but idle and iowait. guest and guest_nice are already
    included in user and nice, so only the first eight fields are summed.
    """
    try:
        with open(path) as f:
            lines = f.read().splitlines()
    except OSError:
        return None
    fields = [int(v) for v in lines[0].split()[1:9]]
    total = sum(fields)
    idle = fields[3] + fields[4]
    cpu_count = sum(
        1 for line in lines if line.startswith("cpu") and line[3:4].isdigit()
    )
    return total - idle, total, cpu_count


@dataclass
class CpuWindow:
    """
    Busy over total across the pipeline call minus the lock wait (D.3).
    `mark()` closes the current interval (when the lock is requested, and at
    the end); `resume()` opens the next one (when the lock is acquired).
    """

    path: str = PROC_STAT
    _open: tuple[int, int, int] | None = None
    _busy: int = 0
    _total: int = 0
    _cpu_count: int = 0
    _available: bool = True

    def resume(self) -> None:
        self._open = read_proc_stat(self.path)
        if self._open is None:
            self._available = False

    def mark(self) -> None:
        now = read_proc_stat(self.path)
        if self._open is None or now is None:
            self._available = False
            return
        self._busy += now[0] - self._open[0]
        self._total += now[1] - self._open[1]
        self._cpu_count = now[2]
        self._open = None

    def metrics(self) -> dict[str, Any]:
        # Never null (D.3): with no /proc/stat, report 0 and say why.
        if not self._available:
            return {"cpu_percent": 0.0, "cpu_scope": "unavailable", "cpu_count": 0}
        percent = 100.0 * self._busy / self._total if self._total else 0.0
        return {
            "cpu_percent": round(percent, 1),
            "cpu_scope": "docker-host",
            "cpu_count": self._cpu_count,
        }


# ---------------------------------------------------------------------------
# The pipeline
# ---------------------------------------------------------------------------


def to_prompt_chunk(chunk: RetrievedChunk) -> PromptChunk:
    m = chunk.metadata
    t = chunk.resource_type
    if t in ("syllabus", "schedule"):
        source = m.get("source_title", "")
    else:
        source = m.get("rel_path", "")
    return PromptChunk(
        resource_type=t,
        text=chunk.text,
        source=source,
        section=m.get("section_path", ""),
        line_start=m.get("line_start", -1),
        line_end=m.get("line_end", -1),
        page_start=m.get("page_start", -1),
        thread=m.get("section_path", "") if t == "historical_qa" else "",
    )


async def run_pipeline(
    course_id: int,
    question: str,
    config: QueryConfig,
    reader: ChunkReader,
    *,
    cpu: CpuWindow | None = None,
) -> PipelineResult:
    """
    One question through the pipeline. The caller has already checked that
    the profile exists (404); the model check here gives 422 even when
    nothing matches, and never falls back (D.6).
    """
    await generation.ensure_model_available(config.generation_model)

    cpu = cpu or CpuWindow()
    cpu.resume()

    embedded = await embeddings.embed(
        config.profile.embedding_model, [question], prefix=config.profile.query_prefix
    )

    start = time.perf_counter()
    candidates = await reader.query(
        course_id, config.profile.id, embedded.vectors[0], settings.RAG_TOP_K
    )
    retrieval_time_ms = (time.perf_counter() - start) * 1000

    retrieved = [c for c in candidates if c.similarity >= config.similarity_threshold]
    metrics: dict[str, Any] = {
        "embedding_time_ms": embedded.elapsed_ms,
        "retrieval_time_ms": retrieval_time_ms,
        "generation_time_ms": 0.0,
        "queue_wait_ms": 0.0,
        "model_load_ms": 0.0,
        "output_tokens": 0,
        "prompt_tokens": 0,
        "prompt_cached_tokens": 0,
    }

    if not retrieved:
        # An unmatched call never takes the lock (D.3).
        cpu.mark()
        metrics.update(cpu.metrics())
        return PipelineResult(False, [], candidates, None, metrics)

    user_message = build_user_message([to_prompt_chunk(c) for c in retrieved], question)
    result = await generation.generate(
        config.generation_model,
        config.system_prompt,
        user_message,
        on_lock_requested=cpu.mark,
        on_lock_acquired=cpu.resume,
    )
    cpu.mark()

    metrics.update(
        generation_time_ms=result.generation_time_ms,
        queue_wait_ms=result.queue_wait_ms,
        model_load_ms=result.model_load_ms,
        output_tokens=result.output_tokens,
        prompt_tokens=result.prompt_tokens,
        prompt_cached_tokens=result.prompt_cached_tokens,
    )
    metrics.update(cpu.metrics())
    return PipelineResult(
        True, retrieved, candidates, result.text, metrics, result.done_reason
    )
