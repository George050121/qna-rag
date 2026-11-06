"""Document identity excludes only the app's known presentation annotations."""

import re
from urllib.parse import parse_qsl, urlsplit, urlunsplit


def source_identity(url: str) -> str:
    parts = urlsplit(url)
    if (
        parts.scheme not in {"http", "https"}
        or not parts.hostname
        or parts.username
        or parts.password
    ):
        raise ValueError("source URL must be HTTP(S) without credentials")
    query = parts.query
    if re.fullmatch(r"/api/files/[1-9][0-9]*/[1-9][0-9]*/.+", parts.path):
        params = parse_qsl(query, keep_blank_values=True)
        if len(params) == 1 and params[0][0] == "lines":
            if match := re.fullmatch(r"([1-9][0-9]*)-([1-9][0-9]*)", params[0][1]):
                if int(match[1]) <= int(match[2]):
                    query = ""
    # Keep all other queries, ports and paths. In particular, a history link's
    # ?course= is an authorization/scope dimension, not a presentation detail.
    return urlunsplit((parts.scheme, parts.netloc, parts.path, query, ""))


def history_course(url: str) -> int | None:
    """Recognize only the app's numeric course scope, never an auth query."""
    parts = urlsplit(url)
    params = parse_qsl(parts.query, keep_blank_values=True)
    if re.fullmatch(r"/student/questions/[1-9][0-9]*", parts.path) and len(params) == 1:
        if params[0][0] == "course" and re.fullmatch(r"[1-9][0-9]*", params[0][1]):
            return int(params[0][1])
    return None


def file_scope(url: str) -> tuple[int, int] | None:
    match = re.fullmatch(
        r"/api/files/([1-9][0-9]*)/([1-9][0-9]*)/.+", urlsplit(url).path
    )
    return (int(match[1]), int(match[2])) if match else None
