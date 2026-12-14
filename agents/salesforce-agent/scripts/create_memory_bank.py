"""Create or reuse a dedicated Memory Bank in the current project and region."""

import os

import vertexai

DISPLAY_NAME = "salesforce-agent-memory"


def ensure_bank(client) -> str:
    engines = client.agent_engines
    matches = [e for e in engines.list() if e.api_resource.display_name == DISPLAY_NAME]
    if len(matches) > 1:
        raise RuntimeError(
            "Multiple banks share this display name. Select an existing ID explicitly."
        )
    if matches:
        print(f"Found {DISPLAY_NAME}")
        engine = matches[0]
    else:
        print(f"Creating {DISPLAY_NAME}")
        engine = engines.create(config={"display_name": DISPLAY_NAME})
    bank_id = engine.api_resource.name.rsplit("/", 1)[-1]
    if not bank_id.isdecimal():
        raise ValueError("Unexpected engine resource name")
    return bank_id


if __name__ == "__main__":
    client = vertexai.Client(
        project=os.environ["GOOGLE_CLOUD_PROJECT"],
        location=os.getenv("MEMORY_BANK_LOCATION", "us-central1"),
    )
    print(f"MEMORY_BANK_ID={ensure_bank(client)}")
