# Verification and limitations

[Project overview](../README.md) · [Deployment guide](deployment.md)

## Original cloud run

The temporary environment was closed after all eight checks passed. These observations describe that run. The service URLs, student account, private documents, credentials and grading screen are excluded from this repository.

| Capability | Observation |
| --- | --- |
| Manual retrieval | The global search datastore imported all 16 source documents. |
| GitHub | An Agent Runtime deployment searched repositories through GitHub MCP. |
| Stack Exchange | Cloud Run exposed the LangGraph specialist through an A2A agent card. |
| Bug history | The GKE specialist retrieved a known background-worker incident using BigQuery vector search. |
| Parallel workflow | The root combined internal and external evidence into a single response. |
| Enterprise access | An authorized user invoked Code Assist in Gemini Enterprise. |
| Salesforce Files | Twelve files were available. After the indexing fallback was added, the root cited ADR-007 alongside BUG-1020 for the mTLS incident. |
| Cross-session memory | A new conversation recalled the Payments team and Spanner preference without either term in the recall prompt. The Memory Bank view showed the fact under the corresponding user scope. |

The score was **100/100**. There is no persistent endpoint or active cloud deployment associated with this repository.

## Reconstructed public version

The published source was rebuilt from the completed configuration and adapted ADK templates. It is designed for a new account and project. The demonstration records reproduce the diagnostic scenarios with newly written text. They contain no copies of the private documents or live search responses.

| Check | What it exercises | Evidence boundary |
| --- | --- | --- |
| `make demo` | ADK workflow scheduling, five branches, join, ranking and response formatting | In-memory session and local fixtures |
| `make test` | Query validation, mocked provider calls, real DOCX parsing, retry behavior, identity forwarding, A2A cards, JSON-RPC requests, synthesis and setup helpers | No real model inference or provider credentials |
| `make lint` | Python formatting, Python static checks and shell checks | Source analysis |
| `make validate` | Terraform syntax and provider schema validation | No cloud plan or resource creation |
| [CI](https://github.com/Bond007-ops/gcp-incident-copilot/actions/workflows/checks.yml) | Repeatable checks for pushes and pull requests | Runs in the GitHub-hosted environment when Actions is enabled |

The reconstructed project passed **76 local tests** across the five independently locked services and setup helpers. Terraform validation, Ruff, ShellCheck and the four local Agents CLI deployment preflights passed. Checks requiring live cloud credentials were skipped.

The example output in the README is a line-wrapped excerpt of the offline demo. A cloud answer depends on provider availability, indexing, model behavior and the records visible to each integration. The public reconstruction has not been redeployed into the closed project.

### How the public configuration differs

The temporary environment made the Stack Exchange and Salesforce endpoints publicly invokable and advertised an external GKE load balancer. The reproducible deployment limits Cloud Run invocation to the root service identity and connects to an internal GKE load balancer through Private Service Connect. This matters because the Salesforce endpoint accepts delegated user metadata.

The original root used the platform-managed reasoning engine identity with Vertex AI User and Discovery Engine Viewer access. This version assigns those roles to a dedicated root account and limits secret access to the two integrations that need it. The original BigQuery table was already populated. Seeding in this repository is a separate, optional developer operation, and the running specialist has read-only dataset access.

## Reproduction cases

Run `uv run --frozen python -m demo "QUESTION"` from `agents/code-assistant`.

| Question | Expected offline evidence |
| --- | --- |
| Why do older replicas report an mTLS handshake failure after certificate rotation? | BUG-1020, ADR-007, certificate rotation runbook |
| Cloud SQL too many connections under load | BUG-1004, ADR-014 |
| Memory leak in background worker | BUG-1051 |
| FastAPI startup dependency upgrade | BUG-1001 |
| Zig compiler comptime generics | No matching incident and no invented bug ID |

## Operational boundaries

- GitHub and Salesforce use application credentials. Every authorized user can potentially see the integration account's data. Limit those accounts to a shared approved corpus. Per-user access to source documents would require a separate authorization design.
- A2A metadata carries identity across a trusted hop. It does not authenticate the caller. Keep the Salesforce service private and limit the ability to invoke it directly. Protect access to the root API and use an authenticated front end that assigns user IDs.
- The public-query filter reduces accidental disclosure. It cannot guarantee complete redaction. Only use prompts approved for the configured external services. Review what may be retained before enabling persistent memory.
- The private GKE listener uses HTTP inside a dedicated VPC. Use authenticated encrypted service-to-service transport and enforce workload-level restrictions before connecting sensitive production datasets.
- A branch can report an empty result or a provider failure. A graph-level failure can still abort an invocation. The current design does not guarantee partial output on every timeout. Session and A2A task state held in a Cloud Run process can disappear during a restart.
