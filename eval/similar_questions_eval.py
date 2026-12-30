"""
How often do similar-question suggestions mislead? Picks the similarity
threshold on AskUbuntu's dev set and reports it on the test set.
Method and results: docs/similar-questions.md.

Each query is a real question with 20 look-alikes found by keyword search,
which people marked as similar or not.
"""

from __future__ import annotations

import argparse
import gzip
import json
from pathlib import Path

import numpy as np
from faiss_bench import onnx_embedder

SHOWN = 3  # suggestions on screen
THRESHOLDS = [round(t, 2) for t in np.arange(0.40, 0.91, 0.05)]


def load(folder: Path, name: str) -> list[tuple[str, set[str], list[str]]]:
    rows = []
    for line in (folder / f"{name}.txt").read_text().splitlines():
        query, similar, candidates, _ = line.split("\t")
        rows.append((query, set(similar.split()), candidates.split()))
    return rows


def score(rows, query_vec, doc_vec, threshold: float) -> dict:
    shown = right = with_any = helped = has_similar = misled = none_similar = 0
    for query, similar, candidates in rows:
        sims = np.array([doc_vec[c] @ query_vec[query] for c in candidates])
        top = [candidates[i] for i in np.argsort(-sims)[:SHOWN] if sims[i] >= threshold]
        good = sum(c in similar for c in top)
        shown += len(top)
        right += good
        with_any += bool(top)
        if similar:
            has_similar += 1
            helped += good > 0
        else:
            none_similar += 1
            misled += bool(top)
    return {
        "threshold": threshold,
        "asks_with_suggestions": round(with_any / len(rows), 3),
        "suggestions_that_are_similar": round(right / shown, 3) if shown else None,
        "found_when_one_exists": f"{helped}/{has_similar}",
        "shown_when_none_exists": f"{misled}/{none_similar}",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--onnx", type=Path, required=True)
    args = parser.parse_args()

    sets = {name: load(args.data, name) for name in ("dev", "test")}
    wanted = {i for rows in sets.values() for q, _, c in rows for i in [q, *c]}
    titles, full = {}, {}
    with gzip.open(args.data / "text_tokenized.txt.gz", "rt") as f:
        for line in f:
            i, title, body = line.rstrip("\n").split("\t")
            if i in wanted:
                titles[i], full[i] = title, f"{title}\n{body}"

    embed = onnx_embedder(args.onnx)

    def vectors(texts: dict[str, str]) -> dict[str, np.ndarray]:
        ids = sorted(texts, key=lambda i: len(texts[i]))  # less padding
        found = embed([texts[i] for i in ids])
        found /= np.linalg.norm(found, axis=1, keepdims=True)
        return dict(zip(ids, found))

    title_vec, full_vec = vectors(titles), vectors(full)
    # The board stores a thread as title + body (+ answer), so the thread side
    # is always the full text. The asking side has a title first, a body later.
    for name, rows in sets.items():
        for label, query_vec in (("title", title_vec), ("title+body", full_vec)):
            print(f"{name}, asked with {label}")
            for t in THRESHOLDS:
                print(" ", json.dumps(score(rows, query_vec, full_vec, t)))


if __name__ == "__main__":
    main()
