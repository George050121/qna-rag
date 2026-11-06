from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path

import httpx
import pytest

from eval.portfolio.cli import main
from eval.portfolio.dataset import Dataset
from eval.portfolio.identity import source_identity
from eval.portfolio.preflight import inspect
from eval.portfolio.runner import map_passages, validate_bindings
from eval.portfolio.schema import RunConfig

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def dataset():
    return Dataset(ROOT / "eval/portfolio/datasets/v1")


@pytest.fixture(scope="module")
def config():
    return RunConfig.model_validate_json(
        (ROOT / "eval/portfolio/config.example.json").read_text()
    )


def fixture_api(dataset, config, tweak=None):
    docs = [d for d in dataset.documents.values() if d.pack == "aurora"]
    profile = {
        "id": 10,
        "course_id": 101,
        "name": config.ingestion_profile,
        "embedding_model": config.embedding_model,
        "frozen": True,
        "query_prefix": "",
        "document_prefix": "",
        "max_embed_tokens": 256,
        "chunking": {
            "syllabus": {"kind": "sliding_window", "size": 200, "overlap": 50}
        },
    }
    resources = [
        {
            "id": i,
            "sync_status": "DONE",
            "source_base": doc.id,
            "provided_via": "UPLOAD",
            "last_synced_hash": "opaque-resource-aggregate",
        }
        for i, doc in enumerate(docs, 1)
    ]
    bindings = {"courses": {"aurora": 101}, "documents": {}}
    chunks = {}
    for i, doc in enumerate(docs, 1):
        url = f"https://fixture.invalid/api/files/101/{i}/{doc.id}"
        bindings["documents"][doc.id] = {
            "source_url": url,
            "version_sha256": doc.sha256,
        }
        span = next(s for s in dataset.spans.values() if s.document_id == doc.id)
        chunks[i] = [
            {
                "id": f"chunk-{i}",
                "citation_url": url
                + ("?lines=1-3#L1" if doc.path.endswith(".md") else "#fragment"),
                "text": span.text,
            }
        ]
    seen = []
    counts = {"profiles": 0, "resources": 0}

    def handler(request):
        seen.append(request)
        assert request.method == "GET" and request.url.host == "fixture.invalid"
        path = request.url.path
        if path.endswith("/profiles"):
            key, body = "profiles", [deepcopy(profile)]
        elif path.endswith("/resources"):
            key, body = "resources", deepcopy(resources)
        elif path.endswith("/chunks"):
            key = "chunks"
            body = deepcopy(chunks[int(path.split("/")[-2])])
        else:
            raise AssertionError(f"unexpected endpoint: {path}")
        if key in counts:
            counts[key] += 1
        if tweak:
            replacement = tweak(key, body, counts)
            if replacement is not None:
                return replacement
        return httpx.Response(200, json=body)

    return bindings, httpx.MockTransport(handler), seen


def run_check(dataset, config, tweak=None):
    bindings, transport, seen = fixture_api(dataset, config, tweak)
    result = inspect(
        dataset,
        config,
        bindings,
        "https://fixture.invalid",
        "dummy-not-a-real-token",
        packs=["aurora"],
        transport=transport,
    )
    return result, seen


def test_get_only_preflight_does_not_query_questions_or_approve_labels(dataset, config):
    approved_before = dataset.summary()["human_approved"]
    result, seen = run_check(dataset, config)
    assert result["ready_for_provisional_collection"] is True
    assert result["ready_for_publishable_scoring"] is False
    assert len(result["snapshot"]["catalog"]) == 7
    assert all(x["resource_chunk_slots"] == 1 for x in result["document_coverage"])
    assert all(
        x["server_raw_version_verified"] is False for x in result["document_coverage"]
    )
    assert all(r.method == "GET" and "/compare" not in str(r.url) for r in seen)
    assert dataset.summary()["human_approved"] == approved_before


@pytest.mark.parametrize(
    "field,value,code",
    [
        ("frozen", False, "PROFILE_NOT_FROZEN"),
        ("embedding_model", "other-model", "EMBEDDING_MODEL_MISMATCH"),
        ("course_id", 102, "CROSS_COURSE_PROFILE"),
    ],
)
def test_profile_prerequisites_prevent_collection(dataset, config, field, value, code):
    def change(key, body, counts):
        if key == "profiles":
            body[0][field] = value

    result, seen = run_check(dataset, config, change)
    assert result["ready_for_provisional_collection"] is False
    assert any(e["code"] == code for e in result["errors"])
    assert len(seen) == 1


def test_queued_resource_is_visible(dataset, config):
    def change(key, body, counts):
        if key == "resources":
            body[0]["sync_status"] = "RUNNING"

    result, _ = run_check(dataset, config, change)
    assert any(e["code"] == "RESOURCE_NOT_DONE" for e in result["errors"])
    assert result["ready_for_provisional_collection"] is False


@pytest.mark.parametrize(
    "what,code",
    [
        ("profile", "PROFILE_CHANGED_DURING_PREFLIGHT"),
        ("resource", "RESOURCES_CHANGED_DURING_PREFLIGHT"),
    ],
)
def test_changes_during_inventory_are_detected(dataset, config, what, code):
    def change(key, body, counts):
        if what == "profile" and key == "profiles" and counts[key] == 2:
            body[0]["frozen"] = False
        if what == "resource" and key == "resources" and counts[key] == 2:
            body[0]["last_synced_hash"] = "changed"

    result, _ = run_check(dataset, config, change)
    assert any(e["code"] == code for e in result["errors"])


def test_fingerprint_order_independent_and_content_sensitive(dataset, config):
    base, _ = run_check(dataset, config)

    def reorder(key, body, counts):
        body.reverse()

    reordered, _ = run_check(dataset, config, reorder)
    assert base["catalog_fingerprint_sha256"] == reordered["catalog_fingerprint_sha256"]

    def alter(key, body, counts):
        if key == "chunks":
            body[0]["text"] += " extra window text"

    changed, _ = run_check(dataset, config, alter)
    assert base["catalog_fingerprint_sha256"] != changed["catalog_fingerprint_sha256"]
    assert all(not row["exact_span_ids"] for row in changed["snapshot"]["catalog"])
    assert any(
        row["contained_span_ids_diagnostic_only"]
        for row in changed["snapshot"]["catalog"]
    )


def test_unbound_source_is_not_silently_ignored(dataset, config):
    def change(key, body, counts):
        if key == "chunks":
            body[0]["citation_url"] = "https://other.invalid/private"

    result, seen = run_check(dataset, config, change)
    assert any(e["code"] == "UNBOUND_OR_AMBIGUOUS_SOURCE" for e in result["errors"])
    assert all(r.url.host == "fixture.invalid" for r in seen)


def test_redirect_does_not_receive_auth_and_error_body_not_saved(dataset, config):
    def change(key, body, counts):
        return httpx.Response(
            302,
            headers={"location": "https://other.invalid"},
            text="dummy-not-a-real-token",
        )

    result, seen = run_check(dataset, config, change)
    assert len(seen) == 1
    assert any(e["code"] == "HTTP_302" for e in result["errors"])
    assert "dummy-not-a-real-token" not in json.dumps(result)


def test_no_chunk_text_is_persisted_in_catalog(dataset, config):
    marker = "private-response-marker-for-test-only"

    def change(key, body, counts):
        if key == "chunks":
            body[0]["text"] = marker

    result, _ = run_check(dataset, config, change)
    assert marker not in json.dumps(result)


def test_malformed_success_response_is_a_failure(dataset, config):
    def change(key, body, counts):
        return httpx.Response(200, json={"not": "a-list"})

    result, _ = run_check(dataset, config, change)
    assert any(e["code"] == "INVALID_RESPONSE" for e in result["errors"])


@pytest.mark.parametrize(
    "url",
    [
        "https://x.invalid/api/files/1/2/a.md?lines=1-3#L1",
        "https://x.invalid/api/files/1/2/a.md#L1",
    ],
)
def test_file_line_selection_is_presentation_only(url):
    assert source_identity(url) == "https://x.invalid/api/files/1/2/a.md"


@pytest.mark.parametrize(
    "suffix",
    [
        "?lines=3-1",
        "?lines=0-2",
        "?lines=1-3&token=dummy",
        "?download=1",
        "?lines=1-3&lines=4-5",
    ],
)
def test_other_query_semantics_are_preserved(suffix):
    base = "https://x.invalid/api/files/1/2/a.md"
    assert source_identity(base + suffix) != source_identity(base)


def test_history_course_scope_is_preserved_and_checked(dataset, config):
    assert source_identity(
        "https://x.invalid/student/questions/3?course=101#fragment"
    ).endswith("?course=101")
    bindings, _, _ = fixture_api(dataset, config)
    doc_id = "aurora/accepted-qa.md"
    bindings["documents"][doc_id]["source_url"] = (
        "https://x.invalid/student/questions/3?course=101"
    )
    validate_bindings(dataset, bindings, dataset.cases[:1])
    bindings["documents"][doc_id]["source_url"] = (
        "https://x.invalid/student/questions/3?course=102"
    )
    with pytest.raises(ValueError, match="wrong course scope"):
        validate_bindings(dataset, bindings, dataset.cases[:1])


def test_markdown_citation_maps_to_exact_full_span(dataset, config):
    bindings, _, _ = fixture_api(dataset, config)
    span = next(
        s for s in dataset.spans.values() if s.document_id == "aurora/handbook.md"
    )
    url = bindings["documents"][span.document_id]["source_url"]
    result = map_passages(
        dataset,
        bindings,
        "aurora",
        [
            {
                "text": span.text,
                "source_url": url + "?lines=1-3#L1",
                "similarity_score": 0.5,
            }
        ],
    )
    assert result[0].span_id == span.id


def test_file_binding_rejects_wrong_course(dataset, config):
    bindings, _, _ = fixture_api(dataset, config)
    bindings["documents"]["aurora/handbook.md"]["source_url"] = (
        "https://fixture.invalid/api/files/102/1/a.md"
    )
    with pytest.raises(ValueError, match="wrong course scope"):
        validate_bindings(dataset, bindings, dataset.cases[:1])


def test_chunk_citation_cannot_claim_another_resource(dataset, config):
    def change(key, body, counts):
        if key == "chunks":
            body[0]["citation_url"] = "https://fixture.invalid/api/files/101/999/a.md"

    result, _ = run_check(dataset, config, change)
    assert any(
        e["code"] == "CROSS_COURSE_OR_RESOURCE_CITATION" for e in result["errors"]
    )


def test_cli_refuses_overwrite_before_network(tmp_path):
    output = tmp_path / "existing.json"
    output.write_text("preserve")
    code = main(
        [
            "preflight",
            "--config",
            "missing.json",
            "--bindings",
            "missing.json",
            "--base-url",
            "https://fixture.invalid",
            "--output",
            str(output),
        ]
    )
    assert code == 2 and output.read_text() == "preserve"


def test_cli_exports_preflight_without_label_gate(
    dataset, config, tmp_path, monkeypatch
):
    from eval.portfolio import cli

    bindings, transport, seen = fixture_api(dataset, config)
    path = tmp_path / "bindings.json"
    path.write_text(json.dumps(bindings))
    output = tmp_path / "preflight.json"
    monkeypatch.setenv("QNA_EVAL_TOKEN", "dummy-not-a-real-token")

    def check(*args, **kwargs):
        return inspect(*args, **kwargs, transport=transport)

    monkeypatch.setattr(cli, "inspect", check)
    assert (
        main(
            [
                "preflight",
                "--config",
                str(ROOT / "eval/portfolio/config.example.json"),
                "--bindings",
                str(path),
                "--base-url",
                "https://fixture.invalid",
                "--pack",
                "aurora",
                "--output",
                str(output),
            ]
        )
        == 0
    )
    report = json.loads(output.read_text())
    assert report["kind"] == "read-only-operational-preflight"
    assert report["ready_for_publishable_scoring"] is False
    assert all(r.method == "GET" for r in seen)
