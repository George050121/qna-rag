"""Read-only VM check against the original evaluation manifest.

Run inside the production backend runtime, with its normal environment:
  PYTHONPATH=/app python <this-file> <deployment-manifest-before.json>
Only public settings, hashes and booleans are printed, never credentials.
"""

import asyncio
import base64
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import select

from app.config import settings
from app.database import AsyncSessionLocal, engine
from app.models.rag import CourseRagSettings, IngestionProfile
from app.models.resource import Resource
from app.models.user import User
from app.services.vector_store import client


async def main():
    before = json.loads(Path(sys.argv[1]).read_text())
    out = {"checked_at_utc": datetime.now(timezone.utc).isoformat(), "profiles": []}
    try:
        assert settings.APP_ENV == "production"
        assert settings.FRONTEND_URL == "http://34.172.90.165"
        assert settings.GITLAB_URL == "https://git.doit.wisc.edu"
        assert settings.GITLAB_TOKEN and not settings.FILE_COOKIE_SECURE
        out["runtime_configuration_ready"] = True
        async with AsyncSessionLocal() as db:
            grader = await db.scalar(select(User).where(User.username == "grader"))
            assert grader and grader.role == "ADMIN"
            assert (
                grader.password_hash
                == base64.b64decode(settings.GRADER_PASSWORD_HASH).decode()
            )
            out["grader_account_ready"] = True
            course = await db.get(CourseRagSettings, 1)
            assert course and not course.enabled
            out["eval_auto_answer_enabled"] = False
            resources = (
                await db.scalars(select(Resource).where(Resource.course_id == 1))
            ).all()
            assert len(resources) == 3 and all(
                resource.sync_status == "DONE" for resource in resources
            )
            out["eval_resources_done"] = True
            profiles = (
                await db.scalars(
                    select(IngestionProfile).where(IngestionProfile.course_id == 1)
                )
            ).all()
            assert len(profiles) == 3
            for profile in profiles:
                old = next(p for p in before["profiles"] if p["id"] == profile.id)
                assert profile.frozen and str(profile.frozen_at) == old["frozen_at"]
                for key in (
                    "name",
                    "embedding_model",
                    "query_prefix",
                    "document_prefix",
                    "max_embed_tokens",
                    "chunking",
                    "frozen_by_user_id",
                ):
                    assert getattr(profile, key) == old[key]
                chunks = (
                    client()
                    .get_collection(profile.collection_name, embedding_function=None)
                    .get(include=["documents", "metadatas"])
                )
                rows = sorted(
                    json.dumps(
                        {"text": d, "metadata": m}, sort_keys=True, ensure_ascii=False
                    )
                    for d, m in zip(chunks["documents"], chunks["metadatas"])
                )
                digest = hashlib.sha256("\n".join(rows).encode()).hexdigest()
                assert (
                    len(chunks["ids"]) == old["total_chunks"]
                    and digest == old["corpus_sha256"]
                )
                out["profiles"].append(
                    {
                        "name": profile.name,
                        "chunks": len(chunks["ids"]),
                        "corpus_sha256": digest,
                        "frozen": True,
                        "unchanged": True,
                    }
                )
            others = (
                await db.scalars(
                    select(CourseRagSettings).where(CourseRagSettings.course_id != 1)
                )
            ).all()
            out["other_saved_auto_answer_settings"] = [
                {
                    "course_id": row.course_id,
                    "enabled": row.enabled,
                    "profile_id": row.live_profile_id,
                }
                for row in others
            ]
        print(json.dumps(out, indent=2))
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
