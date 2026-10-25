"""
Unit tests for the URL check run before every fetch and redirect hop
(docs/design-rag.md, C.4 "Fetching URLs safely").
"""

from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def production(monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "APP_ENV", "production")
    monkeypatch.setattr(settings, "FETCH_ALLOW_PRIVATE_HOSTS", True)


@pytest.mark.parametrize(
    "url",
    [
        "ftp://example.edu/syllabus.html",  # scheme
        "file:///etc/passwd",
        "http://chromadb:8000/api/v2/heartbeat",  # bare Compose service name
        "http://127.0.0.1:11434/api/tags",  # loopback
        "http://169.254.169.254/computeMetadata/v1/",  # cloud metadata
        "http://10.0.0.5/",  # private
        "http://172.18.0.3:7997/",  # Docker network range
        "http://[::1]/",
    ],
)
async def test_internal_and_non_http_urls_are_refused(url):
    from app.services.url_fetch import FetchError, check_url

    # FETCH_ALLOW_PRIVATE_HOSTS is set, but production ignores it.
    with pytest.raises(FetchError):
        await check_url(url)


async def test_public_address_is_allowed():
    from app.services.url_fetch import check_url

    await check_url("https://93.184.215.14/syllabus.html")


async def test_private_hosts_allowed_only_in_development(monkeypatch):
    from app.config import settings
    from app.services.url_fetch import check_url

    monkeypatch.setattr(settings, "APP_ENV", "development")
    await check_url("http://host.docker.internal:8765/syllabus.html")
