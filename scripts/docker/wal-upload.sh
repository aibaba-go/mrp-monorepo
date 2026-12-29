#!/usr/bin/env bash
# Continuous archive (FR-PLAT-23): uploads the WAL files that PostgreSQL's archive_command puts
# into /wal, compressed, to oss://<bucket>/<prefix>/<system identifier>/wal/. A file leaves /wal
# only after its upload, so nothing is missing after an outage.
#   wal-upload.sh          run for ever
#   wal-upload.sh --once   one round; its exit code says whether all is well (tests)
# After every round without a problem it touches $HEALTHY; the health check looks at its age.
# Every 10 minutes it writes an empty transaction, so that the daily check can tell a quiet
# database from an archive that has stopped (FR-PLAT-25).
# Environment: as backup.sh. With BACKUP_LOCAL_ONLY=1 the files stay here for 7 days.
set -uo pipefail

dir="${WAL_DIR:-/wal}"
healthy="${HEALTHY:-/tmp/healthy}"
proved="" # the directory in the bucket that has accepted an upload from this process
log() { echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) wal-upload: $*"; }
query() { psql --no-psqlrc --quiet --tuples-only --no-align --command "$1"; }

upload() {
  local file count=0 system target
  if [ "${BACKUP_LOCAL_ONLY:-0}" = "1" ]; then
    find "$dir" -maxdepth 1 -type f -mmin +$((7 * 24 * 60)) -delete
    return
  fi
  # Asked every time: names repeat in a database that was created again.
  system="$(query 'SELECT system_identifier FROM pg_control_system()')"
  if [ -z "$system" ] || [ -z "${BACKUP_BUCKET:-}" ] || [ -z "${BACKUP_PREFIX:-}" ]; then
    log "not ready: needs the database, BACKUP_BUCKET and BACKUP_PREFIX"
    return 1
  fi
  target="oss://$BACKUP_BUCKET/$BACKUP_PREFIX/$system"
  if [ "$proved" != "$target" ]; then # there may be no WAL yet that would show a wrong key
    date -u >started.txt
    ossutil cp --force --no-progress started.txt "$target/started.txt" ||
      { log "upload failed: the bucket does not accept a test file"; return 1; }
    proved="$target"
  fi
  # In order and one by one: progress is kept, and the archive has no gap at any moment.
  while read -r file; do
    if ! ossutil cp --force --no-progress --quiet "$dir/$file" "$target/wal/$file"; then
      log "upload failed: $file and all after it wait"
      return 1
    fi
    rm -f "$dir/$file"
    count=$((count + 1))
  done < <(find "$dir" -maxdepth 1 -name '*.zst' -exec basename {} \; | sort)
  [ "$count" -eq 0 ] || log "uploaded $count files"
}

archived() { # false while PostgreSQL cannot put its files into /wal
  local failing
  failing="$(query 'SELECT coalesce(last_failed_time > last_archived_time, last_failed_time IS NOT NULL)
    FROM pg_stat_archiver')"
  # An unreachable database has its own health check.
  [ "$failing" != "t" ] || { log "PostgreSQL cannot archive, see its log"; return 1; }
}

round() {
  local status=0
  upload || status=1
  archived || status=1
  [ "$status" -ne 0 ] || touch "$healthy"
  return "$status"
}

cd "$(mktemp -d)" || exit 1 # ossutil writes its error reports into the current directory
if [ "${1:-}" = "--once" ]; then
  round
  exit
fi
chown postgres:postgres "$dir" # a new volume belongs to root
trap 'exit 0' TERM INT
beat=-600
while true; do
  if [ $((SECONDS - beat)) -ge 600 ]; then
    query "SELECT pg_logical_emit_message(true, 'mrp', 'archive heartbeat')" >/dev/null && beat=$SECONDS
  fi
  round
  sleep "${WAL_UPLOAD_SECONDS:-10}" &
  wait $!
done
