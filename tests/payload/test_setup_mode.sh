#!/bin/sh
# Which set-up android-helper.sh chooses for each combination of flag files.
S=$(cd "$(dirname "$0")/../.." && pwd)/payload/android-helper.sh
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT; F=0; mkdir -p $T/oem/r800dev/android $T/data
{ grep -m1 '^DEVF=' $S; grep -m1 '^dev() ' $S; sed -n '/^setup_mode() {/,/^}/p' $S; echo setup_mode; } |
    sed "s#/oem/#$T/oem/#g; s#/data/#$T/data/#g" > $T/f
try() { # expected flags...
    want=$1; shift; rm -f $T/oem/r800dev/android/* $T/data/*
    for f; do case $f in PAIR) touch $T/data/r800-pair-mode;; *) touch $T/oem/r800dev/android/$f;; esac; done
    got=$(busybox ash $T/f)
    if [ "$got" = "$want" ]; then echo "ok   set-up with [$*]: $got"; else echo "FAIL set-up with [$*]: $got, not $want"; F=1; fi
}
try wizard; try wizard PAIR; try skip NOPHONE; try pair NOPHONE PAIR; try skip DEV; try pair DEV PAIR
# Every boot in skip mode must also tell Settings that set-up is over (all three flags).
sed -n '/if \[ $SM = wizard \]/,/^      fi/p' $S | sed 's#/system/bin/##; s/^ *( if skip_tutorial.*//' > $T/g
for m in wizard pair skip; do
    n=$(printf 'k() { :; }; settings() { echo "$*"; }; pm() { :; }; am() { :; }; SM=%s\n. %s\n' $m $T/g | busybox ash |
        grep -cE '^put (global device_provisioned|secure user_setup_complete|system setup_wizard_has_run) 1$')
    want=0; [ $m = skip ] && want=3
    if [ "$n" = $want ]; then echo "ok   $m: $n set-up flags"; else echo "FAIL $m: $n set-up flags, not $want"; F=1; fi
done
exit $F
