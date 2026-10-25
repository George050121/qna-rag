"""
Shallow-clone a course repository by URL (T4; docs/design-rag.md, C.4).

T4: "Repository fetching uses a shallow clone, authenticated with a GitLab
access token that staff provide and the app stores as a runtime secret".
The token is the GITLAB_TOKEN environment variable. It goes to git as an
HTTP header, never in the URL, so it can't end up in .git/config, a remote
listing or an error message, and nothing here logs it. It is sent only to
the trusted GitLab origin, GITLAB_URL: a repository on any other host is
cloned without credentials.

Only `.md` and `.pdf` files are kept (T4), under the same size and count
limits as a zip upload, and stored like uploads so citations can link to
our copy (C.4: a private repository would 404 for students on GitLab).
"""

from __future__ import annotations

import base64
import os
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

from ..config import settings
from .file_store import (
    MAX_UNPACKED_BYTES,
    MAX_UNPACKED_FILES,
    REPO_SUFFIXES,
    UploadedFile,
)

CLONE_TIMEOUT_SECONDS = 300


class CloneError(Exception):
    """A repository that can't be cloned; the message is shown to staff."""


@dataclass
class ClonedRepository:
    commit_sha: str
    files: list[UploadedFile] = field(default_factory=list)
    skipped: int = 0  # files that aren't .md or .pdf


def repository_location(url: str) -> tuple[str, str]:
    """(clone URL, source_base) for a repository's web or .git URL.

    source_base is host plus project path, e.g.
    `git.doit.wisc.edu/cdis/cs/p2-buzzer`: the canonical location (C.4), and
    enough to clone it again on re-sync.
    """
    parts = urlsplit(url.strip())
    if parts.scheme != "https":
        raise CloneError("Repository URLs must use https")
    if parts.username or parts.password:
        raise CloneError(
            "Don't put credentials in the URL; the server uses GITLAB_TOKEN"
        )
    path = parts.path.strip("/")
    # A browser URL may point inside the project: …/project/-/tree/main
    path = path.split("/-/", 1)[0].removesuffix(".git").strip("/")
    if not parts.hostname or path.count("/") < 1:
        raise CloneError("Expected a repository URL such as https://host/group/project")
    return f"https://{parts.hostname}/{path}.git", f"{parts.hostname}/{path}"


def _redact(text: str) -> str:
    token = settings.GITLAB_TOKEN
    return text.replace(token, "***") if token else text


def _origin(url: str) -> str:
    """scheme://host[:port], lowercased, for comparing a URL with GITLAB_URL."""
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    port = f":{parts.port}" if parts.port else ""
    return f"{parts.scheme.lower()}://{host}{port}"


def _git_env(clone_url: str) -> dict[str, str]:
    """git's environment. Config goes in GIT_CONFIG_* variables, not `-c`
    arguments, so the token never appears in a process listing.

    The token is added only when the clone URL is on the trusted GitLab
    origin (GITLAB_URL), and even then under a URL-scoped key
    (`http.<origin>/.extraHeader`), so git sends it to that origin only.
    Any other host, a public repository on github.com say, gets no
    credentials at all.
    """
    config = [("http.followRedirects", "false")]
    trusted = _origin(settings.GITLAB_URL)
    if settings.GITLAB_TOKEN and _origin(clone_url) == trusted:
        credentials = base64.b64encode(f"oauth2:{settings.GITLAB_TOKEN}".encode())
        config.append(
            (
                f"http.{trusted}/.extraHeader",
                f"Authorization: Basic {credentials.decode()}",
            )
        )
    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": tempfile.gettempdir(),
        "GIT_TERMINAL_PROMPT": "0",  # fail instead of asking for a password
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_COUNT": str(len(config)),
    }
    for i, (key, value) in enumerate(config):
        env[f"GIT_CONFIG_KEY_{i}"] = key
        env[f"GIT_CONFIG_VALUE_{i}"] = value
    return env


def _git(args: list[str], clone_url: str, cwd: str | None = None) -> str:
    env = _git_env(clone_url)
    try:
        done = subprocess.run(
            ["git", *args],
            cwd=cwd,
            env=env,
            capture_output=True,
            text=True,
            timeout=CLONE_TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired:
        raise CloneError(f"git timed out after {CLONE_TIMEOUT_SECONDS} s")
    except FileNotFoundError:
        raise CloneError("git is not installed in the backend image")
    if done.returncode != 0:
        message = _redact(done.stderr.strip().splitlines()[-1] if done.stderr else "")
        raise CloneError(f"git failed: {message or f'exit {done.returncode}'}")
    return done.stdout


def clone(clone_url: str) -> ClonedRepository:
    """Shallow-clone `clone_url` and read its .md and .pdf files.

    Blocking; callers run it in a worker thread. The URL's host has already
    passed url_fetch.check_url, and redirects are refused, so a clone can't
    be steered to an internal address.
    """
    with tempfile.TemporaryDirectory(prefix="clone-") as tmp:
        target = str(Path(tmp) / "repo")
        _git(
            ["clone", "--depth", "1", "--single-branch", "--", clone_url, target],
            clone_url,
        )
        commit = _git(["rev-parse", "HEAD"], clone_url, cwd=target).strip()
        return _read_files(Path(target), commit)


def _read_files(root: Path, commit: str) -> ClonedRepository:
    repo = ClonedRepository(commit_sha=commit)
    total = count = 0
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root)
        if rel.parts[0] == ".git" or path.is_symlink() or not path.is_file():
            continue
        count += 1
        if count > MAX_UNPACKED_FILES:
            raise CloneError(f"The repository has more than {MAX_UNPACKED_FILES} files")
        suffix = path.suffix.lower()
        if suffix not in REPO_SUFFIXES:
            repo.skipped += 1
            continue
        total += path.stat().st_size
        if total > MAX_UNPACKED_BYTES:
            raise CloneError(
                f"The repository's .md and .pdf files exceed "
                f"{MAX_UNPACKED_BYTES // (1024 * 1024)} MB"
            )
        repo.files.append(UploadedFile(rel.as_posix(), path.read_bytes(), suffix))
    if not repo.files:
        raise CloneError("The repository has no .md or .pdf files")
    return repo
