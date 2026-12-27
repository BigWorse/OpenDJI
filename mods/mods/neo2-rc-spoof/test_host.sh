#!/bin/sh
# Host test for neo2-rc-spoof pure core (x86-64, no device, no NDK).
set -eu
cd "$(dirname "$0")"
TMPBASE="${TMPDIR:-/tmp/opencode}"
mkdir -p "$TMPBASE"
OUT="$(mktemp "$TMPBASE/odji_neo2_rc_core_test.XXXXXX")"
trap 'rm -f "$OUT"' EXIT
gcc -O2 -Wall -Wextra -I. -I../.. -o "$OUT" test_rc_core.c rc_core.c -lm
"$OUT"
