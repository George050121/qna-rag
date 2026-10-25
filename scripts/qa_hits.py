#!/usr/bin/env python3
"""Supplementary historical-Q&A retrieval check (design-rag.md D.4).

Reads the unchanged harness report and ground truth; writes neither file.
This is our title-based check, separate from the official source-URL score.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def expected_title(section: str) -> str:
    """Ground truth surrounds the thread title with literal double quotes."""
    title = section.strip()
    if len(title) >= 2 and title.startswith('"') and title.endswith('"'):
        return title[1:-1]
    return title


def historical_hits(report: dict, ground_truth: dict) -> list[dict]:
    questions = [
        q for q in ground_truth["questions"] if q["resource_type"] == "historical_qa"
    ]
    results = report["results"]
    labels = list(dict.fromkeys(row["label"] for row in results))
    checks = []
    for label in labels:
        for question in questions:
            rows = [
                r
                for r in results
                if r["label"] == label and r["question_id"] == question["id"]
            ]
            if len(rows) > 1:
                raise ValueError(f"Duplicate result: {label}/{question['id']}")
            title = expected_title(question["expected_source_section"])
            if not title:
                raise ValueError(f"Missing expected thread title: {question['id']}")
            matching = (
                [
                    chunk
                    for chunk in rows[0].get("retrieved_chunks", [])
                    if chunk.get("resource_type") == "historical_qa"
                    and title in chunk.get("text", "")
                ]
                if rows
                else []
            )
            checks.append(
                {
                    "label": label,
                    "question_id": question["id"],
                    "expected_title": title,
                    "status": "missing" if not rows else "hit" if matching else "miss",
                    "source_urls": [c.get("source_url", "") for c in matching],
                }
            )
    return checks


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, default=ROOT / "eval/report.json")
    parser.add_argument(
        "--ground-truth", type=Path, default=ROOT / "eval/ground_truth.json"
    )
    parser.add_argument("--json", action="store_true", help="Print structured checks")
    args = parser.parse_args()
    checks = historical_hits(
        json.loads(args.report.read_text()), json.loads(args.ground_truth.read_text())
    )
    if args.json:
        print(
            json.dumps(
                {"method": "historical_qa_title_contains", "checks": checks}, indent=2
            )
        )
        return
    print("Supplementary historical-Q&A check (our rule, design D.4).")
    print("Official harness source-URL scores are unchanged.")
    print("Enclosing double-quote delimiters are removed from expected thread titles.")
    print()
    print("| Run | Question | Title-based result |")
    print("|---|---|---|")
    for check in checks:
        print(f"| {check['label']} | {check['question_id']} | {check['status']} |")


if __name__ == "__main__":
    main()
