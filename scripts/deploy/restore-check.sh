#!/usr/bin/env bash
# Restore drill (AC-PLAT-27): restore a dump into a throwaway PostgreSQL and print its migration
# version. Touches no other database.
#   restore-check.sh <dump file> [<expected migration version>]
set -euo pipefail

dump="${1:?usage: restore-check.sh <dump file> [<expected version>]}"
expected="${2:-}"
[ -s "$dump" ] || { echo "restore-check: $dump is missing or empty" >&2; exit 1; }

name="mrp-restore-check-$$"
trap 'docker rm --force --volumes "$name" >/dev/null 2>&1 || true' EXIT
# No published port, deleted afterwards, so no password is needed.
docker run --detach --name "$name" -e POSTGRES_HOST_AUTH_METHOD=trust postgres:18 >/dev/null
for _ in $(seq 60); do
  # over TCP: the temporary server during initialisation listens on its socket only
  docker exec "$name" pg_isready --quiet -h 127.0.0.1 -U postgres && break
  sleep 1
done
psql() { docker exec -i "$name" psql -XqtA -v ON_ERROR_STOP=1 -U postgres "$@"; }

# A dump holds no accounts, but its privileges and policies name them. A real restore creates
# them with db-roles.sql first.
roles="$(grep -oE "'mrp_[a-z]+'" "$(dirname "${BASH_SOURCE[0]}")/db-roles.sql" | tr -d "'" | sort -u)"
for role in $roles; do psql -c "CREATE ROLE $role"; done
psql -c "CREATE DATABASE restored"
if ! docker exec -i "$name" pg_restore --exit-on-error -U postgres -d restored <"$dump"; then
  echo "restore-check FAILED: pg_restore could not restore $dump" >&2
  exit 1
fi
version="$(psql -d restored -c "SELECT version_num FROM mrp.alembic_version")"
if [ -z "$version" ] || { [ -n "$expected" ] && [ "$version" != "$expected" ]; }; then
  echo "restore-check FAILED: migration version '$version', expected '${expected:-any}'" >&2
  exit 1
fi
echo "restore-check OK: $dump, migration version $version"
