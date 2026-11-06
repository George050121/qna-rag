"""python -m eval.portfolio --help"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from .dataset import Dataset, canonical, digest, load_jsonl
from .metrics import score
from .preflight import inspect
from .runner import collect, provenance, write_report
from .schema import Case, Corpus, Judgment, Observation, RunConfig

DEFAULT_DATASET = Path(__file__).parent / "datasets" / "v1"


def positive(value: str) -> int:
    number = int(value)
    if number <= 0:
        raise argparse.ArgumentTypeError("must be positive")
    return number


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(description="Versioned passage-level RAG evaluation")
    root.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    commands = root.add_subparsers(dest="command", required=True)
    commands.add_parser("validate")
    commands.add_parser("schemas")
    review = commands.add_parser("review-packet")
    review.add_argument("--output", type=Path, required=True)
    freeze = commands.add_parser("freeze")
    freeze.add_argument("--reviewer", required=True)
    preflight = commands.add_parser("preflight")
    preflight.add_argument("--config", type=Path, required=True)
    preflight.add_argument("--bindings", type=Path, required=True)
    preflight.add_argument("--base-url", required=True)
    preflight.add_argument("--pack", action="append")
    preflight.add_argument("--output", type=Path, required=True)
    for name in ("score", "collect"):
        cmd = commands.add_parser(name)
        cmd.add_argument("--config", type=Path, required=True)
        cmd.add_argument("--split", choices=("dev", "test"), default="dev")
        cmd.add_argument("--case", action="append", default=[])
        cmd.add_argument("--repeats", type=positive, default=1)
        cmd.add_argument("--seed", type=int, default=639)
        cmd.add_argument("--allow-draft", action="store_true")
        cmd.add_argument("--output", type=Path, required=True)
        cmd.add_argument("--judgments", type=Path)
        if name == "score":
            cmd.add_argument("--responses", type=Path, required=True)
        else:
            cmd.add_argument("--base-url", required=True)
            cmd.add_argument("--bindings", type=Path, required=True)
    return root


def review_packet(dataset: Dataset) -> str:
    lines = [
        "# Draft label review",
        "",
        "These labels were AI-authored and mechanically checked against synthetic sources. They have NOT been human-approved.",
        "",
        f"Dataset SHA256: `{dataset.sha256}`",
        "",
        "For each case, read the question and the full pack (including superseded/untrusted notes), check answerability, every expected fact and relevance label. Check unanswerable questions against the whole pack. Correct errors before recording your name/time in the case review. Mechanical quote matching is not semantic review.",
        "",
        "Paraphrases share a group across packs and cannot cross splits. Do not tune against test questions. Freeze only after all 120 reviews. Approval is a human attestation; no command automatically approves labels.",
        "",
    ]
    lines += ["## Full source packs", ""]
    for doc in dataset.documents.values():
        lines += [f"- {doc.pack}: [{doc.title}]({doc.path}) ({doc.authority})"]
    lines += [""]
    for case in dataset.cases:
        lines += [
            f"## {case.id} ({case.split}; {case.group_id})",
            "",
            f"Label review subject SHA256: `{dataset.review_digest(case)}`",
            "",
            case.question,
            "",
            f"Answerable: {case.answerable}; tags: {', '.join(case.tags)}; review: {case.review.status}",
            "",
        ]
        for fact in case.expected_facts:
            lines += [f"- Expected fact `{fact.id}`: {fact.text}"]
        for evidence in case.evidence:
            span = dataset.spans[evidence.span_id]
            doc = dataset.documents[span.document_id]
            lines += [
                "",
                f"Source: [{doc.path}]({doc.path}) ({span.locator}); relevance {evidence.grade}; version `{doc.sha256}`",
                "",
                f"> {span.text}",
            ]
        lines += [
            "",
            "Human check: [ ] approve / [ ] revise; reviewer: ___; date: ___",
            "",
        ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        if args.command == "schemas":
            print(
                json.dumps(
                    {
                        m.__name__: m.model_json_schema()
                        for m in (Corpus, Case, Observation, Judgment, RunConfig)
                    },
                    indent=2,
                )
            )
            return 0
        dataset = Dataset(args.dataset)
        if args.command == "validate":
            print(json.dumps(dataset.summary(), indent=2))
            return 0
        if args.command == "preflight":
            if args.output.exists():
                raise ValueError("output already exists; choose a new preflight path")
            report = inspect(
                dataset,
                RunConfig.model_validate_json(args.config.read_text()),
                json.loads(args.bindings.read_text()),
                args.base_url,
                os.environ.get("QNA_EVAL_TOKEN", ""),
                packs=args.pack,
            )
            with args.output.open("x", encoding="utf-8") as out:
                json.dump(report, out, indent=2, ensure_ascii=False, allow_nan=False)
                out.write("\n")
            print(
                json.dumps(
                    {
                        "output": str(args.output),
                        "ready_for_provisional_collection": report[
                            "ready_for_provisional_collection"
                        ],
                        "errors": report["errors"],
                    },
                    indent=2,
                )
            )
            return 0 if report["ready_for_provisional_collection"] else 2
        if args.command == "review-packet":
            with args.output.open("x", encoding="utf-8") as out:
                out.write(review_packet(dataset))
            print(f"Draft review packet written to {args.output}")
            return 0
        if args.command == "freeze":
            print(dataset.freeze(args.reviewer))
            return 0
        if args.allow_draft:
            if args.split != "dev":
                raise ValueError(
                    "draft runs are limited to dev; freeze before evaluating held-out test"
                )
            frozen = False
        else:
            dataset.require_frozen()
            frozen = True
        cases = [c for c in dataset.cases if c.split == args.split]
        if args.case:
            wanted = set(args.case)
            if wanted - {c.id for c in cases}:
                raise ValueError("requested case is unknown or in another split")
            cases = [c for c in cases if c.id in wanted]
        if not cases:
            raise ValueError("no selected cases")
        if args.output.exists():
            raise ValueError("output already exists; choose a new experiment directory")
        config = RunConfig.model_validate_json(args.config.read_text())
        raw = None
        bindings_hash = None
        if args.command == "collect":
            bindings = json.loads(args.bindings.read_text())
            bindings_hash = digest(canonical(bindings))
            observations, raw = collect(
                dataset,
                cases,
                config,
                bindings,
                args.base_url,
                repeats=args.repeats,
                seed=args.seed,
                token=os.environ.get("QNA_EVAL_TOKEN", ""),
            )
        else:
            observations = load_jsonl(args.responses, Observation)
        judgments = load_jsonl(args.judgments, Judgment) if args.judgments else []
        report = score(
            dataset, cases, observations, repeats=args.repeats, judgments=judgments
        )
        report.update(
            status="frozen-labels"
            if frozen
            else "PROVISIONAL — not a frozen-label evaluation",
            publishable_quality_claim=False,
            split=args.split,
            dataset=dataset.summary(),
            provenance=provenance(
                dataset,
                config,
                observations,
                args.seed,
                "http-compare" if args.command == "collect" else "replay",
            ),
            limitations=[
                "Human semantic/citation judgments are required; no string/URL accuracy proxy.",
                "Model revisions and server source versions are operator declarations, not verified by this collector.",
                "HTTP compare returns post-threshold context, not the unfiltered candidate ranking.",
                "Exact-text adapter can leave normal sliding-window chunks unmapped; do not interpret missing mapping as poor retrieval.",
                "Client hardware is recorded separately from declared server hardware; peak memory is unavailable.",
            ],
        )
        report["provenance"]["bindings_sha256"] = bindings_hash
        report["provenance"]["retrieval_scope"] = (
            "post_threshold_context"
            if args.command == "collect"
            else "declared_recorded_ranking"
        )
        write_report(args.output, report, observations, raw)
        print(
            json.dumps(
                {
                    "output": str(args.output),
                    "status": report["status"],
                    "summary": report["summary"],
                },
                indent=2,
            )
        )
        return 0 if report["summary"]["errors"] == 0 else 2
    except (ValueError, OSError) as exc:
        print(f"Evaluation refused: {exc}", file=sys.stderr)
        return 2
