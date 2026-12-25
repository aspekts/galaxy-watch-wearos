#!/bin/sh
# All tests, in the kernel build container (needs Docker). No watch, no network.
# The installer tests also run on their own: python -m unittest discover -s tests
set -e
export MSYS_NO_PATHCONV=1
R=$(cd "$(dirname "$0")/.." && { pwd -W 2>/dev/null || pwd; })
docker build -q -t r800-kernel-build "$R/build/kernel" > /dev/null
docker run --rm --network none -v "$R:/repo:ro" -e PYTHONDONTWRITEBYTECODE=1 -e CC=gcc r800-kernel-build sh -c '
cd /repo
for f in payload/*.sh; do busybox ash -n "$f"; done
sh tests/kernel/run.sh > /tmp/1 2>&1 & A=$!
(busybox ash tests/payload/test_setup_mode.sh && busybox ash tests/payload/test_tutorial.sh && busybox ash tests/payload/test_deep_sleep.sh) > /tmp/2 2>&1 & B=$!
python3 -W ignore -m unittest discover -s tests > /tmp/3 2>&1 & C=$!
F=0; for p in $A $B $C; do wait $p || F=1; done; cat /tmp/1 /tmp/2 /tmp/3; exit $F'
