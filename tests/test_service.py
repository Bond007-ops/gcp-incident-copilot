"""Run inside each independently locked service environment from its directory."""

import importlib
from pathlib import Path

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def service(monkeypatch):
    settings = {
        "GOOGLE_CLOUD_PROJECT": "example-project",
        "GOOGLE_CLOUD_LOCATION": "global",
        "GOOGLE_GENAI_USE_VERTEXAI": "true",
        "GITHUB_PERSONAL_ACCESS_TOKEN": "offline-only",
        "GITHUB_AGENT_URL": "https://us-central1-aiplatform.googleapis.com/demo/.well-known/agent-card.json",
        "STACKEXCHANGE_AGENT_URL": "https://community-demo.run.app/.well-known/agent-card.json",
        "SALESFORCE_AGENT_URL": "https://files-demo.run.app/a2a/app/.well-known/agent-card.json",
        "BQ_AGENT_URL": "http://10.0.0.12:8080/a2a/app/.well-known/agent-card.json",
        "APP_URL": "https://agent.example.org",
        "PUBLIC_URL": "https://agent.example.org",
        "PYTHON_DOTENV_DISABLED": "1",
    }
    for key, value in settings.items():
        monkeypatch.setenv(key, value)
    for key in (
        "GOOGLE_CLOUD_AGENT_ENGINE_ID",
        "LOGS_BUCKET_NAME",
        "SESSION_SERVICE_URI",
        "MEMORY_BANK_ID",
    ):
        monkeypatch.delenv(key, raising=False)
    is_stack = Path.cwd().name == "stackexchange-agent"
    server = importlib.import_module("app.server" if is_stack else "app.fast_api_app")
    if is_stack:
        return server.create_app(settings["PUBLIC_URL"]), ""
    return server.app, "/a2a/app"


def test_a2a_discovery(service):
    application, prefix = service
    with TestClient(application) as client:
        response = client.get(
            prefix + "/.well-known/agent-card.json", headers={"A2A-Version": "1.0"}
        )
        assert response.status_code == 200
        card = response.json()
        assert card["name"] and card["skills"]
        assert "https://agent.example.org" in response.text
        assert "offline-only" not in response.text
        legacy = client.get(prefix + "/.well-known/agent-card.json")
        assert legacy.status_code == 200
        assert "https://agent.example.org" in legacy.text
