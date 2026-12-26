# Test plan on the watch

One change at a time, each step only after the one before it passed. Note the battery
level and the time at the start and end. Undo a step before you blame the next one.
"Going back" is in [RECOVERY.md](RECOVERY.md).

| # | Do | Pass | Otherwise |
|---|---|---|---|
| 0 | [Checklist](INSTALL-CHECKLIST.md) steps 1 to 3 | Probe finishes, Tizen restarts | Do not flash |
| 1 | Install; first boot on the charger | Set-up screen within 5 min | Wait 10 min, then reinstall once |
| 2 | Charge for 30 min; touch the back | Level rises, only warm | **Stop. Go back to stock** |
| 3 | Boot menu > Download (Wireless), then `--reboot-only` | Watch answers and restarts | Stop experimenting while it still boots |
| 4 | Wi-Fi: join a network, load something in the Play Store | Works | Suspect the inferred Wi-Fi driver option; return to v1.0's kernel |
| 5 | Pair with the phone; vibration, PIN, volume, heart rate, GPS | Each works | Note it, go on |
| 6 | 8 h on the wrist, Bluetooth on, deep sleep off | No Bluetooth crash, link up or back within a minute | Step 7 |
| 7 | Only if 6 failed: compare `hold_ms` 0 (never SICD) and 1000 (SICD between transfers) in `/sys/module/r800_bt_power/parameters`, 2 h each (needs a developer-mode package for root) | Clearly fewer crashes with 0 | SICD is not the cause; report it |
| 8 | One night off the charger, deep sleep off | Note %/h (v1.0: about 2.4 %/h idle, one owner; kernel r800s1: 8 %/h) | |
| 9 | `adb shell settings put global r800_deep_sleep 1`, restart, same night test | Wakes every time, lower %/h than step 8, Bluetooth back after waking | Set it to 0 and restart. After two unclean endings it turns itself off |
| 10 | A week of normal use | At most one forced restart | Go back |

Turn on ADB in Settings > Developer options. Useful commands, none of which needs root:

```
adb shell uname -r                                   # ends in -r800s2 with this kernel
adb shell dumpsys bluetooth_manager | grep -i -A3 crash
adb shell dumpsys batterystats --charged | head -60
adb shell dumpsys battery                            # level, temperature in 0.1 C
adb shell settings get global r800_deep_sleep
```

Do not post full Bluetooth or battery dumps in public: they contain addresses and app lists.
