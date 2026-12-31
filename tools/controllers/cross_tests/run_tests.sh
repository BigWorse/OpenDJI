#!/bin/sh
# Offline cross-track tests; no hardware, serial, USB, ADB or socket access.
set -eu
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/../../.." && pwd)"
cd "$ROOT"
PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest discover \
    -s tools/controllers/cross_tests -p 'test_*.py' -v
