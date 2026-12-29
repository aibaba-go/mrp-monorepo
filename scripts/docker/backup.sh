#!/usr/bin/env bash
# Database backup (FR-PLAT-10), the entrypoint of the mrp-backup image. Runs every day and
# before every migration:
#   1. pg_dump into /backups/<database>-<UTC time>.dump
#   2. a copy of the whole server into /backups/base-<UTC time when finished>.tar.zst, from which
#      restore.sh replays the WAL that wal-upload.sh has archived
#   3. upload both to Alibaba Cloud OSS; the account may only upload, and a lifecycle rule of the
#      bucket deletes objects after 35 days
#   4. delete local files older than 7 days
# Every step runs even if one before it failed; any failure makes the run fail. Finished local
# files are always kept.
# Environment: PGHOST PGUSER PGPASSWORD PGDATABASE, BACKUP_BUCKET, BACKUP_PREFIX, OSS_REGION,
# OSS_ACCESS_KEY_ID, OSS_ACCESS_KEY_SECRET. BACKUP_LOCAL_ONLY=1 skips the upload, for a server
# without a bucket.
set -uo pipefail
umask 077

dir="${BACKUP_DIR:-/backups}"
database="${PGDATABASE:?}"
status=0
now() { date -u +%Y%m%dT%H%M%SZ; }
log() { echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) backup: $*"; }
failed() { log "$*"; status=1; }
partial="$dir/$(now).partial"
trap 'rm -f "$partial"' EXIT

finish() { # <name>: the partial file is complete
  # not root: the server account can restore and delete it
  chown --reference="$dir" "$partial" && mv "$partial" "$dir/$1" || return 1
  log "written: $1 ($(wc -c <"$dir/$1") bytes)"
}
upload() { # <name> <target>
  # --force: do not ask whether the object exists; this account may not read the bucket
  if ossutil cp --force --no-progress "$dir/$1" "$2"; then
    log "uploaded to $2"
  else
    failed "upload failed: $1 (local copy kept)"
  fi
}

dump="$database-$(now).dump"
if ! pg_dump --format=custom --file="$partial" || ! finish "$dump"; then
  failed "dump failed"
  dump=""
fi

# One tar on standard output, with the WAL that makes it consistent by itself.
base=""
if pg_basebackup --pgdata=- --format=tar --wal-method=fetch --checkpoint=fast |
  zstd --quiet >"$partial"; then
  base="base-$(now).tar.zst"
  finish "$base" || base=""
fi
[ -n "$base" ] || failed "base backup failed"

if [ "${BACKUP_LOCAL_ONLY:-0}" = "1" ]; then
  log "not uploaded: BACKUP_LOCAL_ONLY is set (test environment without a bucket)"
elif [ -z "${BACKUP_BUCKET:-}" ] || [ -z "${BACKUP_PREFIX:-}" ]; then
  failed "upload failed: BACKUP_BUCKET or BACKUP_PREFIX is not set (local copies kept)"
else
  root="oss://$BACKUP_BUCKET/$BACKUP_PREFIX"
  cd /tmp || exit 1 # ossutil writes its error reports into the current directory
  [ -z "$dump" ] || upload "$dump" "$root/dump/$dump"
  if [ -n "$base" ]; then
    # as in wal-upload.sh: the base backup lies next to its WAL
    system="$(psql -XqtA -c 'SELECT system_identifier FROM pg_control_system()')"
    if [ -n "$system" ]; then
      upload "$base" "$root/$system/base/$base"
    else
      failed "upload failed: the database does not tell its identifier (local copy kept)"
    fi
  fi
fi

find "$dir" -maxdepth 1 \( -name '*.dump' -o -name 'base-*.tar.zst' \) -mmin +$((7 * 24 * 60)) \
  -print -delete | while read -r old; do
  log "removed old local backup $(basename "$old")"
done
exit "$status"
