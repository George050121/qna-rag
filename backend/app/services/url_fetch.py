"""
Fetch a registered URL without reaching internal services
(docs/design-rag.md, C.4 "Fetching URLs safely").

The backend shares a network with ChromaDB and Ollama, which have no
authentication, and runs on a cloud VM with a metadata endpoint. So the host
must resolve only to public addresses, redirects are followed one hop at a
time with the same check, and the body is capped.
"""

from __future__ import annotations

import asyncio
import ipaddress
import socket
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit

import httpx

from ..config import settings

MAX_FETCH_BYTES = 50 * 1024 * 1024  # the upload limit (C.4)
MAX_REDIRECTS = 5
TIMEOUT = httpx.Timeout(30.0, connect=10.0)


class FetchError(Exception):
    """A URL that can't or mustn't be fetched; the message is shown to staff."""


@dataclass
class Fetched:
    url: str  # after redirects
    content: bytes
    content_type: str


async def check_url(url: str) -> None:
    """Refuse anything but http(s) to a host whose addresses are all public."""
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https"):
        raise FetchError("Only http and https URLs can be fetched")
    host = parts.hostname
    if not host:
        raise FetchError("The URL has no host name")
    if settings.is_development and settings.FETCH_ALLOW_PRIVATE_HOSTS:
        return
    try:
        ipaddress.ip_address(host)
    except ValueError:
        if "." not in host:  # a bare service name such as `chromadb`
            raise FetchError(f"Host {host!r} is not a public host name")
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(
            host, parts.port or (443 if parts.scheme == "https" else 80),
            type=socket.SOCK_STREAM,
        )  # fmt: skip
    except socket.gaierror:
        raise FetchError(f"Host {host!r} could not be resolved")
    for info in infos:
        address = ipaddress.ip_address(info[4][0])
        if not address.is_global:
            raise FetchError(f"Host {host!r} resolves to a non-public address")


async def fetch(url: str, max_bytes: int = MAX_FETCH_BYTES) -> Fetched:
    async with httpx.AsyncClient(timeout=TIMEOUT, follow_redirects=False) as client:
        for _ in range(MAX_REDIRECTS + 1):
            await check_url(url)
            async with client.stream("GET", url) as response:
                if response.is_redirect:
                    location = response.headers.get("location")
                    if not location:
                        raise FetchError("Redirect without a Location header")
                    url = urljoin(url, location)
                    continue
                if response.status_code != 200:
                    raise FetchError(f"The page returned HTTP {response.status_code}")
                chunks: list[bytes] = []
                total = 0
                async for chunk in response.aiter_bytes():
                    total += len(chunk)
                    if total > max_bytes:
                        raise FetchError(
                            f"The page is larger than {max_bytes // (1024 * 1024)} MB"
                        )
                    chunks.append(chunk)
                return Fetched(
                    url=url,
                    content=b"".join(chunks),
                    content_type=response.headers.get("content-type", ""),
                )
    raise FetchError(f"More than {MAX_REDIRECTS} redirects")
