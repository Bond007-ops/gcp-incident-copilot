"""Audience-bound HTTP clients for Agent Runtime, private Cloud Run and MCP."""

import asyncio
import os
import threading
from urllib.parse import urlsplit

import google.auth
import httpx
from google.auth.transport.requests import Request
from google.oauth2 import id_token

SCOPE = "https://www.googleapis.com/auth/cloud-platform"
KNOWLEDGE_URL = "https://developerknowledge.googleapis.com/mcp"


def _origin(url: str, suffix: str) -> str:
    parsed = urlsplit(url)
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or not parsed.hostname.endswith(suffix)
        or parsed.netloc != parsed.hostname
    ):
        raise ValueError(f"Expected HTTPS on a trusted {suffix} host")
    return "https://" + parsed.hostname


class GoogleADCAuth(httpx.Auth):
    """Refresh ADC outside the event loop. Never carry credentials to another origin."""

    def __init__(self, url: str, *, cloud_run: bool = False):
        self.cloud_run = cloud_run
        self.origin = _origin(url, ".run.app" if cloud_run else ".googleapis.com")
        self._credentials = None
        self._lock = threading.Lock()

    def _authorize(self, request: httpx.Request) -> None:
        if (
            str(request.url.copy_with(path="/", query=None, fragment=None)).rstrip("/")
            != self.origin
        ):
            raise ValueError("Refusing a cross-origin credential request")
        with self._lock:
            if self._credentials is None:
                if self.cloud_run:
                    self._credentials = id_token.fetch_id_token_credentials(
                        self.origin, request=Request()
                    )
                else:
                    self._credentials, _ = google.auth.default(scopes=[SCOPE])
            self._credentials.before_request(
                Request(), request.method, str(request.url), request.headers
            )

    def auth_flow(self, request: httpx.Request):
        self._authorize(request)
        yield request

    async def async_auth_flow(self, request: httpx.Request):
        await asyncio.to_thread(self._authorize, request)
        yield request


def google_authed_client(card_url: str, *, cloud_run: bool = False) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        auth=GoogleADCAuth(card_url, cloud_run=cloud_run),
        timeout=httpx.Timeout(100, connect=10),
        follow_redirects=False,
    )


_knowledge_auth = GoogleADCAuth(KNOWLEDGE_URL)


async def knowledge_headers(_context) -> dict[str, str]:
    request = httpx.Request("POST", KNOWLEDGE_URL)
    await asyncio.to_thread(_knowledge_auth._authorize, request)
    return {
        "Authorization": request.headers["Authorization"],
        "X-Goog-User-Project": os.environ["GOOGLE_CLOUD_PROJECT"],
    }
