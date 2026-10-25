"""
Unit tests for shallow-cloning course repositories (T4; docs/design-rag.md C.4).
"""

from __future__ import annotations

import base64
import http.server
import shutil
import subprocess
import threading

import pytest

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")


@pytest.mark.parametrize(
    "url,expected",
    [
        (
            "https://git.doit.wisc.edu/cdis/cs/p2-buzzer",
            ("https://git.doit.wisc.edu/cdis/cs/p2-buzzer.git", "git.doit.wisc.edu/cdis/cs/p2-buzzer"),
        ),
        (
            "https://git.doit.wisc.edu/cdis/cs/p2-buzzer.git",
            ("https://git.doit.wisc.edu/cdis/cs/p2-buzzer.git", "git.doit.wisc.edu/cdis/cs/p2-buzzer"),
        ),
        (  # a browser URL inside the project
            "https://git.doit.wisc.edu/cdis/cs/p2-buzzer/-/tree/main/docs",
            ("https://git.doit.wisc.edu/cdis/cs/p2-buzzer.git", "git.doit.wisc.edu/cdis/cs/p2-buzzer"),
        ),
    ],
)
def test_repository_location(url, expected):
    from app.services.repo_clone import repository_location

    assert repository_location(url) == expected


@pytest.mark.parametrize(
    "url",
    [
        "http://git.doit.wisc.edu/group/project",  # not https
        "https://oauth2:secret@git.doit.wisc.edu/group/project",  # credentials in the URL
        "https://git.doit.wisc.edu/project",  # no group
    ],
)
def test_bad_repository_urls_are_refused(url):
    from app.services.repo_clone import CloneError, repository_location

    with pytest.raises(CloneError):
        repository_location(url)


def test_token_goes_only_to_the_trusted_origin_never_an_argument(monkeypatch):
    from app.config import settings
    from app.services import repo_clone

    monkeypatch.setattr(settings, "GITLAB_TOKEN", "glpat-SECRET")
    monkeypatch.setattr(settings, "GITLAB_URL", "https://git.doit.wisc.edu")
    expected = base64.b64encode(b"oauth2:glpat-SECRET").decode()

    def config(env):
        n = int(env["GIT_CONFIG_COUNT"])
        return {env[f"GIT_CONFIG_KEY_{i}"]: env[f"GIT_CONFIG_VALUE_{i}"] for i in range(n)}

    trusted = config(repo_clone._git_env("https://git.doit.wisc.edu/g/p.git"))
    # URL-scoped, so even git itself only sends it to that origin
    assert trusted["http.https://git.doit.wisc.edu/.extraHeader"] == (
        f"Authorization: Basic {expected}"
    )
    assert trusted["http.followRedirects"] == "false"

    for other in (
        "https://github.com/g/p.git",
        "https://git.doit.wisc.edu.evil.com/g/p.git",  # look-alike host
        "https://git.doit.wisc.edu:8443/g/p.git",  # same host, other port
    ):
        values = " ".join(config(repo_clone._git_env(other)).values())
        assert expected not in values and "SECRET" not in values, other

    assert repo_clone._redact("fatal: glpat-SECRET denied") == "fatal: *** denied"


class _Recorder(http.server.BaseHTTPRequestHandler):
    """Records the headers of every request git makes, then answers 404."""

    seen: list[dict] = []

    def do_GET(self):  # noqa: N802 (http.server's naming)
        type(self).seen.append(dict(self.headers))
        self.send_response(404)
        self.end_headers()

    def log_message(self, *args):
        pass


def _serve():
    handler = type("Handler", (_Recorder,), {"seen": []})
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, handler.seen


def test_other_hosts_receive_no_credentials_from_git(monkeypatch):
    """Regression test (review of !24): with a dummy token configured, a clone
    from a host other than GITLAB_URL must reach the wire with no
    Authorization header, while the trusted origin gets it."""
    from app.config import settings
    from app.services import repo_clone

    trusted, trusted_seen = _serve()
    other, other_seen = _serve()
    try:
        monkeypatch.setattr(settings, "GITLAB_TOKEN", "dummy-token-123")
        monkeypatch.setattr(
            settings, "GITLAB_URL", f"http://127.0.0.1:{trusted.server_port}"
        )
        for server in (other, trusted):
            with pytest.raises(repo_clone.CloneError):  # the servers answer 404
                repo_clone.clone(f"http://127.0.0.1:{server.server_port}/g/p.git")
    finally:
        trusted.shutdown()
        other.shutdown()

    assert other_seen, "git made no request to the untrusted server"
    assert not any("Authorization" in h for h in other_seen)
    expected = "Basic " + base64.b64encode(b"oauth2:dummy-token-123").decode()
    assert trusted_seen and all(h.get("Authorization") == expected for h in trusted_seen)


@pytest.fixture()
def source_repo(tmp_path):
    """A small repository with markdown, a PDF and a file to skip."""
    src = tmp_path / "src"
    (src / "docs").mkdir(parents=True)
    (src / "README.md").write_text("# Project\n\nHello.\n")
    (src / "docs" / "guide.md").write_text("# Guide\n\nSteps.\n")
    (src / "docs" / "slides.pdf").write_bytes(b"%PDF-1.4 fake")
    (src / "main.py").write_text("print('skip me')\n")

    def git(*args):
        subprocess.run(["git", *args], cwd=src, check=True, capture_output=True)

    git("init", "-q")
    git("-c", "user.email=t@example.com", "-c", "user.name=t", "add", ".")
    git("-c", "user.email=t@example.com", "-c", "user.name=t", "commit", "-q", "-m", "init")
    return src


def test_shallow_clone_keeps_only_md_and_pdf(source_repo):
    from app.services import repo_clone

    repo = repo_clone.clone(source_repo.as_uri())
    assert len(repo.commit_sha) == 40
    assert sorted(f.rel_path for f in repo.files) == [
        "README.md",
        "docs/guide.md",
        "docs/slides.pdf",
    ]
    assert repo.skipped == 1  # main.py
    assert {f.content_type for f in repo.files} == {"text/markdown", "application/pdf"}


def test_clone_failure_is_a_clone_error(tmp_path):
    from app.services import repo_clone

    with pytest.raises(repo_clone.CloneError):
        repo_clone.clone((tmp_path / "missing").as_uri())
