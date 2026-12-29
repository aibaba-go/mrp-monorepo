#!/usr/bin/env bash
# Deploy one version on this machine (FR-PLAT-09). Run in the deploy directory, which holds
# .env, compose.yaml, Caddyfile and the scripts next to this one:
#   remote-deploy.sh <image tag>
# Images that are not here yet are pulled. With GHCR_USER set, the registry token is read from
# standard input, and the login is removed again at the end.
#
# Any failure stops the deploy. No backup, no migration (AC-PLAT-29); a version that does not
# become ready is reported and replaces only one instance (AC-PLAT-24).
set -euo pipefail

tag="${1:?usage: remote-deploy.sh <image tag>}"
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "${DEPLOY_DIR:-$here}"
step() { echo "== $*"; }

previous="$(sed -n 's/^IMAGE_TAG=//p' .env | tail -n 1)"
# The new tag is written to .env at the end: until then a restart by hand uses the old version.
export IMAGE_TAG="$tag"
docker compose --profile tools config --quiet # names a missing value of .env

if [ -n "${GHCR_USER:-}" ]; then
  trap 'docker logout ghcr.io >/dev/null 2>&1 || true' EXIT
  docker login ghcr.io --username "$GHCR_USER" --password-stdin >/dev/null
fi
# A full disk stops every database on this server, also those of other systems.
check_space() {
  local place free need="${MIN_FREE_MB:-1500}"
  for place in /var/lib "$(docker info --format '{{.DockerRootDir}}')"; do
    [ -d "$place" ] || continue
    free="$(($(df --output=avail --block-size=1M "$place" | tail -n 1)))"
    if [ "$free" -lt "$need" ]; then
      echo "remote-deploy: only $free MB free at $place, $need MB needed; nothing was changed" >&2
      exit 1
    fi
  done
}
# Our images of other versions than these two; images of other systems are never touched.
remove_old_images() { # <tag> <previous tag>
  docker images --format '{{.Repository}}:{{.Tag}}' |
    grep -E '^ghcr\.io/aibaba-go/mrp-[a-z-]+:[0-9a-f]{40}$' |
    grep -vE ":($1|${2:-none})\$" | xargs --no-run-if-empty docker rmi >/dev/null || true
}
step "images $tag"
check_space
docker compose --profile tools pull --policy missing

step "database and its accounts"
docker compose up --detach --wait postgres
docker compose exec -T postgres psql -qtX -U mrp_admin -d mrp <"$here/db-roles.sql"
# pg_hba.conf is mounted, not watched.
docker compose exec -T postgres psql -qtX -U mrp_admin -d mrp -c "SELECT pg_reload_conf()" >/dev/null

# Not healthy unless it could upload just now.
step "WAL archive"
if ! docker compose up --detach --wait mrp-wal-upload; then
  echo "remote-deploy: the WAL archive does not work; nothing was migrated" >&2
  docker compose logs --no-color --tail 20 mrp-wal-upload >&2 || true
  exit 1
fi
step "backup"
docker compose run --rm mrp-backup
step "migrations"
docker compose run --rm mrp-be-migrate

step "backend instances"
bash "$here/replace-api.sh"
step "other services"
docker compose up --detach --wait --remove-orphans
# The Caddyfile is mounted, not watched.
docker compose exec -T caddy caddy reload --config /etc/caddy/Caddyfile
sleep "${WORKER_CHECK_SECONDS:-5}"
worker="$(docker inspect --format '{{.State.Status}} {{.RestartCount}}' \
  "$(docker compose ps --all --quiet mrp-be-worker)")"
if [ "$worker" != "running 0" ]; then
  echo "remote-deploy: the worker does not stay up ($worker)" >&2
  docker compose logs --no-color --tail 50 mrp-be-worker >&2 || true
  exit 1
fi

umask 077
grep -vE '^(IMAGE_TAG|PREVIOUS_IMAGE_TAG)=' .env >.env.new
if [ "$previous" = "$tag" ]; then
  previous="$(sed -n 's/^PREVIOUS_IMAGE_TAG=//p' .env | tail -n 1)"
fi
{
  echo "IMAGE_TAG=$tag"
  echo "PREVIOUS_IMAGE_TAG=$previous"
} >>.env.new
mv .env.new .env
remove_old_images "$tag" "$previous"
step "deployed $tag (before: ${previous:-nothing})"
