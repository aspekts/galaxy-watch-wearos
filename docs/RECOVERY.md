# Going back, and getting out of trouble

## Before the first flash

Do not flash until you have all of these:

1. Samsung's stock firmware **R800XXU1GWE2** for your region, as `.tar.md5` files, from a
   source you trust, and the check below passes. We found no official public download, so
   this is the step most likely to hold you up.
   ```
   python installer/netodin.py --mode stock --preflight-only --ap FILE.tar.md5
   ```
   Repeat `--ap` if it comes as separate BL/AP/CSC files. `cm.bin` and CSA are left out
   automatically. If the check refuses the package, do not work around it: ask first.
   The digit after the U (R800XXU**1**GWE2) must not be lower than the one on the watch.
2. A successful `--probe` (see [the checklist](INSTALL-CHECKLIST.md)).
3. A watch charged above 50 %. Whether it charges in download mode is not confirmed.

## Which rescue applies

| State | What to do |
|---|---|
| Wear OS runs, you want the previous kernel back | Download mode, then `--mode update` with a package that holds only the earlier `dzImage`. `/data` stays |
| Boots but misbehaves | Bottom button ~10 s, **Download (Wireless)**, flash v1.0 or stock |
| Boot loop or black screen | The same. The boot menu comes from the bootloader and download mode from the recovery partition. Neither depends on Wear OS, and an `update` package never writes them |
| Flash stopped half-way | Enter Download (Wireless), run the same command again. Seen once with an `update` package (the watch went quiet at 54 % of `user.img`): download mode still opened and the second run finished |
| "Custom binary blocked by Reactivation Lock" | Flash stock, sign in on the watch, turn the lock off, start again. There is no other supported way |
| **Download (Wireless) itself does not start** | Only wired flashing is left: [one owner's report](https://akersys.com/posts/unbrick-galaxy-watch-over-usb/) uses hidden USB contacts, a self-made connector and Odin. It does not name the SM-R800. Treat this as possibly permanent |

The dangerous minutes are the first ones of a full `install` or `stock` flash, while the
bootloader and the recovery are written. That is why updates leave them out.

## Back to Tizen

```
python installer/netodin.py --mode stock --ap FILE.tar.md5
```

This path is **not tested**: upstream documents going back with Odin. The transfer is the
same as an install, but nobody has reported a return to GWE2 with this tool. After it,
reset the watch from Samsung's recovery menu if Tizen does not start.

## When to go back

Return to v1.0 or stock if any of these happens:

- the watch or the charger pad gets too hot to hold, or it swells: take it off the
  charger, power it off and do not flash or charge it again;
- it does not charge, or the level falls on the pad;
- more than one forced restart a day, or any boot loop;
- Bluetooth crashes as often as on v1.0 after a day (`block_sicd` = Y);
- Download (Wireless) stops working from the menu: stop experimenting at once, while
  Wear OS still boots.
