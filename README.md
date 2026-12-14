# GCP Incident Copilot

**A software incident assistant that checks five sources in parallel and returns one diagnosis with supporting evidence.**

An engineer reports that older replicas started failing mTLS handshakes after a certificate rotation. A search result might suggest a workaround that violates the team's security policy. Incident Copilot looks up the previous incident, the architecture decision and the runbook alongside upstream reports. It asks Gemini to identify the likely cause, cite the evidence and suggest a reversible check.

[Run locally](#run-locally) · [Architecture](#architecture) · [Cloud deployment](docs/deployment.md) · [Verification](docs/verification.md)

## Run locally

The demo needs [uv](https://docs.astral.sh/uv/) and Make. It uses Python 3.12, the same Google ADK graph as the deployed design, and synthetic records. The first run downloads the locked Python dependencies. It needs no cloud credentials, API keys or running services.

```bash
git clone https://github.com/Bond007-ops/gcp-incident-copilot.git
cd gcp-incident-copilot
make demo
```

The default question is *Why do older replicas report an mTLS handshake failure after certificate rotation?* An excerpt from the local run follows.

```text
5/5 sources matched (synthetic data)

Candidate [BUG-1020] Stale trust bundle after certificate rotation

Next check: Compare the failing replica's trust bundle with the platform CA version.
Refresh the bundle and roll one replica before expanding the rollout.
Keep peer verification enabled.
```

The response also identifies **ADR-007**, the certificate rotation runbook and two simulated community reports. Try a database incident and a query with no matching evidence.

```bash
cd agents/code-assistant
uv run --frozen --no-dev python -m demo "Cloud SQL too many connections under load"
uv run --frozen --no-dev python -m demo "Zig compiler comptime generics"
```

The [offline implementation](agents/code-assistant/demo.py) ranks local text by word-frequency cosine similarity and uses deterministic formatting. The cloud implementation uses service APIs, embeddings and Gemini. The example makes the routing, join and handling of missing evidence reproducible without a model call.

## Architecture

![Code Assist routes an incident to five specialists. An ADK join waits for the results before Gemini synthesizes a response with sources.](docs/architecture.svg)

1. **Extract the question.** The root agent reads the incident and any supplied artifact. It derives a short technical query for public search. It resets the previous turn's findings before dispatch.
2. **Collect evidence.** Four remote specialists communicate over Agent2Agent (A2A). A fifth specialist runs in the root process. Each branch owns a distinct state field.
3. **Join and explain.** An ADK `JoinNode` waits for all five branches. The synthesizer uses internal decisions for policy, official documentation for product behavior and community reports as hypotheses. It asks for a concrete verification step and flags missing evidence.
4. **Retain context.** Salesforce receives a delegated user ID through A2A metadata. Its memory service can recall a preference in a new conversation without using the question itself as an identity.

| Component | Runtime | Implementation |
| --- | --- | --- |
| [Code Assist](agents/code-assistant/app/agent.py) | Google Agent Runtime | ADK workflow, Gemini, artifact loading, parallel routing and response synthesis |
| [Known bugs](agents/bq-agent/app/search.py) | GKE Autopilot | Vertex AI embeddings, parameterized BigQuery `VECTOR_SEARCH`, top three cosine matches |
| [Decision records](agents/salesforce-agent/app/salesforce_client.py) | Cloud Run | Salesforce OAuth, SOSL, SOQL title fallback, DOCX/PDF/text extraction and Memory Bank |
| [Manuals](agents/code-assistant/app/manuals.py) | Inside Code Assist | Vertex AI Search, a skill in Agent Registry and Google Developer Knowledge MCP |
| [GitHub](agents/github-agent/app/agent.py) | Google Agent Runtime | Hosted GitHub Model Context Protocol (MCP) server with a three-tool read-only allowlist |
| [Stack Exchange](agents/stackexchange-agent/app/agent.py) | Cloud Run | LangGraph, Stack Exchange API and a FastAPI A2A endpoint with no model dependency |

The deployment uses Cloud Storage for manual ingestion, Secret Manager for external credentials, Cloud Build and Artifact Registry for images, and Terraform for GKE. Gemini Enterprise provides the user-facing chat experience.

## Implementation decisions

- **Search indexing can lag.** The Salesforce connector tries full-text search first. If it returns nothing and the query contains a document ID, a constrained title lookup can still retrieve the file. A second check keeps `ADR-0070` from matching `ADR-007`.
- **A nearest neighbor can be irrelevant.** The bug tool validates the 768-dimensional input and binds it as a query parameter. The prompt requires matching symptoms before presenting a resolution. The demo includes a no-match case.
- **User identity crosses a service boundary.** The root derives `user_id` from the invocation. The Files service accepts delegated memory requests from the trusted root through Cloud Run IAM. The OAuth token stays in the service process and refreshes once after a 401.
- **Deployment units stay independent.** Each service owns its Dockerfile, manifest or server entry point, dependency lock and tests. A new library version for document extraction can ship without rebuilding the community search service.

## Verification

The original temporary Google Cloud implementation passed **8 of 8 checkpoints (100/100)**. Code Assist cited `BUG-1020` and `ADR-007` together. A new conversation recalled both a team and a database preference stored under the same user identity.

This public repository reconstructs that implementation after the temporary environment closed. It contains original sample records in place of the private corpus, current versioned service adapters and private deployment defaults. The [verification notes](docs/verification.md) distinguish the original cloud observations from the checks on this source tree.

```bash
# From the repository root
make test       # Independent service environments, A2A discovery and integration tests
make lint       # Ruff and ShellCheck
make validate   # Terraform initialization and validation, no apply
```

The [workflow integration test](agents/code-assistant/tests/test_workflow.py) uses the real ADK runner, an in-process A2A server and a controlled model. It checks the outgoing user metadata and verifies that the synthesizer receives all five results exactly once. [GitHub Actions](.github/workflows/checks.yml) runs the checks without provider secrets.

## Deploy on Google Cloud

Follow the [deployment guide](docs/deployment.md) for prerequisites, service accounts, search indexing, Salesforce setup, model configuration, deployment commands, publishing and teardown. The cloud path creates billable resources. Use a dedicated project and approved sample data.

## Code walkthrough

Start with the [graph definition](agents/code-assistant/app/workflow.py), then follow a request through [query filtering and state capture](agents/code-assistant/app/callbacks.py), [bug retrieval](agents/bq-agent/app/search.py) and the [Salesforce tool](agents/salesforce-agent/app/tools.py). Finish with the [A2A identity converter](agents/salesforce-agent/app/app_utils/a2a.py) and [memory tests](agents/salesforce-agent/tests/test_memory.py).

[Third-party notices](THIRD_PARTY.md) cover the Google Agents CLI templates used for the service adapters and infrastructure.
