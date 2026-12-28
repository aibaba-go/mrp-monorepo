#!/usr/bin/env bash
# The whole container stack on this computer, with images that are already built:
#   IMAGE_TAG=ci bash scripts/tests/stack.sh up     start it like a server, then check it
#   IMAGE_TAG=ci bash scripts/tests/stack.sh down   remove it with its data
# Needs docker, curl and Python. Uses a Compose project of its own (mrp-stack).
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=scripts/tests/lib.sh
source "$here/lib.sh"
deploy="$here/../deploy"
stack="${STACK_DIR:-$here/../../temp/stack}"
export IMAGE_TAG="${IMAGE_TAG:?}" COMPOSE_PROJECT_NAME=mrp-stack
export HTTP_PORT="${HTTP_PORT:-18080}" HTTPS_PORT="${HTTPS_PORT:-18443}"
version="${EXPECTED_VERSION:-$IMAGE_TAG}"

if [ "${1:-}" = "down" ]; then
  cd "$stack" && docker compose --profile tools down --volumes --remove-orphans
  exit
fi
[ "${1:-}" = "up" ] || { echo "usage: stack.sh up|down" >&2; exit 2; }

mkdir -p "$stack/backups"
cp "$deploy"/{compose.yaml,Caddyfile,db-roles.sql,replace-api.sh,remote-deploy.sh} "$here/fakes/ossutil" "$stack/"
touch "$stack/.env"
for name in POSTGRES_PASSWORD DB_PASSWORD DB_MIGRATE_PASSWORD DB_DISPATCHER_PASSWORD; do
  grep -q "^$name=" "$stack/.env" || echo "$name=$(openssl rand -hex 24)" >>"$stack/.env"
done
grep -q "^APP_HOST=" "$stack/.env" ||
  printf 'APP_HOST=app.localhost\nADMIN_HOST=admin.localhost\n' >>"$stack/.env"
# Uploads go to a stand-in: no OSS account exists here.
cat >"$stack/compose.override.yaml" <<'YAML'
services:
  mrp-backup:
    environment:
      BACKUP_BUCKET: stack-test
      FAKE_UPLOAD_FAIL: ${FAKE_UPLOAD_FAIL:-0}
    volumes:
      - ./ossutil:/usr/local/bin/ossutil:ro
YAML
cd "$stack"

bash remote-deploy.sh "$IMAGE_TAG"
for host in app.localhost admin.localhost; do
  SMOKE_INSECURE=1 bash "$here/../smoke-check.sh" "https://$host:$HTTPS_PORT" "$version" \
    --timeout-seconds 60
done

query() { docker compose exec -T postgres psql -XqtA -U mrp_admin -d mrp -c "$1"; }
worker_id="$(docker compose ps --quiet mrp-be-worker)"
check "worker runs without restarts" \
  test "$(docker inspect --format '{{.State.Status}} {{.RestartCount}}' "$worker_id")" = "running 0"
check "the database publishes no port" \
  test -z "$(docker port "$(docker compose ps --quiet postgres)")"
check "the backend does not use the owner's account" \
  test "$(query "SELECT rolsuper OR rolbypassrls OR EXISTS (SELECT FROM pg_tables WHERE tableowner = 'mrp_app') FROM pg_roles WHERE rolname = 'mrp_app'")" = "f"

# Not only configured, but usable with its password; API containers must not have it.
check "the worker reaches the job table with its own account" \
  docker compose exec -T mrp-be-worker python -c "
import asyncio
from sqlalchemy import text
from app.config import load_worker_settings
from app.core.db import create_engine
async def main():
    async with create_engine(load_worker_settings().for_dispatcher()).connect() as conn:
        await conn.execute(text('SELECT count(*) FROM mrp.job'))
asyncio.run(main())"
check "the API does not have the dispatcher's password" \
  test -z "$(docker compose exec -T mrp-be-api-1 printenv DB_DISPATCHER_PASSWORD || true)"

echo "== AC-PLAT-20: replace both instances under load"
before="$(docker compose ps --quiet mrp-be-api-1 mrp-be-api-2 | sort)"
rm -f stop-load
"$PYTHON" "$here/load.py" app.localhost "$HTTPS_PORT" stop-load >load.log 2>&1 &
load=$!
sleep 2
replaced=0; bash replace-api.sh || replaced=$?
sleep 2
touch stop-load
failed=0; wait "$load" || failed=$?
cat load.log
check "both instances were replaced" test "$replaced" -eq 0 -a \
  -z "$(comm -12 <(echo "$before") <(docker compose ps --quiet mrp-be-api-1 mrp-be-api-2 | sort))"
check "AC-PLAT-20 no request failed" test "$failed" -eq 0

echo "== a new version that cannot start"
code=0; DB_PASSWORD=wrong bash replace-api.sh >replace.log 2>&1 || code=$?
check "AC-PLAT-24 the replacement reports the failure" test "$code" -ne 0
check "the old instance still serves" \
  curl --silent --fail --insecure "https://app.localhost:$HTTPS_PORT/api/v1/health/ready"
bash replace-api.sh >/dev/null

echo "== backup and restore"
rm -f backups/*.dump
docker compose run --rm mrp-backup
dump="$(find backups -name 'mrp-*.dump')"
check "AC-PLAT-27 the backup can be restored" \
  bash "$deploy/restore-check.sh" "$dump" "$(query 'SELECT version_num FROM mrp.alembic_version')"
code=0; FAKE_UPLOAD_FAIL=1 docker compose run --rm mrp-backup || code=$?
check "AC-PLAT-28 failed upload is reported by the container" test "$code" -ne 0
check "AC-PLAT-28 both local dumps are there" test "$(find backups -name 'mrp-*.dump' | wc -l)" -eq 2
finish
