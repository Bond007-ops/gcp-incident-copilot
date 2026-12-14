from unittest.mock import AsyncMock

import httpx
from app import agent
from app.server import create_app
from fastapi.testclient import TestClient

ITEM = {
    "title": "A &amp; B",
    "link": "https://stackoverflow.com/questions/42/example",
    "score": 3,
    "is_answered": True,
}


def stub(monkeypatch, payload, status=200):
    response = httpx.Response(status, request=httpx.Request("GET", agent.API), json=payload)
    get = AsyncMock(return_value=response)
    monkeypatch.setattr(httpx.AsyncClient, "get", get)
    monkeypatch.setattr(agent, "_retry_at", 0.0)
    return get


def test_link_filter_and_unescape():
    text = agent.format_results([{**ITEM, "link": "https://example.org/bad"}, ITEM])
    assert "A & B" in text and "example.org" not in text
    assert "No matching" in agent.format_results([])


async def test_graph_obeys_backoff(monkeypatch):
    get = stub(monkeypatch, {"items": [ITEM], "backoff": 60})
    output = await agent.graph.ainvoke({"query": "foo & bar"})
    assert ITEM["link"] in output["findings"]
    assert get.await_args.kwargs["params"]["q"] == "foo & bar"
    assert "unavailable" in (await agent.search({"query": "retry"}))["findings"]
    get.assert_awaited_once()


async def test_outage_and_empty_input(monkeypatch):
    get = stub(monkeypatch, {}, 503)
    assert "No search terms" in (await agent.search({}))["findings"]
    get.assert_not_awaited()
    assert "unavailable" in (await agent.search({"query": "grpc"}))["findings"]


def test_a2a_legacy_message_hits_graph(monkeypatch):
    get = stub(monkeypatch, {"items": [ITEM]})
    with TestClient(create_app("https://community.example.org")) as client:
        card = client.get("/.well-known/agent-card.json")
        assert card.is_success
        assert "https://community.example.org/" in card.text
        reply = client.post(
            "/",
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "method": "message/send",
                "params": {
                    "message": {
                        "kind": "message",
                        "messageId": "m1",
                        "role": "user",
                        "parts": [{"kind": "text", "text": "grpc"}],
                    }
                },
            },
        )
        assert reply.status_code == 200
        assert ITEM["link"] in reply.json()["result"]["parts"][0]["text"]
        assert get.await_args.kwargs["params"]["q"] == "grpc"
