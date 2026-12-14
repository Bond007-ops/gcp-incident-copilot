"""Expose the graph through A2A JSON-RPC 1.0 and the 0.3 compatibility binding."""

import os
from uuid import uuid4

from a2a.server.agent_execution import AgentExecutor, RequestContext
from a2a.server.events import EventQueue
from a2a.server.request_handlers import DefaultRequestHandler
from a2a.server.routes import (
    add_a2a_routes_to_fastapi,
    create_agent_card_routes,
    create_jsonrpc_routes,
)
from a2a.server.tasks import InMemoryTaskStore
from a2a.types import AgentCapabilities, AgentCard, AgentInterface, AgentSkill, Message, Part, Role
from fastapi import FastAPI

from app.agent import graph


class SearchExecutor(AgentExecutor):
    async def execute(self, context: RequestContext, event_queue: EventQueue) -> None:
        result = await graph.ainvoke({"query": context.get_user_input()})
        await event_queue.enqueue_event(
            Message(
                message_id=str(uuid4()),
                context_id=context.context_id,
                role=Role.ROLE_AGENT,
                parts=[Part(text=result["findings"])],
            )
        )

    async def cancel(self, context: RequestContext, event_queue: EventQueue) -> None:
        # Single-message responses create no persistent task.
        return None


def create_app(public_url: str) -> FastAPI:
    app = FastAPI(title="Stack Exchange specialist", docs_url=None, redoc_url=None)
    card = AgentCard(
        name="stackexchange_agent",
        description="Find relevant Stack Overflow discussions.",
        version="1.0.0",
        supported_interfaces=[
            AgentInterface(
                protocol_binding="JSONRPC",
                protocol_version=version,
                url=public_url.rstrip("/") + "/",
            )
            for version in ("1.0", "0.3")
        ],
        capabilities=AgentCapabilities(streaming=False),
        default_input_modes=["text/plain"],
        default_output_modes=["text/plain"],
        skills=[
            AgentSkill(
                id="questions",
                name="Search Stack Overflow",
                description="Search community questions by relevance.",
                tags=["stackoverflow", "search"],
            )
        ],
    )
    handler = DefaultRequestHandler(
        agent_executor=SearchExecutor(), task_store=InMemoryTaskStore(), agent_card=card
    )
    add_a2a_routes_to_fastapi(
        app,
        agent_card_routes=create_agent_card_routes(card),
        jsonrpc_routes=create_jsonrpc_routes(handler, rpc_url="/", enable_v0_3_compat=True),
    )
    return app


app = create_app(os.getenv("PUBLIC_URL", "http://127.0.0.1:8080"))
