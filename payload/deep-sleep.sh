#!/oem/r800dev/bin/busybox sh
# Optional deep sleep (full system suspend), started by android-helper.sh once
# Android is up. Off by default: the helper's wakelock then keeps the watch out
# of suspend, as in v1.0. Turn on from a computer or phone with ADB, no root:
#
#   adb shell settings put global r800_deep_sleep 1      then restart the watch
#   adb shell settings put global r800_deep_sleep 0      (restart, or within 1 h)
#
# Known cost: the Bluetooth chip cannot wake the watch (HOST_WAKE is not wired
# up), so phone notifications wait until something else wakes it.
#
# Guards:
# - only on a kernel with the uart5 interrupt fix (release name ...-r800s<n>);
#   v1.0's kernel hangs in deep sleep when Bluetooth is on;
# - the wakelock is released two minutes after boot, so that a watch that hangs
#   in deep sleep still leaves time to turn this off after a restart;
# - two sessions in a row that end without a clean shutdown (hang, forced
#   restart, flat battery) turn it off again. 24 h of use clears the count.
#
# android/SLEEP (developer flag, needs root) still means "never hold the lock".
# The paths can be overridden for tests/payload.
R=${R800_DIR:-/oem/r800dev}
B=${R800_BUSYBOX:-$R/bin/busybox}
D=${R800_STATE:-/data/r800-deepsleep}
SYS=${R800_SYS:-/sys}
SETTINGS=${R800_SETTINGS:-/system/bin/settings}
KMSG=${R800_KMSG:-/dev/kmsg}
UPTIME=${R800_UPTIME:-/proc/uptime}
SETTLE=${R800_SETTLE:-120}
CHECK=${R800_CHECK:-3600}
KREL=${R800_KREL:-$($B uname -r)}
LOCK=r800helper
k() { echo "<6>r800: deep sleep: $*" >> $KMSG; }
wanted() { [ "$($SETTINGS get global r800_deep_sleep 2>/dev/null)" = 1 ]; }
up() { $B cut -d. -f1 $UPTIME; }
strikes() { $B cat $D/strikes 2>/dev/null || echo 0; }

[ -f $R/android/SLEEP ] && exit 0
$B mkdir -p $D
# The last session ended without the clean-up below: count it, whatever the
# setting says now.
if [ -f $D/armed ]; then
    n=$(($(strikes) + 1)); echo $n > $D/strikes; $B rm -f $D/armed
    k "the last session with it on did not end cleanly ($n in a row)"
    if [ $n -ge 2 ]; then
        $SETTINGS put global r800_deep_sleep 0
        $B rm -f $D/strikes
        k "turned off after $n unclean endings"
        exit 0
    fi
fi
wanted || { k "off"; exit 0; }
case "$KREL" in
    *-r800s*) ;;
    *) k "not available on kernel $KREL"; exit 0 ;;
esac

# Undo everything and stop. TERM: init stops its services on a clean shutdown.
off() {
    echo $LOCK > $SYS/power/wake_lock
    echo N > $SYS/module/exynos_pd/parameters/r800_dispaud_sleep_off
    echo 0 > $SYS/module/exynos_pd/parameters/r800_sleep_pd_off
    $B rm -f $D/armed; $B sync
    k "$1"; exit 0
}
nap() { $B sleep $1 & P=$!; wait $P; }
trap 'kill $P 2>/dev/null; off "clean stop"' TERM INT
P=
nap $SETTLE
wanted || off "turned off"
# Power domains that full SLEEP needs off (see android-helper.sh)
echo 3 > $SYS/module/exynos_pd/parameters/r800_sleep_pd_off
echo Y > $SYS/module/exynos_pd/parameters/r800_dispaud_sleep_off
T0=$(up)
echo "$KREL" > $D/armed; $B sync
echo $LOCK > $SYS/power/wake_unlock
k "on (strikes: $(strikes))"
while :; do
    nap $CHECK
    wanted || off "turned off"
    [ $(($(up) - T0)) -ge 86400 ] && $B rm -f $D/strikes
done
