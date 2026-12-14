"""Offline ADK run. The graph is real. Retrieval and synthesis use local fixtures."""

import argparse
import asyncio
import json
import re
from collections import Counter
from math import sqrt
from pathlib import Path

from app.workflow import build_workflow
from google.adk.apps import App
from google.adk.runners import InMemoryRunner
from google.adk.workflow import FunctionNode
from google.genai import types

SAMPLES = Path(__file__).resolve().parents[2] / "samples"
DEFAULT = "Why do older replicas report an mTLS handshake failure after certificate rotation?"
STOP = set(
    "the and why are our with have does after when this that from for under what before".split()
)


def corpus() -> dict[str, list[dict]]:
    sources = json.loads((SAMPLES / "community.json").read_text())
    sources["bug_db_agent"] = [
        {
            "id": row["bug_id"],
            "text": row["title"] + ". " + row["description"],
            "resolution": row["resolution"],
        }
        for row in json.loads((SAMPLES / "bugs.json").read_text())
    ]
    for name, directory in [("manual_search_agent", "manuals"), ("salesforce_agent", "salesforce")]:
        sources[name] = []
        for file in sorted((SAMPLES / directory).glob("*.txt")):
            title, body = file.read_text().split("\n\n", 1)
            sources[name].append({"id": title, "text": body.strip()})
    return sources


def terms(text: str) -> Counter:
    return Counter(
        x
        for x in re.findall(r"[a-z0-9]+(?:-\d+)?", text.casefold())
        if x not in STOP and len(x) > 2
    )


def similarity(query: str, text: str) -> float:
    a, b = terms(query), terms(text)
    dot = sum(a[key] * b[key] for key in a.keys() & b.keys())
    norms = sqrt(sum(v * v for v in a.values()) * sum(v * v for v in b.values()))
    return dot / norms if norms else 0.0


def local_source(name, documents):
    async def retrieve(node_input):
        scores = [(similarity(node_input, row["id"] + " " + row["text"]), row) for row in documents]
        score, best = max(scores, key=lambda pair: pair[0], default=(0.0, {}))
        return best if score >= 0.10 else {}

    return FunctionNode(func=retrieve, name=name)


def extract(ctx):
    return " ".join(p.text for p in ctx.user_content.parts if p.text)


def synthesize(node_input):
    matches = {name: row for name, row in sorted(node_input.items()) if row}
    lines = [f"{len(matches)}/{len(node_input)} sources matched (synthetic data)"]
    if bug := matches.get("bug_db_agent"):
        lines.append(f"Candidate [{bug['id']}] {bug['text'].split('. ')[0]}")
        lines.append(f"Next check: {bug['resolution']}")
    else:
        lines.append("No matching incident. No resolution inferred.")
    for name in ["salesforce_agent", "manual_search_agent"]:
        if row := matches.get(name):
            lines.append(f"[{row['id']}] {row['text']}")
    for name in ["github_agent", "stackexchange_agent"]:
        if row := matches.get(name):
            lines.append(f"[{row['id']}, synthetic] {row['text']}")
    return {"answer": "\n\n".join(lines)}


async def investigate(question: str) -> str:
    graph = build_workflow(
        FunctionNode(func=extract, name="query_extractor"),
        [local_source(name, docs) for name, docs in corpus().items()],
        FunctionNode(func=synthesize, name="code_assist_synthesizer"),
    )
    runner = InMemoryRunner(app=App(name="app", root_agent=graph))
    answer = None
    try:
        session = await runner.session_service.create_session(app_name="app", user_id="demo")
        message = types.Content(role="user", parts=[types.Part.from_text(text=question)])
        async for event in runner.run_async(
            user_id="demo", session_id=session.id, new_message=message
        ):
            if event.error_message:
                raise RuntimeError(event.error_message)
            if isinstance(event.output, dict) and "answer" in event.output:
                answer = event.output["answer"]
        if not answer:
            raise RuntimeError("The join did not produce an answer")
        return answer
    finally:
        await runner.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("question", nargs="?", default=DEFAULT)
    args = parser.parse_args()
    print(asyncio.run(investigate(args.question)))
