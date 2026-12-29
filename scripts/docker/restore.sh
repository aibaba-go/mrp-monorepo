#!/usr/bin/env bash
# Point-in-time recovery from OSS into an empty data directory (FR-PLAT-24):
#   restore.sh latest
#   restore.sh "2026-12-29 10:03+07"      the time zone is required
# Runs in the mrp-backup image with a new volume at /var/lib/postgresql and an account that may
# read the bucket; that account never goes to the server. See docs/deployment/Server-Deployment.md.
#   1. the newest base backup that was finished before that time
#   2. all WAL since then
#   3. PostgreSQL replays it up to that time and is stopped; the volume is ready for use
# Environment: BACKUP_BUCKET, BACKUP_PREFIX, OSS_REGION, OSS_ACCESS_KEY_ID, OSS_ACCESS_KEY_SECRET.
# For the daily check (FR-PLAT-25): MAX_BACKUP_AGE_HOURS fails if the newest base backup is
# older, MAX_DATA_AGE_MINUTES if the last transaction is; wal-upload.sh makes one every 10 minutes.
set -euo pipefail

when="${1:?usage: restore.sh latest | \"YYYY-MM-DD HH:MM[:SS]+07\"}"
data="${PGDATA:?}"
work="$(dirname "$(dirname "$data")")/restore-files" # on the volume: the files can be large
superuser="${PGUSER:-mrp_admin}"
database="${PGDATABASE:-mrp}"
root="oss://${BACKUP_BUCKET:?}/${BACKUP_PREFIX:?}"
unset PGHOST PGUSER PGDATABASE
log() { echo "restore: $*"; }
fail() { echo "restore FAILED: $*" >&2; exit 1; }

format='^[0-9]{4}-[0-9]{2}-[0-9]{2}[ T][0-9]{2}:[0-9]{2}(:[0-9]{2})?(Z|[+-][0-9]{2}(:?[0-9]{2})?)$'
if [ "$when" = "latest" ]; then
  limit="$(date -u +%Y%m%dT%H%M%SZ)"
else
  [[ "$when" =~ $format ]] || fail "write the time with its zone, like \"2026-12-29 10:03+07\""
  limit="$(date -u -d "$when" +%Y%m%dT%H%M%SZ)" || fail "$when is no time"
  target="$(date -u -d "$when" '+%Y-%m-%d %H:%M:%S+00')"
fi
if [ -d "$data" ] && [ -n "$(ls -A "$data")" ]; then
  fail "$data is not empty; use a new volume"
fi

# base-<time when it was finished>.tar.zst sorts by time, whichever database it is from
list="$(ossutil ls "$root/" --short-format --include '*/base/*')" || fail "cannot list $root/"
base=""
newest=""
while read -r object; do
  [[ "$object" =~ /base/base-([0-9TZ]+)\.tar\.zst$ ]] || continue
  stamp="${BASH_REMATCH[1]}"
  if [[ ! "$stamp" > "$limit" && "$stamp" > "$newest" ]]; then
    newest="$stamp"
    base="$object"
  fi
done <<<"$list"
[ -n "$base" ] || fail "there is no base backup from before $when"
log "base backup $base"
if [ -n "${MAX_BACKUP_AGE_HOURS:-}" ]; then
  oldest="$(date -u -d "$MAX_BACKUP_AGE_HOURS hours ago" +%Y%m%dT%H%M%SZ)"
  [[ ! "$newest" < "$oldest" ]] ||
    fail "the newest base backup is from $newest, more than $MAX_BACKUP_AGE_HOURS hours ago"
fi

mkdir -p "$work/wal" "$data"
cd "$work" # ossutil writes its error reports into the current directory
ossutil cp --force --no-progress "$base" "$work/base.tar.zst" || fail "cannot download $base"
zstd --quiet --decompress --stdout base.tar.zst | tar --extract --directory "$data"
rm base.tar.zst
chmod 700 "$data"
pg_verifybackup --quiet --no-parse-wal "$data" || fail "the base backup is damaged"

first="$(sed -nE 's/^START WAL LOCATION: .*\(file ([0-9A-F]{24})\)$/\1/p' "$data/backup_label")"
[ -n "$first" ] || fail "the base backup does not say where its WAL starts"
wal="${base%/base/*}/wal/"
key="${wal#"oss://$BACKUP_BUCKET/"}"
# The name without .zst sorts just before the file itself.
ossutil cp --recursive --force --no-progress --start-after "$key$first" "$wal" "$work/wal/" ||
  fail "cannot download $wal"
count="$(find "$work/wal" -name '*.zst' | wc -l)"
log "$count WAL files since $first"
# PostgreSQL takes a missing file for the end of the archive and would lose all after it. With a
# time given it notices by itself that the archive ends too early.
if [ "$when" = "latest" ]; then
  gap=""
  timeline=""
  while read -r segment; do
    number=$((16#${segment:8:8} * 256 + 16#${segment:16:8}))
    if [ "${segment:0:8}" = "$timeline" ] && [ "$number" -ne $((previous + 1)) ]; then
      gap="$segment"
      break
    fi
    timeline="${segment:0:8}"
    previous="$number"
  done < <(find "$work/wal" -name '*.zst' -exec basename {} .zst \; | grep -xE '[0-9A-F]{24}' | sort)
  [ -z "$gap" ] || fail "the WAL before $gap is missing; restore to a time before the gap instead"
fi
# A file that is there but cannot be unpacked stops the recovery: only codes above 125 do.
cat >"$work/get-wal" <<GET
#!/bin/sh
[ -e "$work/wal/\$1.zst" ] || exit 1
zstd --quiet --force --decompress -o "\$2" "$work/wal/\$1.zst" || exit 200
GET
chmod 755 "$work/get-wal"

settings="$data/postgresql.auto.conf"
cp "$settings" "$work/settings"
{
  echo "restore_command = '\"$work/get-wal\" \"%f\" \"%p\"'"
  echo "hot_standby = off" # no connections before the recovery is complete
  echo "listen_addresses = ''"
  # Keeps the history of the new timeline; the server archives it when it starts.
  echo "archive_mode = on"
  echo "archive_command = '/bin/false'"
  echo "recovery_target_action = 'promote'"
  [ "$when" = "latest" ] || echo "recovery_target_time = '$target'"
} >>"$settings"
touch "$data/recovery.signal"
chown -R postgres:postgres "$data" "$work"
run() { gosu postgres "$@"; }
replayed() { # false if PostgreSQL gave up
  run pg_ctl start --silent --wait --timeout 14400 --pgdata "$data" --log "$work/postgres.log" ||
    return 1
  until pg_isready --quiet --username "$superuser" --dbname "$database"; do
    run pg_ctl status --silent --pgdata "$data" >/dev/null || return 1
    sleep 1
  done
}
if ! replayed; then
  grep -q 'recovery ended before configured recovery target' "$work/postgres.log" &&
    fail "the archive ends before $when; the last state is available with \"latest\"." \
      "$(grep -o 'last completed transaction.*' "$work/postgres.log" | tail -n 1)"
  tail -n 30 "$work/postgres.log" >&2
  fail "PostgreSQL could not replay the WAL"
fi
grep -oE '(recovery stopping .*|last completed transaction .*)' "$work/postgres.log" || true
if [ -n "${MAX_DATA_AGE_MINUTES:-}" ]; then
  last="$(sed -n 's/.*last completed transaction was at log time //p' "$work/postgres.log" | tail -n 1)"
  # None since the base backup, which is itself a sign of life: the next one may not be due yet.
  last="${last:-${newest:0:8} ${newest:9:2}:${newest:11:2}:${newest:13:2}Z}"
  age=$((($(date +%s) - $(date -d "$last" +%s)) / 60))
  [ "$age" -le "$MAX_DATA_AGE_MINUTES" ] ||
    fail "the last transaction in the archive is from $last; the WAL archive has stopped"
fi
version="$(run psql -XqtA -U "$superuser" -d "$database" \
  -c 'SELECT version_num FROM mrp.alembic_version')" || fail "the restored database has no MRP schema"
cp "$work/settings" "$settings"
run pg_ctl stop --silent --wait --mode fast --pgdata "$data"
rm -r "$work"
log "OK: $when, migration version $version"
