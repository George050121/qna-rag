"""Exercise cookie-jar transport rules for production file citation links."""

import pytest
from fastapi import FastAPI, Request, Response
from httpx import ASGITransport, AsyncClient

from app.config import Settings, settings
from app.routers.auth import _set_file_cookie, _set_refresh_cookie


def test_production_defaults_to_secure_file_cookie(monkeypatch):
    monkeypatch.delenv("FILE_COOKIE_SECURE", raising=False)
    assert Settings(_env_file=None, APP_ENV="production").FILE_COOKIE_SECURE is True


@pytest.mark.parametrize(
    "environment,file_secure,origin,expect_file_cookie",
    [
        ("production", True, "http://test", False),
        ("production", False, "http://test", True),
        ("production", True, "https://test", True),
        ("development", True, "http://test", True),
    ],
)
async def test_file_cookie_transport(
    monkeypatch, environment, file_secure, origin, expect_file_cookie
):
    monkeypatch.setattr(settings, "APP_ENV", environment)
    monkeypatch.setattr(settings, "FILE_COOKIE_SECURE", file_secure)
    app = FastAPI()

    @app.get("/login")
    def login(response: Response):
        _set_file_cookie(response, "dummy-access-token")
        _set_refresh_cookie(response, "dummy-refresh-token")
        return {"ok": True}

    @app.get("/api/files/probe")
    def file_probe(request: Request):
        return {"has_file_cookie": "file_session" in request.cookies}

    @app.get("/api/auth/probe")
    def refresh_probe(request: Request):
        return {"has_refresh_cookie": "refresh_token" in request.cookies}

    async with AsyncClient(transport=ASGITransport(app=app), base_url=origin) as client:
        response = await client.get("/login")
        file_header, refresh_header = response.headers.get_list("set-cookie")
        assert "HttpOnly" in file_header
        assert "SameSite=lax" in file_header
        assert "Path=/api/files" in file_header
        assert "Max-Age=7200" in file_header
        assert ("Secure" in refresh_header) == (environment == "production")
        assert (await client.get("/api/files/probe")).json() == {
            "has_file_cookie": expect_file_cookie
        }
        assert (await client.get("/api/auth/probe")).json() == {
            "has_refresh_cookie": environment == "development"
            or origin.startswith("https:")
        }
