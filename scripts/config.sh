#!/usr/bin/env bash
# Common project guard for explicitly invoked cloud commands.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
if [[ ! -f .env ]]; then
  echo "Copy .env.example to .env and configure a new project." >&2
  exit 2
fi
set -a
# shellcheck disable=SC1091
source .env
set +a
if [[ ! "${PROJECT_ID:-}" =~ ^[a-z][a-z0-9-]{4,28}[a-z0-9]$ ]] ||
   [[ "$(gcloud config get-value project 2>/dev/null)" != "$PROJECT_ID" ]]; then
  echo "Check PROJECT_ID and the active gcloud project. They must match." >&2
  exit 2
fi
: "${REGION:?}" "${MODEL:?}" "${BQ_DATASET:?}" "${BQ_TABLE:?}" "${DATASTORE_ID:?}"
export GOOGLE_CLOUD_PROJECT="$PROJECT_ID" GOOGLE_CLOUD_LOCATION=global GOOGLE_GENAI_USE_VERTEXAI=true
export BQ_LOCATION="$REGION" MEMORY_BANK_LOCATION="$REGION" BUCKET="$PROJECT_ID-code-manuals"
export TF_VAR_region="$REGION" TF_VAR_bug_dataset="$BQ_DATASET"
PROJECT_NUMBER="$(gcloud projects describe "$PROJECT_ID" --format='value(projectNumber)')"
[[ "$PROJECT_NUMBER" =~ ^[0-9]+$ ]] || exit 2
ROOT_SA="incident-root@$PROJECT_ID.iam.gserviceaccount.com"
GH_SA="incident-github@$PROJECT_ID.iam.gserviceaccount.com"
SF_SA="incident-files@$PROJECT_ID.iam.gserviceaccount.com"
SE_SA="incident-community@$PROJECT_ID.iam.gserviceaccount.com"
export ROOT_SA GH_SA SF_SA SE_SA PROJECT_NUMBER

grant() {
  gcloud projects add-iam-policy-binding "$PROJECT_ID" --member="serviceAccount:$1" \
    --role="$2" --condition=None --quiet >/dev/null
}

agent_deploy() {
  local name="$1"
  shift
  (
    cd "$ROOT/agents/$name"
    if [[ -e .env || -e app/.env ]]; then
      echo "Remove service-local .env files before deployment. Use secret references." >&2
      exit 2
    fi
    agents-cli deploy --project "$PROJECT_ID" --region "$REGION" --no-confirm-project "$@"
  )
}

run_url() {
  gcloud run services describe "$1" --project="$PROJECT_ID" --region="$REGION" \
    --format='value(status.url)'
}

allow_root() {
  gcloud run services add-iam-policy-binding "$1" --project="$PROJECT_ID" --region="$REGION" \
    --member="serviceAccount:$ROOT_SA" --role=roles/run.invoker --quiet >/dev/null
}
