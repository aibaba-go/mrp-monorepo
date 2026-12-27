#!/usr/bin/env bash
# Replace the API instances one at a time, so that users notice nothing (FR-PLAT-08).
# Run in the directory of compose.yaml; IMAGE_TAG chooses the new version.
#   1. SIGUSR1: the instance reports "not ready", but still answers
#   2. wait until Caddy (checks every second) sends it nothing more
#   3. stop it (it finishes its requests), start the new version, wait until that is ready
# If the new version does not become ready, this stops: the other instance keeps serving.
set -euo pipefail

drain_seconds="${DRAIN_SECONDS:-5}"
for service in mrp-be-api-1 mrp-be-api-2; do
  if [ -n "$(docker compose ps --status running --quiet "$service")" ]; then
    docker compose kill --signal SIGUSR1 "$service"
    sleep "$drain_seconds"
  fi
  # --force-recreate: with an unchanged image the draining process would otherwise stay
  if ! docker compose up --detach --no-deps --force-recreate --wait "$service"; then
    echo "replace-api: $service did not become ready; the remaining instances were not touched" >&2
    docker compose logs --no-color --tail 50 "$service" >&2 || true
    exit 1
  fi
  sleep "${SETTLE_SECONDS:-3}" # Caddy notices the new instance before the next one drains
done
echo "replace-api: both instances replaced"
