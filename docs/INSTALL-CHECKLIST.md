# Install checklist

## 1. On the PC, watch not involved

Windows needs Python 3.8 or later, Wi-Fi, 6 GB free, and preferably Ethernet for the
internet. In PowerShell, `python` or `py` may be right where `python3` opens the Store.

```
python installer/host_check.py
python -m unittest discover -s tests
python installer/netodin.py --preflight-only --ap PACKAGE.tar.md5
```

- `host_check.py` finds the usual blockers (firewall, VPN, exit node). It changes nothing.
- The tests flash a simulated watch on this PC. They show that the installer works here,
  not that the watch will.
- Compare the SHA-256 from the preflight with the published one or with `manifest.json`.
- Run the same preflight on your stock package: see [RECOVERY.md](RECOVERY.md).

## 2. On the watch, still in Tizen

- **The back says SM-R800**, 46 mm. Not SM-R810, SM-R805 or SM-R815. Settings > About
  watch shows the model and software version too.
- Back up what you need. Remove the Samsung account and turn Reactivation Lock off in the
  normal settings. If you cannot, stop: there is no way around it.
- Charge above 50 %, and check that the charger works.

## 3. Read the watch, write nothing

```
python installer/netodin.py --probe --save-pit my-watch.pit
```

Start it, bring the watch to Download (Wireless), press the bottom button twice for AP
mode, join `SM-R800-xxxx`. The PC must get 192.168.49.20. Success ends with "Probe
finished", and Tizen restarts. If this fails, an install would too, and nothing is lost.
Then check that your remote connection to the PC survived.

## 4. Install

Start with the official v1.0 or the candidate `install` package:

```
python installer/netodin.py --ap PACKAGE.tar.md5
```

Leave the watch and the PC alone until the watch restarts. Later versions:
`--mode update` with an `update` or `kernel` package, which leaves the bootloader and
recovery alone. An `update` package does not write `/data`, so apps and pairing should
stay.

Then follow [TEST-PLAN.md](TEST-PLAN.md).

## Which phone

- **Android phone:** the watch presents itself as a Pixel Watch. An owner reports that it
  asks for the [Google Pixel Watch app](https://support.google.com/googlepixelwatch/answer/12652073),
  not the old Wear OS app. Google requires Android 8 or later for the first Pixel Watch.
- **iPhone:** Google says iPhones are not supported.
  [Merge](https://www.merge.watch/guides/does-wear-os-work-with-iphone/) is a third-party
  app that claims notifications on iPhone for Wear OS 3 and later, and set-up without
  Android for Galaxy Watches. It describes Samsung's own Wear OS watches; **nobody has
  reported it on this port**. Expect to need an Android device for the first set-up.
- **Android tablet:** Google's pages only mention phones and neither include nor exclude
  tablets. **Not proven.** It costs nothing to check, before flashing, whether the Play
  Store offers the Pixel Watch app on the tablet. If not, borrow a phone.
- Without any phone, developer mode skips the set-up screen, but it opens a root shell on
  the network. Use it only for tests.
