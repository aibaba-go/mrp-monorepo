#!/usr/bin/env bash
# Every shell script and fake command must be executable in git (Windows does not set it).
set -uo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=scripts/tests/lib.sh
source "$here/lib.sh"
cd "$here/../.." || exit 1
while read -r mode _ _ path; do
  check "$path is executable in git" test "$mode" = "100755"
done < <(git ls-files -s -- 'scripts/*.sh' 'scripts/tests/fakes/*')
finish
