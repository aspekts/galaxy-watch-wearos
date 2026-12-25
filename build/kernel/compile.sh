#!/bin/bash
# Compile a prepared tree (runs in the container): compile.sh <work> <repo> <variant> <out>
set -euo pipefail
T=$1/build/$3; REPO=$2; VARIANT=$3; OUT=$4
cd "$T"
# Fixed build identity, so that two builds can be compared byte for byte.
export KBUILD_BUILD_TIMESTAMP='Thu Jan  1 00:00:00 UTC 2026' KBUILD_BUILD_USER=r800 KBUILD_BUILD_HOST=build KBUILD_BUILD_VERSION=1
# The build IDs cover debug data, which names the build folder: give it a fixed name.
export KCFLAGS="-ffile-prefix-map=$T=/kernel" KAFLAGS="-ffile-prefix-map=$T=/kernel"
MK="make ARCH=arm64 LLVM=1 LLVM_IAS=1 CC=clang LD=ld.lld AR=llvm-ar NM=llvm-nm OBJCOPY=llvm-objcopy OBJDUMP=llvm-objdump STRIP=llvm-strip CLANG_TRIPLE=aarch64-linux-gnu- CROSS_COMPILE=aarch64-linux-gnu- HOSTCC=clang -j${JOBS:-8}"
$MK olddefconfig > /dev/null
mkdir -p "$OUT"
# Any difference here means the tree does not match the one r800.config came from.
diff <(grep -E '^(CONFIG_|# CONFIG_)' "$REPO/src/kernel/r800.config" | sort) \
     <(grep -E '^(CONFIG_|# CONFIG_)' .config | sort) > "$OUT/config.diff" || true
echo "config lines that differ from r800.config: $(grep -c '^[<>]' "$OUT/config.diff" || true)"
# WIFI_ONLY=1: compile just the Wi-Fi driver, a quick check of the glue above.
[ -z "${WIFI_ONLY:-}" ] || { $MK drivers/net/wireless/bcmdhd/ > "$OUT/build.log" 2>&1 || { grep -E "error" "$OUT/build.log" | head -20; exit 1; }; echo "bcmdhd compiles"; exit 0; }
$MK Image > "$OUT/build.log" 2>&1 || { grep -nE "error|Error|undefined" "$OUT/build.log" | head -30; exit 1; }
cp arch/arm64/boot/Image System.map "$OUT/"
cp .config "$OUT/config"
dtc -q -I dts -O dtb -S 133120 -o "$OUT/r800.dtb" "$REPO/src/dt/r800.dts"
[ "$(stat -c %s "$OUT/r800.dtb")" -eq 133120 ] || { echo "dtb is not 133120 bytes"; exit 1; }
cd "$OUT" && sha256sum Image r800.dtb config | tee SHA256SUMS
strings -n 12 Image > /tmp/strings; grep -m1 '^Linux version' /tmp/strings
[ "$(stat -c %s Image)" -le 18737152 ] || { echo "Image does not fit the boot partition"; exit 1; }
