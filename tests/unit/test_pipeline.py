"""
Unit tests for the RAG pipeline (docs/design-rag.md, D.2, D.3, D.6).

Infinity, ChromaDB and Ollama are stubbed: the embedding and generation
clients are monkeypatched, and the chunk reader is a fake. /proc/stat is a
temporary file.

Run with:
    cd tests/unit && pytest test_pipeline.py -v
"""

from __future__ import annotations

import pytest

from app.services import pipeline
from app.services.embeddings import EmbeddingResult
from app.services.generation import GenerationResult, ModelNotAvailableError
from app.services.pipeline import (
    CpuWindow,
    ProfileRef,
    QueryConfig,
    RetrievedChunk,
    read_proc_stat,
    run_pipeline,
)

MINILM = "sentence-transformers/all-MiniLM-L6-v2"
CONFIG = QueryConfig(
    profile=ProfileRef(id=3, name="sliding-window", embedding_model=MINILM),
    similarity_threshold=0.65,
    system_prompt="SYSTEM",
    generation_model="qwen2.5:1.5b",
)


def chunk(similarity: float, resource_type: str = "repo_markdown", **meta):
    return RetrievedChunk(
        text=f"text at {similarity}",
        similarity=similarity,
        source_url=f"http://x/{similarity}",
        metadata={"resource_type": resource_type, **meta},
    )


class FakeReader:
    def __init__(self, chunks):
        self.chunks = chunks
        self.calls = []

    async def query(self, course_id, profile_id, vector, k):
        self.calls.append((course_id, profile_id, vector, k))
        return self.chunks[:k]


@pytest.fixture
def stubs(monkeypatch):
    seen = {}

    async def ensure(model):
        if model != "qwen2.5:1.5b":
            raise ModelNotAvailableError(model)

    async def embed(model, texts, *, prefix=""):
        seen["embed"] = (model, texts, prefix)
        return EmbeddingResult(vectors=[[0.1, 0.2]], elapsed_ms=12.0)

    async def generate(model, system_prompt, user_message, **callbacks):
        seen["generate"] = (model, system_prompt, user_message)
        callbacks["on_lock_requested"]()
        callbacks["on_lock_acquired"]()
        return GenerationResult(
            text="Answer.",
            generation_time_ms=900.0,
            model_load_ms=50.0,
            queue_wait_ms=0.0,
            output_tokens=40,
            prompt_tokens=600,
            prompt_cached_tokens=0,
            done_reason="stop",
        )

    monkeypatch.setattr(pipeline.generation, "ensure_model_available", ensure)
    monkeypatch.setattr(pipeline.embeddings, "embed", embed)
    monkeypatch.setattr(pipeline.generation, "generate", generate)
    return seen


async def test_matched_filters_by_threshold_and_generates(stubs):
    reader = FakeReader([chunk(0.9, rel_path="a.md"), chunk(0.7), chunk(0.5)])
    result = await run_pipeline(1, "How many slip days?", CONFIG, reader)

    assert reader.calls == [(1, 3, [0.1, 0.2], 5)]
    assert result.matched is True
    assert [c.similarity for c in result.retrieved] == [0.9, 0.7]
    assert [c.similarity for c in result.candidates] == [0.9, 0.7, 0.5]
    assert result.answer == "Answer."
    model, system, user = stubs["generate"]
    assert (model, system) == ("qwen2.5:1.5b", "SYSTEM")
    assert 'source="a.md"' in user and "text at 0.5" not in user
    assert result.metrics["embedding_time_ms"] == 12.0
    assert result.metrics["generation_time_ms"] == 900.0
    assert result.metrics["output_tokens"] == 40


async def test_threshold_is_inclusive(stubs):
    result = await run_pipeline(1, "q", CONFIG, FakeReader([chunk(0.65)]))
    assert result.matched is True


async def test_unmatched_returns_no_answer_and_numeric_metrics(stubs):
    result = await run_pipeline(1, "q", CONFIG, FakeReader([chunk(0.3)]))

    assert result.matched is False
    assert result.retrieved == [] and result.answer is None
    assert len(result.candidates) == 1  # still logged (D.2)
    assert "generate" not in stubs
    # Never null: the harness's sum() would crash (D.3).
    assert all(v is not None for v in result.metrics.values())
    assert result.metrics["generation_time_ms"] == 0.0


async def test_model_not_pulled_is_422_even_when_nothing_matches(stubs):
    config = QueryConfig(CONFIG.profile, 0.65, "SYSTEM", "qwen2.5:7b")
    with pytest.raises(ModelNotAvailableError):
        await run_pipeline(1, "q", config, FakeReader([]))


async def test_query_prefix_is_sent(stubs):
    profile = ProfileRef(
        id=4, name="embedding-alt", embedding_model="gte", query_prefix="Q: "
    )
    config = QueryConfig(profile, 0.65, "SYSTEM", "qwen2.5:1.5b")
    await run_pipeline(1, "q", config, FakeReader([]))
    assert stubs["embed"] == ("gte", ["q"], "Q: ")


# ---------------------------------------------------------------------------
# CPU window
# ---------------------------------------------------------------------------


def write_stat(path, busy, idle):
    # user nice system idle iowait irq softirq steal guest guest_nice
    path.write_text(
        f"cpu  {busy} 0 0 {idle} 0 0 0 0 99 99\ncpu0 1 0 0 1\ncpu1 1 0 0 1\nintr 0\n"
    )


def test_read_proc_stat(tmp_path):
    stat = tmp_path / "stat"
    write_stat(stat, busy=30, idle=70)
    assert read_proc_stat(str(stat)) == (30, 100, 2)  # guest fields not double-counted
    assert read_proc_stat(str(tmp_path / "missing")) is None


def test_cpu_window_leaves_out_the_lock_wait(tmp_path):
    stat = tmp_path / "stat"
    cpu = CpuWindow(path=str(stat))

    write_stat(stat, busy=0, idle=0)
    cpu.resume()  # start
    write_stat(stat, busy=10, idle=90)
    cpu.mark()  # lock requested: 10% busy
    write_stat(stat, busy=1000, idle=90)  # another request's generation
    cpu.resume()  # lock acquired
    write_stat(stat, busy=1090, idle=100)
    cpu.mark()  # end: 90% busy

    m = cpu.metrics()
    assert m == {"cpu_percent": 50.0, "cpu_scope": "docker-host", "cpu_count": 2}


def test_cpu_window_without_proc_stat_reports_zero(tmp_path):
    cpu = CpuWindow(path=str(tmp_path / "missing"))
    cpu.resume()
    cpu.mark()
    assert cpu.metrics() == {
        "cpu_percent": 0.0,
        "cpu_scope": "unavailable",
        "cpu_count": 0,
    }
