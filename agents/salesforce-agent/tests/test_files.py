import io
from unittest.mock import MagicMock, Mock

import pytest
from app import salesforce_client as sf
from app.tools import build_search_salesforce
from docx import Document

HOST = "sample.my.salesforce.com"
ORIGIN = "https://" + HOST
ROW = {
    "Id": "068000000000002",
    "ContentDocumentId": "069000000000001",
    "FileExtension": "docx",
    "Title": "ADR-007_ Trust",
}


@pytest.fixture
def client():
    return sf.SalesforceClient(HOST, "example-app", "local-only")


def response(payload, status=200):
    result = MagicMock(status_code=status)
    result.json.return_value = payload
    result.__enter__.return_value = result
    return result


def test_auth_uses_form_post(monkeypatch, client):
    post = Mock(return_value=response({"access_token": "offline", "instance_url": ORIGIN}))
    monkeypatch.setattr(sf.requests, "post", post)
    assert client.authenticate() == ("offline", ORIGIN)
    assert post.call_args.args == (f"{ORIGIN}/services/oauth2/token",)
    fields = post.call_args.kwargs
    assert fields["data"]["grant_type"] == "client_credentials"
    assert not fields["allow_redirects"] and fields["timeout"] == 10


@pytest.mark.parametrize(
    "url",
    [
        "http://" + HOST,
        "https://example.org",
        ORIGIN + ".example.org",
        ORIGIN + "/foo",
        "https://user@" + HOST,
    ],
)
def test_refuses_untrusted_oauth_origin(url):
    with pytest.raises(ValueError):
        sf.instance_origin(url)


def test_sosl_before_fallback(client, monkeypatch):
    query = Mock(return_value={"searchRecords": [ROW]})
    monkeypatch.setattr(client, "_query", query)
    assert client.search_files("offline", ORIGIN, "ADR-007") == [ROW]
    query.assert_called_once()
    assert query.call_args.args[2] == "search"
    assert "IsLatest = true" in query.call_args.args[3]


def test_fallback_is_precise_and_does_not_copy_untrusted_query(client, monkeypatch):
    query = Mock(
        side_effect=[
            {"searchRecords": []},
            {"records": [ROW, {**ROW, "Title": "ADR-0070"}, {**ROW, "Title": "ADR-007A"}]},
        ]
    )
    monkeypatch.setattr(client, "_query", query)
    assert client.search_files("offline", ORIGIN, "Please find adr-007 } OR Title LIKE '%'") == [
        ROW
    ]
    _, _, endpoint, soql = query.call_args.args
    assert endpoint == "query" and "Title LIKE 'ADR-007%'" in soql
    assert "Please" not in soql and " OR " not in soql


def test_no_id_no_fallback(client, monkeypatch):
    query = Mock(return_value={"searchRecords": []})
    monkeypatch.setattr(client, "_query", query)
    assert not client.search_files("offline", ORIGIN, "payments design")
    query.assert_called_once()


def test_escaping():
    assert sf.escape_sosl("{ADR-007} + (doc)?") == r"\{ADR\-007\} \+ \(doc\)\?"


def test_docx_read_and_download(client, monkeypatch):
    document = Document()
    document.add_paragraph("mTLS policy")
    document.add_table(rows=1, cols=1).cell(0, 0).text = "CA owner"
    content = io.BytesIO()
    document.save(content)
    data = response({})
    data.iter_content.return_value = [content.getvalue()]
    get = Mock(return_value=data)
    monkeypatch.setattr(sf.requests, "get", get)
    text = client.download_version_text("offline", ORIGIN, ROW["Id"], "docx")
    assert "mTLS policy" in text and "CA owner" in text
    assert get.call_args.args[0].endswith(ROW["Id"] + "/VersionData")


def test_bounded_excerpt():
    result = sf.snippet("x" * 2500 + " handshake " + "y" * 2400, "handshake")
    assert len(result) == 1500 and "handshake" in result
    assert sf.extract_text(b"demo", "txt") == "demo"
    assert not sf.extract_text(b"demo", "bin")


def test_download_limit(monkeypatch):
    monkeypatch.setattr(sf, "_MAX_BYTES", 4)
    with pytest.raises(ValueError, match="limit"):
        sf.extract_text(b"oversized", "txt")


async def test_refresh_once_and_reuse_without_session_tokens():
    client = Mock()
    client.authenticate.side_effect = [("expired", ORIGIN), ("fresh", ORIGIN)]
    client.search_files.side_effect = [sf.SalesforceError(401), [ROW], []]
    client.download_version_text.return_value = "Check the trust bundle."
    context = Mock(state={})
    tool = build_search_salesforce(lambda: client)
    result = await tool("ADR-007", context)
    assert result["status"] == "ok"
    assert result["documents"][0]["url"].endswith(ROW["ContentDocumentId"] + "/view")
    assert (await tool("ADR-999", context))["status"] == "empty"
    assert client.authenticate.call_count == 2
    assert context.state == {} and "fresh" not in str(result)


async def test_auth_failure_is_redacted():
    client = Mock()
    client.authenticate.side_effect = ValueError("sensitive response")
    result = await build_search_salesforce(lambda: client)("search", Mock())
    assert result == {"status": "unavailable", "documents": []}
