"""Use ephemeral memory in development and a regional Memory Bank when configured."""

import os

from google.adk.memory import InMemoryMemoryService
from google.adk.memory.vertex_ai_memory_bank_service import VertexAiMemoryBankService


def memory_service():
    if memory_id := os.getenv("MEMORY_BANK_ID"):
        if not memory_id.isdecimal():
            raise ValueError("MEMORY_BANK_ID must be a numeric engine ID")
        return VertexAiMemoryBankService(
            project=os.environ["GOOGLE_CLOUD_PROJECT"],
            location=os.getenv("MEMORY_BANK_LOCATION", "us-central1"),
            agent_engine_id=memory_id,
        )
    return InMemoryMemoryService()
