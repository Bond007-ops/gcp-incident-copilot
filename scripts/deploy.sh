#!/usr/bin/env bash
# Deploy one component at a time. See docs/deployment.md for the dependency order.
set -euo pipefail
# shellcheck source=scripts/config.sh
source "$(dirname "$0")/config.sh"

common="GOOGLE_CLOUD_LOCATION=global,GOOGLE_GENAI_USE_VERTEXAI=True,MODEL=$MODEL"
card_path="/a2a/app/.well-known/agent-card.json"

github_card() {
  local resource
  resource="$(jq -er '.remote_agent_runtime_id' agents/github-agent/deployment_metadata.json)"
  if [[ "$resource" != "projects/$PROJECT_NUMBER/locations/$REGION/reasoningEngines/"* &&
        "$resource" != "projects/$PROJECT_ID/locations/$REGION/reasoningEngines/"* ]]; then
    echo "Unexpected GitHub Agent Runtime resource. Check the project and region." >&2
    exit 2
  fi
  printf 'https://%s-aiplatform.googleapis.com/reasoningEngines/v1/%s/api%s' "$REGION" "$resource" "$card_path"
}

bug_ip() {
  local ip
  ip="$(kubectl -n bq-agent get service bq-agent -o jsonpath='{.status.loadBalancer.ingress[0].ip}')"
  if [[ ! "$ip" =~ ^10\.0\.[0-9]+\.[0-9]+$ ]]; then
    echo "Waiting for the private bq-agent IP. Check kubectl and the load balancer." >&2
    exit 2
  fi
  printf '%s' "$ip"
}

case "${1:-}" in
  github)
    agent_deploy github-agent --service-account "$GH_SA" --update-env-vars "$common" \
      --update-secrets "GITHUB_PERSONAL_ACCESS_TOKEN=$GITHUB_SECRET_NAME:latest" --no-wait
    ;;
  stackexchange)
    image="$REGION-docker.pkg.dev/$PROJECT_ID/agents/stackexchange-agent:latest"
    (cd agents/stackexchange-agent && gcloud builds submit --project="$PROJECT_ID" --tag "$image" .)
    gcloud run deploy stackexchange-agent --project="$PROJECT_ID" --image "$image" \
      --region "$REGION" --no-allow-unauthenticated --service-account="$SE_SA" --port 8080
    url="$(run_url stackexchange-agent)"
    gcloud run services update stackexchange-agent --project="$PROJECT_ID" --region="$REGION" \
      --update-env-vars="PUBLIC_URL=$url"
    allow_root stackexchange-agent
    printf '%s/.well-known/agent-card.json\n' "$url"
    ;;
  seed)
    (cd agents/bq-agent && uv run --frozen python -m scripts.seed_bugs)
    ;;
  bugs)
    agent_deploy bq-agent --update-env-vars \
      "$common,BQ_DATASET=$BQ_DATASET,BQ_TABLE=$BQ_TABLE,BQ_LOCATION=$REGION,EMBEDDING_MODEL=$EMBEDDING_MODEL"
    ip="$(bug_ip)"
    kubectl -n bq-agent set env deployment/bq-agent "APP_URL=http://$ip:8080"
    kubectl -n bq-agent rollout status deployment/bq-agent --timeout=15m
    if ! gcloud compute network-attachments describe incident-root --project="$PROJECT_ID" \
        --region="$REGION" >/dev/null 2>&1; then
      gcloud compute network-attachments create incident-root --project="$PROJECT_ID" \
        --region="$REGION" --subnets=bq-agent-subnet --connection-preference=ACCEPT_MANUAL
    fi
    printf 'http://%s:8080%s\n' "$ip" "$card_path"
    ;;
  skill)
    python3 scripts/publish_skill.py
    ;;
  memory)
    (cd agents/salesforce-agent && uv run --frozen python scripts/create_memory_bank.py)
    ;;
  salesforce)
    [[ "$SALESFORCE_DOMAIN" != YOUR_* ]] || { echo "Set SALESFORCE_DOMAIN first." >&2; exit 2; }
    vars="$common,GOOGLE_CLOUD_PROJECT=$PROJECT_ID,SALESFORCE_DOMAIN=$SALESFORCE_DOMAIN"
    vars+=",SALESFORCE_API_VERSION=$SALESFORCE_API_VERSION,MEMORY_BANK_LOCATION=$MEMORY_BANK_LOCATION"
    if [[ -n "${MEMORY_BANK_ID:-}" ]]; then
      [[ "$MEMORY_BANK_ID" =~ ^[0-9]+$ ]] || exit 2
      vars+=",MEMORY_BANK_ID=$MEMORY_BANK_ID"
    fi
    agent_deploy salesforce-agent --service-account "$SF_SA" --update-env-vars "$vars" \
      --update-secrets "SALESFORCE_CLIENT_ID=$SF_ID_SECRET_NAME:latest,SALESFORCE_CLIENT_SECRET=$SF_KEY_SECRET_NAME:latest"
    url="$(run_url salesforce-agent)"
    gcloud run services update salesforce-agent --project="$PROJECT_ID" --region="$REGION" \
      --update-env-vars="APP_URL=$url"
    allow_root salesforce-agent
    printf '%s%s\n' "$url" "$card_path"
    ;;
  root)
    gh_card="$(github_card)"
    se_url="$(run_url stackexchange-agent)"
    sf_url="$(run_url salesforce-agent)"
    gcloud container clusters get-credentials bq-agent --region="$REGION" --project="$PROJECT_ID"
    ip="$(bug_ip)"
    vars="$common,DATASTORE_ID=$DATASTORE_ID,SKILL_REGISTRY_LOCATION=$SKILL_REGISTRY_LOCATION"
    vars+=",GITHUB_AGENT_URL=$gh_card,STACKEXCHANGE_AGENT_URL=$se_url/.well-known/agent-card.json"
    vars+=",SALESFORCE_AGENT_URL=$sf_url$card_path,BQ_AGENT_URL=http://$ip:8080$card_path"
    agent_deploy code-assistant --service-account "$ROOT_SA" --update-env-vars "$vars" \
      --network-attachment "projects/$PROJECT_ID/regions/$REGION/networkAttachments/incident-root" --no-wait
    ;;
  github-status|root-status)
    if [[ "$1" == github-status ]]; then service=github-agent; else service=code-assistant; fi
    agent_deploy "$service" --status
    ;;
  publish)
    cd agents/code-assistant
    agents-cli publish gemini-enterprise --project "$PROJECT_ID" \
      --gemini-enterprise-app-id "projects/$PROJECT_NUMBER/locations/global/collections/default_collection/engines/$GEMINI_APP_ID" \
      --display-name "Code Assist" --description "Investigate software incidents using engineering records, manuals and upstream evidence."
    ;;
  *)
    echo "Use github, github-status, stackexchange, seed, bugs, skill, memory, salesforce, root, root-status or publish." >&2
    exit 2
    ;;
esac
