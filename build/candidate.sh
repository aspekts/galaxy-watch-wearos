#!/bin/sh
# Build candidate packages from your own copy of the official v1.0 package.
# Run build/kernel/build.sh first. Needs Docker and about 10 GB in its storage.
#
#   build/candidate.sh <R800-WearOS.zip> <kernel out dir> <new out dir> [mkcandidate.py options]
#
# --no-phone makes packages that skip the phone set-up (docs/IPHONE.md).
set -e
export MSYS_NO_PATHCONV=1
abs() { (cd "$1" && { pwd -W 2>/dev/null || pwd; }); }
[ -f "$1" ] && [ -f "$2/Image" ] && [ -n "$3" ] && [ ! -e "$3" ] || {
	echo "usage: $0 <R800-WearOS.zip> <kernel out dir> <new out dir>"; exit 2; }
R=$(abs "$(dirname "$0")/.."); B=$(abs "$(dirname "$1")"); K=$(abs "$2")
D=$3; mkdir -p "$D"; O=$(abs "$D"); N=$(basename "$1"); shift 3; X=$*
docker build -q -t r800-kernel-build "$R/build/kernel" > /dev/null
docker run --rm --network none -v "$R:/repo:ro" -v "$B:/base:ro" -v "$K:/k:ro" -v "$O:/o" -e PYTHONDONTWRITEBYTECODE=1 \
	r800-kernel-build sh -c "python3 /repo/build/mkcandidate.py --base '/base/$N' --kernel /k \
	--out /tmp/out --commit '$(git -C "$R" rev-parse HEAD)' $X && cp /tmp/out/* /o/" || { rmdir "$D" 2>/dev/null; exit 1; }
