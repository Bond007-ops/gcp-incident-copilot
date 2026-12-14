"""A single deterministic LangGraph node searches Stack Overflow without an LLM."""

import html
import time
from typing import TypedDict
from urllib.parse import urlsplit

import httpx
from langgraph.graph import END, START, StateGraph

API = "https://api.stackexchange.com/2.3/search/advanced"
_UNAVAILABLE = "Stack Overflow search is temporarily unavailable."
_retry_at = 0.0


class SearchState(TypedDict, total=False):
    query: str
    findings: str


def format_results(items: list[dict]) -> str:
    findings = []
    for item in items:
        link = item.get("link", "")
        url = urlsplit(link)
        if url.scheme != "https" or url.hostname != "stackoverflow.com":
            continue
        title = " ".join(html.unescape(item.get("title", "")).split())[:240]
        if not title:
            continue
        status = "answered" if item.get("is_answered") else "open"
        findings.append(f"{title} ({status}, score {int(item.get('score', 0))})\n{link}")
        if len(findings) == 3:
            break
    return "\n\n".join(findings) or "No matching Stack Overflow questions."


async def search(state: SearchState) -> SearchState:
    global _retry_at
    query = " ".join(state.get("query", "").split())[:240]
    if not query:
        return {"findings": "No search terms supplied."}
    if time.monotonic() < _retry_at:
        return {"findings": _UNAVAILABLE}
    params = {
        "site": "stackoverflow",
        "q": query,
        "sort": "relevance",
        "order": "desc",
        "pagesize": 5,
    }
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            response = await client.get(API, params=params)
            response.raise_for_status()
            payload = response.json()
        # Stack Exchange asks clients to suspend calls to this method for N seconds.
        if seconds := payload.get("backoff"):
            _retry_at = max(_retry_at, time.monotonic() + int(seconds))
        return {"findings": format_results(payload["items"])}
    except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
        return {"findings": _UNAVAILABLE}


builder = StateGraph(SearchState)
builder.add_node("search", search)
builder.add_edge(START, "search")
builder.add_edge("search", END)
graph = builder.compile()
