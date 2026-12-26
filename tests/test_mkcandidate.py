"""Runs build/mkcandidate.py on a small made-up v1.0 package (needs e2fsprogs; Linux).

    tests/run.sh        runs this in the build container, with the other tests

The images are real ext4 with the paths the script touches. It cannot show that the
published v1.0 package has the same contents: the script checks that itself.
"""
import hashlib
import json
import os
import shutil
import struct
import subprocess
import sys
import tarfile
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(ROOT, "build"), os.path.join(ROOT, "installer"), os.path.join(ROOT, "tests")]
import mkcandidate as mk  # noqa: E402
import r800_safety as safety  # noqa: E402

LABEL = b"u:object_r:vendor_configs_file:s0"
GATE = ("<hal format=\"hidl\">\n <name>android.hardware.gatekeeper</name>\n <interface>\n <name>IGatekeeper</name>\n"
        " </interface>\n </hal>\n")


def write(path, data, mode=0o644):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data if isinstance(data, bytes) else data.encode())
    os.chmod(path, mode)


@unittest.skipUnless(shutil.which("debugfs") and shutil.which("mke2fs"), "needs e2fsprogs")
class Candidate(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.d = d.name
        self.kernel = b"MZ" + bytes(54) + b"ARMd" + os.urandom(5000)
        write(f"{self.d}/k/Image", self.kernel)
        write(f"{self.d}/k/r800.dtb", b"D" * 133120)
        write(f"{self.d}/k/SHA256SUMS", hashlib.sha256(self.kernel).hexdigest() + "  Image\n")

    def ext4(self, name, tree, mb):
        out = f"{self.d}/{name}"
        subprocess.run(["mke2fs", "-q", "-t", "ext4", "-I", "256", "-O", "^metadata_csum,^64bit", "-d", tree,
                        out, f"{mb}M"], check=True, capture_output=True)
        return out

    def base(self, vib=None, dev=False, start=None):
        v, manifest = f"{self.d}/v", open(f"{ROOT}/src/vendor/etc/vintf/manifest.xml").read()
        lib = bytearray(b"\x7fELF".ljust(0x2000, b"\xcc"))
        for off, old, _ in mk.VIB_EDITS:
            lib[off:off + len(old) // 2] = vib or bytes.fromhex(old)
        write(v + mk.VIB, bytes(lib))
        write(f"{v}/etc/audio_policy_configuration.xml", "old")
        write(f"{v}/etc/vintf/manifest.xml", manifest.replace("</manifest>", GATE + "</manifest>"))
        write(f"{v}/etc/init/android.hardware.gatekeeper@1.0-service.rc", "service x")
        for n in mk.NFC:
            write(f"{v}/etc/permissions/{n}", "nfc")
        vendor = self.ext4("vendor.img", v, 8)
        lab = f"{self.d}/lab"
        write(lab, LABEL)
        for p in ("/etc/vintf/manifest.xml", "/etc/audio_policy_configuration.xml"):
            subprocess.run(["debugfs", "-w", "-R", f"ea_set -f {lab} {p} security.selinux", vendor],
                           check=True, capture_output=True)
        c, u = f"{self.d}/c", f"{self.d}/u"
        os.makedirs(f"{c}/r800-android")
        shutil.move(vendor, f"{c}/r800-android/vendor.img")
        for n in mk.SCRIPTS_V1:
            write(f"{u}/r800dev/{n}", start or f"v1 {n}", 0o755)
        write(f"{u}/r800dev/android/BOOT_ANDROID", "")
        write(u + mk.COMPOSER, "v1 composer")
        write(u + mk.SENSORS, "v1 sensors")
        if dev:
            write(f"{u}/r800dev/android/DEV", "")
        self.dt = (b"EXYN".ljust(2048, b"\0") + b"D" * 133120)
        self.sig = b"\1" * 272
        boot = struct.pack("<4s6I", b"NZIT", 0x8000, 3000, 3000 + 0x8000, len(self.dt), 0x1E00000, 2048).ljust(2048, b"\0")
        boot = (boot + b"K" * 3000 + bytes(1096) + self.dt + self.sig).ljust(mk.BOOT_BYTES, b"\0")
        write(f"{self.d}/boot", boot)
        write(f"{self.d}/rec", b"NZIT samsung recovery")
        write(f"{self.d}/x", b"x")
        src = {"dzImage": "boot", "dzImage-recovery": "rec"}
        files = [(n, f"{self.d}/{src.get(n, 'x')}") for n in safety.R800_PIT]
        files = [(n, self.ext4("csc.img", c, 24) if n == "csc.img" else self.ext4("user.img", u, 8) if n == "user.img" else p)
                 for n, p in files]
        return mk.package(f"{self.d}/base.tar", files)

    def run_it(self, base, *extra):
        r = subprocess.run([sys.executable, f"{ROOT}/build/mkcandidate.py", "--base", base, "--kernel", f"{self.d}/k",
                            "--out", f"{self.d}/out", "--work", self.d, *extra], capture_output=True, text=True)
        return r.returncode, r.stdout + r.stderr

    def test_builds_and_changes_only_what_it_says(self):
        self.build_and_check()

    def test_no_phone(self):
        self.build_and_check("--no-phone")

    def test_only_scripts(self):
        code, out = self.run_it(self.base(), "--unknown-base", "--no-phone", "--only", "scripts")
        self.assertEqual(code, 0, out)
        name = "R800-candidate-scripts.tar.md5"
        self.assertEqual(sorted(os.listdir(f"{self.d}/out")), [name, "manifest.json"])
        with tarfile.open(f"{self.d}/out/{name}") as tar:
            self.assertEqual(sorted(tar.getnames()), ["dzImage", "user.img"])

    def test_composer_and_sensors(self):
        so = b"\x7fELF\x01\x01\x01".ljust(16, b"\0") + b"\x03\0\x28\0" + os.urandom(3000)
        write(f"{self.d}/new.so", so)
        so2 = so[:20] + os.urandom(2000)
        write(f"{self.d}/new2.so", so2)
        code, out = self.run_it(self.base(), "--unknown-base", "--only", "scripts", "--composer", f"{self.d}/new.so",
                                 "--sensors", f"{self.d}/new2.so")
        self.assertEqual(code, 0, out)
        with tarfile.open(f"{self.d}/out/R800-candidate-scripts.tar.md5") as tar:
            tar.extract("user.img", f"{self.d}/w", filter="data")
        for path, want in ((mk.COMPOSER, so), (mk.SENSORS, so2)):
            subprocess.run(["debugfs", "-R", f"dump {path} {self.d}/got.so", f"{self.d}/w/user.img"],
                           check=True, capture_output=True)
            self.assertEqual(open(f"{self.d}/got.so", "rb").read(), want)

    def test_composer_for_the_wrong_machine(self):
        write(f"{self.d}/new.so", b"\x7fELF\x02\x01\x01".ljust(16, b"\0") + b"\x03\0\xb7\0")
        code, out = self.run_it(self.base(), "--unknown-base", "--composer", f"{self.d}/new.so")
        self.assertEqual(code, 1)
        self.assertIn("not a 32-bit ARM library", out)

    def build_and_check(self, *extra):
        base = self.base()
        code, out = self.run_it(base, "--unknown-base", *extra)
        self.assertEqual(code, 0, out)
        info = json.load(open(f"{self.d}/out/manifest.json"))
        w = f"{self.d}/w"
        os.makedirs(w)
        for t, sub in ((f"{self.d}/out/R800-candidate-install.tar.md5", "new"), (base, "old")):
            with tarfile.open(t) as tar:
                tar.extractall(f"{w}/{sub}", filter="data")
        for n in safety.R800_PIT:
            same = mk.digest(f"{w}/new/{n}") == mk.digest(f"{w}/old/{n}")
            self.assertEqual(same, n not in ("dzImage", "user.img", "csc.img"), n)
        boot = open(f"{w}/new/dzImage", "rb").read()
        self.assertEqual(len(boot), mk.BOOT_BYTES)
        self.assertEqual(boot[2048:2048 + len(self.kernel)], self.kernel)
        at = 2048 + (len(self.kernel) + 2047 & ~2047)
        self.assertEqual(boot[at:at + len(self.dt) + 272], self.dt + self.sig)
        u = mk.Ext4(f"{w}/new/user.img", w)
        for n in ("start.sh", "android-helper.sh", "deep-sleep.sh"):
            self.assertEqual(mk.digest(u.read(f"/r800dev/{n}")), mk.digest(f"{ROOT}/payload/{n}"))
            self.assertEqual(u.stat(f"/r800dev/{n}")["mode"] & 0o777, 0o755)
        self.assertEqual(bool(u.stat("/r800dev/android/NOPHONE")), bool(extra))
        self.assertIsNone(u.stat("/r800dev/android/DEV"))
        shutil.copy(mk.Ext4(f"{w}/new/csc.img", w).read("/r800-android/vendor.img"), f"{w}/vendor.img")
        v = mk.Ext4(f"{w}/vendor.img", w)
        lib = open(v.read(mk.VIB), "rb").read()
        for off, _, new in mk.VIB_EDITS:
            self.assertEqual(lib[off:off + len(new) // 2].hex(), new)
        self.assertNotIn("<name>android.hardware.gatekeeper", open(v.read("/etc/vintf/manifest.xml")).read())
        lock = "/etc/permissions/android.software.secure_lock_screen.xml"
        self.assertEqual((v.label(lock), v.stat(lock)["mode"] & 0o777), (LABEL, 0o644))
        self.assertEqual(v.label("/etc/default_volume_tables.xml"), LABEL)
        for gone in [f"/etc/permissions/{n}" for n in mk.NFC] + ["/etc/init/android.hardware.gatekeeper@1.0-service.rc"]:
            self.assertIsNone(v.stat(gone), gone)
        for name, p in info["packages"].items():
            r = subprocess.run([sys.executable, f"{ROOT}/installer/netodin.py", "--preflight-only", "--mode", p["mode"],
                                "--ap", f"{self.d}/out/{name}"], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn(p["sha256"], r.stdout)

    def test_label_in_its_own_block(self):
        # v1.0's vendor image has such a label; plain "rm" left its block marked as used.
        t = f"{self.d}/t"
        for n in ("a", "b"):
            write(f"{t}/{n}", n)
        img = f"{self.d}/small.img"
        subprocess.run(["mke2fs", "-q", "-t", "ext4", "-I", "128", "-O", "^metadata_csum,^64bit", "-d", t, img, "4M"],
                       check=True, capture_output=True)
        lab = f"{self.d}/lab"
        write(lab, LABEL)
        for n in ("a", "b"):
            subprocess.run(["debugfs", "-w", "-R", f"ea_set -f {lab} /{n} security.selinux", img],
                           check=True, capture_output=True)
        fs = mk.Ext4(img, self.d)
        fs.check()
        write(f"{self.d}/new", "new")
        fs.put("/a", f"{self.d}/new")
        fs.remove("/b")
        fs.check()
        self.assertEqual(fs.label("/a"), LABEL)

    def test_refuses(self):
        base = self.base()
        code, out = self.run_it(base)
        self.assertEqual(code, 1)
        self.assertIn("not the published v1.0", out)
        for kw, says in (({"vib": b"\0" * 20}, "unexpected code"), ({"dev": True}, "developer mode")):
            shutil.rmtree(f"{self.d}/v"), shutil.rmtree(f"{self.d}/c"), shutil.rmtree(f"{self.d}/u")
            code, out = self.run_it(self.base(**kw), "--unknown-base")
            self.assertEqual(code, 1, out)
            self.assertIn(says, out)
            self.assertFalse(os.path.exists(f"{self.d}/out"))


if __name__ == "__main__":
    unittest.main()
