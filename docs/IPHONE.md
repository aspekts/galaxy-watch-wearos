# Using the watch with an iPhone

**First try: 25 December 2026, one SM-R800.** The app installs and runs, the watch paired
with an iPhone through nRF Connect, stayed connected, and received an event from its
notification service. Not confirmed yet: a notification shown on the watch, music, calls,
reconnecting by itself, and battery life.

**26 December 2026:** the Galaxios iPhone app runs too, and records from the watch reach it.
Seen so far: after an iPhone restart the watch had to be paired again, and the iPhone lists it
as "Pixel Watch", because that is what this Wear OS build calls itself.

**A lost connection can break the pairing.** Seen after restarts of the watch (kernels r800s1
and r800s2), after the watch's Bluetooth was switched off and on, and after an ordinary drop.
The Bluetooth logs show two faults, both only when the *watch* starts the connection:

- The iPhone uses a changing address. The controller refuses the entry it needs to recognise it
  (`Add_ResolvingList` status 0x17), so the watch calls the iPhone's fixed address and never
  finds it: 376 attempts in 3 hours on 27 December, which also cost battery.
- When it does get through, the iPhone answers the watch's encryption request with 0x06 (key
  missing), and Android then deletes the pairing. Why the iPhone refuses is not known.

Every connection the *iPhone* started was encrypted without trouble. So on Android 11 the patch
no longer calls the iPhone. The watch stays visible, once a second after the first 2 minutes, and
the Galaxios app on the iPhone connects. On one SM-R800 on 27 December the iPhone came back every
time with its stored key and no new pairing: 25 seconds after an update of the app, 36 seconds
after its Bluetooth was switched off (it was off for part of that), 35 seconds after the link was
lost in an iPhone restart, and in a restart of the watch, 7 seconds after the watch had started
Galaxios by itself. The link also held for the whole night. **Not tested yet:** Bluetooth off and
on at the watch, and coming back after hours away.

**With deep sleep the link is not reliable.** In the night of 28 December it was lost five times in
six and a half hours and came back each time, once only after 11 minutes. The sixth time it stayed
down for hours: the watch was no longer visible. Probable cause: Galaxios remembered a leftover
entry of the iPhone, Android removed it, and the app then took the iPhone for unpaired. The patch
now falls back to the entry that is left, and keeps the watch visible whatever failed before.

If the pairing is broken anyway, **Pair Again** on the Galaxios home screen removes the leftover
on the watch, which Wear OS has no way to do. Forget the watch on the iPhone first. Used three
times on a watch so far; each time the pairing after it worked.

Google's own app does not support iPhones. But every iPhone offers its notifications to
paired Bluetooth accessories
([Apple's ANCS](https://developer.apple.com/library/archive/documentation/CoreBluetooth/Reference/AppleNotificationCenterServiceSpecification/Specification/Specification.html)),
which is what sports watches use. [Galaxios](https://github.com/sherifrahim/galaxios) (MIT)
is a free watch app that does this on newer Galaxy Watches. No iPhone app is needed for
notifications.

## What to expect

| Feature | On newer watches | Here |
|---|---|---|
| Notifications, clearing them | Yes | Should work |
| Music control, camera button, iPhone battery | Yes | Should work |
| Incoming calls: see, answer, decline | Yes | Should work, but talk on the iPhone: call audio on this port is broken (#23) |
| Replying to iMessages and texts | Yes, says its README (the way a car does), one person at a time | Unknown |
| Internet through the iPhone | No | No. Use Wi-Fi, or the iPhone's hotspot |
| Steps, heart rate, workouts in Apple Health | Yes, with a second app on the iPhone | Steps are recorded once you turn on Record Health (below). Heart rate: measured on the wrist and received by the iPhone app; its display in Apple Health is not confirmed. Sleep: an estimate of when, no stages, new and not yet tried for a night (below). The iPhone app is signed for 7 days at a time with a free Apple ID |
| Google account and Play Store on the watch | After a phone set-up | Unknown without one. Apps can be installed with `adb` |

Other apps: Bridge needs
[Wear OS 4 or later](https://olabs.app/bridge/guides/android-watch-on-iphone-limitations/),
so it is out. [Merge](https://www.merge.watch/guides/does-wear-os-work-with-iphone/) does not
say which version it needs, is a subscription, and has
[2.8 stars from 41 ratings](https://apps.apple.com/ca/app/id6698894276). Try it only if
Galaxios fails.

## What was in the way

1. **Set-up needs an Android phone.** `build/candidate.sh ... --no-phone` makes packages that
   skip it (`android/NOPHONE`). It runs the same commands as developer mode, which skips
   set-up on v1.0, but opens no root shell.
   With set-up skipped, the home screen shows a tutorial that gets stuck at "Press the side
   button to see your recently used apps", because no button here does that
   ([upstream #13](https://github.com/Depth118/galaxy-watch-wearos/issues/13)). The packages
   now end it by themselves. In an older one: restart the watch and tap the X on the left of
   the "Hi there" screen, or leave the watch alone for 15 minutes.
   Packages built before 26 December 2026 also left out the flag that set-up is over, so
   Settings hid most of its menu and ignored the taps on the build number.
2. **Galaxios needs Android 12; this is Android 11.** `iphone/galaxios-android11.patch`
   changes that. On Android 11 the app waited for Bluetooth permissions that do not exist
   there, lacked one that does, and used a call that is missing (asking for the iPhone's
   notification service in the watch's Bluetooth broadcast). WatchBridge and WristLink, which
   say they support Wear OS 3, have the same three problems in their code. With the patch, the
   app builds, its 75 tests pass, and Google's checker finds no call that Android 11 lacks.

   Without that broadcast the iPhone does not list the watch in Settings. So the first
   connection comes from a Bluetooth app on the iPhone, after which the watch asks to pair. That
   step is the least certain one. In its favour:
   [Galaxios's own guide](https://github.com/sherifrahim/galaxios/blob/main/SETUP.md) suggests it
   when the iPhone does not list the watch, and [another project](https://github.com/unitenist/watchbridge)
   pairs without the broadcast.
3. **Health Services refuses this watch's heart-rate sensor.** It wants one that can wake the
   watch, and the port has only an ordinary one ("Failed to get default sensor for type 21").
   With the patch, on Android 11 the app reads that sensor itself, once in 10 minutes. The
   sensor driver then lights it for under a minute each time, and not at all off the wrist.
   Heart rate during workouts still comes from Health Services, so it needs the driver change
   in `src/hal/sensors_r800.c` (a wake-up copy of the sensor), which `mkcandidate.py --sensors` adds to a package.

   Lying still for about ten minutes makes Samsung's sensor hub report "off the wrist", and the
   driver then skips the measurement: 15 times in the night of 27 December. So when no reading
   has come for 11 minutes, the patched app asks for one a second for at most 45 seconds, which
   the driver allows whatever the hub says, and keeps the result only if five values agree.
   After three failures it tries less often, down to once an hour. The build runs on a watch and
   leaves normal readings alone (7 in an hour, none extra). In its first night it made 47 direct
   readings, none without a pulse. Most of them were not due to the hub: in deep sleep the
   driver's own timer stands still.
4. **Health Services on this watch cannot tell sleep.** The patched app estimates it afterwards.
   A night is at least 3 hours, its middle between 22:00 and noon, without a cluster of 8
   screen-ons in 10 minutes, 30 steps, or the charger. It starts with the first half hour
   without the screen coming on; a break of up to 30 minutes splits it in two parts. If there
   are enough readings, the heart must not be more than 5 % faster than outside it (it was equal
   on the second night, so it says little). It is written once the night
   has been over for half an hour. **Fitted to two nights of one person**, so treat the
   times as rough: reading in bed without touching the watch counts as sleep.
5. **Records sent in batches were lost.** The watch packed as many records into one message as the
   iPhone's packet size allowed, but Galaxios itself then lowers that size to 256. Android 11 cut
   the messages to 253 bytes, the iPhone dropped them, and still confirmed the batch. In the logs
   of 26 and 27 December that hit batches of 85 and 31 records; on 28 December it took a night's
   sleep and 12 hours of heart rate. The patch sends one record per message, and sends the sleep
   once more. Other records lost before that stay on the watch. On a watch, three records went out
   as three whole messages and the iPhone confirmed them.
6. **Steps stopped.** Health Services is meant to use the ordinary sensors
   (`payload/android-helper.sh` sets that), but since 26 December it asks for the Pixel Watch's
   sensor hub again ("Failed to register with ContextHub") and reports nothing. Why the setting
   did not hold is not known. The patched app now reads the step counter itself. No distance or
   calories, which it would have to guess. On a watch, two intervals of about five minutes
   were stored and confirmed by the iPhone on 29 December. No wake locks or alarms for it, and
   Galaxios as a whole used 20 seconds of processor time in 9 h 44 min. How exact the count is has
   not been checked. Health Services crashed once when it was told to leave steps out, and
   restarted by itself.

## Steps

1. Build the packages with `--no-phone` at the end:
   ```
   sh build/candidate.sh R800-WearOS.zip out/kernel out/candidate --no-phone
   ```
   Install the `install` one and do steps 0 to 4 of [the test plan](TEST-PLAN.md). In its
   step 1, expect the watch face instead of the set-up screen. Leave deep sleep off: with
   it, notifications can be late.
2. On the watch, join Wi-Fi. Then Settings > System > About, tap the build number 7 times, and
   in Developer options turn on ADB debugging and Wireless debugging.
3. Build the app (needs Android Studio, on Windows) and install it. The second script asks for
   the pairing code that the watch shows:
   ```
   git clone https://github.com/sherifrahim/galaxios
   cd galaxios
   git checkout c32638d222b358ec7ba4bfe051136cd4278281e8
   git apply PATH-TO-THIS-REPO/iphone/galaxios-android11.patch
   powershell -ExecutionPolicy Bypass -File build.ps1
   powershell -ExecutionPolicy Bypass -File install-watch.ps1
   ```
   It is normal that some permissions "could not be granted": Android 11 does not have them.
4. On the watch: Galaxios > Get Started > Connect > Start Pairing.
5. On the iPhone, install nRF Connect (free, from Nordic Semiconductor). Scan, find
   **Galaxios**, tap **Connect**, then accept **Pair** and allow notifications. It does not
   show up in Settings > Bluetooth yet: that needs Android 12.
6. In Settings > Bluetooth, tap the (i) next to the watch and turn on **Share System
   Notifications**. nRF Connect can go.
7. For health data, turn on **Galaxios > Health > Record Health** on the watch. It is off at
   first, and nothing is recorded until then.
8. Do not install Galaxios updates from the watch: they need Android 12.

## Pass or fail

- Lock the iPhone and send yourself a message: it shows on the watch.
- Walk out of range for 5 minutes and come back: it reconnects by itself.
- Restart both devices: the same.
- 8 hours on the wrist: note the battery and any Bluetooth crash, and compare with step 6 of
  the test plan.

If pairing fails, nothing is lost: uninstall the app, and remove the watch on the iPhone.
Going back to an Android phone means installing a package built without `--no-phone`, which
erases the watch.
