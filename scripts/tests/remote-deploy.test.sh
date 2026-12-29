#!/usr/bin/env bash
# Tests for scripts/deploy/remote-deploy.sh with a fake docker (FR-PLAT-09, FR-PLAT-10): the
# order of the steps, and what must not happen after a failure. stack.sh runs the real thing.
set -uo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=scripts/tests/lib.sh
source "$here/lib.sh"
script="$here/../deploy/remote-deploy.sh"
export PATH="$here/fakes:$PATH" DRAIN_SECONDS=0 SETTLE_SECONDS=0 WORKER_CHECK_SECONDS=0

setup() {
  work="$(mktemp -d)"
  export DEPLOY_DIR="$work" FAKE_LOG="$work/calls.log"
  unset FAKE_FAIL FAKE_WORKER GHCR_USER FAKE_IMAGES FAKE_DOCKER_ROOT
  export MIN_FREE_MB=0
  printf 'DB_PASSWORD=secret-1\nIMAGE_TAG=old\nAPP_HOST=a\n' >"$work/.env"
  : >"$FAKE_LOG"
}
deploy() { bash "$script" new >"$work/out.log" 2>&1; }
line() { grep -n -m1 -- "$1" "$FAKE_LOG" | cut -d: -f1; }
called() { grep -q -- "$1" "$FAKE_LOG"; }
in_order() { # in_order <pattern>...: every pattern was called, one after the other
  local last=0 now
  for pattern in "$@"; do
    now="$(line "$pattern")"
    if [ -z "$now" ] || [ "$now" -le "$last" ]; then echo "out of order: $pattern"; return 1; fi
    last="$now"
  done
}

setup
deploy; code=$?
check "normal deploy exits 0" test "$code" -eq 0
check "steps run in order" in_order 'config --quiet' ' pull ' '--wait postgres' 'exec -T postgres psql' \
  '--wait mrp-wal-upload' 'run --rm mrp-backup' 'run --rm mrp-be-migrate' \
  'SIGUSR1 mrp-be-api-1' '--wait mrp-be-api-1' \
  'SIGUSR1 mrp-be-api-2' '--wait mrp-be-api-2' '--remove-orphans' 'caddy reload'
check "new tag recorded" grep -qx 'IMAGE_TAG=new' "$work/.env"
check "previous tag recorded" grep -qx 'PREVIOUS_IMAGE_TAG=old' "$work/.env"
check "other values kept" grep -qx 'DB_PASSWORD=secret-1' "$work/.env"
check "no registry login without a user" bash -c "! grep -q login '$FAKE_LOG'"
deploy
check "same tag again keeps the previous tag" grep -qx 'PREVIOUS_IMAGE_TAG=old' "$work/.env"
check "one line per tag" test "$(grep -c 'IMAGE_TAG=' "$work/.env")" -eq 2
rm -rf "$work"

setup
export FAKE_FAIL='run --rm mrp-backup'
deploy; code=$?
check "AC-PLAT-29 a failed backup fails the deploy" test "$code" -ne 0
check "AC-PLAT-29 and nothing is migrated" bash -c "! grep -q mrp-be-migrate '$FAKE_LOG'"
check "AC-PLAT-29 and nothing is replaced" bash -c "! grep -q mrp-be-api '$FAKE_LOG'"
check "the old tag stays" grep -qx 'IMAGE_TAG=old' "$work/.env"
rm -rf "$work"

setup
export FAKE_FAIL='--wait mrp-wal-upload'
deploy; code=$?
check "AC-PLAT-69 a WAL archive that does not work fails the deploy" test "$code" -ne 0
check "AC-PLAT-69 and nothing is migrated" bash -c "! grep -q mrp-be-migrate '$FAKE_LOG'"
check "AC-PLAT-69 and the reason is given" grep -q 'WAL archive does not work' "$work/out.log"
rm -rf "$work"

setup
export FAKE_FAIL='run --rm mrp-be-migrate'
deploy; code=$?
check "a failed migration fails the deploy" test "$code" -ne 0
check "a failed migration replaces nothing" bash -c "! grep -q mrp-be-api '$FAKE_LOG'"
rm -rf "$work"

setup
export FAKE_FAIL='--wait mrp-be-api-1'
deploy; code=$?
check "AC-PLAT-24 an instance that is not ready fails the deploy" test "$code" -ne 0
check "AC-PLAT-24 the second instance is left alone" bash -c "! grep -q 'mrp-be-api-2' '$FAKE_LOG'"
check "AC-PLAT-24 the failure is explained" grep -q 'did not become ready' "$work/out.log"
check "the old tag stays" grep -qx 'IMAGE_TAG=old' "$work/.env"
rm -rf "$work"

setup
FAKE_WORKER='restarting 3' deploy; code=$?
check "a worker that keeps crashing fails the deploy" test "$code" -ne 0
rm -rf "$work"

setup
export FAKE_FAIL='config --quiet'
deploy; code=$?
check "an incomplete .env fails before anything changes" test "$code" -ne 0 -a "$(wc -l <"$FAKE_LOG")" -eq 1
rm -rf "$work"

setup
FAKE_DOCKER_ROOT="$work" MIN_FREE_MB=999999999 deploy; code=$?
check "a nearly full disk stops the deploy" test "$code" -ne 0
check "and nothing is pulled or started" bash -c "! grep -qE ' pull | up ' '$FAKE_LOG'"
check "and the reason is given" grep -q 'MB free at' "$work/out.log"
rm -rf "$work"

setup
sha() { printf "%040d" "$1"; }
printf 'DB_PASSWORD=x\nIMAGE_TAG=%s\n' "$(sha 2)" >"$work/.env"
export FAKE_IMAGES="$work/images"
for n in 1 2 3; do echo "ghcr.io/aibaba-go/mrp-be-api:$(sha "$n")"; done >"$FAKE_IMAGES"
printf '%s\n' "ghcr.io/aibaba-go/saiflow-be-api:$(sha 1)" "ghcr.io/aibaba-go/mrp-be-api:local" \
  "postgres:18" >>"$FAKE_IMAGES"
bash "$script" "$(sha 3)" >"$work/out.log" 2>&1
check "only our images older than the previous version are removed" \
  test "$(grep 'docker rmi' "$FAKE_LOG")" = "docker rmi ghcr.io/aibaba-go/mrp-be-api:$(sha 1)"
rm -rf "$work"

setup
export FAKE_FAIL='run --rm mrp-backup'
printf 'token-123' | GHCR_USER=bot deploy
check "registry login is removed, also after a failure" called 'logout ghcr.io'
check "the token is not on a command line" bash -c "! grep -q token-123 '$FAKE_LOG'"
rm -rf "$work"
finish
