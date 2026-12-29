#!/usr/bin/env bash
# Continuous archive (FR-PLAT-23): uploads the WAL files that PostgreSQL's archive_command puts
# into /wal, compressed, to oss://<bucket>/<prefix>/<system identifier>/wal/. A file leaves /wal
# only after its upload, so nothing is missing after an outage.
#   wal-upload.sh          run for ever
#   wal-upload.sh --once   one round; its exit code says whether all is well (tests)
# After every round without a problem it touches $HEALTHY; the health check looks at its age.
# Environment: as backup.sh. With BACKUP_LOCAL_ONLY=1 the files stay here for 7 days.
set -uo pipefail

dir="${WAL_DIR:-/wal}"
healthy="${HEALTHY:-/tmp/healthy}"
system=""
log() { echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) wal-upload: $*"; }
query() { psql --no-psqlrc --quiet --tuples-only --no-align --command "$1"; }

upload() {
  local files target
  if [ "${BACKUP_LOCAL_ONLY:-0}" = "1" ]; then
    find "$dir" -maxdepth 1 -type f -mmin +$((7 * 24 * 60)) -delete
    return
  fi
  # Names repeat in another database, so its identifier is part of the path.
  [ -n "$system" ] || system="$(query 'SELECT system_identifier FROM pg_control_system()')"
  if [ -z "$system" ] || [ -z "${BACKUP_BUCKET:-}" ] || [ -z "${BACKUP_PREFIX:-}" ]; then
    log "not ready: needs the database, BACKUP_BUCKET and BACKUP_PREFIX"
    return 1
  fi
  # Listed before the upload: a file that appears meanwhile waits for the next round.
  mapfile -t files < <(find "$dir" -maxdepth 1 -name '*.zst' | sort)
  [ "${#files[@]}" -gt 0 ] || return 0
  target="oss://$BACKUP_BUCKET/$BACKUP_PREFIX/$system/wal/"
  if ! ossutil cp --recursive --force --no-progress --include '*.zst' "$dir/" "$target"; then
    log "upload failed: ${#files[@]} files wait"
    return 1
  fi
  rm -f "${files[@]}"
  log "uploaded ${#files[@]} files, the last is $(basename "${files[-1]}")"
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

cd /tmp || exit 1 # ossutil writes its error reports into the current directory
if [ "${1:-}" = "--once" ]; then
  round
  exit
fi
chown postgres:postgres "$dir" # a new volume belongs to root
trap 'exit 0' TERM INT
while true; do
  round
  sleep "${WAL_UPLOAD_SECONDS:-10}" &
  wait $!
done
