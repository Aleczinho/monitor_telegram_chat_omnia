#!/usr/bin/env bash
set -euo pipefail

fail() {
  echo "::error::$1" >&2
  exit 1
}

[[ "$GITHUB_REF" == refs/heads/main ]] || fail "Only main can deploy."
[[ "$GITHUB_SHA" =~ ^[0-9a-f]{40}$ ]] || fail "Invalid revision."
head_sha=$(gh api "repos/$GITHUB_REPOSITORY/commits/main" --jq .sha)
[[ "$head_sha" == "$GITHUB_SHA" ]] || fail "This run is stale. Deploy the current main commit."

# Validate both secrets before updating either service. Never print webhook URLs.
for name in PORTAINER_API_WEBHOOK PORTAINER_WORKER_WEBHOOK; do
  [[ ${!name:-} =~ ^https://[^/?#[:space:]]+(/[^/?#[:space:]]+)*/api/webhooks/[a-zA-Z0-9_-]+$ ]] ||
    fail "Configure $name with the HTTPS service webhook in GitHub environment production."
done
[[ "$PORTAINER_API_WEBHOOK" != "$PORTAINER_WORKER_WEBHOOK" ]] ||
  fail "API and worker need different service webhooks."

tag="sha-${GITHUB_SHA:0:7}"
update_service() {
  local status
  status=$(curl --silent --connect-timeout 10 --max-time 150 --output /dev/null \
    --write-out '%{http_code}' --request POST "$2?tag=$tag") ||
    fail "Cannot reach Portainer for $1. Check connectivity and TLS."
  [[ "$status" == 2?? ]] || fail "Portainer returned HTTP $status for $1."
  echo "Portainer accepted $tag for $1."
}

update_service api "$PORTAINER_API_WEBHOOK"
ready_url=https://telegram-monitor.cloud.grupopw2c.com.br/health/ready
for attempt in {1..30}; do
  if headers=$(curl --silent --fail --connect-timeout 3 --max-time 5 --output /dev/null \
    --dump-header - "$ready_url?revision=$GITHUB_SHA&attempt=$attempt") &&
    tr -d '\r' <<< "$headers" | grep -iqx "x-monitor-revision: $GITHUB_SHA"; then
    echo "API ready at $GITHUB_SHA."
    update_service worker "$PORTAINER_WORKER_WEBHOOK"
    exit 0
  fi
  sleep 5
done
fail "API did not become ready at $GITHUB_SHA. Worker was not updated. Check Swarm tasks."
