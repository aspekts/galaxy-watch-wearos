#!/usr/bin/env python3
"""Turn the official v1.0 package plus our kernel into candidate packages.

    build/mkcandidate.py --base R800-WearOS.zip --kernel <kernel out dir> --out <new dir>

The base package comes from you: it holds Google's and Samsung's files, which this
repository does not contain or download. The result does too, so keep it to yourself.
Needs debugfs and e2fsck (e2fsprogs); no root and no mounts. build/candidate.sh runs it
in the kernel build container.

What changes, and nothing else:
  dzImage   the kernel; v1.0's device trees and signature block are kept byte for byte
  user.img  start.sh, android-helper.sh; new deep-sleep.sh; with --composer the display
            composer and with --sensors the sensor driver (build/build_hwc.sh)
  csc.img   inside vendor.img, what upstream main fixed after v1.0: vibration settings
            crash, call/media volume tables, PIN lock, leftover NFC declarations
Every changed file is first compared with what v1.0 has. Anything unexpected stops it.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tarfile
import tempfile
import zipfile

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "installer"))
import r800_safety as safety  # noqa: E402

BOOT_BYTES = 18874368    # p11
SCRIPTS_V1 = {
    "start.sh": "5fa7320d9ae279c2a60d37f0401a709dceb6fcdba221018f6e9bc305b650b440",
    "android-helper.sh": "323690a949c2985fe0b3a715a8881c5a03a99720f83bd34ac5a3d7de33fd8c96",
}
COMPOSER = "/r800dev/hwc/hwcomposer.r800.so"
COMPOSER_V1 = "d514ee45c3e1d1661266d0dc8022fc415f616c1f79389020ef453b81bdfe339c"
SENSORS = "/r800dev/hwc/sensors.r800.so"
SENSORS_V1 = "ab640b82abf37597470d28ea00e361fff385273114b795e7a4343bd38142bbbe"
VIB = "/lib/hw/android.hardware.vibrator@1.0-impl.so"
# offset, v1.0 bytes, new bytes: as in build/mk_vendor_vib.sh (supportsAmplitudeControl
# returns true, setAmplitude returns OK), so that Settings > Vibration does not crash
VIB_EDITS = [
    (0x1ac0, "0021c0ef50001222c0f80e1040f9820a01607047", "0021c0ef500040f98f0a01610175012141757047"),
    (0x1ad4, "00210322c0ef5000c0f80d108261112240f9820a01607047",
     "00210022c0ef5000c0f80d108261112240f9820a01607047"),
]
AUDIO = ["audio_policy_configuration.xml", "audio_policy_volumes.xml", "default_volume_tables.xml"]
LOCK = ('<?xml version="1.0" encoding="utf-8"?>\n<permissions>\n'
        '    <feature name="android.software.secure_lock_screen" />\n</permissions>\n')
NFC = ["com.nxp.mifare.xml", "android.hardware.nfc.hce.xml", "android.hardware.nfc.hcef.xml"]


class Stop(Exception):
    pass


def digest(path, algo="sha256"):
    h = hashlib.new(algo)
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(4 << 20), b""):
            h.update(b)
    return h.hexdigest()


class Ext4:
    """Edit an ext4 image through debugfs."""

    def __init__(self, path, work):
        self.path, self.work = path, work

    def do(self, *cmds, write=False):
        script = os.path.join(self.work, "debugfs.cmd")
        with open(script, "w") as f:
            f.write("\n".join(cmds) + "\n")
        r = subprocess.run(["debugfs", *(["-w"] if write else []), "-f", script, self.path],
                           capture_output=True, text=True)
        err = "\n".join(l for l in r.stderr.splitlines() if not l.startswith("debugfs 1."))
        if r.returncode or (write and err.strip()):
            raise Stop(f"debugfs failed on {os.path.basename(self.path)}: {err}")
        return r.stdout + err

    def stat(self, path):
        out = self.do(f"stat {path}")
        m = re.search(r"Type: (\w+)\s+Mode:\s+(\d+)", out)
        if not m:
            return None
        o = re.search(r"User:\s*(\d+)\s+Group:\s*(\d+)", out)
        return {"type": m[1], "mode": int(m[2], 8), "uid": int(o[1]), "gid": int(o[2])}

    def read(self, path):
        out = os.path.join(self.work, "dumped")
        if os.path.exists(out):
            os.remove(out)
        self.do(f"dump {path} {out}")
        if not self.stat(path) or not os.path.exists(out):
            raise Stop(f"{path} is not in {os.path.basename(self.path)}")
        return out

    def label(self, path):
        out = os.path.join(self.work, "label")
        if os.path.exists(out):
            os.remove(out)
        self.do(f"ea_get -f {out} {path} security.selinux")
        if os.path.exists(out) and os.path.getsize(out):
            with open(out, "rb") as f:
                return f.read()
        return None

    def put(self, path, src, like=None, mode=None):
        """Write src at path, with the owner, mode and SELinux label the file had, or
        those of the file `like` when it is new."""
        ref = path if self.stat(path) else like
        st, label = self.stat(ref), self.label(ref)
        if not st:
            raise Stop(f"{ref} is not in {os.path.basename(self.path)}")
        d, name = path.rsplit("/", 1)
        cmds = [f"cd {d or '/'}"]
        if ref == path:
            cmds.append(f"rm {name}")
        cmds += [f"write {src} {name}",
                 f"set_inode_field {name} mode 0{0o100000 | (mode or st['mode']):o}",
                 f"set_inode_field {name} uid {st['uid']}", f"set_inode_field {name} gid {st['gid']}"]
        if label:
            lab = os.path.join(self.work, "label.in")
            with open(lab, "wb") as f:
                f.write(label)
            cmds.append(f"ea_set -f {lab} {name} security.selinux")
        self.do(*cmds, write=True)
        if digest(self.read(path)) != digest(src) or self.label(path) != label:
            raise Stop(f"{path} did not come out as written")

    def remove(self, path):
        if self.stat(path):
            self.do(f"rm {path}", write=True)
            return True
        return False

    def check(self):
        """Require a clean file system. debugfs's rm leaves the block of a label that had
        one of its own marked as used; e2fsck may free such blocks, and only those."""
        r = subprocess.run(["e2fsck", "-fn", self.path], capture_output=True, text=True)
        faults = re.sub(r"(?m)^(Pass \d.*|Fix\? no|.*\*\*\*\*.*|.* files \(.*blocks|\s*)$", "", r.stdout).strip()
        if r.returncode == 4 and re.fullmatch(r"Block bitmap differences: (\s+-(\d+|\(\d+--\d+\)))+", faults):
            subprocess.run(["e2fsck", "-fp", self.path], capture_output=True)
            r = subprocess.run(["e2fsck", "-fn", self.path], capture_output=True, text=True)
        if r.returncode:
            raise Stop(f"{os.path.basename(self.path)} fails e2fsck:\n{r.stdout[-1500:]}")


def new_kernel(old, image, out):
    """Replace the kernel in v1.0's NZIT container, keeping everything after it."""
    with open(old, "rb") as f:
        data = f.read()
    with open(image, "rb") as f:
        kernel = f.read()
    magic, align, ksize, total, dt_size, ramdisk, hdr = struct.unpack("<4s6I", data[:28])
    if magic != b"NZIT" or hdr != 2048:
        raise Stop("v1.0's dzImage is not an NZIT container")
    if kernel[56:60] != b"ARMd":
        raise Stop(f"{image} is not an arm64 kernel Image")
    pad = lambda n: (n + 2047) & ~2047  # noqa: E731
    dt = data[2048 + pad(ksize):2048 + pad(ksize) + dt_size]
    sig = data[2048 + pad(ksize) + dt_size:][:272]
    if dt[:4] != b"EXYN" or len(sig) != 272:
        raise Stop("no device tree table where v1.0's dzImage should have it")
    head = struct.pack("<4s6I", magic, align, len(kernel), len(kernel) + align, dt_size, ramdisk, hdr)
    new = head + data[28:2048] + kernel.ljust(pad(len(kernel)), b"\0") + dt + sig
    if len(new) > BOOT_BYTES:
        raise Stop(f"the kernel image is {len(new) - BOOT_BYTES} bytes too large for its partition")
    with open(out, "wb") as f:
        f.write(new.ljust(BOOT_BYTES, b"\0"))
    return dt


def patch_vendor(img, work, src):
    v, done = Ext4(img, work), []
    with open(v.read(VIB), "rb") as f:
        lib = bytearray(f.read())
    for off, old, new in VIB_EDITS:
        old, new = bytes.fromhex(old), bytes.fromhex(new)
        have = bytes(lib[off:off + len(old)])
        if have not in (old, new):
            raise Stop(f"unexpected code at {off:#x} in {VIB}")
        lib[off:off + len(old)] = new
    tmp = os.path.join(work, "vib.so")
    with open(tmp, "wb") as f:
        f.write(lib)
    v.put(VIB, tmp)
    done.append("vendor: vibration settings no longer crash")
    for name in AUDIO:
        v.put(f"/etc/{name}", os.path.join(src, "src", "vendor", "audio", name),
              like="/etc/audio_policy_configuration.xml", mode=0o644)
    done.append("vendor: volume tables, so calls and media are not silent")
    tmp = os.path.join(work, "lock.xml")
    with open(tmp, "w", newline="\n") as f:
        f.write(LOCK)
    v.put("/etc/permissions/android.software.secure_lock_screen.xml", tmp,
          like="/etc/vintf/manifest.xml", mode=0o644)
    # The donor's gatekeeper crashes, and without PIN support nothing used it so far.
    # Without the declaration gatekeeperd uses Android's software implementation.
    with open(v.read("/etc/vintf/manifest.xml"), encoding="utf8") as f:
        xml = f.read()
    new, n = re.subn(r"\s*<hal\b[^>]*>\s*<name>android\.hardware\.gatekeeper</name>.*?</hal>", "", xml, flags=re.S)
    if n > 1:
        raise Stop("more than one gatekeeper entry in the vendor manifest")
    if n:
        tmp = os.path.join(work, "manifest.xml")
        with open(tmp, "w", encoding="utf8", newline="\n") as f:
            f.write(new)
        v.put("/etc/vintf/manifest.xml", tmp)
    v.remove("/etc/init/android.hardware.gatekeeper@1.0-service.rc")
    done.append("vendor: PIN and pattern lock available, crashing gatekeeper service not started")
    hals = set(re.findall(r"<name>((?:android|vendor)\.[\w.]+)</name>", new))
    with open(os.path.join(src, "src", "vendor", "etc", "vintf", "manifest.xml"), encoding="utf8") as f:
        want = set(re.findall(r"<name>((?:android|vendor)\.[\w.]+)</name>", f.read()))
    if want - hals:
        raise Stop(f"v1.0's vendor manifest lacks {', '.join(sorted(want - hals))}")
    gone = [n for n in NFC if v.remove(f"/etc/permissions/{n}")]
    done.append(f"vendor: NFC declarations removed ({len(gone)})")
    v.check()
    return done


def package(path, files):
    with tarfile.open(path, "w", format=tarfile.USTAR_FORMAT) as tar:
        for name, src in files:
            info = tarfile.TarInfo(name)
            info.size, info.mode = os.path.getsize(src), 0o644
            with open(src, "rb") as f:
                tar.addfile(info, f)
    md5 = digest(path, "md5")
    out = path + ".md5"
    os.rename(path, out)
    with open(out, "ab") as f:
        f.write(f"{md5}  {os.path.basename(path)}\n".encode())
    return out


def build(args, work):
    base = args.base
    sha = digest(base)
    known = safety.KNOWN_ZIPS.get(sha)
    if not known and not args.unknown_base:
        raise Stop(f"{base} is not the published v1.0 zip (SHA-256 {sha}). Use that file, or "
                   "--unknown-base if you know what this one is")
    print(f"[*] Base: {known or 'UNKNOWN'} {sha}")
    if zipfile.is_zipfile(base):
        with zipfile.ZipFile(base) as z:
            names = [n for n in z.namelist() if n.endswith(".tar.md5")]
            if len(names) != 1:
                raise Stop("expected one .tar.md5 in the zip")
            base = os.path.join(work, "base.tar.md5")
            with z.open(names[0]) as i, open(base, "wb") as o:
                shutil.copyfileobj(i, o, 4 << 20)
    images, _ = safety.preflight([base], "install")
    parts = {}
    for image in images:
        parts[image.name] = os.path.join(work, image.name)
        tar, f = image.open()
        with tar, open(parts[image.name], "wb") as o:
            shutil.copyfileobj(f, o, 4 << 20)

    with open(os.path.join(args.kernel, "SHA256SUMS")) as f:
        if digest(os.path.join(args.kernel, "Image")) not in f.read():
            raise Stop("the kernel Image does not match its SHA256SUMS")
    changes = []
    boot = os.path.join(work, "dzImage.new")
    dt = new_kernel(parts["dzImage"], os.path.join(args.kernel, "Image"), boot)
    with open(os.path.join(args.kernel, "r800.dtb"), "rb") as f:
        same = dt[2048:2048 + 133120] == f.read()
    changes.append("dzImage: new kernel, v1.0 device trees kept"
                   + ("" if same else " (they differ from what src/dt/r800.dts compiles to)"))
    parts["dzImage"] = boot

    user = Ext4(parts["user.img"], work)
    for name, want in SCRIPTS_V1.items():
        have = digest(user.read(f"/r800dev/{name}"))
        if have != want and not args.unknown_base:
            raise Stop(f"{name} in the package is not v1.0's ({have}); its changes would be lost")
    for name in ("start.sh", "android-helper.sh", "deep-sleep.sh"):
        user.put(f"/r800dev/{name}", os.path.join(REPO, "payload", name),
                 like="/r800dev/android-helper.sh", mode=0o755)
    if user.stat("/r800dev/android/DEV"):
        raise Stop("developer mode (a root shell on the network) is on in this package")
    if args.no_phone:
        empty = os.path.join(work, "NOPHONE")
        open(empty, "w").close()
        user.put("/r800dev/android/NOPHONE", empty, like="/r800dev/android-helper.sh", mode=0o644)
        changes.append("user.img: android/NOPHONE, Wear OS's phone set-up is skipped")
    for new, path, v1, what in (
            (args.composer, COMPOSER, COMPOSER_V1, "display composer with screen correction"),
            (args.sensors, SENSORS, SENSORS_V1, "sensor driver with a wake-up heart-rate sensor")):
        if not new:
            continue
        with open(new, "rb") as f:
            head = f.read(20)
        if head[:5] != b"\x7fELF\x01" or head[16:20] != b"\x03\0\x28\0":
            raise Stop(f"{new} is not a 32-bit ARM library")
        have = digest(user.read(path))
        if have != v1 and not args.unknown_base:
            raise Stop(f"{path} in the package is not v1.0's ({have}); its changes would be lost")
        user.put(path, new)
        changes.append(f"user.img: {what} ({digest(new)[:12]})")
    user.check()
    changes.append("user.img: start.sh, android-helper.sh, deep-sleep.sh")

    csc = Ext4(parts["csc.img"], work)
    vendor = os.path.join(work, "vendor.img")
    shutil.move(csc.read("/r800-android/vendor.img"), vendor)
    changes += patch_vendor(vendor, work, REPO)
    csc.put("/r800-android/vendor.img", vendor)
    csc.check()

    os.makedirs(args.out)
    order = [i.name for i in images]
    result = {}
    for kind, mode, names in (("kernel", "update", ["dzImage"]),
                              ("scripts", "update", ["dzImage", "user.img"]),
                              ("update", "update", ["dzImage", "csc.img", "user.img"]),
                              ("install", "install", order)):
        if kind not in (args.only or ("kernel", "update", "install")):
            continue
        out = package(os.path.join(args.out, f"R800-candidate-{kind}.tar"),
                      [(n, parts[n]) for n in order if n in names])
        safety.preflight([out], mode)
        result[os.path.basename(out)] = {"mode": mode, "sha256": digest(out)}
    commit = subprocess.run(["git", "-C", REPO, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    info = {"base_sha256": sha, "base": known or "unknown", "source_commit": args.commit or commit or "unknown",
            "kernel_sha256": digest(os.path.join(args.kernel, "Image")),
            "images": {n: digest(parts[n]) for n in order}, "packages": result, "changes": changes}
    with open(os.path.join(args.out, "manifest.json"), "w", newline="\n") as f:
        json.dump(info, f, indent=2)
        f.write("\n")
    for c in changes:
        print(f"[+] {c}")
    for name, r in result.items():
        print(f"[+] {name}  --mode {r['mode']}  SHA-256 {r['sha256']}")
    print("[*] Not tested on a watch. Contains Google's and Samsung's files: do not share it.")


def main():
    p = argparse.ArgumentParser(description="Build candidate packages from the official v1.0 package")
    p.add_argument("--base", required=True, help="R800-WearOS.zip or R800-WearOS.tar.md5, v1.0")
    p.add_argument("--kernel", required=True, help="output of build/kernel/build.sh")
    p.add_argument("--out", required=True, help="new directory for the packages")
    p.add_argument("--work", help="where to unpack (about 5 GB)")
    p.add_argument("--commit", help="source commit to record")
    p.add_argument("--no-phone", action="store_true",
                   help="skip Wear OS's phone set-up, to use the watch without an Android phone")
    p.add_argument("--composer", help="hwcomposer.r800.so from build/build_hwc.sh, to replace v1.0's")
    p.add_argument("--sensors", help="sensors.r800.so from build/build_hwc.sh, to replace v1.0's")
    p.add_argument("--only", action="append", choices=("kernel", "scripts", "update", "install"),
                   help="write only this package; may be repeated (default: kernel, update, install). "
                        "scripts is an update without the vendor image")
    p.add_argument("--unknown-base", action="store_true", help="accept a base other than the published zip")
    args = p.parse_args()
    if os.path.exists(args.out):
        p.error(f"{args.out} exists already")
    with tempfile.TemporaryDirectory(dir=args.work, prefix="r800-") as work:
        try:
            build(args, work)
        except (Stop, safety.SafetyError) as e:
            shutil.rmtree(args.out, ignore_errors=True)
            print(f"[-] {e}", file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
