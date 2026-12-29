#!/usr/bin/env bash
# Tests for scripts/docker/backup.sh with a fake pg_dump and a fake ossutil (FR-PLAT-10).
set -uo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=scripts/tests/lib.sh
source "$here/lib.sh"
backup="$here/../docker/backup.sh"
export PATH="$here/fakes:$PATH" PGDATABASE=mrp

setup() {
  work="$(mktemp -d)"
  export BACKUP_DIR="$work" FAKE_LOG="$work/calls.log" BACKUP_BUCKET=test-bucket BACKUP_PREFIX=mrp/ci
  unset FAKE_DUMP_FAIL FAKE_BASE_FAIL FAKE_UPLOAD_FAIL
  : >"$FAKE_LOG"
}
dumps() { find "$work" -name 'mrp-2*.dump' | wc -l; }
bases() { find "$work" -name 'base-2*.tar.zst' | wc -l; }

setup
bash "$backup" >/dev/null 2>&1; code=$?
check "normal run exits 0" test "$code" -eq 0
check "one local dump" test "$(dumps)" -eq 1
check "one base backup" test "$(bases)" -eq 1
check "the dump is uploaded" grep -q '^ossutil cp .* oss://test-bucket/mrp/ci/dump/mrp-2.*\.dump$' "$FAKE_LOG"
check "the base backup is uploaded next to its WAL" \
  grep -q '^ossutil cp .* oss://test-bucket/mrp/ci/7001/base/base-2.*\.tar\.zst$' "$FAKE_LOG"
rm -rf "$work"

setup
touch -d '8 days ago' "$work/mrp-old8.dump"
touch -d '6 days ago' "$work/mrp-old6.dump"
touch -d '8 days ago' "$work/base-old8.tar.zst"
bash "$backup" >/dev/null 2>&1
check "8 days old: deleted" test ! -e "$work/mrp-old8.dump"
check "8 days old base backup: deleted" test ! -e "$work/base-old8.tar.zst"
check "6 days old: kept" test -e "$work/mrp-old6.dump"
rm -rf "$work"

setup
touch -d '8 days ago' "$work/mrp-old8.dump"
out="$(FAKE_UPLOAD_FAIL=1 bash "$backup" 2>&1)"; code=$?
check "AC-PLAT-28 failed upload fails the run" test "$code" -ne 0
check "AC-PLAT-28 the local copies are kept" test "$(dumps)" -eq 1 -a "$(bases)" -eq 1
check "AC-PLAT-28 the failure is reported" grep -q 'upload failed' <<<"$out"
check "old dumps are removed even then" test ! -e "$work/mrp-old8.dump"
rm -rf "$work"

setup
out="$(BACKUP_BUCKET='' bash "$backup" 2>&1)"; code=$?
check "no bucket configured fails the run" test "$code" -ne 0
check "no bucket configured is named" grep -q 'BACKUP_BUCKET' <<<"$out"
check "no bucket configured keeps the local dump" test "$(dumps)" -eq 1
rm -rf "$work"

setup
out="$(BACKUP_BUCKET='' BACKUP_LOCAL_ONLY=1 bash "$backup" 2>&1)"; code=$?
check "local test environment: succeeds without a bucket" test "$code" -eq 0 -a "$(dumps)" -eq 1
check "local test environment: says that nothing was uploaded" grep -q 'not uploaded' <<<"$out"
rm -rf "$work"

setup
FAKE_DUMP_FAIL=1 bash "$backup" >/dev/null 2>&1; code=$?
check "failed dump fails the run" test "$code" -ne 0
check "failed dump leaves no file" test -z "$(find "$work" -name '*.dump*' -o -name '*.partial')"
check "failed dump does not stop the base backup" test "$(bases)" -eq 1
rm -rf "$work"

setup
touch -d '8 days ago' "$work/mrp-old8.dump"
FAKE_BASE_FAIL=1 bash "$backup" >/dev/null 2>&1; code=$?
check "failed base backup fails the run" test "$code" -ne 0
check "failed base backup leaves no half file" test "$(find "$work" -type f ! -name calls.log | wc -l)" -eq 1
check "failed base backup keeps and uploads the dump" \
  test "$(dumps)" -eq 1 -a "$(grep -c '^ossutil cp .*/dump/' "$FAKE_LOG")" -eq 1
check "old files are removed even then" test ! -e "$work/mrp-old8.dump"
rm -rf "$work"

finish
