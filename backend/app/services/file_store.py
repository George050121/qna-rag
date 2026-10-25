"""
Uploaded files: validation, zip cleanup and storage (docs/design-rag.md, C.4).

An upload stands for a path staff type in (`source_base`), so a citation's link
contains the path the T6 harness matches, e.g.
`eval/sample_data/repo/lecture-10/slides.pdf`. Files are stored under
FILES_DIR (the `backend_files` volume) by a random key, never by their
uploaded name, and served back by `routers/files.py`.
"""

from __future__ import annotations

import hashlib
import io
import re
import stat
import uuid
import zipfile
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from ..config import settings

MAX_UPLOAD_BYTES = 50 * 1024 * 1024
MAX_UNPACKED_BYTES = 200 * 1024 * 1024
MAX_UNPACKED_FILES = 2000

# Letters, digits and - . _ / ~ ; no "..", no leading or trailing "/" (C.4)
_SOURCE_BASE = re.compile(r"^[A-Za-z0-9._~-]+(/[A-Za-z0-9._~-]+)*$")

HTML_SUFFIXES = (".html", ".htm")
REPO_SUFFIXES = (".md", ".pdf")  # T4: only these are ingested from a repository

CONTENT_TYPES = {
    ".html": "text/html",
    ".htm": "text/html",
    ".md": "text/markdown",
    ".pdf": "application/pdf",
}


class UploadError(ValueError):
    """An upload that can't be accepted; the message is shown to staff."""


@dataclass
class UploadedFile:
    rel_path: str  # "" for a single file; the path inside the zip otherwise
    data: bytes
    suffix: str  # ".html", ".md" or ".pdf"; from the upload's name for a single file

    @property
    def content_type(self) -> str:
        return CONTENT_TYPES.get(self.suffix, "application/octet-stream")


@dataclass
class UploadPlan:
    files: list[UploadedFile] = field(default_factory=list)
    skipped: list[tuple[str, str]] = field(default_factory=list)  # (name, why)


def check_source_base(source_base: str) -> str:
    source_base = source_base.strip()
    if (
        not _SOURCE_BASE.match(source_base)
        or ".." in source_base.split("/")
        or "." in source_base.split("/")
    ):
        raise UploadError(
            "source_base must be a relative path of letters, digits and - . _ / ~, "
            "with no '..' and no leading or trailing '/'"
        )
    return source_base


def plan_upload(
    filename: str, data: bytes, resource_type: str, keep_top_folder: bool = False
) -> UploadPlan:
    """What an upload will store: one file, or the cleaned-up files of a zip."""
    suffix = PurePosixPath(filename).suffix.lower()
    if resource_type in ("SYLLABUS", "SCHEDULE"):
        if suffix not in HTML_SUFFIXES:
            raise UploadError("A syllabus or schedule upload must be an .html file")
        return UploadPlan(files=[UploadedFile("", data, suffix)])
    if suffix in REPO_SUFFIXES:
        # One repository file: source_base names the file itself.
        return UploadPlan(files=[UploadedFile("", data, suffix)])
    if suffix == ".zip":
        return _plan_zip(data, keep_top_folder)
    raise UploadError("A repository upload must be a .zip, .md or .pdf file")


def _plan_zip(data: bytes, keep_top_folder: bool) -> UploadPlan:
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise UploadError("The file is not a valid zip archive")

    entries: list[tuple[str, zipfile.ZipInfo]] = []
    plan = UploadPlan()
    total = 0
    for info in archive.infolist():
        name = info.filename
        if info.is_dir():
            continue
        parts = PurePosixPath(name).parts
        # Rule 1: macOS metadata (__MACOSX/ and ._ files) is never content.
        if (parts and parts[0] == "__MACOSX") or PurePosixPath(name).name.startswith(
            "._"
        ):
            continue
        # Rule 3: unsafe entries reject the whole archive.
        if name.startswith("/") or ".." in parts or "\\" in name:
            raise UploadError(f"Unsafe path in the zip: {name!r}")
        if stat.S_ISLNK(info.external_attr >> 16):
            raise UploadError(f"The zip contains a symbolic link: {name!r}")
        total += info.file_size
        entries.append((name, info))
    if len(entries) > MAX_UNPACKED_FILES:
        raise UploadError(f"The zip has more than {MAX_UNPACKED_FILES} files")
    if total > MAX_UNPACKED_BYTES:
        raise UploadError(
            f"The zip unpacks to more than {MAX_UNPACKED_BYTES // (1024 * 1024)} MB"
        )

    # Rule 2: drop one top folder that every entry shares.
    tops = {PurePosixPath(n).parts[0] for n, _ in entries}
    strip = (
        not keep_top_folder
        and len(tops) == 1
        and all(len(PurePosixPath(n).parts) > 1 for n, _ in entries)
    )
    for name, info in sorted(entries):
        rel = "/".join(PurePosixPath(name).parts[1:]) if strip else name
        suffix = PurePosixPath(rel).suffix.lower()
        if suffix not in REPO_SUFFIXES:
            plan.skipped.append((rel, "only .md and .pdf files are ingested"))
            continue
        with archive.open(info) as fh:
            # Read at most the declared size + 1, so a lying header can't blow up.
            content = fh.read(info.file_size + 1)
        if len(content) > info.file_size:
            raise UploadError(f"Entry {name!r} is larger than its header says")
        plan.files.append(UploadedFile(rel, content, suffix))
    if not plan.files:
        raise UploadError("The zip has no .md or .pdf files")
    return plan


def link_path(source_base: str, rel_path: str) -> str:
    """The path a file's links will contain (shown in the upload preview)."""
    return f"{source_base}/{rel_path}" if rel_path else source_base


# ---------------------------------------------------------------------------
# Storage
# ---------------------------------------------------------------------------


def _path_for(storage_key: str) -> Path:
    if not re.fullmatch(r"[0-9a-f]{32}", storage_key):
        raise ValueError("Bad storage key")
    return Path(settings.FILES_DIR) / storage_key[:2] / storage_key


def save(data: bytes) -> tuple[str, str]:
    """Store bytes under a new random key; returns (storage_key, sha256)."""
    key = uuid.uuid4().hex
    path = _path_for(key)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(data)
    tmp.replace(path)
    return key, hashlib.sha256(data).hexdigest()


def read(storage_key: str) -> bytes:
    return _path_for(storage_key).read_bytes()


def delete(storage_key: str) -> None:
    _path_for(storage_key).unlink(missing_ok=True)
