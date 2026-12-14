"""A2A serving surface. Authentication is enforced by Cloud Run IAM."""

import os
from contextlib import asynccontextmanager

from a2a.server.tasks import InMemoryTaskStore
from fastapi import FastAPI
from google.adk.artifacts import InMemoryArtifactService
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService

from app.agent import app as adk_app
from app.app_utils.a2a import attach_a2a_routes
from app.memory import memory_service


@asynccontextmanager
async def lifespan(api: FastAPI):
    runner = Runner(
        app=adk_app,
        session_service=InMemorySessionService(),
        memory_service=memory_service(),
        artifact_service=InMemoryArtifactService(),
        auto_create_session=True,
    )
    api.state.runner = runner
    await attach_a2a_routes(
        api,
        agent=adk_app.root_agent,
        runner=runner,
        task_store=InMemoryTaskStore(),
        rpc_path="/a2a/app",
        app_url=os.getenv("APP_URL", "http://127.0.0.1:8080").rstrip("/"),
    )
    try:
        yield
    finally:
        await runner.close()


app = FastAPI(title="Salesforce Files", lifespan=lifespan, docs_url=None, redoc_url=None)


@app.get("/healthz")
def health():
    return {"status": "ok"}
