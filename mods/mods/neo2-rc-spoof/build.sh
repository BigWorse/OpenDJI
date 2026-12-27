#!/bin/sh
# Build mod_neo2_rc_spoof.so for aarch64/bionic (observer/UI-spoof build).
# Device build requires Android NDK r27c (API 28 aarch64 clang).
# Host-only tests do not need NDK/Docker/device: sh test_host.sh
set -eu
cd "$(dirname "$0")"
OUT="${OUT:-../../build}"
mkdir -p "$OUT"
CLANG=""
if [ -n "${ANDROID_NDK_HOME:-}" ] && \
   [ -x "$ANDROID_NDK_HOME/toolchains/llvm/prebuilt/linux-x86_64/bin/aarch64-linux-android28-clang" ]; then
    CLANG="$ANDROID_NDK_HOME/toolchains/llvm/prebuilt/linux-x86_64/bin/aarch64-linux-android28-clang"
elif [ -n "${ANDROID_NDK_ROOT:-}" ] && \
     [ -x "$ANDROID_NDK_ROOT/toolchains/llvm/prebuilt/linux-x86_64/bin/aarch64-linux-android28-clang" ]; then
    CLANG="$ANDROID_NDK_ROOT/toolchains/llvm/prebuilt/linux-x86_64/bin/aarch64-linux-android28-clang"
elif command -v aarch64-linux-android28-clang >/dev/null 2>&1; then
    CLANG="aarch64-linux-android28-clang"
fi
if [ -n "$CLANG" ]; then
    "$CLANG" -O2 -Wall -Wextra -fPIC -fvisibility=hidden \
        -I../.. -shared -o "$OUT/mod_neo2_rc_spoof.so" \
        neo2_rc_spoof.c rc_core.c
elif docker image inspect opendji-mods-builder >/dev/null 2>&1; then
    MODS_DIR="$(cd ../.. && pwd)"
    OUT_DIR="$(cd "$OUT" && pwd)"
    docker run --rm -v "$MODS_DIR":/src -v "$OUT_DIR":/out opendji-mods-builder \
        sh -c 'aarch64-linux-android28-clang -O2 -Wall -Wextra -fPIC \
               -fvisibility=hidden -I/src -shared \
               -o /out/mod_neo2_rc_spoof.so \
               /src/mods/neo2-rc-spoof/neo2_rc_spoof.c \
               /src/mods/neo2-rc-spoof/rc_core.c'
else
    echo "no NDK r27c and no opendji-mods-builder image; running host syntax check only (NO .so built)" >&2
    if gcc -fsyntax-only -I../.. -Wall -Wextra neo2_rc_spoof.c rc_core.c; then
        echo "host syntax OK, but cross-build artifact was NOT produced" >&2
    fi
    exit 2
fi
file "$OUT/mod_neo2_rc_spoof.so"
