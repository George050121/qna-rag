"""Real clone/re-sync acceptance, including coexistence with a frozen profile.

Opt in with --repository-url=https://github.com/octocat/Spoon-Knife. This
uses real git, HTTP, MySQL, Chroma and Infinity; no service is mocked. Its
fresh course is separate from the frozen evaluation course. Only admin
login is needed, so this test also works with production auth restrictions.
The source need not change: this checks replacement without duplicate
chunks, not whether a third party publishes another commit during a test.
"""

from __future__ import annotations

import json
import re
import time
import uuid
from urllib.parse import urlsplit

import httpx
import pytest

from .conftest import admin_headers

MINILM = "sentence-transformers/all-MiniLM-L6-v2"
TYPES = ("syllabus", "schedule", "repo_markdown", "repo_pdf")


def _profile(name: str) -> dict:
    return {
        "name": name,
        "embedding_model": MINILM,
        "max_embed_tokens": 256,
        "chunking": {
            kind: {"kind": "sliding_window", "size": 200, "overlap": 40}
            for kind in TYPES
        },
    }


def _done(client: httpx.Client, path: str) -> dict:
    deadline = time.monotonic() + 180
    while time.monotonic() < deadline:
        response = client.get(path)
        assert response.status_code == 200, response.text
        resource = response.json()
        if resource["sync_status"] in ("DONE", "FAILED"):
            assert resource["sync_status"] == "DONE", resource["sync_error"]
            return resource
        time.sleep(1)
    pytest.fail("Repository ingestion did not finish in three minutes")


def _chunks(client: httpx.Client, path: str, wait: bool = False) -> list:
    deadline = time.monotonic() + (120 if wait else 1)
    while time.monotonic() < deadline:
        response = client.get(path)
        assert response.status_code == 200, response.text
        rows = response.json()
        if rows or not wait:
            return rows
        time.sleep(1)
    pytest.fail("Profile backfill did not produce repository chunks")


def test_real_clone_resync_preserves_frozen_profile(
    request,
    base_url,
    admin_token,
):
    repo_url = request.config.getoption("--repository-url")
    if not repo_url:
        pytest.skip(
            "Pass --repository-url to opt in to the live network acceptance test"
        )
    assert urlsplit(repo_url).scheme == "https"
    with httpx.Client(
        base_url=base_url,
        headers=admin_headers(admin_token),
        cookies={"file_session": admin_token},
        timeout=30,
    ) as client:
        response = client.post(
            "/api/admin/courses",
            json={
                "name": f"Repository acceptance {uuid.uuid4().hex[:8]}",
                "semester": "Test",
            },
        )
        assert response.status_code == 201, response.text
        course = response.json()["id"]
        root = f"/api/courses/{course}/rag"
        response = client.post(f"{root}/profiles", json=_profile("frozen-copy"))
        assert response.status_code == 201, response.text
        frozen = response.json()["id"]
        response = client.post(
            f"{root}/resources",
            json={
                "resource_type": "REPOSITORY",
                "title": "Acceptance fixture",
                "url": repo_url,
            },
        )
        assert response.status_code == 202, response.text
        resource_id = response.json()["id"]
        resource_path = f"{root}/resources/{resource_id}"
        original = _done(client, resource_path)
        assert original["provided_via"] == "URL"
        assert re.fullmatch(r"[0-9a-f]{40}", original["last_synced_hash"])
        frozen_path = f"{root}/profiles/{frozen}/resources/{resource_id}/chunks"
        initial = _chunks(client, frozen_path)
        assert initial and any(row["rel_path"].endswith(".md") for row in initial)
        for row in initial:
            assert row["text"].strip()
            assert f"/api/files/{course}/{resource_id}/" in row["citation_url"]
        citation = next(row for row in initial if row["rel_path"].endswith(".md"))
        # Use the cookie accepted by normal file links, not a special test endpoint.
        file_response = client.get(citation["citation_url"])
        assert file_response.status_code == 200
        assert 'id="L' in file_response.text

        response = client.patch(
            f"{root}/profiles/{frozen}/freeze", json={"frozen": True}
        )
        assert response.status_code == 200 and response.json()["frozen"]
        assert client.post(f"{resource_path}/resync").status_code == 409

        response = client.post(f"{root}/profiles", json=_profile("active-copy"))
        assert response.status_code == 201, response.text
        active = response.json()["id"]
        active_path = f"{root}/profiles/{active}/resources/{resource_id}/chunks"
        active_before = _chunks(client, active_path, wait=True)
        assert {row["text"] for row in active_before} == {
            row["text"] for row in initial
        }

        response = client.post(f"{resource_path}/resync")
        assert response.status_code == 202, response.text
        current = _done(client, resource_path)
        assert current["id"] == resource_id
        assert current["source_base"] == original["source_base"]
        assert current["last_synced_at"] > original["last_synced_at"]
        assert re.fullmatch(r"[0-9a-f]{40}", current["last_synced_hash"])
        active_after = _chunks(client, active_path)
        assert len(active_after) == len(active_before)
        assert not (
            {row["id"] for row in active_before} & {row["id"] for row in active_after}
        )
        # Ingestion replaces only the active collection; the frozen one is byte-for-byte stable.
        assert _chunks(client, frozen_path) == initial
        profiles = client.get(f"{root}/profiles").json()
        assert (
            next(profile for profile in profiles if profile["id"] == frozen)["frozen"]
            is True
        )
        print(
            json.dumps(
                {
                    "course_id": course,
                    "resource_id": resource_id,
                    "frozen_profile_id": frozen,
                    "active_profile_id": active,
                    "chunks_before": len(active_before),
                    "chunks_after": len(active_after),
                    "frozen_chunks_preserved": len(initial),
                    "original_commit": original["last_synced_hash"],
                    "resynced_commit": current["last_synced_hash"],
                    "original_sync_at": original["last_synced_at"],
                    "resynced_at": current["last_synced_at"],
                },
                sort_keys=True,
            )
        )
