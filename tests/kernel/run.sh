#!/bin/sh
# Host tests of kernel code, against the driver source as the patches leave it.
#   tests/kernel/run.sh          needs git, sed and a C compiler (cc)
set -e
R=$(cd "$(dirname "$0")/../.." && pwd); T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
P=$R/src/kernel
F=drivers/misc/r800-bt-power.c
cd "$T"; git init -q .
git apply --include=$F "$P/r800-wearos.patch"
build() { sed '/^#include </d' $F > driver.c; ${CC:-cc} -w $1 -I. -o t "$R/tests/kernel/test_bt_idle.c"; }
# The unpatched driver must fail, or the test proves nothing.
build; if ./t > /dev/null; then echo "test does not detect the unpatched driver"; exit 1; fi
git apply "$P/patches/0004-bluetooth-block-sicd-while-on.patch"
build -DHAVE_PARAM; ./t
git apply --include=$F "$P/patches/0007-bluetooth-sicd-between-transfers.patch"
build "-DHAVE_PARAM -DBETWEEN"; ./t

# The kernel's name must be one that payload/deep-sleep.sh accepts, and v1.0's not.
name() { sed -n 's/^echo //p' scripts/setlocalversion; }
gate() { case "4.19.279$1" in *-r800s*) return 0 ;; esac; return 1; }
grep -q '^    \*-r800s\*) ;;$' "$R/payload/deep-sleep.sh"
mkdir -p scripts; printf '#!/bin/sh\necho -wearos\nexit 0\n' > scripts/setlocalversion
if gate "$(name)"; then echo "deep-sleep.sh accepts v1.0's kernel"; exit 1; fi
git apply "$P"/patches/0006-*.patch; gate "$(name)"; echo "kernel name: ok ($(name))"
