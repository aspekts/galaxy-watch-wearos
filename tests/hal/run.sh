#!/bin/sh
# Test the display composer's screen correction and the sensor driver on an ARM emulator. Needs the Android NDK
# and Docker with ARM emulation (Docker Desktop has it; tests/run.sh does not run this).
#   tests/hal/run.sh <ndk>/toolchains/llvm/prebuilt/<host>/bin <new work dir>
# seccomp is off because qemu needs personality(), which Docker blocks; no network.
set -e
export MSYS_NO_PATHCONV=1
[ -d "$1" ] && [ -n "$2" ] && [ ! -e "$2" ] || { echo "usage: $0 <ndk bin dir> <new work dir>"; exit 2; }
R=$(dirname "$0")/../..; mkdir -p "$2"; O=$(cd "$2" && { pwd -W 2>/dev/null || pwd; })
"$1/clang" --target=armv7a-linux-androideabi30 -mfpu=neon -static -O2 -Wall -Wno-unused-function \
	-I"$R/src/hal/include" -o "$2/t" "$R/tests/hal/test_screenfix.c" -ldl
"$1/clang" --target=armv7a-linux-androideabi30 -static -O2 -Wall -Wno-unused-function \
	-I"$R/src/hal/include" -o "$2/s" "$R/tests/hal/test_sensors.c" -lm
docker run --rm --network none --security-opt seccomp=unconfined -v "$O:/t:ro" -w /tmp r800-kernel-build \
	sh -c 'cp /t/t /t/s . && chmod +x t s && ./s && ./t'
