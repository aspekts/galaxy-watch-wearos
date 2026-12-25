#!/bin/sh
# android-helper.sh ends the home screen's tutorial, and stops once it is saved.
S=$(cd "$(dirname "$0")/../.." && pwd)/payload/android-helper.sh
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT; F=0
P=$T/data/user_de/0/com.google.android.wearable.sysui/shared_prefs; mkdir -p $P $T/bin
{ echo 'B=bb; bb() { [ "$1" = sleep ] || busybox "$@"; }'
  grep -m1 '^SYSUI=' $S; grep -m1 '^tutorial_done() ' $S; sed -n '/^skip_tutorial() {/,/^}/p' $S; echo skip_tutorial; } |
    sed "s#/data/data/#$T/data/data/#g; s#/data/user_de/#$T/data/user_de/#g; s#/system/bin/am#$T/bin/am#g" > $T/f
# A home screen that starts listening at broadcast number $LISTENS.
cat > $T/bin/am <<A
#!/bin/sh
echo "\$*" >> $T/sent
[ \$(wc -l < $T/sent) -ge \$LISTENS ] && echo '    <int name="oobe_version.OobeService" value="3" />' > $P/home_preferences.xml
exit 0
A
chmod +x $T/bin/am
try() { # name, listens, value saved before, expected broadcasts, expected exit
    rm -f $P/*; : > $T/sent
    [ -n "$3" ] && echo "    <int name=\"oobe_version.OobeService\" value=\"$3\" />" > $P/home_preferences.xml
    LISTENS=$2 busybox ash $T/f; r=$?; [ $r = 0 ] || r=1; n=$(wc -l < $T/sent)
    if [ $n = $4 ] && [ $r = $5 ]; then echo "ok   tutorial, $1: $n broadcasts"
    else echo "FAIL tutorial, $1: $n broadcasts, exit $r, not $4 and $5"; F=1; fi
}
try "first boot" 1 "" 1 0
try "home screen slow to start" 4 "" 4 0
try "already done" 1 3 0 0
try "done in an older version" 1 2 1 0
try "never listens" 99 "" 10 1
grep -q 'action.TUTORIAL_SKIP -p com.google.android.wearable.sysui$' $T/sent || { echo "FAIL wrong broadcast: $(head -1 $T/sent)"; F=1; }
exit $F
