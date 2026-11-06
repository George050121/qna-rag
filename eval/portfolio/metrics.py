"""Explicit denominators, rank-preserving passage metrics, and human judgments."""

from __future__ import annotations

import math
from statistics import fmean

from .dataset import Dataset, digest, normalize
from .schema import Case, Judgment, Observation


def ratio(numerator: int | float, denominator: int) -> float | None:
    return numerator / denominator if denominator else None


def percentile(values: list[float], quantile: float) -> float | None:
    """Linear interpolation, including the single-observation case."""
    if not values:
        return None
    values = sorted(values)
    index = (len(values) - 1) * quantile
    lo, hi = math.floor(index), math.ceil(index)
    return values[lo] + (values[hi] - values[lo]) * (index - lo)


def retrieval(
    case: Case, observation: Observation, dataset: Dataset, k: int = 5
) -> dict:
    ranked = observation.retrieved[:k]
    # Unknown passage identity is not evidence of a retrieval miss. Preserve
    # its slot and report metrics unavailable, instead of guessing by URL.
    unknown = sum(p.span_id is None or p.span_id not in dataset.spans for p in ranked)
    result = {
        "k": k,
        "returned_slots": len(ranked),
        "unmapped_slots": unknown,
        "recall_at_5": None,
        "ndcg_at_5": None,
    }
    if not case.answerable or observation.outcome == "error" or unknown:
        return result
    grades = {e.span_id: e.grade for e in case.evidence}
    seen: set[str] = set()
    gains = []
    for passage in ranked:
        span_id = passage.span_id
        grade = grades.get(span_id, 0) if span_id not in seen else 0
        gains.append(2**grade - 1)
        seen.add(span_id)
    dcg = sum(gain / math.log2(rank + 2) for rank, gain in enumerate(gains))
    ideal = sorted((2**g - 1 for g in grades.values()), reverse=True)[:k]
    idcg = sum(gain / math.log2(rank + 2) for rank, gain in enumerate(ideal))
    result.update(
        recall_at_5=len(seen & grades.keys()) / len(grades), ndcg_at_5=dcg / idcg
    )
    return result


def score(
    dataset: Dataset,
    cases: list[Case],
    observations: list[Observation],
    *,
    repeats: int,
    judgments: list[Judgment] | None = None,
) -> dict:
    case_map = {c.id: c for c in cases}
    expected = {(c.id, r) for c in cases for r in range(1, repeats + 1)}
    observed: dict[tuple, Observation] = {}
    for item in observations:
        key = (item.case_id, item.repeat)
        if key not in expected or key in observed:
            raise ValueError(f"unexpected or duplicate observation: {key}")
        # Wrong-course identities are corrupt data, not low retrieval scores.
        for passage in item.retrieved:
            span = dataset.spans.get(passage.span_id)
            if (
                span
                and passage.text
                and normalize(span.text) != normalize(passage.text)
            ):
                raise ValueError(f"declared span text mismatch: {item.case_id}")
            if (
                span
                and dataset.documents[span.document_id].pack
                != case_map[item.case_id].pack
            ):
                raise ValueError(f"retrieval crossed course boundary: {item.case_id}")
        observed[key] = item
    judged: dict[tuple, Judgment] = {}
    for judgment in judgments or []:
        key = (judgment.case_id, judgment.repeat)
        item = observed.get(key)
        if key in judged or item is None or item.outcome != "answered":
            raise ValueError(f"duplicate judgment or no matching answer: {key}")
        if judgment.review.status != "approved":
            raise ValueError("answer judgments require attributed human approval")
        if judgment.dataset_sha256 != dataset.sha256:
            raise ValueError(f"stale dataset judgment: {key}")
        if digest(item.answer.encode()) != judgment.answer_sha256:
            raise ValueError(f"stale answer judgment: {key}")
        if set(judgment.facts) != {f.id for f in case_map[item.case_id].expected_facts}:
            raise ValueError(f"judgment must assess every expected fact: {key}")
        judged[key] = judgment

    rows = []
    for case in cases:
        for repeat in range(1, repeats + 1):
            key = (case.id, repeat)
            item = observed.get(key)
            if item is None:
                item = Observation(
                    case_id=case.id,
                    repeat=repeat,
                    phase="uncontrolled",
                    outcome="error",
                    error_code="MISSING_OBSERVATION",
                )
            metrics = retrieval(case, item, dataset)
            judgment = judged.get(key)
            # A successful abstention on an answerable case is a known miss;
            # an answered case's semantic correctness needs a human judgment.
            correctness = None
            if item.outcome != "error":
                if item.outcome == "abstained":
                    correctness = not case.answerable
                elif judgment:
                    correctness = (
                        all(judgment.facts.values()) and judgment.all_claims_supported
                    )
            rows.append(
                {
                    "case_id": case.id,
                    "pack": case.pack,
                    "repeat": repeat,
                    "answerable": case.answerable,
                    "resource_formats": sorted(
                        {
                            dataset.documents[
                                dataset.spans[e.span_id].document_id
                            ].format
                            for e in case.evidence
                        }
                    ),
                    "observation": item.model_dump(),
                    "retrieval": metrics,
                    "expected_facts": [f.model_dump() for f in case.expected_facts],
                    "judgment": judgment.model_dump() if judgment else None,
                    "correct": correctness,
                }
            )
    successful = [r for r in rows if r["observation"]["outcome"] != "error"]
    answers = [r for r in successful if r["observation"]["outcome"] == "answered"]
    abstained = [r for r in successful if r["observation"]["outcome"] == "abstained"]
    no_answer = [r for r in successful if not r["answerable"]]
    true_abstentions = sum(not r["answerable"] for r in abstained)
    known = [r for r in successful if r["correct"] is not None]
    incorrect = sum(r["correct"] is False for r in known)
    scorable = [r for r in rows if r["retrieval"]["recall_at_5"] is not None]
    latency = {}
    for phase in sorted({r["observation"]["phase"] for r in successful}):
        samples = [
            r["observation"]["latency_ms"]
            for r in successful
            if r["observation"]["phase"] == phase
        ]
        latency[phase] = {}
        for stage in sorted({k for s in samples for k in s}):
            values = [s[stage] for s in samples if stage in s]
            latency[phase][stage] = {
                "n": len(values),
                "p50_ms": percentile(values, 0.5),
                "p95_ms": percentile(values, 0.95),
            }
    format_breakdown = {}
    for kind in sorted({x for r in rows for x in r["resource_formats"]}):
        subset = [r for r in scorable if kind in r["resource_formats"]]
        format_breakdown[kind] = {
            "scorable_cases": len(subset),
            "mean_recall_at_5": fmean(r["retrieval"]["recall_at_5"] for r in subset)
            if subset
            else None,
        }
    citation = {}
    for field in (
        "citation_resolves",
        "citation_exact_span",
        "citation_supports_answer",
    ):
        values = [
            getattr(j, field) for j in judged.values() if getattr(j, field) is not None
        ]
        citation[field] = {
            "n": len(values),
            "passed": sum(values),
            "rate": ratio(sum(values), len(values)),
        }
    fact_values = [
        value for judgment in judged.values() for value in judgment.facts.values()
    ]
    return {
        "summary": {
            "expected_calls": len(expected),
            "successful_calls": len(successful),
            "errors": len(rows) - len(successful),
            "answer_coverage_on_successes": ratio(len(answers), len(successful)),
            "answer_coverage_on_all_calls": ratio(len(answers), len(rows)),
            "abstention_precision": ratio(true_abstentions, len(abstained)),
            "abstention_recall_on_successes": ratio(true_abstentions, len(no_answer)),
            "successful_unanswerable_calls": len(no_answer),
            "true_abstentions": true_abstentions,
            "abstention_count": len(abstained),
            "human_judged_answers": len(judged),
            "expected_fact_judgments": {
                "n": len(fact_values),
                "present": sum(fact_values),
                "recall": ratio(sum(fact_values), len(fact_values)),
            },
            "all_claims_supported_on_judged_answers": ratio(
                sum(j.all_claims_supported for j in judged.values()), len(judged)
            ),
            "correctness_known": len(known),
            "correctness_unknown": len(successful) - len(known),
            "incorrect_known": incorrect,
            "incorrect_rate_on_known": ratio(incorrect, len(known)),
            "retrieval_scorable_calls": len(scorable),
            "answerable_calls": sum(r["answerable"] for r in rows),
            "mean_recall_at_5": fmean(r["retrieval"]["recall_at_5"] for r in scorable)
            if scorable
            else None,
            "mean_ndcg_at_5": fmean(r["retrieval"]["ndcg_at_5"] for r in scorable)
            if scorable
            else None,
            "by_resource_format": format_breakdown,
            "citation_judgments": citation,
            "latency_by_declared_phase": latency,
        },
        "cases": rows,
    }
