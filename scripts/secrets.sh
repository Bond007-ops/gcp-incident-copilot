#!/usr/bin/env bash
# Create three fresh secrets from hidden terminal input. Values are never process arguments.
set -euo pipefail
set +x
# shellcheck source=scripts/config.sh
source "$(dirname "$0")/config.sh"

create_secret() {
  local name="$1" account="$2" value
  if ! gcloud secrets describe "$name" --project="$PROJECT_ID" >/dev/null 2>&1; then
    read -r -s -p "Enter $name and press Return: " value
    printf '\n'
    [[ -n "$value" ]] || exit 2
    printf '%s' "$value" | gcloud secrets create "$name" --data-file=- \
        --replication-policy=automatic --project="$PROJECT_ID"
    unset value
  else
    echo "Keeping the existing version of $name"
  fi
  gcloud secrets add-iam-policy-binding "$name" --project="$PROJECT_ID" \
    --member="serviceAccount:$account" --role=roles/secretmanager.secretAccessor --quiet >/dev/null
}

create_secret "$GITHUB_SECRET_NAME" "$GH_SA"
create_secret "$SF_ID_SECRET_NAME" "$SF_SA"
create_secret "$SF_KEY_SECRET_NAME" "$SF_SA"
