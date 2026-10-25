"""Read-only validation and descriptive metrics for the real harness report."""

from collections import Counter
import json
from pathlib import Path
from statistics import mean
import sys

root = Path(sys.argv[1])
report = json.loads((root / "eval/report.json").read_text())
configs = json.loads((root / "eval/configs.json").read_text())
truth = json.loads((root / "eval/ground_truth.json").read_text())
rows = report["results"]
questions = {q["id"] for q in truth["questions"]}
expected_labels = {"baseline"} | {c["label"] for c in configs["comparisons"]}
assert len(rows) == len(questions) * len(expected_labels) == 112
assert len({(r["label"], r["question_id"]) for r in rows}) == len(rows)
assert {r["label"] for r in rows} == expected_labels
assert all(
    set(r["metrics"])
    >= {"embedding_time_ms", "retrieval_time_ms", "generation_time_ms", "cpu_percent"}
    for r in rows
)
for r in rows:
    for k in (
        "embedding_time_ms",
        "retrieval_time_ms",
        "generation_time_ms",
        "cpu_percent",
    ):
        assert isinstance(r["metrics"][k], (int, float)) and r["metrics"][k] >= 0, (
            r["label"],
            r["question_id"],
            k,
        )
    if not r["matched"]:
        assert r["answer"] is None and r["metrics"]["generation_time_ms"] == 0

summaries = []
for label in dict.fromkeys(r["label"] for r in rows):
    group = [r for r in rows if r["label"] == label]
    assert {r["question_id"] for r in group} == questions
    matched = [r for r in group if r["matched"]]
    scored = [r for r in group if r["retrieval_hit"] is not None]
    no_match = [r for r in group if r["expected_no_match"]]
    stat = {
        "label": label,
        "calls": len(group),
        "matched": len(matched),
        "official_retrieval_hits": sum(bool(r["retrieval_hit"]) for r in scored),
        "official_retrieval_denominator": len(scored),
        "q14_no_match_correct": all(r["no_match_correct"] for r in no_match),
        "mean_wall_clock_ms": mean(r["wall_clock_ms"] for r in group),
        "mean_generation_ms_all_rows": mean(
            r["metrics"]["generation_time_ms"] for r in group
        ),
        "mean_generation_ms_matched": mean(
            r["metrics"]["generation_time_ms"] for r in matched
        )
        if matched
        else None,
        "mean_output_tokens_matched": mean(
            r["metrics"]["output_tokens"] for r in matched
        )
        if matched
        else None,
        "max_queue_wait_ms": max(r["metrics"]["queue_wait_ms"] for r in group),
        "max_model_load_ms": max(r["metrics"]["model_load_ms"] for r in group),
        "total_prompt_cached_tokens": sum(
            r["metrics"]["prompt_cached_tokens"] for r in group
        ),
        "mean_embedding_ms": mean(r["metrics"]["embedding_time_ms"] for r in group),
        "mean_retrieval_ms": mean(r["metrics"]["retrieval_time_ms"] for r in group),
        "mean_cpu_percent": mean(r["metrics"]["cpu_percent"] for r in group),
        "cpu_scopes": dict(Counter(r["metrics"].get("cpu_scope") for r in group)),
        "cpu_counts": dict(Counter(r["metrics"].get("cpu_count") for r in group)),
        "missed_sources": [
            r["question_id"] for r in group if r["retrieval_hit"] is False
        ],
        "unmatched_questions": [r["question_id"] for r in group if not r["matched"]],
    }
    summaries.append(stat)
print(
    json.dumps(
        {"calls": len(rows), "validation": "passed", "summary": summaries}, indent=2
    )
)
