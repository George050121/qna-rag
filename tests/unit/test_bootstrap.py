"""
Unit tests for the startup bootstrap's course grader account.

No Docker stack required: the database session is replaced by a fake.

Run with:
    cd tests/unit && pytest test_bootstrap.py -v
"""
from __future__ import annotations

import base64
from unittest.mock import AsyncMock, MagicMock, patch

from app.services import bootstrap
from app.services.auth_service import hash_password, verify_password


def encoded_hash(password: str) -> str:
    return base64.b64encode(hash_password(password).encode()).decode()


def fake_session(existing):
    """An AsyncSessionLocal stand-in whose one query returns `existing`."""
    result = MagicMock()
    result.scalars.return_value.first.return_value = existing
    db = MagicMock()
    db.execute = AsyncMock(return_value=result)
    db.commit = AsyncMock()
    factory = MagicMock()
    factory.return_value.__aenter__ = AsyncMock(return_value=db)
    factory.return_value.__aexit__ = AsyncMock(return_value=False)
    return factory, db


def test_grader_hash_decodes_to_a_usable_bcrypt_hash():
    with patch.object(bootstrap.settings, "GRADER_PASSWORD_HASH", encoded_hash("s3cret-pass")):
        decoded = bootstrap.grader_password_hash()
    assert decoded is not None and verify_password("s3cret-pass", decoded)


def test_unset_or_malformed_grader_hash_is_ignored():
    for value in ("", "not base64 !!", base64.b64encode(b"plain text").decode()):
        with patch.object(bootstrap.settings, "GRADER_PASSWORD_HASH", value):
            assert bootstrap.grader_password_hash() is None


async def test_grader_account_is_created_as_admin():
    factory, db = fake_session(existing=None)
    with patch.object(bootstrap, "AsyncSessionLocal", factory):
        await bootstrap._ensure_grader("$2b$12$examplehash")
    user = db.add.call_args.args[0]
    assert (user.username, user.role, user.password_hash) == ("grader", "ADMIN", "$2b$12$examplehash")
    db.commit.assert_awaited_once()


async def test_existing_grader_account_follows_a_changed_hash():
    grader = MagicMock(password_hash="$2b$12$old", role="USER")
    factory, db = fake_session(existing=grader)
    with patch.object(bootstrap, "AsyncSessionLocal", factory):
        await bootstrap._ensure_grader("$2b$12$new")
    assert (grader.password_hash, grader.role) == ("$2b$12$new", "ADMIN")
    db.add.assert_not_called()
    db.commit.assert_awaited_once()


def fake_get_session(existing):
    """An AsyncSessionLocal stand-in whose `db.get` returns `existing`."""
    db = MagicMock()
    db.get = AsyncMock(return_value=existing)
    db.commit = AsyncMock()
    factory = MagicMock()
    factory.return_value.__aenter__ = AsyncMock(return_value=db)
    factory.return_value.__aexit__ = AsyncMock(return_value=False)
    return factory, db


async def test_ai_user_is_created_without_a_way_to_sign_in():
    factory, db = fake_get_session(existing=None)
    with patch.object(bootstrap, "AsyncSessionLocal", factory):
        await bootstrap._ensure_ai_user()
    user = db.add.call_args.args[0]
    assert user.id == bootstrap.AI_USER_ID
    assert (user.role, user.password_hash, user.username) == ("USER", None, None)
    db.commit.assert_awaited_once()


async def test_tampered_ai_user_is_repaired():
    ai = MagicMock(display_name="x", role="ADMIN", password_hash="$2b$12$h", username="ai")
    factory, db = fake_get_session(existing=ai)
    with patch.object(bootstrap, "AsyncSessionLocal", factory):
        await bootstrap._ensure_ai_user()
    assert (ai.role, ai.password_hash, ai.username) == ("USER", None, None)
    db.commit.assert_awaited_once()


async def test_intact_ai_user_is_left_alone():
    ai = MagicMock(
        display_name=bootstrap.AI_DISPLAY_NAME, role="USER", password_hash=None, username=None
    )
    factory, db = fake_get_session(existing=ai)
    with patch.object(bootstrap, "AsyncSessionLocal", factory):
        await bootstrap._ensure_ai_user()
    db.commit.assert_not_awaited()
