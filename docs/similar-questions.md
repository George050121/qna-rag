# Similar resolved questions

While a student writes a question, the page links to up to three resolved
threads that may already answer it. A new answer takes about 10 s to generate
(October evaluation median) or waits for staff. This needs no generation, and
the threads shown already have an accepted or staff answer. Written and measured
with Claude in December 2026, after the course project.

## How it works

1. After a 400 ms pause, the page sends the title and body to
   `GET /api/courses/{id}/questions/similar`.
2. The backend embeds the text and searches only the `historical_qa` chunks of
   the course's live profile, with whichever reader `RAG_RETRIEVER` selects.
   Ingestion already keeps those chunks, so nothing new is stored.
3. Results under the threshold are dropped. The rest are checked against the
   database, because a thread may have been reopened since it was indexed.

It shows links and never blocks posting: if the search fails, nothing appears.
A course with no live profile, or one that uses a model other than MiniLM, gets
no suggestions.

With Faiss, a filtered search is always exact. HNSW visits few nodes, so it could
miss most of a small group of threads.

## How often it is wrong

Measured 2026-12-30 on [AskUbuntu](https://github.com/taolei87/askubuntu): real
technical questions, each with 20 look-alikes that people marked as similar or
not. The threshold was picked on the 200 dev questions: 0.70 was the lowest
where at least 70% of suggestions were similar when asking with a title. These
are the 200 test questions at 0.70, with at most three suggestions each:

| Asked with | Suggestions that are similar | Finds one when one exists | Shows something when none exists |
|---|---:|---:|---:|
| Title | 72% | 94 of 186 (51%) | 3 of 14 |
| Title and body | 75% | 104 of 186 (56%) | 2 of 14 |

So **about one suggestion in four is wrong, and it misses almost half**. That is
acceptable for a list of links, but not for posting an old answer automatically.
On the test set, a threshold of 0.80 raises the share that is similar to
82–86% but finds only 15–24%.

**The app uses 0.65, not 0.70.** It stores each thread as question plus answer,
and the answer lowers the score. In a check with six rewordings of the demo
course's resolved threads, the score fell by 0.04 on average. All six matched
the right thread, though two scored only 0.63 and would not be shown at 0.65.
Six unrelated questions scored at most 0.29. That check is small and Claude
wrote the rewordings, so set `SIMILAR_QUESTIONS_THRESHOLD` again from real
course questions when there are enough.

## Speed

On a 4-vCPU VM with 1,000 chunks, a third of them threads, the filtered search
took 0.14 ms with Faiss and 8.1 ms with Chroma (medians). Embedding the question
comes on top: a median of 31 ms in the October evaluation. Either reader is fast
enough here; the benefit is skipping generation, not Faiss itself.

## Reproduce

```bash
mkdir -p data/askubuntu && cd data/askubuntu
for f in dev.txt test.txt text_tokenized.txt.gz; do
  curl -LO https://raw.githubusercontent.com/taolei87/askubuntu/master/$f
done
cd ../..
# The environment and data/onnx come from docs/faiss-retrieval.md.
.venv/bin/python eval/similar_questions_eval.py --data data/askubuntu --onnx data/onnx/onnx
```
