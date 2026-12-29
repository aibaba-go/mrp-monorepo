#!/usr/bin/env bash
# Database backup (FR-PLAT-10), the entrypoint of the mrp-backup image. Runs every day and
# before every migration:
#   1. pg_dump into /backups/<database>-<UTC time>.dump
#   2. a copy of the whole server into /backups/base-<UTC time when finished>.tar.zst, from which
#      restore.sh replays the WAL that wal-upload.sh has archived
#   3. upload both to Alibaba Cloud OSS; the account may only upload, and a lifecycle rule of the
#      bucket deletes objects after 35 days
#   4. delete local files older than 7 days, also when the upload failed
# Any failure makes the run fail; finished local files are always kept.
# Environment: PGHOST PGUSER PGPASSWORD PGDATABASE, BACKUP_BUCKET, BACKUP_PREFIX, OSS_REGION,
# OSS_ACCESS_KEY_ID, OSS_ACCESS_KEY_SECRET. BACKUP_LOCAL_ONLY=1 skips the upload, for a server
# without a bucket.
set -euo pipefail
umask 077

dir="${BACKUP_DIR:-/backups}"
now() { date -u +%Y%m%dT%H%M%SZ; }
partial="$dir/$(now).partial"
trap 'rm -f "$partial"' EXIT
log() { echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) backup: $*"; }

finish() { # <name>: the partial file is complete
  chown --reference="$dir" "$partial" # not root: the server account can restore and delete it
  mv "$partial" "$dir/$1"
  log "written: $1 ($(wc -c <"$dir/$1") bytes)"
}

dump="${PGDATABASE:?}-$(now).dump"
pg_dump --format=custom --file="$partial" || { log "dump failed"; exit 1; }
finish "$dump"

# One tar on standard output, with the WAL that makes it consistent by itself.
if ! pg_basebackup --pgdata=- --format=tar --wal-method=fetch --checkpoint=fast |
  zstd --quiet >"$partial"; then
  log "base backup failed"
  exit 1
fi
base="base-$(now).tar.zst"
finish "$base"

status=0
if [ "${BACKUP_LOCAL_ONLY:-0}" = "1" ]; then
  log "not uploaded: BACKUP_LOCAL_ONLY is set (test environment without a bucket)"
elif [ -z "${BACKUP_BUCKET:-}" ] || [ -z "${BACKUP_PREFIX:-}" ]; then
  log "upload failed: BACKUP_BUCKET or BACKUP_PREFIX is not set (local copies kept)"
  status=1
else
  # as in wal-upload.sh: the base backup lies next to its WAL
  system="$(psql -XqtA -c 'SELECT system_identifier FROM pg_control_system()')"
  root="oss://$BACKUP_BUCKET/$BACKUP_PREFIX"
  cd /tmp # ossutil writes its error reports into the current directory
  for pair in "$dump $root/dump/$dump" "$base $root/$system/base/$base"; do
    read -r name target <<<"$pair"
    # --force: do not ask whether the object exists; this account may not read the bucket
    if ossutil cp --force --no-progress "$dir/$name" "$target"; then
      log "uploaded to $target"
    else
      log "upload failed: $name (local copy kept)"
      status=1
    fi
  done
fi

find "$dir" -maxdepth 1 \( -name '*.dump' -o -name 'base-*.tar.zst' \) -mmin +$((7 * 24 * 60)) -print -delete | while read -r old; do
  log "removed old local backup $(basename "$old")"
done
exit "$status"
