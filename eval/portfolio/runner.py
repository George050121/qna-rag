"""Read-only compare collection and replay. Neither mode invents source identity."""

from __future__ import annotations

import importlib.metadata
import json
import os
import platform
import random
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit

import httpx

from .dataset import Dataset, canonical, digest, normalize
from .identity import file_scope, history_course, source_identity
from .schema import Case, CompareReply, Observation, RankedPassage, RunConfig


def plan(cases: list[Case], repeats: int, seed: int) -> list[tuple[Case, int]]:
    randomizer = random.Random(seed)
    result = []
    for repeat in range(1, repeats + 1):
        order = list(cases)
        randomizer.shuffle(order)
        result.extend((case, repeat) for case in order)
    return result


def validate_bindings(dataset: Dataset, bindings: dict, cases: list[Case]) -> None:
    if not isinstance(bindings, dict) or set(bindings) != {"courses", "documents"}:
        raise ValueError("bindings require exactly courses and documents")
    if not isinstance(bindings["courses"], dict) or not isinstance(
        bindings["documents"], dict
    ):
        raise ValueError("course and document bindings must be objects")
    if any(type(v) is not int or v <= 0 for v in bindings["courses"].values()):
        raise ValueError("course IDs must be positive integers")
    for pack in {c.pack for c in cases}:
        course = bindings["courses"].get(pack)
        if type(course) is not int or course <= 0:
            raise ValueError(f"missing positive course ID for {pack}")
    if len(set(bindings["courses"].values())) != len(bindings["courses"]):
        raise ValueError("each synthetic course pack needs an isolated course")
    for doc_id, bound in bindings["documents"].items():
        if not isinstance(bound, dict) or set(bound) != {
            "source_url",
            "version_sha256",
        }:
            raise ValueError("document bindings require URL and declared version hash")
        if not all(isinstance(v, str) for v in bound.values()):
            raise ValueError("source URL/version bindings must be strings")
        if (
            doc_id not in dataset.documents
            or bound["version_sha256"] != dataset.documents[doc_id].sha256
        ):
            raise ValueError(f"document binding version mismatch: {doc_id}")
        parts = urlsplit(bound["source_url"])
        scoped_course = history_course(bound["source_url"])
        if parts.username or parts.password or (parts.query and scoped_course is None):
            raise ValueError(
                "source bindings must not contain credentials or query tokens"
            )
        if scoped_course is not None and scoped_course != bindings["courses"].get(
            dataset.documents[doc_id].pack
        ):
            raise ValueError("historical-Q&A binding has the wrong course scope")
        source_identity(bound["source_url"])
        scope = file_scope(bound["source_url"])
        if scope and scope[0] != bindings["courses"].get(
            dataset.documents[doc_id].pack
        ):
            raise ValueError("file binding has the wrong course scope")


def map_passages(
    dataset: Dataset, bindings: dict, pack: str, chunks: list
) -> list[RankedPassage]:
    mapped = []
    for chunk in chunks:
        text = chunk["text"]
        source = chunk["source_url"]
        if not isinstance(text, str) or not isinstance(source, str):
            raise ValueError("compare chunk text/source must be strings")
        candidates = [
            s.id
            for s in dataset.spans.values()
            if dataset.documents[s.document_id].pack == pack
            and s.document_id in bindings["documents"]
            and source_identity(bindings["documents"][s.document_id]["source_url"])
            == source_identity(source)
            and normalize(s.text) == normalize(text)
        ]
        # No substring or best-score guessing. Ambiguous/unrecognized chunks
        # retain their rank and text for later inspection, with no span claim.
        mapped.append(
            RankedPassage(
                span_id=candidates[0] if len(candidates) == 1 else None,
                score=chunk["similarity_score"],
                text=text,
                source_url=source,
            )
        )
    return mapped


def collect(
    dataset: Dataset,
    cases: list[Case],
    config: RunConfig,
    bindings: dict,
    base_url: str,
    *,
    repeats: int,
    seed: int,
    token: str,
    transport: httpx.BaseTransport | None = None,
) -> tuple[list[Observation], list[dict]]:
    validate_bindings(dataset, bindings, cases)
    parts = urlsplit(base_url)
    if (
        parts.scheme not in {"http", "https"}
        or not parts.netloc
        or parts.username
        or parts.password
        or parts.query
        or parts.fragment
    ):
        raise ValueError("base URL must be HTTP(S), without credentials/query/fragment")
    if not token.strip():
        raise ValueError(
            "QNA_EVAL_TOKEN is required; no credentials are read from .env"
        )
    observations = []
    raw = []
    with httpx.Client(
        timeout=config.timeout_seconds,
        follow_redirects=False,
        trust_env=False,
        headers={"Authorization": f"Bearer {token}"},
        transport=transport,
    ) as client:
        for case, repeat in plan(cases, repeats, seed):
            start = time.perf_counter()
            payload = {
                "question": case.question,
                "ingestion_profile": config.ingestion_profile,
                "similarity_threshold": config.similarity_threshold,
                "system_prompt": config.system_prompt,
                "generation_model": config.generation_model,
            }
            url = f"{base_url.rstrip('/')}/api/courses/{bindings['courses'][case.pack]}/rag/compare"
            response = None
            try:
                response = client.post(url, json=payload)
                response.raise_for_status()
                body = CompareReply.model_validate_json(response.content).model_dump()
                if type(body["matched"]) is not bool or not isinstance(
                    body["retrieved_chunks"], list
                ):
                    raise ValueError("invalid compare response")
                answer = body["answer"]
                if body["matched"] and not (isinstance(answer, str) and answer.strip()):
                    raise ValueError("matched compare response has no answer")
                if not body["matched"] and answer is not None:
                    raise ValueError("unmatched compare response contains an answer")
                observation = Observation(
                    case_id=case.id,
                    repeat=repeat,
                    phase="uncontrolled",
                    outcome="answered" if body["matched"] else "abstained",
                    answer=answer,
                    retrieved=map_passages(
                        dataset, bindings, case.pack, body["retrieved_chunks"]
                    ),
                    latency_ms={
                        **{
                            k: v
                            for k, v in body["metrics"].items()
                            if k.endswith("_ms")
                        },
                        "wall_time_ms": (time.perf_counter() - start) * 1000,
                    },
                )
                raw.append({"case_id": case.id, "repeat": repeat, "response": body})
            except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
                code = (
                    f"HTTP_{response.status_code}"
                    if response is not None and response.is_error
                    else type(exc).__name__
                )
                # Never persist exception messages, headers, tokens or error
                # bodies from an authenticated service.
                observation = Observation(
                    case_id=case.id,
                    repeat=repeat,
                    phase="uncontrolled",
                    outcome="error",
                    error_code=code,
                    latency_ms={"wall_time_ms": (time.perf_counter() - start) * 1000},
                )
            observations.append(observation)
    return observations, raw


def provenance(
    dataset: Dataset,
    config: RunConfig,
    observations: list[Observation],
    seed: int,
    mode: str,
) -> dict:
    repository = Path(__file__).resolve().parents[2]
    try:
        revision = subprocess.check_output(
            ["git", "rev-parse", "HEAD"],
            cwd=repository,
            stderr=subprocess.DEVNULL,
            text=True,
        ).strip()
        dirty = bool(
            subprocess.check_output(
                ["git", "status", "--porcelain"], cwd=repository, text=True
            ).strip()
        )
    except (subprocess.SubprocessError, FileNotFoundError):
        revision, dirty = None, None
    return {
        "schema_version": "1.0",
        "dataset_sha256": dataset.sha256,
        "corpus_sha256": digest(canonical(dataset.corpus.model_dump())),
        "config_sha256": digest(canonical(config.model_dump())),
        "observations_sha256": digest(
            canonical([x.model_dump() for x in observations])
        ),
        "config": config.model_dump(),
        "mode": mode,
        "random_seed": seed,
        "runner_commit": revision,
        "runner_worktree_dirty": dirty,
        "client_runtime": {
            "python": sys.version.split()[0],
            "os": platform.system(),
            "architecture": platform.machine(),
            "cpu_count": os.cpu_count(),
        },
        "client_dependencies": {
            name: importlib.metadata.version(name)
            for name in ("httpx", "pydantic", "pypdf")
        },
        "model_revisions_verified": False,
        "server_corpus_version_verified": False,
        "peak_memory_bytes": None,
        "timing_note": "Phases are declared; the collector does not clear caches or label the first request cold. Client hardware is not server hardware.",
    }


def write_report(
    output: Path,
    report: dict,
    observations: list[Observation],
    raw: list[dict] | None = None,
) -> None:
    # Refuse to overwrite an experiment, including partially created results.
    output.mkdir(parents=True, exist_ok=False)
    (output / "report.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    )
    (output / "observations.jsonl").write_text(
        "".join(x.model_dump_json() + "\n" for x in observations)
    )
    if raw is not None:
        (output / "raw-responses.jsonl").write_text(
            "".join(json.dumps(x, ensure_ascii=False) + "\n" for x in raw)
        )
    summary = report["summary"]
    lines = [
        "# Portfolio evaluation",
        "",
        f"Status: **{report['status']}**",
        "",
        "This report is not the original course evaluation. Replay/smoke outputs are not application quality measurements.",
        "",
        f"Dataset SHA256: `{report['provenance']['dataset_sha256']}`",
        "",
        "| Metric | Value |",
        "|---|---:|",
    ]
    for key in (
        "expected_calls",
        "successful_calls",
        "errors",
        "retrieval_scorable_calls",
        "mean_recall_at_5",
        "mean_ndcg_at_5",
        "human_judged_answers",
        "correctness_unknown",
        "incorrect_rate_on_known",
        "abstention_precision",
        "abstention_recall_on_successes",
    ):
        value = summary[key]
        lines.append(f"| {key} | {value if value is not None else 'unavailable'} |")
    lines += [
        "",
        "Passage identities must be exact. Unknown ranks, errors and missing calls remain visible in report.json. Missing human judgments produce unavailable semantic/citation metrics, not zero or perfect accuracy.",
        "",
        "Cold/warm timing, every per-case result, manual fact/citation judgments and resource-format breakdowns are in report.json. Inspect coverage and denominators before comparing means.",
    ]
    (output / "report.md").write_text("\n".join(lines) + "\n")
