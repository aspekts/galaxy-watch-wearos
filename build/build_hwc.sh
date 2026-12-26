#!/bin/sh
# Build the display composer and the sensor driver, src/hal/{hwcomposer,sensors}_r800.c, with the Android NDK (r26 or r27).
#   build/build_hwc.sh <ndk>/toolchains/llvm/prebuilt/<host>/bin <new out dir>
# Then: build/mkcandidate.py --composer <out dir>/hwcomposer.r800.so --sensors <out dir>/sensors.r800.so
set -e
[ -d "$1" ] && [ -n "$2" ] && [ ! -e "$2" ] || { echo "usage: $0 <ndk bin dir> <new out dir>"; exit 2; }
R=$(dirname "$0")/..; mkdir -p "$2"
"$1/clang" --target=armv7a-linux-androideabi30 -mfpu=neon -shared -fPIC -O2 -Wall -s -Wl,-soname,hwcomposer.r800.so \
	-I"$R/src/hal/include" -o "$2/hwcomposer.r800.so" "$R/src/hal/hwcomposer_r800.c" -llog -ldl
"$1/clang" --target=armv7a-linux-androideabi30 -mfpu=neon -shared -fPIC -O2 -Wall -s -Wl,-soname,sensors.r800.so \
	-I"$R/src/hal/include" -o "$2/sensors.r800.so" "$R/src/hal/sensors_r800.c" -llog
ls -l "$2/hwcomposer.r800.so" "$2/sensors.r800.so"
