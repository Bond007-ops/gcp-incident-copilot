#!/usr/bin/env bash
# One-time setup for a fresh, billing-enabled project.
set -euo pipefail
# shellcheck source=scripts/config.sh
source "$(dirname "$0")/config.sh"

gcloud services enable --project="$PROJECT_ID" \
  aiplatform.googleapis.com agentregistry.googleapis.com artifactregistry.googleapis.com \
  bigquery.googleapis.com cloudbuild.googleapis.com cloudresourcemanager.googleapis.com \
  compute.googleapis.com container.googleapis.com developerknowledge.googleapis.com \
  discoveryengine.googleapis.com iam.googleapis.com iamcredentials.googleapis.com \
  run.googleapis.com secretmanager.googleapis.com storage.googleapis.com \
  logging.googleapis.com cloudtrace.googleapis.com serviceusage.googleapis.com

for api in aiplatform.googleapis.com agentregistry.googleapis.com; do
  gcloud beta services identity create --service="$api" --project="$PROJECT_ID"
done
for account in "$ROOT_SA" "$GH_SA" "$SF_SA" "$SE_SA"; do
  if ! gcloud iam service-accounts describe "$account" --project="$PROJECT_ID" >/dev/null 2>&1; then
    gcloud iam service-accounts create "${account%%@*}" --project="$PROJECT_ID"
  fi
done
for account in "$ROOT_SA" "$GH_SA" "$SF_SA"; do
  grant "$account" roles/aiplatform.user
  grant "$account" roles/serviceusage.serviceUsageConsumer
done
grant "$ROOT_SA" roles/discoveryengine.viewer
grant "$ROOT_SA" roles/agentregistry.viewer
grant "$SF_SA" roles/aiplatform.memoryUser

# Allow the platform service agent to update a PSC attachment without network administration.
role=incidentAttachmentManager
if ! gcloud iam roles describe "$role" --project="$PROJECT_ID" >/dev/null 2>&1; then
  gcloud iam roles create "$role" --project="$PROJECT_ID" \
    --title="Incident assistant attachment manager" \
    --permissions=compute.networkAttachments.get,compute.networkAttachments.update,compute.regionOperations.get
fi
grant "service-$PROJECT_NUMBER@gcp-sa-aiplatform.iam.gserviceaccount.com" "projects/$PROJECT_ID/roles/$role"

if ! gcloud artifacts repositories describe agents --location="$REGION" --project="$PROJECT_ID" >/dev/null 2>&1; then
  gcloud artifacts repositories create agents --repository-format=docker \
    --location="$REGION" --project="$PROJECT_ID"
fi
if ! gcloud storage buckets describe "gs://$BUCKET" --project="$PROJECT_ID" >/dev/null 2>&1; then
  gcloud storage buckets create "gs://$BUCKET" --project="$PROJECT_ID" --location="$REGION" \
    --uniform-bucket-level-access --public-access-prevention
fi
gcloud storage cp samples/manuals/*.txt "gs://$BUCKET/code_manuals/" --project="$PROJECT_ID"
python3 scripts/import_manuals.py
