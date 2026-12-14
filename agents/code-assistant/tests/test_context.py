from types import SimpleNamespace
from unittest.mock import Mock

import httpx
import pytest
from app import auth, callbacks
from app.app_utils.a2a import user_id_meta_provider
from google.genai import types


def test_no_history_to_public_search():
    ctx = SimpleNamespace(
        session=SimpleNamespace(
            state={"clean_query": "Cloud SQL pool"}, events=["private history"]
        ),
        user_content=types.Content(parts=[types.Part.from_text(text="internal report")]),
    )
    parts, context_id = callbacks.clean_query_context(ctx, "community", lambda part: part)
    assert [part.text for part in parts] == ["Cloud SQL pool"] and context_id is None
    parts, _ = callbacks.current_question(ctx, "files", lambda part: part)
    assert [part.text for part in parts] == ["internal report"]


@pytest.mark.parametrize(
    "query",
    [
        "",
        "ADR-007 read this",
        "PREFERENCES_ONLY",
        "db 10.0.0.7",
        "Bearer private",
        "someone@example.org",
        "https://example.org",
    ],
)
def test_public_terms_filter(query):
    assert callbacks.public_query(query) == ""


def test_private_identity_comes_from_invocation():
    assert user_id_meta_provider(SimpleNamespace(user_id="reader"), {"user_id": "spoof"}) == {
        "user_id": "reader"
    }
    with pytest.raises(ValueError):
        user_id_meta_provider(SimpleNamespace(user_id=""), {})


def test_ignores_prior_invocations_and_thoughts():
    ctx = SimpleNamespace(
        state={"bug_findings": "stale"},
        session=SimpleNamespace(events=[]),
        invocation_id="today",
        agent_name="bugs",
    )
    callbacks.start_turn(ctx)
    assert not ctx.state["bug_findings"]
    event = SimpleNamespace(
        author="bugs",
        invocation_id="yesterday",
        error_message=None,
        partial=False,
        content=types.Content(
            parts=[types.Part(text="hidden", thought=True), types.Part.from_text(text="BUG-1020")]
        ),
    )
    ctx.session.events.append(event)
    capture = callbacks.capture_response_to_state("bug_findings")
    capture(ctx)
    assert "BUG-1020" not in ctx.state["bug_findings"]
    event.invocation_id = "today"
    capture(ctx)
    assert ctx.state["bug_findings"] == "BUG-1020"


@pytest.mark.parametrize(
    "url", ["http://bad.googleapis.com", "https://example.org", "https://run.app.evil.org"]
)
def test_refuse_untrusted_endpoints(url):
    with pytest.raises(ValueError):
        auth.GoogleADCAuth(url)


async def test_audience_is_bound_to_cloud_run_service(monkeypatch):
    creds = Mock()
    fetch = Mock(return_value=creds)
    monkeypatch.setattr(auth.id_token, "fetch_id_token_credentials", fetch)
    url = "https://files-test.run.app"
    client_auth = auth.GoogleADCAuth(url + "/a2a/app", cloud_run=True)
    async with httpx.AsyncClient(
        auth=client_auth, transport=httpx.MockTransport(lambda request: httpx.Response(200))
    ) as client:
        await client.get(url + "/a2a/app")
        assert fetch.call_args.args[0] == url
        creds.before_request.assert_called_once()
        with pytest.raises(ValueError, match="cross-origin"):
            await client.get("https://other.run.app/")
        creds.before_request.assert_called_once()


def test_no_external_search_for_preferences():
    ctx = SimpleNamespace(state={"clean_query": "PREFERENCES_ONLY"})
    assert "skipped" in callbacks.skip_unsearchable(ctx).parts[0].text
    ctx.state["clean_query"] = "Cloud Run startup"
    assert callbacks.skip_unsearchable(ctx) is None
