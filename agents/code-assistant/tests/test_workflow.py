"""In-process integration across ADK, A2A discovery, JSON-RPC and the graph join."""

from contextlib import AsyncExitStack

import httpx
from a2a.server.tasks import InMemoryTaskStore
from app.app_utils.a2a import attach_a2a_routes, user_id_meta_provider
from app.callbacks import (
    capture_response_to_state,
    current_question,
    start_turn,
)
from app.workflow import build_workflow
from fastapi import FastAPI
from google.adk.agents import Agent
from google.adk.agents.remote_a2a_agent import RemoteA2aAgent
from google.adk.apps import App
from google.adk.models.base_llm import BaseLlm
from google.adk.models.llm_response import LlmResponse
from google.adk.runners import InMemoryRunner
from google.genai import types


class FixedModel(BaseLlm):
    """Emit a controlled response without any model API."""

    model: str = "fixture"
    answer: str

    async def generate_content_async(self, llm_request, stream=False):
        text = self.answer or str(llm_request.config.system_instruction)
        yield LlmResponse(content=types.Content(role="model", parts=[types.Part(text=text)]))


def fixed(name, text, **options):
    return Agent(
        name=name, description="Local integration fixture", model=FixedModel(answer=text), **options
    )


async def test_five_branch_graph_and_remote_callbacks():
    async with AsyncExitStack() as stack:
        server = FastAPI()
        remote = fixed("salesforce_agent", "Decision ADR-007")
        peer = InMemoryRunner(app=App(name="app", root_agent=remote))
        stack.push_async_callback(peer.close)
        await attach_a2a_routes(
            server,
            agent=remote,
            runner=peer,
            task_store=InMemoryTaskStore(),
            rpc_path="/a2a/app",
            app_url="https://specialist.example.org",
        )
        calls = []

        async def record(request):
            if request.method == "POST":
                calls.append((await request.aread()).decode())

        client = await stack.enter_async_context(
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=server), event_hooks={"request": [record]}
            )
        )
        specialist = RemoteA2aAgent(
            name="salesforce_agent",
            description="A2A integration test",
            agent_card="https://specialist.example.org/a2a/app/.well-known/agent-card.json",
            httpx_client=client,
            use_legacy=False,
            context_builder=current_question,
            a2a_request_meta_provider=user_id_meta_provider,
            after_agent_callback=capture_response_to_state("salesforce_findings"),
        )
        graph = build_workflow(
            fixed(
                "query_extractor",
                "mTLS error",
                output_key="clean_query",
                before_agent_callback=start_turn,
            ),
            [
                specialist,
                fixed("bug_db_agent", "BUG-1020", output_key="bug_findings"),
                fixed("manual_search_agent", "Handbook", output_key="manual_findings"),
                fixed("github_agent", "Upstream issue", output_key="github_findings"),
                fixed("stackexchange_agent", "Discussion", output_key="stackexchange_findings"),
            ],
            fixed(
                "code_assist_synthesizer",
                "",
                instruction="Summarize {salesforce_findings?} {bug_findings?} {manual_findings?} "
                "{github_findings?} {stackexchange_findings?}",
            ),
        )
        runner = InMemoryRunner(app=App(name="app", root_agent=graph))
        stack.push_async_callback(runner.close)
        session = await runner.session_service.create_session(app_name="app", user_id="reader-a")
        message = types.Content(role="user", parts=[types.Part(text="Explain this incident")])
        events = [
            event
            async for event in runner.run_async(
                user_id="reader-a", session_id=session.id, new_message=message
            )
        ]
        assert calls and "reader-a" in calls[0] and "Explain this incident" in calls[0]
        results = [
            e.content.parts[0].text
            for e in events
            if e.author == "code_assist_synthesizer" and e.content
        ]
        assert len(results) == 1
        for phrase in ["ADR-007", "BUG-1020", "Handbook", "Upstream issue", "Discussion"]:
            assert phrase in results[0]
