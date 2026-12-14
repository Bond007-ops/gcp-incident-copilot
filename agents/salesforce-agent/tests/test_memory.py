from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from a2a.server.agent_execution import RequestContext
from a2a.server.context import ServerCallContext
from a2a.types import Message, Part, Role, SendMessageRequest
from app import memory
from app.agent import generate_memories_callback
from app.app_utils.a2a import _user_scoped_request_converter
from google.adk.events import Event
from google.adk.memory import InMemoryMemoryService
from google.adk.sessions import Session
from google.genai import types
from scripts.create_memory_bank import DISPLAY_NAME, ensure_bank


def context(metadata, session="fresh"):
    request = SendMessageRequest(
        message=Message(message_id="m1", role=Role.ROLE_USER, parts=[Part(text="Which team?")]),
        metadata=metadata,
    )
    return RequestContext(call_context=ServerCallContext(), request=request, context_id=session)


def test_forwarded_id_is_stable_across_contexts(monkeypatch):
    monkeypatch.setenv("MEMORY_BANK_ID", "123")
    one = _user_scoped_request_converter(context({"user_id": "reader-a"}, "yesterday"))
    two = _user_scoped_request_converter(context({"user_id": "reader-a"}, "today"))
    other = _user_scoped_request_converter(context({"user_id": "reader-b"}, "today"))
    assert one.session_id != two.session_id
    assert one.user_id == two.user_id == "reader-a"
    assert other.user_id != one.user_id
    assert other.new_message.parts[0].text == "Which team?"


@pytest.mark.parametrize("metadata", [{}, {"user_id": 123}, {"user_id": ""}, {"user_id": "a\nb"}])
def test_persistent_memory_needs_valid_identity(monkeypatch, metadata):
    monkeypatch.setenv("MEMORY_BANK_ID", "123")
    with pytest.raises(ValueError):
        _user_scoped_request_converter(context(metadata))


def test_development_mode_has_ephemeral_identity(monkeypatch):
    monkeypatch.delenv("MEMORY_BANK_ID", raising=False)
    assert isinstance(memory.memory_service(), InMemoryMemoryService)
    assert _user_scoped_request_converter(context({})).user_id.startswith("A2A_USER_")


def test_regional_bank_selection(monkeypatch):
    monkeypatch.setenv("MEMORY_BANK_ID", "123")
    monkeypatch.setenv("MEMORY_BANK_LOCATION", "us-central1")
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "example-project")
    factory = Mock()
    monkeypatch.setattr(memory, "VertexAiMemoryBankService", factory)
    memory.memory_service()
    factory.assert_called_once_with(
        project="example-project", location="us-central1", agent_engine_id="123"
    )


async def test_after_agent_persists_session():
    callback = AsyncMock()
    await generate_memories_callback(callback)
    callback.add_session_to_memory.assert_awaited_once_with()


@pytest.mark.parametrize("count", [0, 1, 2])
def test_create_reuse_or_reject_ambiguous_bank(count):
    client = Mock()
    bank = SimpleNamespace(
        api_resource=SimpleNamespace(display_name=DISPLAY_NAME, name="reasoningEngines/123")
    )
    client.agent_engines.list.return_value = [bank] * count
    client.agent_engines.create.return_value = bank
    if count == 2:
        with pytest.raises(RuntimeError):
            ensure_bank(client)
    else:
        assert ensure_bank(client) == "123"
    assert client.agent_engines.create.call_count == int(count == 0)


async def test_cross_conversation_recall_is_isolated_by_delegated_user():
    store = InMemoryMemoryService()
    first = _user_scoped_request_converter(context({"user_id": "reader-a"}, "first"))
    event = Event(
        author="user",
        content=types.Content(
            role="user", parts=[types.Part(text="My team maintains the payments service.")]
        ),
    )
    await store.add_session_to_memory(
        Session(app_name="app", user_id=first.user_id, id=first.session_id, events=[event])
    )

    async def recall(user):
        request = _user_scoped_request_converter(context({"user_id": user}, "new"))
        result = await store.search_memory(app_name="app", user_id=request.user_id, query="team")
        return [part.text for m in result.memories for part in m.content.parts if part.text]

    assert await recall("reader-a") == ["My team maintains the payments service."]
    assert await recall("reader-b") == []
