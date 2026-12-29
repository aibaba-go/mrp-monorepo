#!/usr/bin/env bash
# Tests for scripts/docker/wal-upload.sh, and for what restore.sh refuses, with a directory as
# the bucket (FR-PLAT-23, 24, 25). stack.sh runs a real database through all of it.
set -uo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=scripts/tests/lib.sh
source "$here/lib.sh"
docker="$here/../docker"
export PATH="$here/fakes:$PATH" BACKUP_BUCKET=b BACKUP_PREFIX=mrp/ci

setup() {
  work="$(mktemp -d)"
  mkdir -p "$work/wal" "$work/bucket"
  export WAL_DIR="$work/wal" HEALTHY="$work/healthy" FAKE_LOG="$work/calls.log"
  export FAKE_BUCKET="$work/bucket" PGDATA="$work/pg/18/docker"
  : >"$FAKE_LOG"
}
upload() { bash "$docker/wal-upload.sh" --once >"$work/out.log" 2>&1; }
waiting() { find "$WAL_DIR" -type f | wc -l; }
stored() { find "$FAKE_BUCKET/mrp/ci/$1" -type f 2>/dev/null | wc -l; }

setup
touch "$WAL_DIR/01.zst" "$WAL_DIR/02.zst" "$WAL_DIR/03.partial"
upload; code=$?
check "a round uploads the finished files" test "$code" -eq 0 -a "$(stored 7001/wal)" -eq 2
check "and only the unfinished file stays" test "$(waiting)" -eq 1 -a -e "$WAL_DIR/03.partial"
check "and reports that all is well" test -e "$HEALTHY"
FAKE_SYSTEM=7002 upload
touch "$WAL_DIR/01.zst"; FAKE_SYSTEM=7002 upload
check "another database does not overwrite these files" test "$(stored 7002/wal)" -eq 1 -a "$(stored 7001/wal)" -eq 2
rm -rf "$work"

setup
touch "$WAL_DIR/01.zst" "$FAKE_BUCKET/.down"
upload; code=$?
check "AC-PLAT-65 a failed upload is reported" test "$code" -ne 0 -a ! -e "$HEALTHY"
check "AC-PLAT-65 and the file waits" test -e "$WAL_DIR/01.zst"
touch "$WAL_DIR/02.zst"; rm "$FAKE_BUCKET/.down"
upload; code=$?
check "AC-PLAT-65 afterwards all files are uploaded" test "$code" -eq 0 -a "$(stored 7001/wal)" -eq 2 -a "$(waiting)" -eq 0
rm -rf "$work"

setup
FAKE_ARCHIVE_FAILING=t upload; code=$?
check "PostgreSQL that cannot archive is reported" test "$code" -ne 0 -a ! -e "$HEALTHY"
rm -rf "$FAKE_BUCKET"; mkdir "$FAKE_BUCKET"; touch "$FAKE_BUCKET/.down"
upload; code=$?
check "a bucket that refuses is noticed without any WAL" test "$code" -ne 0 -a ! -e "$HEALTHY"
rm "$FAKE_BUCKET/.down"
touch "$WAL_DIR/01.zst"
FAKE_SYSTEM='' upload; code=$?
check "an unknown database uploads nothing" test "$code" -ne 0 -a -e "$WAL_DIR/01.zst"
BACKUP_PREFIX='' upload; code=$?
check "a missing directory name uploads nothing" test "$code" -ne 0 -a -e "$WAL_DIR/01.zst"
rm -rf "$work"

setup
touch "$WAL_DIR/01.zst"; touch -d '8 days ago' "$WAL_DIR/00.zst"
BACKUP_LOCAL_ONLY=1 upload; code=$?
check "without a bucket files stay for 7 days" test "$code" -eq 0 -a -e "$WAL_DIR/01.zst" -a ! -e "$WAL_DIR/00.zst"
rm -rf "$work"

restore() { bash "$docker/restore.sh" "$@" >"$work/out.log" 2>&1; }
says() { grep -q -- "$1" "$work/out.log"; }
base() { # <how long ago>
  mkdir -p "$FAKE_BUCKET/mrp/ci/7001/base"
  touch "$FAKE_BUCKET/mrp/ci/7001/base/base-$(date -u -d "$1" +%Y%m%dT%H%M%SZ).tar.zst"
}
downloads() { grep -c '^ossutil cp' "$FAKE_LOG"; }

setup
base "1 hour ago"
mkdir -p "$PGDATA"; echo 18 >"$PGDATA/PG_VERSION"
restore latest; code=$?
check "AC-PLAT-67 an existing database is not touched" test "$code" -ne 0 -a "$(ls "$PGDATA")" = "PG_VERSION"
check "AC-PLAT-67 and the reason is given" says 'is not empty'
rm -rf "$work"

setup
base "1 hour ago"
restore "$(date -u -d '2 hours ago' +%Y-%m-%dT%H:%MZ)"; code=$?
check "AC-PLAT-68 a time before the first backup is refused" test "$code" -ne 0 -a "$(downloads)" -eq 0
check "AC-PLAT-68 and the reason is given" says 'no base backup from before'
restore "2026-12-29 10:03"; code=$?
check "a time without its zone is refused" test "$code" -ne 0
check "and the reason is given" says 'with its zone'
rm -rf "$work"

setup
base "50 hours ago"; base "27 hours ago"
MAX_BACKUP_AGE_HOURS=26 restore latest; code=$?
check "AC-PLAT-70 an old backup fails the check" test "$code" -ne 0 -a "$(downloads)" -eq 0
check "AC-PLAT-70 and its time is given" says "backup is from $(date -u -d '27 hours ago' +%Y%m%dT%H)"
restore "$(date -u -d '30 hours ago' +%Y-%m-%dT%H:%MZ)"
check "the newest backup before the time is taken" says "base-$(date -u -d '50 hours ago' +%Y%m%dT%H)"
rm -rf "$work"
finish
