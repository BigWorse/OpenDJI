#!/bin/sh
# Run all offline (no NDK/hardware) tests for the UI/state spoof track.
set -eu
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/../../.." && pwd)"
echo "== mods/mods/neo2-rc-spoof/test_host.sh =="
sh "$ROOT/mods/mods/neo2-rc-spoof/test_host.sh"
echo "== tools/controllers/rc_spoof_offline unittest =="
cd "$HERE"
python3 -m unittest -v test_rc_spoof_sim.py
