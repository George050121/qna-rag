"""
Serve uploaded and cloned files back for citation links (docs/design-rag.md, C.4).

`GET /api/files/{course_id}/{resource_id}/{path}` where `path` is the
resource's `source_base`, plus `/rel_path` for a file of a repository. The path
is matched as a string against the resource's stored files and never used as
a filesystem path. Read-only. Authenticated by the `file_session` cookie.
"""

from __future__ import annotations

import asyncio
import html
import re
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from fastapi.responses import HTMLResponse, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..common.dependencies import file_session_user
from ..common.exceptions import NotFoundError
from ..database import get_db
from ..models.resource import Resource, ResourceFile
from ..models.user import User
from ..services import file_store

router = APIRouter(prefix="/files", tags=["files"])

# A staff-uploaded HTML page served from our origin could run scripts that read
# the token in localStorage; `sandbox` gives it an origin of its own. Text
# Fragments still work under it (C.4). PDFs don't get it: Chrome's viewer
# may not load in a sandboxed document, and runs in its own origin anyway.
_SANDBOX = {
    "Content-Security-Policy": "sandbox",
    "X-Content-Type-Options": "nosniff",
    "Cache-Control": "private, no-cache",
}
_LINES = re.compile(r"^(\d+)-(\d+)$")

_SIGN_IN_PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Sign in again</title>
<meta name="viewport" content="width=device-width, initial-scale=1"></head>
<body style="font-family: system-ui, sans-serif; max-width: 36rem; margin: 4rem auto;
padding: 0 1rem; line-height: 1.5">
<h1 style="font-size: 1.4rem">Sign in again to open this file</h1>
<p>Course files open only while you're signed in to QnA. Your session has
ended, or started before file links were available. Sign in again, then reopen
the link.</p>
</body></html>"""


def _markdown_viewer(name: str, text: str, lines: str | None) -> str:
    """The file's text, escaped, one numbered row per line (id="L40"), with
    the `?lines=a-b` range highlighted. No script runs in it."""
    first = last = 0
    if lines and (m := _LINES.match(lines)):
        first, last = int(m.group(1)), int(m.group(2))
    rows = []
    for number, line in enumerate(text.splitlines(), start=1):
        mark = ' class="hit"' if first <= number <= last else ""
        rows.append(
            f'<tr id="L{number}"{mark}><td class="n">{number}</td>'
            f"<td><pre>{html.escape(line) or ' '}</pre></td></tr>"
        )
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>{html.escape(name)}</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
:root {{ color-scheme: light dark; --bg: #fbf9f4; --fg: #1e1b16; --muted: #625a4c;
  --hit: #f4e2b3; --line: #ded6c7; }}
@media (prefers-color-scheme: dark) {{ :root {{ --bg: #201d18; --fg: #ede6d6;
  --muted: #a39a86; --hit: #4a3d22; --line: #36312a; }} }}
body {{ margin: 0; background: var(--bg); color: var(--fg);
  font: 14px/1.5 ui-monospace, SFMono-Regular, Menlo, monospace; }}
h1 {{ font: 600 15px system-ui, sans-serif; margin: 0; padding: 12px 16px;
  border-bottom: 1px solid var(--line); }}
table {{ border-collapse: collapse; width: 100%; }}
td {{ vertical-align: top; padding: 0 12px; }}
td.n {{ color: var(--muted); text-align: right; user-select: none; width: 1%; }}
pre {{ margin: 0; white-space: pre-wrap; word-break: break-word; }}
tr.hit {{ background: var(--hit); }}
tr.hit td.n {{ color: var(--fg); }}
</style></head>
<body><h1>{html.escape(name)}</h1><table>{"".join(rows)}</table></body></html>"""


@router.get("/{course_id}/{resource_id}/{path:path}")
async def serve_file(
    course_id: int,
    resource_id: int,
    path: str,
    user: Annotated[User | None, Depends(file_session_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    lines: Annotated[str | None, Query(max_length=20)] = None,
) -> Response:
    if user is None:
        # A 404 would look like a missing file (C.4).
        return HTMLResponse(_SIGN_IN_PAGE, status_code=401)

    resource = await db.get(Resource, resource_id)
    if not resource or resource.course_id != course_id:
        raise NotFoundError("File not found")
    base = resource.source_base
    if path == base:
        rel_path = ""
    elif path.startswith(base + "/"):
        rel_path = path[len(base) + 1 :]
    else:
        raise NotFoundError("File not found")
    result = await db.execute(
        select(ResourceFile).where(
            ResourceFile.resource_id == resource_id, ResourceFile.rel_path == rel_path
        )
    )
    stored = result.scalar_one_or_none()
    if not stored:
        raise NotFoundError("File not found")
    data = await asyncio.to_thread(file_store.read, stored.storage_key)

    if stored.content_type == "text/html":
        return Response(data, media_type="text/html", headers=_SANDBOX)
    if stored.content_type == "application/pdf":
        return Response(
            data,
            media_type="application/pdf",
            headers={
                "Content-Disposition": "inline",
                "X-Content-Type-Options": "nosniff",
                "Cache-Control": "private, no-cache",
            },
        )
    if stored.content_type == "text/markdown":
        page = _markdown_viewer(
            path.rsplit("/", 1)[-1], data.decode("utf-8", errors="replace"), lines
        )
        return HTMLResponse(page, headers=_SANDBOX)
    raise NotFoundError("File not found")
