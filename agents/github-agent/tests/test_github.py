import importlib

import pytest


@pytest.fixture
def agent(monkeypatch):
    monkeypatch.setenv("GITHUB_PERSONAL_ACCESS_TOKEN", "local-test-only")
    return importlib.import_module("app.agent")


def test_read_only_scope(agent):
    tools = agent.root_agent.tools[0]
    assert tools.tool_filter == ["search_repositories", "search_issues", "list_issues"]
    assert tools.connection_params.headers["X-MCP-Readonly"] == "true"
    assert tools.connection_params.url == "https://api.githubcopilot.com/mcp/"
    assert "local-test-only" not in agent.root_agent.instruction


def test_rejects_other_origins(agent, monkeypatch):
    monkeypatch.setenv("GITHUB_MCP_URL", "https://example.invalid/mcp/")
    with pytest.raises(ValueError, match="hosted"):
        agent.github_tools()


def test_missing_token_fails_closed(agent, monkeypatch):
    monkeypatch.delenv("GITHUB_PERSONAL_ACCESS_TOKEN")
    with pytest.raises(ValueError, match="secret reference"):
        agent.github_tools()
