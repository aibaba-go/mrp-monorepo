#!/usr/bin/env bash
# Database backup (FR-PLAT-10), the entrypoint of the mrp-backup image. Runs every day and
# before every migration:
#   1. pg_dump into /backups/<database>-<UTC time>.dump
#   2. upload it to Alibaba Cloud OSS; the account may only upload, and a lifecycle rule of the
#      bucket deletes objects after 35 days
#   3. delete local dumps older than 7 days, also when the upload failed
# Any failure makes the run fail; a finished local dump is always kept.
# Environment: PGHOST PGUSER PGPASSWORD PGDATABASE, BACKUP_BUCKET, OSS_REGION,
# OSS_ACCESS_KEY_ID, OSS_ACCESS_KEY_SECRET. BACKUP_LOCAL_ONLY=1 skips the upload; only the local
# test environment sets it.
set -euo pipefail
umask 077

dir="${BACKUP_DIR:-/backups}"
name="${PGDATABASE:?}-$(date -u +%Y%m%dT%H%M%SZ).dump"
partial="$dir/$name.partial"
log() { echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) backup: $*"; }

if ! pg_dump --format=custom --file="$partial"; then
  rm -f "$partial"
  log "dump failed"
  exit 1
fi
chown --reference="$dir" "$partial" # not root: the server account can restore and delete it
mv "$partial" "$dir/$name"
log "dump written: $name ($(wc -c <"$dir/$name") bytes)"

status=0
if [ "${BACKUP_LOCAL_ONLY:-0}" = "1" ]; then
  log "not uploaded: BACKUP_LOCAL_ONLY is set (test environment without a bucket)"
elif [ -z "${BACKUP_BUCKET:-}" ]; then
  log "upload failed: BACKUP_BUCKET is not set (local copy kept)"
  status=1
# --force: do not ask whether the object exists; this account may not read the bucket
elif ossutil cp --force "$dir/$name" "oss://$BACKUP_BUCKET/$name"; then
  log "uploaded to oss://$BACKUP_BUCKET/$name"
else
  log "upload failed: $name (local copy kept)"
  status=1
fi

find "$dir" -maxdepth 1 -name '*.dump' -mmin +$((7 * 24 * 60)) -print -delete | while read -r old; do
  log "removed old local backup $(basename "$old")"
done
exit "$status"
