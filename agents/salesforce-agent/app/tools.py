"""Process-local client-credentials cache and the model-facing search tool."""

import asyncio
import os
import threading
from functools import lru_cache

import requests
from google.adk.tools import ToolContext

from app.salesforce_client import SalesforceClient, SalesforceError, record_id, snippet


@lru_cache(maxsize=1)
def configured_client() -> SalesforceClient:
    return SalesforceClient(
        os.environ["SALESFORCE_DOMAIN"],
        os.environ["SALESFORCE_CLIENT_ID"],
        os.environ["SALESFORCE_CLIENT_SECRET"],
        os.getenv("SALESFORCE_API_VERSION"),
    )


def build_search_salesforce(client_factory=configured_client):
    # The OAuth token belongs to the service's integration user. It must never be
    # placed in ADK state, a prompt, a log or the user's long-term memory.
    credentials = None
    lock = threading.Lock()

    def fetch(query: str) -> dict:
        nonlocal credentials
        client = client_factory()
        for attempt in range(2):
            with lock:
                if credentials is None:
                    credentials = client.authenticate()
                token, origin = credentials
            try:
                rows = client.search_files(token, origin, query)
                documents = []
                for row in rows[:3]:
                    doc_id = record_id(row["ContentDocumentId"])
                    try:
                        text = client.download_version_text(
                            token, origin, row["Id"], row.get("FileExtension") or ""
                        )
                    except SalesforceError as error:
                        if error.status == 401:
                            raise
                        text = ""
                    except (ValueError, OSError, requests.RequestException):
                        text = ""
                    documents.append(
                        {
                            "name": row["Title"],
                            "snippet": snippet(text, query) or "No readable excerpt available.",
                            "url": f"{origin}/lightning/r/ContentDocument/{doc_id}/view",
                        }
                    )
                return {"status": "ok" if documents else "empty", "documents": documents}
            except SalesforceError as error:
                if error.status != 401 or attempt:
                    raise
                with lock:
                    if credentials and credentials[0] == token:
                        credentials = None
        raise RuntimeError("Unreachable")

    async def search_salesforce(query: str, tool_context: ToolContext) -> dict:
        """Search the integration user's approved Files for a topic or a document ID."""
        if not query.strip():
            return {"status": "empty", "documents": []}
        try:
            return await asyncio.to_thread(fetch, query.strip()[:200])
        except Exception:
            # No provider payloads, stack traces or credentials go back to the model.
            return {"status": "unavailable", "documents": []}

    return search_salesforce


search_salesforce = build_search_salesforce()
