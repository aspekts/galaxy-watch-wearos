#!/bin/sh
# Runs payload/deep-sleep.sh under busybox ash (the watch's shell) with a fake /sys
# and a fake "settings" command.   tests/payload/test_deep_sleep.sh   (needs busybox)
S=$(cd "$(dirname "$0")/../.." && pwd)/payload/deep-sleep.sh
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT; F=0
ok() { if eval "$2"; then echo "ok   $1"; else echo "FAIL $1"; F=1; fi; }
cat > $T/settings <<'X'
#!/bin/sh
[ "$1" = get ] && cat $T/set || echo "$4" > $T/set
X
chmod +x $T/settings; export T
fresh() { rm -rf $T/w $T/d; mkdir -p $T/w/android $T/s/power $T/s/module/exynos_pd/parameters
    : > $T/s/power/wake_lock; : > $T/s/power/wake_unlock; : > $T/k; echo ${1:-1} > $T/set; echo "100.0 1" > $T/up; }
start() { : > $T/s/power/wake_lock; : > $T/s/power/wake_unlock
    R800_DIR=$T/w R800_BUSYBOX=$(command -v busybox) R800_STATE=$T/d R800_SYS=$T/s R800_SETTINGS=$T/settings \
    R800_KMSG=$T/k R800_UPTIME=$T/up R800_SETTLE=${SETTLE:-0} R800_CHECK=1 R800_KREL=${KREL:-4.19.279-r800s1} \
    busybox ash $S & PID=$!; sleep 0.6; }
alive() { kill -0 $PID 2>/dev/null; }
unlocked() { grep -q r800helper $T/s/power/wake_unlock; }

fresh null; start; ok "off by default: lock kept" '! alive && ! unlocked && [ ! -f $T/d/armed ]'
fresh; KREL=4.19.279; start; KREL=; ok "refuses a kernel without the fix" '! alive && ! unlocked'
fresh; touch $T/w/android/SLEEP; start; ok "leaves android/SLEEP alone" '! alive && ! unlocked'
fresh; SETTLE=3; start; ok "keeps the lock while settling" 'alive && ! unlocked && [ ! -f $T/d/armed ]'
kill $PID; wait $PID; SETTLE=; ok "stop while settling is clean" '[ ! -f $T/d/armed ]'
fresh; start; ok "armed and released" 'alive && unlocked && [ -f $T/d/armed ] && grep -q 3 $T/s/module/exynos_pd/parameters/r800_sleep_pd_off'
kill $PID; wait $PID; ok "TERM: clean stop, lock back" '[ ! -f $T/d/armed ] && grep -q r800helper $T/s/power/wake_lock'
start; ok "clean stop leaves no strike" 'alive && [ ! -f $T/d/strikes ]'
kill -9 $PID; wait $PID 2>/dev/null; start; ok "1st unclean ending: strike, still on" 'alive && unlocked && [ "$(cat $T/d/strikes)" = 1 ]'
kill -9 $PID; wait $PID 2>/dev/null; start; ok "2nd in a row: turned off" '! alive && ! unlocked && [ "$(cat $T/set)" = 0 ] && [ ! -f $T/d/armed ]'
fresh; start; kill -9 $PID; wait $PID 2>/dev/null; start; echo "90000.0 1" > $T/up; sleep 1.5
ok "24 h of use clears the strike" 'alive && [ ! -f $T/d/strikes ]'
echo 0 > $T/set; sleep 1.5; ok "setting 0: lock back without a restart" '! alive && grep -q r800helper $T/s/power/wake_lock && [ ! -f $T/d/armed ]'
exit $F
