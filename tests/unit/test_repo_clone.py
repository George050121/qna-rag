"""
Unit tests for shallow-cloning course repositories (T4; docs/design-rag.md C.4).
"""

from __future__ import annotations

import base64
import shutil
import subprocess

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


def test_token_goes_to_git_as_a_header_never_an_argument(monkeypatch):
    from app.config import settings
    from app.services import repo_clone

    monkeypatch.setattr(settings, "GITLAB_TOKEN", "glpat-SECRET")
    env = repo_clone._git_env()
    values = [env[f"GIT_CONFIG_VALUE_{i}"] for i in range(int(env["GIT_CONFIG_COUNT"]))]
    expected = base64.b64encode(b"oauth2:glpat-SECRET").decode()
    assert f"Authorization: Basic {expected}" in values
    assert "false" in values  # http.followRedirects
    assert repo_clone._redact("fatal: glpat-SECRET denied") == "fatal: *** denied"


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
