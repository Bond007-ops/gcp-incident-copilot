# Deploy Incident Copilot

[Overview](../README.md) · [Verified behavior and limitations](verification.md)

This is the optional **billable** path. Start with `make demo` if you only want to inspect the graph. The commands below target a fresh Google Cloud project. They provision a GKE Autopilot cluster, load balancer, Cloud NAT, Agent Runtime deployments, Cloud Run services, storage, search, embeddings and a Memory Bank. Confirm available quota, model access, enterprise licensing and cost limits before starting.

## 1. Prepare a project and tools

Use Bash, Git, Make, Python 3.12, [uv](https://docs.astral.sh/uv/), the Google Cloud CLI with its beta commands and GKE auth plugin, `kubectl`, `jq`, Terraform 1.11 or newer and ShellCheck. Use a principal authorized to enable APIs, create service accounts and custom roles, grant IAM access, create the listed services and act as the deployment service accounts. Your organization may separate these duties. Use a dedicated project with billing enabled and private, disposable example data.

```bash
git clone https://github.com/Bond007-ops/gcp-incident-copilot.git
cd gcp-incident-copilot
uv python install 3.12
uv tool install google-agents-cli==1.18.0
agents-cli info
make test
make lint
make validate
cp .env.example .env
```

Edit the root `.env`. Set `PROJECT_ID` to your own dedicated project. Leave the default region at `us-central1` for the first run. The cluster is regional. `ZONE` is provided for zonal CLI operations. Keep model inference in `global` and the embedding model, BigQuery dataset, cluster, runtime, skill registry and memory resources in compatible locations. The example uses `gemini-3.5-flash` and `text-embedding-004`. If an account lacks a model, change the setting to a supported equivalent. For a new embedding model, create a **fresh table** and regenerate all document vectors with the same 768-dimensional model used for queries.

```bash
source .env
gcloud auth login
gcloud config set project "$PROJECT_ID"
gcloud config set compute/region "$REGION"
gcloud config set compute/zone "$ZONE"
gcloud auth application-default login
gcloud auth application-default set-quota-project "$PROJECT_ID"
gcloud auth list --filter=status:ACTIVE
gcloud config get-value project
```

The shell helpers load `.env` as shell assignments. Keep it local and review it before sourcing. `scripts/config.sh` stops when the active CLI project differs from the configured project. Never put secret values in that file, an agent directory, a Docker build argument or a Terraform variable.

## 2. Configure search, build access and discovery

```bash
bash scripts/bootstrap.sh
bash scripts/deploy.sh skill
```

[Bootstrap](../scripts/bootstrap.sh) enables APIs, creates four service accounts and writes the sample manuals into a private Cloud Storage bucket. The [importer](../scripts/import_manuals.py) creates a global unstructured [search datastore](https://docs.cloud.google.com/generative-ai-app-builder/docs/create-data-store-es) and imports the `code_manuals/*` prefix incrementally. It polls both operations and rejects partial failures. In the datastore's activity view, check that all four sample files were accepted. Allow time for search indexing.

The [skill publisher](../scripts/publish_skill.py) creates a ZIP with `SKILL.md` at the root and registers it as a standalone skill. Run this creation step once. Check that the skill is active after any organization-required scan. See [registering skills](https://docs.cloud.google.com/agent-registry/register-skills) and [Developer Knowledge MCP](https://developers.google.com/knowledge/mcp). The connector uses ADC and a billing project header.

Confirm the identity used by Cloud Build in this project can build and push images. On a fresh project that uses a default build identity without build permissions, a project administrator can grant the builder role to that specific identity. Inspect the command output before changing IAM.

```bash
gcloud builds get-default-service-account --project "$PROJECT_ID"
```

| Identity | Access |
| --- | --- |
| `incident-root` | Vertex AI, search viewer, Agent Registry viewer, service usage, invocation of the two Cloud Run services |
| `incident-github` | Vertex AI, service usage and the GitHub read secret |
| `incident-files` | Vertex AI, service usage, Memory Bank user and the two Salesforce secrets |
| `incident-community` | No application data roles required |
| `bq-agent-app` | Terraform-managed workload identity, BigQuery job creation and dataset-scoped read access |
| Google-managed Vertex AI service agent | A custom role for Private Service Connect attachment lookup, update and regional operation lookup |

Grant the deploying principal `iam.serviceAccounts.actAs` on the selected service accounts if needed. Use the [Agent Runtime setup guidance](https://docs.cloud.google.com/gemini/platform/build/runtime/setup) for service-agent and custom-identity prerequisites. Build or service identity policies vary by organization.

## 3. Restrict the external integrations

**GitHub.** Use the [hosted GitHub MCP server](https://github.com/github/github-mcp-server) with a read-only token limited to the intended example repositories and issue data. Confirm your organization allows access. The application sets the read-only header and permits only repository search, issue search and issue listing.

**Salesforce.** Use a separate Salesforce developer or sandbox org. Upload the two example text files from [samples/salesforce](../samples/salesforce) into Files. Give a dedicated integration user API access and read access to those files. Configure an External Client App with OAuth enabled, API access and the client credentials flow. Under the app's policies, set the flow's **Run As** principal to this integration user. If the setup form requires a callback URL, use `https://login.salesforce.com/services/oauth2/callback`. The token grant itself requires no browser redirect or refresh token.

Set `SALESFORCE_DOMAIN` in `.env` to your My Domain host, for example `your-org.my.salesforce.com`, without a URL scheme or path. Configure approved egress for any organization IP restrictions. The client authenticates with `client_credentials` and reads [ContentVersion](https://developer.salesforce.com/docs/platform/object-reference/references/standard-objects/object-contentversion.html) records. Review which files the integration user can read before connecting it.

```bash
bash scripts/secrets.sh
```

The script reads the GitHub token, Salesforce client ID and Salesforce client secret from hidden terminal prompts. It creates the three entries in Secret Manager and grants access per secret. Existing secret names are reused. Choose unique names in a new project. Deployments pass secret references to Agents CLI. Redeploy a consumer after rotating a secret.

## 4. Ship the specialists

Run every command from the repository root. The [deployment script](../scripts/deploy.sh) keeps each service in its own build context. The GitHub agent uses [Agent Runtime](https://docs.cloud.google.com/gemini/platform/build/runtime), the Stack Exchange and Salesforce services use IAM-protected Cloud Run, and known-bug retrieval runs inside a private GKE network.

```bash
bash scripts/deploy.sh github
bash scripts/deploy.sh github-status
```

The first command starts a deployment in the background. Repeat the status command until it reports success. Keep the generated, ignored `agents/github-agent/deployment_metadata.json` locally. The script uses its runtime resource name to assemble the A2A card address and checks the project and region.

```bash
bash scripts/deploy.sh stackexchange
bash scripts/deploy.sh seed
bash scripts/deploy.sh bugs
```

The community service publishes the Cloud Run URL in its agent card after creation. The [seed command](../agents/bq-agent/scripts/seed_bugs.py) creates four sample bugs with document embeddings. It refuses to overwrite an existing table. Skip seeding when using an already compatible dataset. Use strings for `bug_id`, `title`, `description` and `resolution`, plus a repeated FLOAT64 field called `description_embedding`.

The GKE deployment invokes Terraform through Agents CLI. It creates the [network, cluster and Kubernetes objects](../agents/bq-agent/deployment/terraform/single-project/service.tf), including a private load balancer. Terraform state stays local and must be protected. The command also creates an attachment for the root's [Private Service Connect interface](https://docs.cloud.google.com/gemini/platform/scale/runtime/private-service-connect-interface). If a private IP has not yet appeared, wait for the Service and repeat the `bugs` command. No public IP is needed.

To inspect the GKE deployment from an authorized development machine, use a local port forward. The card itself advertises the private service address.

```bash
kubectl -n bq-agent get pods,service
kubectl -n bq-agent port-forward svc/bq-agent 8080:8080
# In a second terminal
curl -fsS http://127.0.0.1:8080/a2a/app/.well-known/agent-card.json | jq .name
```

## 5. Configure user-scoped memory

```bash
bash scripts/deploy.sh salesforce
bash scripts/deploy.sh memory
```

The first deployment can run with ephemeral memory. The [memory helper](../agents/salesforce-agent/scripts/create_memory_bank.py) reuses the regional engine named `salesforce-agent-memory` or creates one if absent. Copy the printed numeric `MEMORY_BANK_ID` into the root `.env`, then deploy the Files service again.

```bash
bash scripts/deploy.sh salesforce
```

The enabled [Memory Bank](https://docs.cloud.google.com/gemini/platform/scale/memory-bank/setup) stores information from the session. Only use approved example messages. The root must be trusted to assign the current user's ID. A direct A2A call that omits the ID is rejected when persistent memory is enabled. Do not add `allUsers` as an invoker.

## 6. Connect the root and publish

```bash
bash scripts/deploy.sh root
bash scripts/deploy.sh root-status
```

Repeat the status command until it succeeds. The script resolves all four agent cards and deploys the graph. Local ADC access tokens authorize the deployment commands. The running agent uses its workload identity to obtain scoped Google API credentials and audience-bound Cloud Run ID tokens.

Create a **global Gemini Enterprise app** in the same project, configure Google Identity for sign-in, and put the app's actual engine ID in `GEMINI_APP_ID`. The suggested default is `enterprise-app`. Use a deployment identity with permission to register an agent on that app.

```bash
bash scripts/deploy.sh publish
```

Open the app's agent management page, locate **Code Assist**, and grant the intended test principal the Agent User permission. Keep administrative sharing rights separate from end-user access. If your organization requires agent approval, complete that step before testing.

## 7. Verify the cloud path

| Probe | Expected observation |
| --- | --- |
| Ask which upstream repository contains Google's Python ADK | GitHub returns a repository link |
| Ask why older replicas fail an mTLS handshake after certificate rotation, explicitly mentioning ADR-007 | The response should compare BUG-1020 and the decision record and suggest a trust-bundle check |
| Ask about Cloud SQL connection exhaustion after scaling out | Check the incident ID and compare the recommendation with the connection budget manual |
| Ask for an unknown decision ID such as ADR-999 | Check that no invented document is cited |
| State a team and database preference, then open a new conversation after memory generation and ask what was saved | The same user should recover both details. A different authorized test identity should not recover them |

For an independent runtime check, use the API resource in the ignored metadata file. The URL below is the ADK runtime URL. The A2A card instead uses the `/reasoningEngines/v1/…/api/a2a/app/.well-known/agent-card.json` path.

```bash
source .env
resource="$(jq -er .remote_agent_runtime_id agents/github-agent/deployment_metadata.json)"
cd agents/github-agent
agents-cli run --url "https://$REGION-aiplatform.googleapis.com/v1/$resource" \
  --mode adk "Find the google/adk-python repository"
```

To test the bug specialist over A2A, use an authorized machine with a route to the cluster's VPC and a Kubernetes context set to the example cluster. Run this block from the repository root.

```bash
ip="$(kubectl -n bq-agent get service bq-agent -o jsonpath='{.status.loadBalancer.ingress[0].ip}')"
cd agents/bq-agent
agents-cli run --url "http://$ip:8080" --mode a2a "Have we seen a memory leak in a background worker?"
```

For an interactive development session, `agents-cli install` and `agents-cli playground` run from a service directory with its required environment exported. For example, the BigQuery agent can be tested locally after seeding by running the following from the repository root. The developer needs ADC, dataset read permission, BigQuery job creation and prediction access. Keep the playground on localhost.

```bash
source scripts/config.sh
cd agents/bq-agent
agents-cli install
agents-cli playground
```

If a request fails, check the service identity and invoker grants, the A2A card's advertised URL, PSC connectivity, indexing status and matching embedding dimensions. Inspect service logs without enabling prompt capture or printing tokens.

## 8. Clean up

Remove the Code Assist registration and the two Agent Runtime deployments before detaching the private network. Delete the dedicated Memory Bank and any retained example memories. Remove the network attachment before destroying the GKE network. If you are retaining the project, start with a Terraform destroy **plan** and review the resources in the saved state.

```bash
source .env
terraform -chdir=agents/bq-agent/deployment/terraform/single-project plan -destroy \
  -var="project_id=$PROJECT_ID" -var="region=$REGION" -var="bug_dataset=$BQ_DATASET"
```

Delete only resources owned by this deployment, including the two Cloud Run services, Artifact Registry images, sample datastore, storage bucket, example dataset, registry skill, secrets and unused service accounts. Revoke the GitHub token and Salesforce client grant, then check billing. For a dedicated disposable project, project deletion after confirming ownership and retention requirements is an alternative. A local checkout removal has no effect on cloud billing.
