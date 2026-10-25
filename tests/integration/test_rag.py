"""
Integration tests for ingestion profiles, the upload fallback, citation file
links and POST /rag/compare (T7; docs/design-rag.md C.4, D.5, D.6).

Each test gets a fresh course (the `course_id` fixture). Uploading needs the
`infinity-minilm` service and /rag/compare's generation needs Ollama with
qwen2.5:1.5b; tests that need them skip, with the reason, when they're down.
"""

from __future__ import annotations

import io
import time
import uuid
import zipfile
from pathlib import Path

import httpx
import pytest

from .conftest import admin_headers, login_as_netid

SAMPLE = Path(__file__).resolve().parents[2] / "eval" / "sample_data"
MINILM = "sentence-transformers/all-MiniLM-L6-v2"
GUARDRAIL = (
    "Only use the information provided in the tagged context to answer questions. "
    "If the context does not contain enough information to answer, say so rather "
    "than guessing."
)
WINDOW = {"kind": "sliding_window", "size": 200, "overlap": 40}


def _profile_body(name: str = "sliding-window", **chunking) -> dict:
    types = ("syllabus", "schedule", "repo_markdown", "repo_pdf")
    return {
        "name": name,
        "embedding_model": MINILM,
        "max_embed_tokens": 256,
        "chunking": {t: chunking.get(t, WINDOW) for t in types},
    }


def _repo_zip() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for path in (SAMPLE / "repo").rglob("*"):
            if path.is_file():
                zf.write(path, f"repo/{path.relative_to(SAMPLE / 'repo')}")
    return buf.getvalue()


def _wait_done(base_url: str, course_id: int, resource_id: int, headers: dict) -> dict:
    for _ in range(90):
        r = httpx.get(
            f"{base_url}/api/courses/{course_id}/rag/resources/{resource_id}",
            headers=headers,
            timeout=10.0,
        )
        if r.json()["sync_status"] in ("DONE", "FAILED"):
            return r.json()
        time.sleep(2)
    pytest.fail("Ingestion did not finish in 3 minutes")


@pytest.fixture()
def staff(base_url, admin_token, course_id) -> dict:
    return admin_headers(login_as_netid(base_url, admin_token, course_id, "STAFF"))


@pytest.fixture()
def profile(base_url, course_id, staff) -> dict:
    r = httpx.post(
        f"{base_url}/api/courses/{course_id}/rag/profiles",
        json=_profile_body(),
        headers=staff,
        timeout=10.0,
    )
    assert r.status_code == 201, r.text
    return r.json()


@pytest.fixture()
def ingested(base_url, course_id, staff, profile) -> dict:
    """The sample syllabus and repository, uploaded as T6 does."""
    uploads = [
        (
            "syllabus.html",
            (SAMPLE / "web" / "syllabus.html").read_bytes(),
            "SYLLABUS",
            "eval/sample_data/web/syllabus.html",
        ),
        ("repo.zip", _repo_zip(), "REPOSITORY", "eval/sample_data/repo"),
    ]
    resources = {}
    for name, data, kind, base in uploads:
        r = httpx.post(
            f"{base_url}/api/courses/{course_id}/rag/resources/upload",
            files={"file": (name, data)},
            data={"resource_type": kind, "source_base": base, "title": name},
            headers=staff,
            timeout=60.0,
        )
        assert r.status_code == 202, r.text
        done = _wait_done(base_url, course_id, r.json()["id"], staff)
        if done["sync_status"] == "FAILED" and "Infinity" in (done["sync_error"] or ""):
            pytest.skip(f"infinity-minilm is not running: {done['sync_error']}")
        assert done["sync_status"] == "DONE", done["sync_error"]
        resources[kind] = done
    return resources


def _compare(base_url, course_id, headers, **overrides) -> httpx.Response:
    body = {
        "question": "How many slip days does each student get?",
        "ingestion_profile": "sliding-window",
        "similarity_threshold": 0.45,
        "system_prompt": GUARDRAIL,
        "generation_model": "qwen2.5:1.5b",
    } | overrides
    return httpx.post(
        f"{base_url}/api/courses/{course_id}/rag/compare",
        json=body,
        headers=headers,
        timeout=180.0,
    )


# ---------------------------------------------------------------------------
# Profiles (D.5)
# ---------------------------------------------------------------------------


class TestProfiles:
    def test_staff_create_and_duplicate_names_conflict(self, base_url, course_id, staff, profile):
        assert profile["collection_name"] == f"c{course_id}-p{profile['id']}"
        r = httpx.post(
            f"{base_url}/api/courses/{course_id}/rag/profiles",
            json=_profile_body(),
            headers=staff,
            timeout=10.0,
        )
        assert r.status_code == 409

    def test_sizes_must_fit_the_model(self, base_url, course_id, staff):
        too_big = WINDOW | {"size": 255}
        r = httpx.post(
            f"{base_url}/api/courses/{course_id}/rag/profiles",
            json=_profile_body("too-big", syllabus=too_big),
            headers=staff,
            timeout=10.0,
        )
        assert r.status_code == 422
        assert "254" in r.json()["message"]

    def test_semantic_fallback_is_accepted(self, base_url, course_id, staff):
        semantic = {
            "kind": "semantic",
            "similarity_threshold": 0.25,
            "max_size": 200,
            "overflow": {"size": 200, "overlap": 40},
        }
        r = httpx.post(
            f"{base_url}/api/courses/{course_id}/rag/profiles",
            json=_profile_body("type-tailored", syllabus=semantic),
            headers=staff,
            timeout=10.0,
        )
        assert r.status_code == 201, r.text
        assert r.json()["chunking"]["syllabus"]["kind"] == "semantic"

    def test_students_cannot_manage_profiles(self, base_url, course_id, student_token):
        r = httpx.post(
            f"{base_url}/api/courses/{course_id}/rag/profiles",
            json=_profile_body(),
            headers=admin_headers(student_token),
            timeout=10.0,
        )
        assert r.status_code == 403


# ---------------------------------------------------------------------------
# Upload fallback and citation links (C.4)
# ---------------------------------------------------------------------------


class TestUploads:
    def test_preview_lists_every_link_path(self, base_url, course_id, staff, profile):
        r = httpx.post(
            f"{base_url}/api/courses/{course_id}/rag/resources/upload/preview",
            files={"file": ("repo.zip", _repo_zip())},
            data={"resource_type": "REPOSITORY", "source_base": "eval/sample_data/repo"},
            headers=staff,
            timeout=30.0,
        )
        assert r.status_code == 200, r.text
        paths = {f["link_path"] for f in r.json()["files"]}
        assert "eval/sample_data/repo/lecture-10/slides.pdf" in paths
        assert "eval/sample_data/repo/p2-buzzer/docs/realtime.md" in paths

    def test_bad_source_base_is_refused(self, base_url, course_id, staff, profile):
        r = httpx.post(
            f"{base_url}/api/courses/{course_id}/rag/resources/upload/preview",
            files={"file": ("repo.zip", _repo_zip())},
            data={"resource_type": "REPOSITORY", "source_base": "../etc"},
            headers=staff,
            timeout=30.0,
        )
        assert r.status_code == 422

    def test_links_contain_the_expected_sources(self, base_url, course_id, staff, profile, ingested):
        urls = []
        for resource in ingested.values():
            r = httpx.get(
                f"{base_url}/api/courses/{course_id}/rag/profiles/{profile['id']}"
                f"/resources/{resource['id']}/chunks",
                headers=staff,
                timeout=30.0,
            )
            urls += [c["citation_url"] for c in r.json()]
        for expected in (
            "eval/sample_data/web/syllabus.html",
            "eval/sample_data/repo/lecture-10/slides.pdf",
            "eval/sample_data/repo/p1-side-scroller/instructions.md",
            "eval/sample_data/repo/p2-buzzer/docs/realtime.md",
        ):
            assert any(expected in u for u in urls), expected

    def test_file_links_need_the_cookie_and_course_access(
        self, base_url, admin_token, course_id, ingested
    ):
        repo = ingested["REPOSITORY"]
        path = f"/api/files/{course_id}/{repo['id']}/eval/sample_data/repo/p2-buzzer/instructions.md"

        assert httpx.get(base_url + path, timeout=10.0).status_code == 401

        # A member, signed in through the browser flow, so the client keeps
        # the file_session cookie (Path=/api/files).
        with httpx.Client(base_url=base_url, timeout=10.0) as browser:
            netid = f"test-student-{uuid.uuid4().hex[:8]}"
            temp = browser.post("/api/auth/login", json={"netid": netid}).json()["temp_token"]
            browser.post("/api/auth/exchange-temp", headers={"Authorization": f"Bearer {temp}"})
            assert browser.get(path).status_code == 404  # signed in, not in the course

            users = httpx.get(
                f"{base_url}/api/admin/users", headers=admin_headers(admin_token), timeout=10.0
            ).json()
            user = next(u for u in users if u["netid"] == netid)
            httpx.post(
                f"{base_url}/api/admin/users/{user['id']}/course-access",
                json={"course_id": course_id, "role": "STUDENT"},
                headers=admin_headers(admin_token),
                timeout=10.0,
            )
            r = browser.get(path, params={"lines": "1-3"})
            assert r.status_code == 200
            assert r.headers["content-security-policy"] == "sandbox"
            assert 'id="L1" class="hit"' in r.text


# ---------------------------------------------------------------------------
# POST /rag/compare (D.6)
# ---------------------------------------------------------------------------


class TestCompare:
    def test_unknown_profile_is_404(self, base_url, course_id, staff, profile):
        r = _compare(base_url, course_id, staff, ingestion_profile="no-such-profile")
        assert r.status_code == 404

    def test_unknown_fields_and_bad_threshold_are_422(self, base_url, course_id, staff, profile):
        assert _compare(base_url, course_id, staff, extra="x").status_code == 422
        assert _compare(base_url, course_id, staff, similarity_threshold=1.5).status_code == 422

    def test_students_cannot_compare(self, base_url, course_id, student_token, profile):
        r = _compare(base_url, course_id, admin_headers(student_token))
        assert r.status_code == 403

    def test_model_not_pulled_is_422_never_a_fallback(self, base_url, course_id, staff, profile):
        r = _compare(base_url, course_id, staff, generation_model="not-a-model:0b")
        if r.status_code == 503:
            pytest.skip(f"Ollama is not running: {r.json()['message']}")
        assert r.status_code == 422
        assert r.json()["error"] == "MODEL_NOT_AVAILABLE"

    def test_matched_question_answers_with_citations(self, base_url, course_id, staff, ingested):
        r = _compare(base_url, course_id, staff)
        if r.status_code in (422, 503):
            pytest.skip(f"Ollama or qwen2.5:1.5b unavailable: {r.json()['message']}")
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["matched"] is True
        assert body["answer"]
        assert any(
            "eval/sample_data/web/syllabus.html" in c["source_url"]
            for c in body["retrieved_chunks"]
        )
        assert all(c["similarity_score"] >= 0.45 for c in body["retrieved_chunks"])
        for key in ("embedding_time_ms", "retrieval_time_ms", "generation_time_ms", "cpu_percent"):
            assert isinstance(body["metrics"][key], (int, float)), key

    def test_unmatched_question_has_no_answer_and_numeric_metrics(
        self, base_url, course_id, staff, ingested
    ):
        r = _compare(base_url, course_id, staff, question="What's the best pizza topping?")
        if r.status_code in (422, 503):
            pytest.skip(f"Ollama or qwen2.5:1.5b unavailable: {r.json()['message']}")
        body = r.json()
        assert body["matched"] is False
        assert body["answer"] is None
        assert body["retrieved_chunks"] == []
        # Never null: the harness's summary would crash on sum() (D.3).
        assert body["metrics"]["generation_time_ms"] == 0
        assert isinstance(body["metrics"]["cpu_percent"], (int, float))

    def test_compare_writes_nothing(self, base_url, course_id, staff, profile, ingested):
        """A dry run: no Question or Post, and no chunk added or removed (T6)."""

        def snapshot():
            questions = httpx.get(
                f"{base_url}/api/courses/{course_id}/questions", headers=staff, timeout=10.0
            ).json()
            chunks = sum(
                len(
                    httpx.get(
                        f"{base_url}/api/courses/{course_id}/rag/profiles/{profile['id']}"
                        f"/resources/{res['id']}/chunks",
                        headers=staff,
                        timeout=30.0,
                    ).json()
                )
                for res in ingested.values()
            )
            return len(questions), chunks

        before = snapshot()
        for question in ("How many slip days do I get?", "What's the best pizza topping?"):
            r = _compare(base_url, course_id, staff, question=question)
            if r.status_code in (422, 503):
                pytest.skip(f"Ollama or qwen2.5:1.5b unavailable: {r.json()['message']}")
        assert snapshot() == before


# ---------------------------------------------------------------------------
# Repository URLs and re-sync (T4; C.4, C.6)
# ---------------------------------------------------------------------------


class TestResync:
    def test_uploads_are_updated_by_uploading_not_resync(
        self, base_url, course_id, staff, ingested
    ):
        resource = ingested["SYLLABUS"]
        r = httpx.post(
            f"{base_url}/api/courses/{course_id}/rag/resources/{resource['id']}/resync",
            headers=staff,
            timeout=10.0,
        )
        assert r.status_code == 409

    def test_unknown_resource_is_404(self, base_url, course_id, staff, profile):
        r = httpx.post(
            f"{base_url}/api/courses/{course_id}/rag/resources/999999/resync",
            headers=staff,
            timeout=10.0,
        )
        assert r.status_code == 404

    @pytest.mark.parametrize(
        "url",
        [
            "http://git.doit.wisc.edu/group/project",  # must be https
            "https://oauth2:secret@git.doit.wisc.edu/group/project",  # no credentials in URLs
        ],
    )
    def test_bad_repository_urls_are_422(self, base_url, course_id, staff, profile, url):
        r = httpx.post(
            f"{base_url}/api/courses/{course_id}/rag/resources",
            json={"resource_type": "REPOSITORY", "title": "repo", "url": url},
            headers=staff,
            timeout=10.0,
        )
        assert r.status_code == 422

    def test_students_cannot_resync(self, base_url, course_id, student_token, ingested):
        resource = ingested["SYLLABUS"]
        r = httpx.post(
            f"{base_url}/api/courses/{course_id}/rag/resources/{resource['id']}/resync",
            headers=admin_headers(student_token),
            timeout=10.0,
        )
        assert r.status_code == 403
