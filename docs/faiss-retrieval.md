# Faiss retrieval

Set `RAG_RETRIEVER=faiss` and the backend searches a Faiss index in its own
memory instead of asking ChromaDB over HTTP. The default is still `chroma`, so
the October evaluation stays reproducible. Written and measured with Claude in
December 2026, after the course project.

## Results

Measured 2026-12-30 on a 4-vCPU Intel Xeon 2.1 GHz cloud VM with 15 GB of
memory, Faiss 1.16.1 and ChromaDB 1.5.9. Raw output:
[`eval/faiss_results.json`](../eval/faiss_results.json).

**In the app.** Time for one `ChunkReader.query` call (top 5), which is what
the pipeline records as `retrieval_time_ms`:

| Chunks | Data | Chroma p50 / p95 | Faiss p50 / p95 | Recall@5, Chroma / Faiss | Faiss index |
|---:|---|---:|---:|---:|---|
| 194 | Staff sample corpus, 14 questions | 5.8 / 6.9 ms | 0.28 / 0.43 ms | same 5 chunks for all 14 | exact |
| 10,000 | arXiv titles, 1,000 queries | 6.3 / 7.3 ms | 0.96 / 1.34 ms | 99.9% / 100% | exact |
| 100,000 | arXiv titles, 1,000 queries | 6.8 / 8.2 ms | 0.95 / 1.19 ms | 99.6% / 99.96% | HNSW |

**Index types.** 1,000,000 arXiv-title vectors, top 10, one thread:

| Index | p50 / p95 | Recall@10 | Build (4 threads) | Size |
|---|---:|---:|---:|---:|
| Flat (exact) | 131 / 153 ms | 100% | none | 1.5 GB |
| HNSW, M=32, efSearch=16 | 0.15 / 0.22 ms | 98.6% | 281 s | 1.8 GB |
| HNSW, M=32, efSearch=128 (the app's setting) | 0.80 / 1.04 ms | 99.7% | same index | same |
| HNSW, M=32, efSearch=512 | 2.6 / 3.5 ms | 99.9% | same index | same |
| IVF, 4096 lists, nprobe=32 | 1.35 / 1.64 ms | 93.1% | 64 s | 1.6 GB |
| IVF, 4096 lists, nprobe=128 | 4.5 / 5.3 ms | 97.2% | same index | same |

### What these numbers do and don't show

- **Students won't notice.** In the October evaluation the median answer spent
  about 10 s in generation and 14 ms in retrieval. This change makes retrieval
  faster, not answers.
- **Answers don't get better.** On the sample corpus both readers return the
  same chunks, so they find the right source file for the same 10 of the 11
  questions that have one.
- **Most of the gap is not the index.** Chroma uses HNSW too. The reader makes
  two HTTP requests per question: one looks the collection up, one queries.
  Keeping the collection handle would cut Chroma to 4.2–4.4 ms by itself. The
  rest is Chroma's own work, such as reading text and metadata, and JSON.
- The arXiv vectors are public and use the same MiniLM model and 384
  dimensions as the app, but they are paper titles, not course material. No
  course has 100,000 chunks. Those rows show how the design scales.
- Chroma ran as a local process, not in Docker, with its default settings.

## How it works

```mermaid
flowchart LR
  I[Ingestion] -->|add, delete| C[(ChromaDB)]
  I -.->|bumps the write count| F
  C -->|copy after a write| F[Faiss index, text and metadata in memory]
  Q[Question vector] --> F --> P[Top 5 chunks]
```

- **Chroma stays the store of record.** Ingestion is unchanged. The Faiss copy
  can be thrown away at any time, and turning it off is one setting.
- **Same scores.** Vectors are normalized and searched by inner product, which
  equals cosine similarity, so the 0.45 threshold keeps its meaning.
- **Exact up to 20,000 chunks, HNSW above.** Comparing every vector takes about
  1 ms at 10,000 chunks, so an approximate index would lose recall for nothing.
  At 1M it takes 131 ms, and HNSW gives up 0.3% recall to get under 1 ms.
- **HNSW rather than IVF.** At these settings HNSW has higher recall at every
  comparable latency. IVF builds faster and is somewhat smaller, which would
  matter if the index were rebuilt often or memory were short.
- **Writes trigger a background rebuild.** HNSW in Faiss cannot delete, and
  re-syncing a resource replaces its chunks, so the whole copy is rebuilt.
  Copying the collection takes 40 ms for the sample corpus, 1.6 s for 10,000
  chunks and 35 s for 100,000. Queries use the old copy meanwhile, so a deleted
  chunk can still be cited until the swap.

## Limits

- One backend process. The write count lives in memory, so several workers, or
  a write from another program, would need a shared counter (Redis, say).
- The first question after a restart waits for the first build.
- Every collection that has been queried stays in memory, with its text.

## Reproduce

```bash
python3.12 -m venv .venv && .venv/bin/pip install -r backend/requirements.txt onnxruntime
# The Chroma server needs its own environment: it conflicts with our bcrypt pin.
python3.12 -m venv .chroma && .chroma/bin/pip install chromadb==1.5.9
.chroma/bin/chroma run --path /tmp/chroma-bench --port 8001 &

mkdir -p data/arxiv data/onnx   # data/ is ignored by git; 3.1 GB download
curl -L https://storage.googleapis.com/ann-filtered-benchmark/datasets/arxiv_no_filters.tar.gz | tar -xz -C data/arxiv
curl -L https://chroma-onnx-models.s3.amazonaws.com/all-MiniLM-L6-v2/onnx.tar.gz | tar -xz -C data/onnx

export CHROMA_URL=http://127.0.0.1:8001
python=.venv/bin/python
$python eval/faiss_bench.py course --onnx data/onnx/onnx
$python eval/faiss_bench.py readers --data data/arxiv --n 10000
$python eval/faiss_bench.py readers --data data/arxiv --n 100000
$python eval/faiss_bench.py build --data data/arxiv --kind ivf
$python eval/faiss_bench.py build --data data/arxiv --kind hnsw   # about 5 minutes
$python eval/faiss_bench.py index --data data/arxiv
```

Queries come from the data set's own test file, skipping any that are also in
the data. Recall counts a result as correct when it is as similar as the true
k-th neighbour, so duplicate titles are not counted as misses.
