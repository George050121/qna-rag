"""
Retrieval latency and recall: ChromaDB over HTTP against in-process Faiss.
Method, setup commands and results: docs/faiss-retrieval.md.

  course   the staff sample corpus, chunked and written by the app's own code
  readers  both ChunkReaders over the first N public arXiv-title vectors
  build    build and save the 1M-vector Faiss indexes that `index` measures
  index    Faiss index types on 1M vectors: recall@10 against latency

Queries run one at a time. Run nothing else on the machine meanwhile.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import faiss
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.config import settings  # noqa: E402
from app.services import faiss_store, ingestion, tokens, vector_store  # noqa: E402

SAMPLE = ROOT / "eval" / "sample_data"
MODEL = tokens.REFERENCE_MODEL
WINDOW = {"kind": "sliding_window", "size": 200, "overlap": 40}  # the baseline
CHUNKING = {t: WINDOW for t in ("syllabus", "schedule", "repo_markdown", "repo_pdf")}
K = settings.RAG_TOP_K


def pct(ms: list[float]) -> dict:
    return {
        "p50_ms": round(float(np.percentile(ms, 50)), 3),
        "p95_ms": round(float(np.percentile(ms, 95)), 3),
    }


def recall(scores: np.ndarray, truth: np.ndarray) -> float:
    """
    Share of results as similar as the true k-th neighbour. Scoring by
    similarity rather than id keeps duplicate vectors from counting as misses.
    """
    return round(float(np.mean(scores >= truth[:, -1:] - 1e-5)), 4)


# --------------------------------------------------------------- the readers


async def timed(reader, course: int, queries: np.ndarray, repeat: int = 1):
    """Latency of `reader.query`, exactly as the pipeline times it."""
    vectors = queries.tolist()
    for v in vectors[:50]:  # warm up; for Faiss this builds the index
        await reader.query(course, 1, v, K)
    results, ms = [], []
    for _ in range(repeat):
        results = []
        for v in vectors:
            start = time.perf_counter()
            got = await reader.query(course, 1, v, K)
            ms.append((time.perf_counter() - start) * 1000)
            results.append(got)
    return results, ms


def http_floor() -> dict:
    ms = []
    for _ in range(200):
        start = time.perf_counter()
        vector_store.client().heartbeat()
        ms.append((time.perf_counter() - start) * 1000)
    return pct(ms)


def one_request(name: str, queries: np.ndarray) -> dict:
    """
    Chroma's query alone. `ChromaChunkReader` also looks the collection up on
    every call; this shows what it would cost if it kept the handle.
    """
    collection = vector_store.client().get_collection(name, embedding_function=None)
    ms = []
    for v in queries.tolist():
        start = time.perf_counter()
        collection.query(
            query_embeddings=[v],
            n_results=K,
            include=["documents", "metadatas", "distances"],
        )
        ms.append((time.perf_counter() - start) * 1000)
    return pct(ms)


def rebuild_ms(name: str) -> float:
    start = time.perf_counter()
    faiss_store._load(name)
    return round((time.perf_counter() - start) * 1000, 1)


READERS = {
    "chroma": vector_store.ChromaChunkReader,
    "faiss": faiss_store.FaissChunkReader,
}


# ---------------------------------------------------------------- course


def onnx_embedder(model_dir: Path):
    """MiniLM as Infinity runs it: mean pooling, 256 tokens."""
    import onnxruntime
    from tokenizers import Tokenizer

    tokenizer = Tokenizer.from_file(str(model_dir / "tokenizer.json"))
    tokenizer.enable_truncation(256)
    tokenizer.enable_padding()
    session = onnxruntime.InferenceSession(str(model_dir / "model.onnx"))

    def embed(texts: list[str]) -> np.ndarray:
        out = []
        for i in range(0, len(texts), 32):
            enc = tokenizer.encode_batch(texts[i : i + 32])
            ids = np.array([e.ids for e in enc], dtype=np.int64)
            mask = np.array([e.attention_mask for e in enc], dtype=np.int64)
            hidden = session.run(
                None,
                {
                    "input_ids": ids,
                    "attention_mask": mask,
                    "token_type_ids": np.zeros_like(ids),
                },
            )[0]
            m = mask[..., None]
            out.append((hidden * m).sum(1) / m.sum(1))
        return np.concatenate(out).astype(np.float32)

    return embed


def course_chunks() -> tuple[list[str], list[dict]]:
    texts, metadatas = [], []
    web = [(p, p.stem.upper()) for p in sorted((SAMPLE / "web").glob("*.html"))]
    repos = [(p, "REPOSITORY") for p in sorted((SAMPLE / "repo").iterdir())]
    for i, (path, kind) in enumerate(web + repos, 1):
        names = (
            [path]
            if path.is_file()
            else sorted(p for p in path.rglob("*") if p.suffix in (".md", ".pdf"))
        )
        resource = SimpleNamespace(
            id=i,
            resource_type=kind,
            provided_via="UPLOAD",
            source_base=str(path.relative_to(ROOT)),
            title=path.name,
        )
        files = [
            SimpleNamespace(
                rel_path=p.name if path.is_file() else str(p.relative_to(path)),
                storage_key=str(p),
                content_type={
                    ".html": "text/html",
                    ".md": "text/markdown",
                    ".pdf": "application/pdf",
                }[p.suffix],
            )
            for p in names
        ]
        docs = ingestion._parse_stored(resource, files)
        t, m = ingestion._prepare(resource, docs, CHUNKING)
        texts += t
        metadatas += m
    return texts, metadatas


async def course(args) -> dict:
    model_dir = Path(args.onnx)
    from tokenizers import Tokenizer

    tokenizer = Tokenizer.from_file(str(model_dir / "tokenizer.json"))
    tokenizer.no_padding()
    tokenizer.no_truncation()
    tokens._tokenizer = lambda _model: tokenizer
    ingestion.file_store = SimpleNamespace(read=lambda key: Path(key).read_bytes())

    embed = onnx_embedder(model_dir)
    texts, metadatas = course_chunks()
    name = vector_store.collection_name(1, 1)
    writer = vector_store.CollectionWriter(name)
    if not writer.count():
        ids = [str(i) for i in range(len(texts))]
        writer.add(ids, texts, embed(texts).tolist(), metadatas)

    questions = json.loads((ROOT / "eval/ground_truth.json").read_text())["questions"]
    queries = embed([q["question"] for q in questions])
    report: dict = {"chunks": len(texts), "questions": len(questions)}
    tops = {}
    for label, make in READERS.items():
        results, ms = await timed(make(), 1, queries, repeat=50)
        tops[label] = [[c.text for c in r] for r in results]
        report[label] = pct(ms)
        # q12-q14 have no source file in the sample corpus.
        report[label]["source_file_in_top5"] = sum(
            any(
                f"{c.metadata['source_base']}/{c.metadata['rel_path']}".endswith(
                    q["expected_source"]
                )
                or c.metadata["source_base"] == q["expected_source"]
                for c in r
            )
            for q, r in zip(questions[:11], results)
        )
    report["identical_top5"] = sum(a == b for a, b in zip(*tops.values()))
    report["chroma_reusing_handle"] = one_request(name, np.tile(queries, (50, 1)))
    report["http_floor"] = http_floor()
    report["faiss_rebuild_ms"] = rebuild_ms(name)
    return report


# --------------------------------------------------------- public vectors


def arxiv(args, n: int, queries: int) -> tuple[np.ndarray, np.ndarray]:
    base = np.load(Path(args.data) / "vectors.npy", mmap_mode="r")[:n]
    held_out = []
    with open(Path(args.data) / "tests.jsonl") as f:
        for line in f:
            row = json.loads(line)
            # Skip queries that are themselves in the data set.
            if row["closest_scores"][0] < 0.9999:
                held_out.append(row["query"])
            if len(held_out) == queries:
                break
    return np.array(base, dtype=np.float32), np.array(held_out, dtype=np.float32)


def exact(base: np.ndarray, queries: np.ndarray, k: int) -> np.ndarray:
    return faiss.knn(queries, base, k, metric=faiss.METRIC_INNER_PRODUCT)[0]


async def readers(args) -> dict:
    n = args.n
    base, queries = arxiv(args, n, args.queries)
    course_id = 1000 + n
    name = vector_store.collection_name(course_id, 1)
    writer = vector_store.CollectionWriter(name)
    done = writer.count()
    # The data set has no text; use filler the length of a 200-token chunk.
    filler = "Course material filler text. " * 28
    for i in range(done, n, 2000):
        rows = range(i, min(i + 2000, n))
        metadatas = [
            ingestion._base_metadata(
                SimpleNamespace(
                    id=1, provided_via="UPLOAD", source_base="b", title="t"
                ),
                ingestion._Document("syllabus", "a.html"),
                "s",
                str(r),
            )
            for r in rows
        ]
        writer.add(
            [str(r) for r in rows],
            [f"{r} {filler}" for r in rows],
            base[rows.start : rows.stop].tolist(),
            metadatas,
        )
    truth = exact(base, queries, K)
    report: dict = {"chunks": n, "queries": len(queries)}
    for label, make in READERS.items():
        results, ms = await timed(make(), course_id, queries)
        scores = np.array(
            [[c.similarity for c in r] + [-1.0] * (K - len(r)) for r in results]
        )
        report[label] = pct(ms) | {"recall_at_5": recall(scores, truth)}
    report["faiss_index"] = type(faiss_store._snapshots[name].index).__name__
    report["chroma_reusing_handle"] = one_request(name, queries)
    report["http_floor"] = http_floor()
    report["faiss_rebuild_ms"] = rebuild_ms(name)
    return report


# ------------------------------------------------------------ index types


def make_index(kind: str, dim: int) -> faiss.Index:
    ip = faiss.METRIC_INNER_PRODUCT
    if kind == "hnsw":
        index = faiss.IndexHNSWFlat(dim, faiss_store.HNSW_M, ip)
        index.hnsw.efConstruction = faiss_store.HNSW_EF_CONSTRUCTION
        return index
    return faiss.index_factory(dim, "IVF4096,Flat" if kind == "ivf" else "Flat", ip)


async def build(args) -> dict:
    base, _ = arxiv(args, args.n, 1)
    faiss.normalize_L2(base)
    index = make_index(args.kind, base.shape[1])
    start = time.perf_counter()
    if not index.is_trained:
        index.train(base[:: max(1, len(base) // 160_000)])
    index.add(base)
    seconds = time.perf_counter() - start
    path = Path(args.data) / f"{args.kind}-{args.n}.index"
    faiss.write_index(index, str(path))
    return {
        "kind": args.kind,
        "vectors": args.n,
        "build_s": round(seconds, 1),
        "size_mb": round(path.stat().st_size / 1e6),
        "threads": faiss.omp_get_max_threads(),
    }


async def index(args) -> dict:
    base, queries = arxiv(args, args.n, args.queries)
    faiss.normalize_L2(base)
    faiss.normalize_L2(queries)
    truth = exact(base, queries, 10)
    faiss.omp_set_num_threads(1)  # one question at a time, one core
    flat = make_index("flat", base.shape[1])
    flat.add(base)
    del base
    rows = []

    def measure(ix, label, some):
        for q in some[:50]:
            ix.search(q[None], 10)
        ms, scores = [], []
        for q in some:
            start = time.perf_counter()
            found = ix.search(q[None], 10)[0]
            ms.append((time.perf_counter() - start) * 1000)
            scores.append(found[0])
        got = recall(np.array(scores), truth[: len(some)])
        rows.append({"index": label} | pct(ms) | {"recall_at_10": got})

    measure(flat, "Flat", queries[:200])
    del flat
    hnsw = faiss.read_index(str(Path(args.data) / f"hnsw-{args.n}.index"))
    for ef in (16, 32, 64, 128, 256, 512):
        hnsw.hnsw.efSearch = ef
        measure(hnsw, f"HNSW32 efSearch={ef}", queries)
    del hnsw
    ivf = faiss.read_index(str(Path(args.data) / f"ivf-{args.n}.index"))
    for nprobe in (8, 32, 128):
        ivf.nprobe = nprobe
        measure(ivf, f"IVF4096 nprobe={nprobe}", queries)
    return {"vectors": args.n, "queries": len(queries), "rows": rows}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("part", choices=["course", "readers", "build", "index"])
    parser.add_argument("--data", help="folder with vectors.npy and tests.jsonl")
    parser.add_argument("--onnx", help="folder with model.onnx and tokenizer.json")
    parser.add_argument("--n", type=int, default=1_000_000)
    parser.add_argument("--queries", type=int, default=1000)
    parser.add_argument("--kind", choices=["hnsw", "ivf"], default="hnsw")
    args = parser.parse_args()
    report = asyncio.run(globals()[args.part](args))
    print(json.dumps({"part": args.part, "cpus": os.cpu_count()} | report, indent=2))


if __name__ == "__main__":
    main()
