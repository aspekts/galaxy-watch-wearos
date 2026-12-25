#!/bin/sh
# Build the SM-R800 kernel from public sources in a container. Needs Docker, git,
# network for the first run, and about 8 GB in Docker's storage.
#
#   build/kernel/build.sh [out dir]        default: out/kernel (git ignores it)
#
# Result: Image, r800.dtb, System.map, config, SHA256SUMS. The same sources and container
# image give the same bytes. Nothing here touches a watch. JOBS sets the number of compilers.
set -e
export MSYS_NO_PATHCONV=1    # Git Bash on Windows: leave /k and /repo alone
R=$(cd "$(dirname "$0")/../.." && { pwd -W 2>/dev/null || pwd; })
OUT=${1:-$R/out/kernel}; mkdir -p "$OUT"; OUT=$(cd "$OUT" && { pwd -W 2>/dev/null || pwd; })
VOL=${R800_VOLUME:-r800-kernel}; NAME=${R800_NAME:-candidate}
docker build -q -t r800-kernel-build "$R/build/kernel" > /dev/null
# Sources and objects stay in a volume: bind mounts from Windows are slow and
# cannot hold the kernel's symlinks and case-only file names.
docker run --rm -e JOBS="${JOBS:-8}" -v "$VOL:/k" -v "$R:/repo:ro" -v "$OUT:/out" r800-kernel-build \
	sh -c "bash /repo/build/kernel/prepare.sh /k /repo $NAME && bash /repo/build/kernel/compile.sh /k /repo $NAME /out"
