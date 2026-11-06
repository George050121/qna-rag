from __future__ import annotations

import json
import math
import shutil
from copy import deepcopy
from pathlib import Path

import httpx
import pytest
from pydantic import ValidationError

from eval.portfolio.cli import main
from eval.portfolio.dataset import Dataset, digest
from eval.portfolio.metrics import percentile, retrieval, score
from eval.portfolio.runner import collect, map_passages, plan, write_report
from eval.portfolio.schema import (
    Evidence,
    Judgment,
    Observation,
    RankedPassage,
    Review,
    RunConfig,
)

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "eval/portfolio/datasets/v1"
CONFIG = ROOT / "eval/portfolio/config.example.json"


@pytest.fixture(scope="module")
def dataset():
    return Dataset(DATA)


@pytest.fixture
def copied(tmp_path):
    path = tmp_path / "dataset"
    shutil.copytree(DATA, path)
    return path


def case(dataset, case_id="aurora-01"):
    return next(c for c in dataset.cases if c.id == case_id)


def obs(
    case_id="aurora-01",
    *,
    ids=(),
    outcome="answered",
    phase="replay",
    answer=None,
    latency=None,
):
    return Observation(
        case_id=case_id,
        phase=phase,
        outcome=outcome,
        answer=answer
        if answer is not None
        else ("Fixture answer" if outcome == "answered" else None),
        retrieved=[RankedPassage(span_id=i) for i in ids],
        latency_ms=latency or {},
        error_code="TIMEOUT" if outcome == "error" else None,
    )


def mutate(root, filename, change):
    path = root / filename
    value = (
        [json.loads(s) for s in path.read_text().splitlines()]
        if filename.endswith("jsonl")
        else json.loads(path.read_text())
    )
    change(value)
    path.write_text(
        "".join(json.dumps(r) + "\n" for r in value)
        if filename.endswith("jsonl")
        else json.dumps(value)
    )


def test_dataset_release_counts(dataset):
    s = dataset.summary()
    assert s["cases"] == 120 and s["splits"] == {"dev": 60, "test": 60}
    assert s["unanswerable"] == 30 and s["adversarial_or_conflicting"] == 15
    assert set(s["formats"]) == {"pdf", "html", "markdown", "historical_qa"}


def test_one_unreviewed_label_prevents_freeze(copied):
    mutate(
        copied, "cases.jsonl", lambda rows: rows[0].update(review={"status": "draft"})
    )
    with pytest.raises(ValueError, match="human label review"):
        Dataset(copied).check_release_requirements()


def test_source_tamper(copied):
    path = copied / "packs/aurora/handbook.md"
    path.write_text(path.read_text() + "\nEdited after labeling.\n")
    with pytest.raises(ValueError, match="source hash mismatch"):
        Dataset(copied)


@pytest.mark.parametrize(
    "kind,pattern",
    [
        ("path", "escapes dataset"),
        ("quote", "absent from source"),
        ("page", "declared page"),
    ],
)
def test_source_identity_and_location(copied, kind, pattern):
    def change(data):
        if kind == "path":
            data["documents"][0]["path"] = "../outside.html"
        elif kind == "quote":
            data["spans"][0]["text"] = "Fabricated evidence."
        else:
            next(s for s in data["spans"] if s["document_id"].endswith("lab.pdf"))[
                "locator"
            ] = "page:2"

    mutate(copied, "corpus.json", change)
    with pytest.raises(ValueError, match=pattern):
        Dataset(copied)


@pytest.mark.parametrize(
    "kind,pattern",
    [("split", "group crosses splits"), ("pack", "crosses course packs")],
)
def test_case_boundaries(copied, kind, pattern):
    def change(rows):
        rows[20].update(split="test") if kind == "split" else rows[0].update(
            pack="harbor"
        )

    mutate(copied, "cases.jsonl", change)
    with pytest.raises(ValueError, match=pattern):
        Dataset(copied)


@pytest.mark.parametrize("stamp", [None, "not-a-date", "2026-11-06T12:00:00"])
def test_review_needs_attribution_and_timestamp(stamp):
    with pytest.raises(ValidationError):
        Review(status="approved", reviewer="test-fixture-only", reviewed_at=stamp)


def test_freeze_detects_changed_labels(copied):
    (copied / "dataset.lock.json").unlink(missing_ok=True)
    initial = Dataset(copied)
    subjects = {c.id: initial.review_digest(c) for c in initial.cases}

    def approve(rows):
        # Only temporary test data is approved, never the committed dataset.
        for row in rows:
            row["review"] = {
                "status": "approved",
                "reviewer": "test-fixture-only",
                "reviewed_at": "2026-11-06T12:00:00Z",
                "subject_sha256": subjects[row["id"]],
            }

    mutate(copied, "cases.jsonl", approve)
    d = Dataset(copied)
    d.freeze("test-fixture-only")
    assert d.require_frozen()["dataset_sha256"] == d.sha256
    with pytest.raises(FileExistsError):
        d.freeze("test-fixture-only")
    mutate(
        copied,
        "cases.jsonl",
        lambda rows: rows[0].update(question=rows[0]["question"] + " Clarify."),
    )
    with pytest.raises(ValueError, match="label review is stale"):
        Dataset(copied).require_frozen()


def test_recall_all_evidence_and_duplicates_keep_rank(dataset):
    c = case(dataset).model_copy(deep=True)
    other = case(dataset, "aurora-02").evidence[0].span_id
    first = c.evidence[0].span_id
    c.evidence.append(Evidence(span_id=other, grade=1))
    m = retrieval(c, obs(ids=[first, first, other]), dataset)
    assert m["recall_at_5"] == 1
    assert m["ndcg_at_5"] == pytest.approx(
        (3 + 1 / math.log2(4)) / (3 + 1 / math.log2(3))
    )


def test_rank_six_not_counted(dataset):
    c = case(dataset)
    wrong = case(dataset, "aurora-02").evidence[0].span_id
    m = retrieval(c, obs(ids=[wrong] * 5 + [c.evidence[0].span_id]), dataset)
    assert m["recall_at_5"] == m["ndcg_at_5"] == 0


def test_unmapped_not_a_miss_and_unanswerable_not_a_retrieval_case(dataset):
    m = retrieval(case(dataset), obs(ids=[None]), dataset)
    assert m["unmapped_slots"] == 1 and m["recall_at_5"] is None
    assert (
        retrieval(
            case(dataset, "aurora-31"), obs("aurora-31", outcome="abstained"), dataset
        )["recall_at_5"]
        is None
    )


def test_missing_and_error_not_successful_abstentions(dataset):
    r = score(
        dataset,
        [case(dataset, "aurora-31"), case(dataset, "aurora-32")],
        [obs("aurora-31", outcome="error")],
        repeats=1,
    )
    assert r["summary"]["expected_calls"] == r["summary"]["errors"] == 2
    assert r["summary"]["abstention_precision"] is None
    assert r["summary"]["abstention_recall_on_successes"] is None
    assert r["cases"][1]["observation"]["error_code"] == "MISSING_OBSERVATION"


def test_duplicate_observations_rejected(dataset):
    with pytest.raises(ValueError, match="duplicate observation"):
        score(dataset, [case(dataset)], [obs(), obs()], repeats=1)


def test_no_semantic_scores_without_judgment(dataset):
    r = score(
        dataset,
        [case(dataset), case(dataset, "aurora-31")],
        [obs(), obs("aurora-31", answer="No supported answer.")],
        repeats=1,
    )
    assert r["summary"]["correctness_unknown"] == 2
    assert r["summary"]["incorrect_rate_on_known"] is None
    assert r["summary"]["citation_judgments"]["citation_exact_span"]["rate"] is None


def test_judgment_binds_exact_answer_and_all_facts(dataset):
    c, o = case(dataset), obs()
    j = Judgment(
        case_id=c.id,
        dataset_sha256=dataset.sha256,
        repeat=1,
        answer_sha256=digest(o.answer.encode()),
        review=Review(
            status="approved",
            reviewer="test-fixture-only",
            reviewed_at="2026-11-06T12:00:00Z",
        ),
        facts={f.id: True for f in c.expected_facts},
        all_claims_supported=True,
        citation_exact_span=False,
    )
    r = score(dataset, [c], [o], repeats=1, judgments=[j])
    assert r["cases"][0]["correct"] is True
    assert r["summary"]["expected_fact_judgments"]["recall"] == 1
    assert r["summary"]["citation_judgments"]["citation_exact_span"] == {
        "n": 1,
        "passed": 0,
        "rate": 0,
    }
    with pytest.raises(ValueError, match="stale answer judgment"):
        score(dataset, [c], [obs(answer="Changed")], repeats=1, judgments=[j])
    j.dataset_sha256 = "0" * 64
    with pytest.raises(ValueError, match="stale dataset judgment"):
        score(dataset, [c], [o], repeats=1, judgments=[j])
    j.dataset_sha256 = dataset.sha256
    j.facts = {}
    with pytest.raises(ValueError, match="every expected fact"):
        score(dataset, [c], [o], repeats=1, judgments=[j])


def test_latency_phases_and_interpolation(dataset):
    r = score(
        dataset,
        [case(dataset), case(dataset, "aurora-02")],
        [
            obs(phase="cold", latency={"wall_time_ms": 100.0}),
            obs("aurora-02", phase="warm", latency={"wall_time_ms": 10.0}),
        ],
        repeats=1,
    )
    assert (
        r["summary"]["latency_by_declared_phase"]["warm"]["wall_time_ms"]["p95_ms"]
        == 10
    )
    assert percentile([10.0, 20.0], 0.95) == pytest.approx(19.5)
    assert percentile([], 0.95) is None


@pytest.mark.parametrize("value", [-1.0, float("nan"), float("inf")])
def test_invalid_timings(value):
    with pytest.raises(ValidationError):
        obs(latency={"wall_time_ms": value})


def test_forged_span_and_cross_course_retrieval(dataset):
    c = case(dataset)
    o = obs(ids=[c.evidence[0].span_id])
    o.retrieved[0].text = "Invented policy."
    with pytest.raises(ValueError, match="span text mismatch"):
        score(dataset, [c], [o], repeats=1)
    with pytest.raises(ValueError, match="crossed course boundary"):
        score(
            dataset,
            [c],
            [obs(ids=[case(dataset, "harbor-01").evidence[0].span_id])],
            repeats=1,
        )


def binding(dataset):
    return {
        "courses": {"aurora": 101},
        "documents": {
            d.id: {
                "source_url": f"https://fixture.invalid/{d.id}",
                "version_sha256": d.sha256,
            }
            for d in dataset.documents.values()
            if d.pack == "aurora"
        },
    }


def test_mapping_exact_and_ambiguous_identity(dataset):
    d = deepcopy(dataset)
    s = d.corpus.spans[0]
    chunks = [
        {
            "text": s.text,
            "source_url": binding(d)["documents"][s.document_id]["source_url"]
            + "#fragment",
            "similarity_score": 0.6,
        }
    ]
    assert map_passages(d, binding(d), "aurora", chunks)[0].span_id == s.id
    chunks[0]["text"] += " extra window context"
    assert map_passages(d, binding(d), "aurora", chunks)[0].span_id is None
    chunks[0]["text"] = s.text
    d.spans["duplicate"] = s.model_copy(update={"id": "duplicate"})
    assert map_passages(d, binding(d), "aurora", chunks)[0].span_id is None


def test_http_redirect_is_not_followed_and_later_calls_continue(dataset):
    requests = []

    def handler(request):
        requests.append(str(request.url))
        if len(requests) == 1:
            return httpx.Response(
                302, headers={"location": "https://other.invalid/leak"}
            )
        return httpx.Response(
            200,
            json={
                "matched": False,
                "answer": None,
                "retrieved_chunks": [],
                "metrics": {},
            },
        )

    result, raw = collect(
        dataset,
        [case(dataset, "aurora-31"), case(dataset, "aurora-32")],
        RunConfig.model_validate_json(CONFIG.read_text()),
        binding(dataset),
        "https://fixture.invalid",
        repeats=1,
        seed=1,
        token="dummy-not-a-real-token",
        transport=httpx.MockTransport(handler),
    )
    assert len(requests) == 2 and all("other.invalid" not in x for x in requests)
    assert [o.outcome for o in result] == ["error", "abstained"]
    assert len(raw) == 1 and all(o.phase == "uncontrolled" for o in result)


def test_auth_and_error_body_not_persisted(dataset):
    token = "dummy-not-a-real-token"

    def handler(request):
        assert request.headers["Authorization"] == f"Bearer {token}"
        return httpx.Response(401, json={"debug": token})

    result, raw = collect(
        dataset,
        [case(dataset)],
        RunConfig.model_validate_json(CONFIG.read_text()),
        binding(dataset),
        "https://fixture.invalid",
        repeats=1,
        seed=1,
        token=token,
        transport=httpx.MockTransport(handler),
    )
    assert result[0].error_code == "HTTP_401" and raw == []
    assert token not in result[0].model_dump_json()


@pytest.mark.parametrize("metrics", [None, [], "invalid"])
def test_malformed_compare_response_is_a_visible_call_failure(dataset, metrics):
    def handler(request):
        return httpx.Response(
            200,
            json={
                "matched": False,
                "answer": None,
                "retrieved_chunks": [],
                "metrics": metrics,
            },
        )

    result, raw = collect(
        dataset,
        [case(dataset)],
        RunConfig.model_validate_json(CONFIG.read_text()),
        binding(dataset),
        "https://fixture.invalid",
        repeats=1,
        seed=1,
        token="dummy-not-a-real-token",
        transport=httpx.MockTransport(handler),
    )
    assert result[0].outcome == "error" and raw == []


def test_plan_deterministic_complete_repeats(dataset):
    a = [(c.id, r) for c, r in plan(dataset.cases[:10], 2, 639)]
    assert a == [(c.id, r) for c, r in plan(dataset.cases[:10], 2, 639)]
    assert len(a) == len(set(a)) == 20
    assert [x[0] for x in a[:10]] != [x[0] for x in a[10:]]


def test_cli_smoke_not_quality_claim(tmp_path):
    args = [
        "score",
        "--config",
        str(CONFIG),
        "--allow-draft",
        "--responses",
        str(ROOT / "eval/portfolio/fixtures/smoke-responses.jsonl"),
        "--output",
        str(tmp_path / "run"),
    ]
    for i in ("01", "02", "31", "32"):
        args.extend(["--case", f"aurora-{i}"])
    assert main(args) == 0
    r = json.loads((tmp_path / "run/report.json").read_text())
    assert r["publishable_quality_claim"] is False
    assert r["provenance"]["mode"] == "replay"
    assert r["summary"]["correctness_unknown"] == 3
    assert r["summary"]["mean_recall_at_5"] == 0.5
    assert main(args) == 2


def test_cli_requires_freeze_and_protects_draft_test_split(tmp_path, copied):
    (copied / "dataset.lock.json").unlink(missing_ok=True)
    args = [
        "--dataset",
        str(copied),
        "score",
        "--config",
        str(CONFIG),
        "--responses",
        str(ROOT / "eval/portfolio/fixtures/smoke-responses.jsonl"),
        "--output",
        str(tmp_path / "run"),
    ]
    assert main(args) == 2
    assert main(args + ["--allow-draft", "--split", "test"]) == 2
    assert not (tmp_path / "run").exists()


def test_reports_not_overwritten(tmp_path):
    with pytest.raises(FileExistsError):
        write_report(tmp_path, {}, [])
