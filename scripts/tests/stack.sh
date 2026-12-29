#!/usr/bin/env bash
# The whole container stack on this computer, with images that are already built:
#   IMAGE_TAG=ci bash scripts/tests/stack.sh up     start it like a server, then check it
#   IMAGE_TAG=ci bash scripts/tests/stack.sh down   remove it with its data
# Needs docker, curl and Python. Uses a Compose project of its own (mrp-stack).
# OSS_ENV_FILE names a file like oss-backup.env.example to use a real bucket instead of a
# directory; OSS_READER_ENV_FILE holds the account that restores, if it is another one.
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
  docker rm --force mrp-stack-restored >/dev/null 2>&1 || true # of a run that was stopped
  docker volume rm --force mrp-stack-restored >/dev/null || true
  cd "$stack" && docker compose --profile tools down --volumes --remove-orphans
  exit
fi
[ "${1:-}" = "up" ] || { echo "usage: stack.sh up|down" >&2; exit 2; }

mkdir -p "$stack/backups" "$stack/bucket" "$stack/secrets"
cp "$deploy"/{compose.yaml,Caddyfile,db-roles.sql,pg_hba.conf,replace-api.sh,remote-deploy.sh} \
  "$here/fakes/ossutil" "$stack/"
touch "$stack/.env"
for name in POSTGRES_PASSWORD DB_PASSWORD DB_MIGRATE_PASSWORD DB_DISPATCHER_PASSWORD DB_AUTH_PASSWORD; do
  grep -q "^$name=" "$stack/.env" || echo "$name=$(openssl rand -hex 24)" >>"$stack/.env"
done
grep -q "^APP_HOST=" "$stack/.env" ||
  printf 'APP_HOST=app.localhost\nADMIN_HOST=admin.localhost\n' >>"$stack/.env"
# Uploads go to a directory, unless a real account is given.
if [ -n "${OSS_ENV_FILE:-}" ]; then
  cp "$OSS_ENV_FILE" "$stack/secrets/oss-backup.env"
  cp "${OSS_READER_ENV_FILE:-$OSS_ENV_FILE}" "$stack/secrets/reader.env"
  rm -f "$stack/compose.override.yaml"
else
  cat >"$stack/secrets/oss-backup.env" <<'ENV'
BACKUP_BUCKET=stack-test
BACKUP_PREFIX=mrp/stack
FAKE_BUCKET=/bucket
ENV
  cp "$stack/secrets/oss-backup.env" "$stack/secrets/reader.env"
  cat >"$stack/compose.override.yaml" <<'YAML'
services:
  mrp-backup: &fake
    volumes:
      - ./ossutil:/usr/local/bin/ossutil:ro
      - ./bucket:/bucket
  mrp-wal-upload: *fake
YAML
fi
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

for host in app.localhost admin.localhost; do
  page="$(curl --silent --insecure --head "https://$host:$HTTPS_PORT/sign-in" | tr -d '\r')"
  check "$host: other sites cannot embed the pages" \
    grep -qix "content-security-policy: frame-ancestors 'none'" <<<"$page"
  check "$host: browsers do not guess file types" \
    grep -qix "x-content-type-options: nosniff" <<<"$page"
done

echo "== idle connections"
check "Caddy closes an idle connection after 30 seconds"   test "$(docker compose exec -T caddy caddy adapt --config /etc/caddy/Caddyfile 2>/dev/null |
    grep -o '"idle_timeout":30000000000' | sort -u | wc -l)" -eq 1
check "the backend keeps it longer, so no request is sent into a closed one"   docker compose exec -T mrp-be-api-1 python -c "
import http.client, time
connection = http.client.HTTPConnection('127.0.0.1', 8000)
used = set()
for wait in (0, 33):
    time.sleep(wait)
    connection.request('POST', '/api/v1/nothing')
    assert connection.getresponse().read()
    used.add(connection.sock.getsockname())
assert len(used) == 1"

echo "== sign in through the HTTPS entry"
echo "stack-test-password" | docker compose exec -T mrp-be-api-1 python -m app.cli operator create ops
sign_in() { # <password> <claimed address>
  curl --silent --insecure --output /dev/null --dump-header - --request POST \
    --header "X-Requested-With: test" --header "X-Forwarded-For: $2" \
    --header "Content-Type: application/json" --data "{\"username\":\"ops\",\"password\":\"$1\"}" \
    "https://admin.localhost:$HTTPS_PORT/api/v1/admin/auth/sign-in"
}
cookie="$(sign_in stack-test-password 203.0.113.1 | grep -i '^set-cookie' || true)"
check "AC-ADM-01 the operator signs in" grep -qi 'mrp_operator=' <<<"$cookie"
check "the cookie is for HTTPS only and hidden from scripts" \
  test "$(grep -oiE '; (secure|httponly)' <<<"$cookie" | wc -l)" -eq 2
for i in 1 2 3 4 5; do sign_in wrong "203.0.113.$i" >/dev/null; done
check "AC-IAM-03 both instances count failures together" \
  grep -q ' 429' <<<"$(sign_in stack-test-password 203.0.113.9)"
check "an address that the visitor claims is ignored" \
  test "$(query "SELECT count(*) FROM mrp.auth_attempt, generate_series(1, 9) n WHERE key_hash = sha256(convert_to('address:203.0.113.' || n, 'UTF8'))")" = "0"
check "failures are counted for the account and one address" \
  test "$(query 'SELECT count(*) FROM mrp.auth_attempt')" = "2"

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

echo "== point-in-time recovery"
wal_waiting() { docker compose exec -T mrp-wal-upload find /wal -type f | wc -l; }
until_uploaded() { # everything committed so far is in the bucket
  query "SELECT pg_switch_wal()" >/dev/null
  sleep 2
  for _ in $(seq 60); do [ "$(wal_waiting)" -gt 0 ] || return 0; sleep 2; done
  return 1
}
restore() { # <when> [<docker options>]: into a new volume
  local when="$1"; shift
  local fake=()
  [ -n "${OSS_ENV_FILE:-}" ] || fake=(-v "$PWD/ossutil:/usr/local/bin/ossutil:ro" -v "$PWD/bucket:/bucket")
  docker volume rm --force mrp-stack-restored >/dev/null
  docker run --rm --env-file secrets/reader.env "${fake[@]}" "$@" \
    -v mrp-stack-restored:/var/lib/postgresql --entrypoint restore.sh \
    "ghcr.io/aibaba-go/mrp-backup:$IMAGE_TAG" "$when"
}
dated="-e MAX_BACKUP_AGE_HOURS=1 -e MAX_DATA_AGE_MINUTES"
restored() { # <query>: the answer of the restored database, started like any other server
  docker run --detach --name mrp-stack-restored -v mrp-stack-restored:/var/lib/postgresql \
    postgres:18 >/dev/null
  for _ in $(seq 30); do
    docker exec mrp-stack-restored pg_isready --quiet -U mrp_admin -d mrp && break
    sleep 1
  done
  docker exec mrp-stack-restored psql -XqtA -U mrp_admin -d mrp -c "$1"
  # not --rm: that removes it only some time after it has stopped, and the name is used again
  docker rm --force mrp-stack-restored >/dev/null
}
# shellcheck disable=SC2086  # options
check "the check passes right after a backup" restore latest $dated=10
query "CREATE TABLE public.drill (note text)" >/dev/null
query "INSERT INTO public.drill VALUES ('kept')" >/dev/null
sleep 2
before="$(query "SELECT to_char(now() AT TIME ZONE 'Asia/Bangkok', 'YYYY-MM-DD HH24:MI:SS+07')")"
sleep 2
if [ -z "${OSS_ENV_FILE:-}" ]; then
  touch bucket/.down
  code=0; docker compose run --rm mrp-backup || code=$?
  check "AC-PLAT-28 failed upload is reported by the container" test "$code" -ne 0
  check "AC-PLAT-28 both local dumps are there" test "$(find backups -name 'mrp-*.dump' | wc -l)" -eq 2
fi
query "DELETE FROM public.drill; INSERT INTO public.drill VALUES ('later')" >/dev/null
query "SELECT pg_switch_wal()" >/dev/null
sleep 12
if [ -z "${OSS_ENV_FILE:-}" ]; then
  check "AC-PLAT-65 the WAL waits while the bucket is down" test "$(wal_waiting)" -gt 0
  check "AC-PLAT-65 the database works meanwhile" test "$(query 'SELECT note FROM public.drill')" = "later"
  rm bucket/.down
fi
check "AC-PLAT-65 all WAL is uploaded afterwards" until_uploaded
check "AC-PLAT-66 a restore to the minute before the mistake succeeds" restore "$before"
check "AC-PLAT-66 the deleted row is there" test "$(restored 'SELECT note FROM public.drill')" = "kept"
# shellcheck disable=SC2086  # options
check "AC-PLAT-64 the newest state can be restored" restore latest $dated=10
check "AC-PLAT-64 the last commit is there" test "$(restored 'SELECT note FROM public.drill')" = "later"
check "a restored database keeps no recovery settings" \
  test "$(restored "SELECT current_setting('restore_command') || current_setting('archive_command')")" = "(disabled)"
query "INSERT INTO public.drill VALUES ('on its own')" >/dev/null
echo "waiting for archive_timeout"
sleep 180
check "AC-PLAT-64 a commit reaches the bucket within minutes without help" restore latest
check "AC-PLAT-64 and is there" grep -q 'on its own' <<<"$(restored 'SELECT note FROM public.drill')"
code=0; restore "$(date -u -d '+1 hour' +%Y-%m-%dT%H:%MZ)" >restore.log 2>&1 || code=$?
check "a time after the archive is refused" test "$code" -ne 0
check "and the reason is given" grep -q 'the archive ends before' restore.log
if [ -z "${OSS_ENV_FILE:-}" ]; then
  docker compose stop mrp-wal-upload
  sleep 61
  code=0
  # shellcheck disable=SC2086
  restore latest $dated=0 >restore.log 2>&1 || code=$?
  check "AC-PLAT-72 an archive that has stopped fails the check" test "$code" -ne 0
  check "AC-PLAT-72 and the time is given" grep -q 'last transaction in the archive is from 20' restore.log
  # The files belong to root, so a container changes them.
  in_bucket() { docker run --rm -v "$PWD/bucket:/bucket" postgres:18 sh -c "$1"; }
  wal="$(in_bucket 'ls /bucket/mrp/stack/*/wal/*.zst' | grep -E '/[0-9A-F]{24}\.zst$' | tail -n 2 | head -n 1)"
  in_bucket "mv $wal /bucket/kept && head -c 100 /bucket/kept >$wal"
  code=0; restore latest >restore.log 2>&1 || code=$?
  check "a damaged WAL file fails the restore" test "$code" -ne 0
  in_bucket "rm $wal"
  code=0; restore latest >restore.log 2>&1 || code=$?
  check "AC-PLAT-71 a missing WAL file fails the restore" test "$code" -ne 0
  check "AC-PLAT-71 and the place is given" grep -q 'is missing; restore to a time before' restore.log
  in_bucket "mv /bucket/kept $wal"
  docker compose start mrp-wal-upload
fi
query "DROP TABLE public.drill" >/dev/null
finish
