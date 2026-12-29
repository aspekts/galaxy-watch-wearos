# What this candidate changes, and what is proven

This fork is upstream `main` (after v1.0) plus the changes below. "Field-tested" means
that the author of that change ran it on their own SM-R800.

**First install: 25 December 2026, one SM-R800 (from Tizen R800XXU1GWE2), `--no-phone`
package.** The installer finished without an error, the watch boots Wear OS, and it charges.
An `update` package went on after it, also without an error, and kept the settings. Wi-Fi
connects (one of two home networks: on a Wi-Fi 6 router it said only "Saved", cause
unknown). Bluetooth did not crash in the first 21 minutes. Battery life and the rest of
[the test plan](TEST-PLAN.md) are still untested with this combination.

Released v1.0 has the same `start.sh` and `android-helper.sh` as upstream `main`. What
`main` adds after v1.0 is in the kernel and in the scripts that build the vendor image,
so flashing v1.0 gives you none of it.

## Changes

| Problem | Change | Evidence |
|---|---|---|
| Watch hangs in deep sleep with Bluetooth on (#3) | uart5 interrupt fix, upstream #10, merged after v1.0 | Field-tested for days by its author |
| Bluetooth process crashes, link drops (#12, #32) | Kernel patch 0004: no SICD (system-idle state) while Bluetooth is on | Cause inferred from source and from a field trial with SICD off (no crash in 5 h 47 min and 9 h 38 min; first crash 52 s after turning it back on). **On one SM-R800: no crash in its first night (9 h).** It is suspected of a high idle drain, next row |
| Idle drain of about 8 %/h, 40 to 50 mA (26 December 2026, one SM-R800 with 0004, one night and one hour of measuring) | Patch 0007: SICD allowed again between Bluetooth transfers. The always-on clock is only about 5 mA of it | v1.0, without 0004, idled at 2.4 %/h for another owner. 0007 runs on one SM-R800 since 26 December 2026 (`block_sicd`=Y, `hold_ms`=1000): it started, and Bluetooth stayed on for 10 minutes without an iPhone connected. **Better, but not settled**: one full night with an iPhone connected used 5.5 %/h (94 to 62 % in 5 h 51 min, 27 December), after about 8 %/h the night before 0007. One night each, and the iPhone app changed in between |
| Bluetooth switches itself off when idle (#12) | Setting `user_absent_radios_off_for_small_battery_enabled` = 0, once | Field-tested by an SM-R800 owner. Both long runs without a crash had it, so its share is unknown |
| Always-on display aborts suspend; log flood | Upstream PR #33 (includes #26) | Field-tested by its author |
| Wi-Fi scan retry every 2 s keeps the watch awake; no CPU/GPU temperature limits | Upstream PR #18; patch 0005 lets the watch sleep when a scan is skipped | #18 field-tested by its author; 0005 compiled only |
| Battery drain: the watch never sleeps (#3, #32) | Optional deep sleep with automatic fallback, `payload/deep-sleep.sh`. **Off by default** | Logic tested in the watch's shell. Deep sleep itself: field-tested by others, with mixed savings. **On one SM-R800 with patch 0007 it suspended 93 % of the time and saved nothing measurable** (28 December 2026: 4.9 %/h with Wi-Fi on, 6.0 %/h with it off, 5.5 %/h the night before without it), and the iPhone link was lost six times. So most of the drain is there in suspend too; the always-on display is the next suspect. The night after, with that off and deep sleep off, used 4.6 %/h overall and 3.3 %/h in the quiet hours (02:22 to 08:22), with Wi-Fi on and the iPhone linked without a drop. One night each |
| Display watchdog uses 2.3 % of a core | Fewer processes per check (by EmotionChipMissing, MIT) | Its author measured 0.24 % after. Recovery from a real display hang was never provoked |
| Vibration settings crash, silent volumes, no PIN (#8, #32) | Upstream #8, put into v1.0's vendor image by `build/mkcandidate.py` | Field-tested by its author; the repackaging is tested on a made-up package |
| A vendor image built from source loses Wi-Fi, sensors, GPS | Upstream PR #17 | v1.0's own image already has these entries |
| Factory partition (CSA) mounted read-only could still be written (journal replay) | `noload` mount option, in both scripts | From the ext4 documentation; not run on a watch |
| Set-up needs an Android phone | Optional `--no-phone` packages, and a patch that lets an iPhone app run on Android 11: [IPHONE.md](IPHONE.md) | Skipping uses the same commands as v1.0's developer mode. The app is built and checked on a PC. Pairing with an iPhone worked once; that page lists what is not confirmed |
| Tutorial stuck at "Press the side button" (#13) | With the phone set-up skipped, the helper ends the tutorial at boot, the way its own X button does. After a normal set-up it still has to be skipped by hand | Seen on an SM-R800. The fix follows the home screen's own code and is host-tested. It was installed after the tutorial had been closed by hand, so **not yet proven on a watch** |
| Green or yellow circle and ghosts on a worn screen | Optional correction for each pixel in the display composer, with a switch on the watch: [SCREEN.md](SCREEN.md) | Runs on one SM-R800 since 26 December 2026: about 6,800 frames in the first 7 minutes, none failed, no crash or restart. **How it looks on the real screen, and what it costs in battery, are not confirmed yet** |
| Installer could write to a guessed partition | Rewritten checks, see below | Tested through its command line against a simulated watch |

## The installer

`installer/netodin.py` keeps v1.0's transfer sequence and flash order, which worked in
the field. Before the first write it now requires: a complete `.tar.md5` with only the
expected files, never `cm.bin` or CSA; a recovery kernel that is not the Wear OS one; the
model typed in; a connection from the watch's own network; and a partition table, read
from the watch, that places every file where an SM-R800 has it. v1.0 used a built-in
table when the watch's could not be read, and partition 0 for unknown names.

It does not claim to verify writes: the watch acknowledges them, nothing is read back.
The partition table is the same on the SM-R810, so only your eyes can confirm the model.

## Not solved

| Issue | State |
|---|---|
| Google Play Services crash loop about NFC (#32) | v1.0 already hides the NFC features and it still loops. It starts on Bluetooth changes, so fewer Bluetooth crashes may mean fewer loops. Not fixed |
| Always-on clock runs a minute late (#27) | Needs a patched `services.jar` from Google's image. [EmotionChipMissing's AOD clock tool](https://github.com/EmotionChipMissing/sm-r800-wearos-tools) builds one and ran it on a watch. Left out here, to add later on its own |
| No voice in calls (#23) | v1.0's volumes were 0, which is fixed. The reporter still had no voice after that; the route goes through the audio DSP and needs a watch to debug |
| Health apps (#21) | Health Services wants a heart-rate sensor that can wake the watch. `src/hal/sensors_r800.c` now offers one (tested on a PC only). Not tried with Samsung or Google health apps |
| NFC payments (#25) | Missing drivers; not attempted |
| Late notifications in deep sleep | The Bluetooth chip's wake line is not wired up in the kernel. One reason deep sleep is off by default |
| Factory reset from settings (#16) | Does not clear `/data`. Reinstall instead |

Upstream PRs left out: #4 (contradicts the SICD evidence), #19 (performance), #20 (bezel),
#22 (sensor calibration). None is needed for a stable first install.

## Security notes

- No passwords or keys were found in the repository. The overlays are signed with the
  public Android debug key.
- SELinux is permissive and the bootloader accepts unsigned kernels. Do not treat this
  watch as a secure device: use no payment apps and consider a separate Google account.
- `android/DEV` opens a root shell to the whole Wi-Fi network. Packages are refused if
  it is on.
- GPS assistance data is fetched over plain HTTP and read by a root process (as in v1.0).
- MD5 finds a damaged download, not a tampered one. Compare the SHA-256 that
  `--preflight-only` prints with the publisher's.

## Rebuilding

`build/kernel/build.sh` builds the kernel from pinned public sources. Two clean builds in
different folders on the same PC, with the same container image, gave the same `Image`:
SHA-256 `08b43727c12b547372663ef56817836e67f24b2ca7bd1c2c512ed5371be540b6`. The container
takes its packages from Alpine 3.21 without fixing their exact versions, so a later build
or another PC may differ; that was not tested.

The port's patch is a diff against a private tree; 54 of its 61 base files match the
public sources exactly, and `build/kernel/prepare.sh` recreates the other seven, which
are Makefile and Kconfig lines (and one symlink). One setting is inferred: the Wi-Fi
driver's chip option (BCM43013). Check Wi-Fi early in the test plan.

`build/mkcandidate.py` needs the official v1.0 `R800-WearOS.zip` from you, because the
system, vendor and bootloader files are Google's and Samsung's. The scripts that made
those images from scratch depend on donor firmware that is not public, so a full build
from source is not possible.
