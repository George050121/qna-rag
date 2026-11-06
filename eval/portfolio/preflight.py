"""Read-only operational and mapping checks; never call compare or approve labels.

The existing API cannot enumerate all historical-Q&A chunks or prove per-file
raw versions for uploaded repositories. This report makes those gaps explicit.
"""

from __future__ import annotations

from urllib.parse import urlsplit

import httpx
from pydantic import BaseModel, ConfigDict, Field

from .dataset import Dataset, canonical, digest, normalize
from .identity import file_scope, source_identity
from .runner import validate_bindings
from .schema import RunConfig


class Profile(BaseModel):
    model_config = ConfigDict(extra="ignore", strict=True)
    id: int = Field(gt=0)
    course_id: int = Field(gt=0)
    name: str
    embedding_model: str
    frozen: bool
    query_prefix: str
    document_prefix: str
    max_embed_tokens: int = Field(gt=0)
    chunking: dict


class Resource(BaseModel):
    model_config = ConfigDict(extra="ignore", strict=True)
    id: int = Field(gt=0)
    sync_status: str
    source_base: str
    provided_via: str
    last_synced_hash: str | None


class Chunk(BaseModel):
    model_config = ConfigDict(extra="ignore", strict=True)
    id: str = Field(min_length=1)
    citation_url: str
    text: str


class ReadFailure(Exception):
    def __init__(self, code: str):
        self.code = code


def get_records(client: httpx.Client, url: str, model: type) -> list:
    try:
        response = client.get(url)
        if response.status_code != 200:
            raise ReadFailure(f"HTTP_{response.status_code}")
        rows = response.json()
        if not isinstance(rows, list):
            raise ValueError("expected list")
        return [model.model_validate(row) for row in rows]
    except httpx.HTTPError as exc:
        raise ReadFailure(type(exc).__name__) from None
    except (ValueError, TypeError):
        raise ReadFailure("INVALID_RESPONSE") from None


def inspect(
    dataset: Dataset,
    config: RunConfig,
    bindings: dict,
    base_url: str,
    token: str,
    *,
    packs: list[str] | None = None,
    transport: httpx.BaseTransport | None = None,
) -> dict:
    selected = set(packs or {d.pack for d in dataset.documents.values()})
    if not selected or selected - {d.pack for d in dataset.documents.values()}:
        raise ValueError("unknown or empty course-pack selection")
    validate_bindings(
        dataset, bindings, [c for c in dataset.cases if c.pack in selected]
    )
    if selected - bindings["courses"].keys():
        raise ValueError("selected pack has no course binding")
    parts = urlsplit(base_url)
    if (
        parts.scheme not in {"http", "https"}
        or not parts.netloc
        or parts.username
        or parts.password
        or parts.query
        or parts.fragment
    ):
        raise ValueError("base URL must be HTTP(S) without credentials/query/fragment")
    if not token.strip():
        raise ValueError("QNA_EVAL_TOKEN is required")

    errors: list[dict] = []
    courses = []
    catalog = []
    coverage = []
    with httpx.Client(
        timeout=config.timeout_seconds,
        follow_redirects=False,
        trust_env=False,
        headers={"Authorization": f"Bearer {token}"},
        transport=transport,
    ) as client:
        for pack in sorted(selected):
            course_id = bindings["courses"][pack]
            prefix = f"{base_url.rstrip('/')}/api/courses/{course_id}/rag"
            try:
                profiles = get_records(client, prefix + "/profiles", Profile)
                matching = [p for p in profiles if p.name == config.ingestion_profile]
                if len(matching) != 1:
                    raise ReadFailure("PROFILE_NOT_UNIQUE_OR_MISSING")
                profile = matching[0]
                if profile.course_id != course_id:
                    raise ReadFailure("CROSS_COURSE_PROFILE")
                if not profile.frozen:
                    raise ReadFailure("PROFILE_NOT_FROZEN")
                if profile.embedding_model != config.embedding_model:
                    raise ReadFailure("EMBEDDING_MODEL_MISMATCH")
                resources = get_records(client, prefix + "/resources", Resource)
                if len({r.id for r in resources}) != len(resources):
                    raise ReadFailure("DUPLICATE_RESOURCE_ID")
                courses.append(
                    {
                        "pack": pack,
                        "course_id": course_id,
                        "profile": profile.model_dump(),
                    }
                )
                chunk_ids = set()
                for resource in sorted(resources, key=lambda r: r.id):
                    if resource.sync_status != "DONE":
                        errors.append(
                            {
                                "pack": pack,
                                "resource_id": resource.id,
                                "code": "RESOURCE_NOT_DONE",
                            }
                        )
                    try:
                        chunks = get_records(
                            client,
                            f"{prefix}/profiles/{profile.id}/resources/{resource.id}/chunks",
                            Chunk,
                        )
                        for chunk in sorted(chunks, key=lambda c: c.id):
                            if chunk.id in chunk_ids:
                                raise ReadFailure("DUPLICATE_CHUNK_ID")
                            chunk_ids.add(chunk.id)
                            try:
                                identity = source_identity(chunk.citation_url)
                            except ValueError:
                                raise ReadFailure("INVALID_CITATION_URL") from None
                            scope = file_scope(chunk.citation_url)
                            if scope and scope != (course_id, resource.id):
                                raise ReadFailure("CROSS_COURSE_OR_RESOURCE_CITATION")
                            documents = [
                                d
                                for d in dataset.documents.values()
                                if d.pack == pack
                                and d.id in bindings["documents"]
                                and source_identity(
                                    bindings["documents"][d.id]["source_url"]
                                )
                                == identity
                            ]
                            if len(documents) != 1:
                                errors.append(
                                    {
                                        "pack": pack,
                                        "resource_id": resource.id,
                                        "code": "UNBOUND_OR_AMBIGUOUS_SOURCE",
                                    }
                                )
                            doc = documents[0] if len(documents) == 1 else None
                            spans = [
                                s
                                for s in dataset.spans.values()
                                if doc
                                and s.document_id == doc.id
                                and normalize(s.text) == normalize(chunk.text)
                            ]
                            # Subspan containment is diagnostic only. Never use
                            # it as a passage identity or relevance assignment.
                            contained = [
                                s.id
                                for s in dataset.spans.values()
                                if doc
                                and s.document_id == doc.id
                                and normalize(s.text) in normalize(chunk.text)
                            ]
                            catalog.append(
                                {
                                    "pack": pack,
                                    "course_id": course_id,
                                    "profile_id": profile.id,
                                    "resource_id": resource.id,
                                    "chunk_id": chunk.id,
                                    "document_id": doc.id if doc else None,
                                    "source_identity_sha256": digest(identity.encode()),
                                    "text_sha256": digest(chunk.text.encode()),
                                    "exact_span_ids": sorted(s.id for s in spans),
                                    "contained_span_ids_diagnostic_only": sorted(
                                        contained
                                    ),
                                }
                            )
                    except ReadFailure as exc:
                        errors.append(
                            {"pack": pack, "resource_id": resource.id, "code": exc.code}
                        )
                # Catch visible changes during the sequence of GETs. This is
                # a consistency check, not a transactional snapshot guarantee.
                after_profiles = get_records(client, prefix + "/profiles", Profile)
                after = [p for p in after_profiles if p.id == profile.id]
                if len(after) != 1 or after[0].model_dump() != profile.model_dump():
                    raise ReadFailure("PROFILE_CHANGED_DURING_PREFLIGHT")
                after_resources = get_records(client, prefix + "/resources", Resource)
                before_rows = sorted(
                    (r.model_dump() for r in resources), key=lambda r: r["id"]
                )
                after_rows = sorted(
                    (r.model_dump() for r in after_resources), key=lambda r: r["id"]
                )
                if before_rows != after_rows:
                    raise ReadFailure("RESOURCES_CHANGED_DURING_PREFLIGHT")
            except ReadFailure as exc:
                errors.append({"pack": pack, "code": exc.code})

    for doc in dataset.documents.values():
        if doc.pack not in selected:
            continue
        rows = [row for row in catalog if row["document_id"] == doc.id]
        mapped = {
            s
            for row in rows
            for s in row["exact_span_ids"]
            if len(row["exact_span_ids"]) == 1
        }
        coverage.append(
            {
                "document_id": doc.id,
                "declared_version_sha256": doc.sha256,
                "server_raw_version_verified": False,
                "bound": doc.id in bindings["documents"],
                "resource_chunk_slots": len(rows),
                "unique_exactly_mapped_spans": len(mapped),
                "expected_spans": sum(
                    s.document_id == doc.id for s in dataset.spans.values()
                ),
            }
        )
        if doc.id not in bindings["documents"]:
            errors.append(
                {
                    "pack": doc.pack,
                    "document_id": doc.id,
                    "code": "MISSING_DOCUMENT_BINDING",
                }
            )
        elif not rows:
            errors.append(
                {
                    "pack": doc.pack,
                    "document_id": doc.id,
                    "code": "NO_RESOURCE_CHUNKS_FOR_DOCUMENT",
                }
            )
    catalog.sort(key=lambda r: (r["pack"], r["resource_id"], r["chunk_id"]))
    snapshot = {"courses": courses, "catalog": catalog}
    return {
        "schema_version": "1.0",
        "kind": "read-only-operational-preflight",
        "ready_for_provisional_collection": not errors,
        "ready_for_publishable_scoring": False,
        "dataset_sha256": dataset.sha256,
        "corpus_sha256": digest(canonical(dataset.corpus.model_dump())),
        "config_sha256": digest(canonical(config.model_dump())),
        "bindings_sha256": digest(canonical(bindings)),
        "catalog_fingerprint_sha256": digest(canonical(snapshot)),
        "snapshot": snapshot,
        "document_coverage": coverage,
        "errors": errors,
        "limitations": [
            "No questions were queried; these checks do not measure quality or approve labels.",
            "Catalog enumerates resource chunks only; the current API does not enumerate all historical-Q&A windows.",
            "Document hashes in bindings are operator declarations; raw stored file versions are not verified.",
            "Frozen/profile/resource flags are checked twice, not read transactionally; ABA/concurrent chunk replacement is not excluded.",
            "The fingerprint covers IDs/text hashes, not vectors, model weights or exact citation/browser highlights.",
            "Contained spans are diagnostic only; sliding-window mapping gaps still need an explicit versioned alignment design.",
        ],
    }
