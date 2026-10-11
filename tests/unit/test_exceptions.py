"""
Unit tests for the 422 validation error response.

The frontends show an error response's `message` field to the user. A 422
used to carry only `detail`, so a too-short password showed up as "HTTP 422"
with no hint of what to fix. These tests pin down that `message` names the
field and the reason, and that `detail` is still there unchanged.
"""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel, Field


class _Body(BaseModel):
    username: str = Field(..., min_length=3)
    password: str = Field(..., min_length=8)


def _client() -> TestClient:
    from app.common.exceptions import register_exception_handlers

    app = FastAPI()
    register_exception_handlers(app)

    @app.post("/things")
    async def create_thing(body: _Body, limit: int = 10) -> dict:
        return {"ok": True}

    return TestClient(app)


def test_422_message_names_each_invalid_field():
    r = _client().post("/things", json={"username": "ab", "password": "123"})

    assert r.status_code == 422
    data = r.json()
    assert data["error"] == "VALIDATION_ERROR"
    assert data["message"] == (
        "username: String should have at least 3 characters; "
        "password: String should have at least 8 characters"
    )
    assert [e["loc"] for e in data["detail"]] == [
        ["body", "username"],
        ["body", "password"],
    ]


def test_422_message_for_query_parameter_drops_the_location_prefix():
    r = _client().post(
        "/things?limit=abc", json={"username": "abc", "password": "12345678"}
    )

    assert r.status_code == 422
    assert r.json()["message"].startswith("limit: ")


def test_validation_message_without_a_field_uses_the_bare_message():
    from app.common.exceptions import validation_message

    # A model_validator failure (e.g. LoginRequest.check_credentials) has
    # loc == ["body"], so there is no field name to prefix.
    errors = [{"loc": ["body"], "msg": "Value error, Provide username+password"}]

    assert validation_message(errors) == "Value error, Provide username+password"
    assert validation_message([]) == "Invalid request"
