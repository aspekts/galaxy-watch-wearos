"""Runs the real installer/netodin.py command line against a fake watch on localhost.

    python -m unittest discover -s tests        no other packages needed

The fake watch speaks the download-mode protocol as netodin.py documents it. It shows
that the flasher sends the right bytes to the right partition and refuses bad input;
it cannot show how a real bootloader behaves.
"""
import hashlib
import io
import os
import socket
import struct
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NETODIN = os.path.join(ROOT, "installer", "netodin.py")
sys.path.insert(0, os.path.join(ROOT, "installer"))
import r800_safety as safety  # noqa: E402


def images(big=None):
    out = {n: (b"NZIT" if n.startswith("dzImage") else b"") + n.encode() * 50 for n in safety.R800_PIT}
    if big:     # crosses the 30 MB window, not a multiple of the 128 KB block
        out["user.img"] = os.urandom(1 << 20) * 30 + b"tail" * 77777
    return out


def package(path, files, trailer=True, damage=False, kind=None):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w", format=tarfile.USTAR_FORMAT) as tar:
        for name, data in (files.items() if isinstance(files, dict) else files):
            info = tarfile.TarInfo(name)
            if kind and name == kind[0]:
                info.type, info.linkname = kind[1], "/etc/passwd"
                tar.addfile(info)
                continue
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    data = bytearray(buf.getvalue())
    md5 = hashlib.md5(data).hexdigest()
    if damage:
        data[600] ^= 1
    with open(path, "wb") as f:
        f.write(data)
        if trailer:
            f.write(f"{md5}  pkg.tar\n".encode())
    return path


def pit(names=None, magic=safety.PIT_MAGIC, count=None):
    names = dict(safety.R800_PIT, **{"cm.bin": 10, "csa.img": 1}) if names is None else names
    items = names.items() if isinstance(names, dict) else names
    body = b""
    for name, pid in items:
        e = bytearray(132)
        struct.pack_into("<I", e, 8, pid)
        e[68:68 + len(name)] = name.encode()
        body += e
    return struct.pack("<II", magic, len(body) // 132 if count is None else count).ljust(28, b"\0") + body


class FakeWatch(threading.Thread):
    """Connects to the flasher like the watch does and records what it would write."""

    def __init__(self, port, table=None, hello=b"LOKE", fail_at=None, drop_at=None, pit_ack=101, setup_status=0):
        super().__init__(daemon=True)
        self.port, self.table, self.hello = port, pit() if table is None else table, hello
        self.fail_at, self.drop_at, self.pit_ack, self.setup_status = fail_at, drop_at, pit_ack, setup_status
        self.written, self.total, self.rebooted, self.ended, self.error = {}, None, False, False, None

    def run(self):
        try:
            for _ in range(200):
                try:
                    s = socket.create_connection(("127.0.0.1", self.port), 0.2)
                    break
                except OSError:
                    time.sleep(0.05)
            with s:
                s.settimeout(20)
                self.talk(s)
        except (OSError, EOFError) as e:
            self.error = e

    def get(self, s, n):
        b = b""
        while len(b) < n:
            c = s.recv(min(n - len(b), 1 << 20))
            if not c:
                raise EOFError
            b += c
        return b

    def talk(self, s):
        assert self.get(s, 4) == b"ODIN"
        s.sendall(self.hello)
        ack = lambda c, v=0: s.sendall(struct.pack("<II", c, v & 0xFFFFFFFF))  # noqa: E731
        size, window, commits = 0, b"", 0
        while True:
            p = struct.unpack("<10I", self.get(s, 1024)[:40])
            cmd, sub, d = p[0], p[1], p[2:]
            if cmd == 100:
                if sub == 2:
                    self.total = d[0] | d[1] << 32
                ack(100, self.setup_status or (4 << 16 if sub == 0 else 0))
            elif cmd == 101:
                if sub == 1:
                    ack(self.pit_ack, len(self.table))
                elif sub == 2:
                    s.sendall(self.table[d[0] * 500:d[0] * 500 + 500])
                else:
                    ack(101)
            elif cmd == 102 and sub == 0:
                window = b""
                ack(102)
            elif cmd == 102 and sub == 2:
                size = d[0]
                ack(102)
                for i in range(size // 131072):
                    window += self.get(s, 131072)
                    ack(i)
            elif cmd == 102 and sub == 3:
                commits += 1
                if commits == self.drop_at:
                    return
                self.written[d[4]] = self.written.get(d[4], b"") + window[:d[1]]
                ack(102, -1 if commits == self.fail_at else 0)
            elif cmd == 103:
                ack(103)
                self.ended = True
                if sub == 1:
                    self.rebooted = True
                    return


class Cli(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]

    def path(self, name="pkg.tar.md5"):
        return os.path.join(self.dir.name, name)

    def cli(self, *args, watch=None, local=True, timeout="15", confirm=True):
        cmd = [sys.executable, NETODIN, "--port", str(self.port), "--timeout", timeout, *args]
        if local:
            cmd += ["--host", "127.0.0.1", "--allow-from", "127.0.0.0/8"]
        if confirm and "--ap" in args:
            cmd += ["--confirm-model", "SM-R800"]
        if watch:
            watch.start()
        r = subprocess.run(cmd, capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=90)
        if watch:
            watch.join(10)
        return r.returncode, r.stdout + r.stderr

    def flash(self, files, *args, **kw):
        w = FakeWatch(self.port, **kw)
        code, out = self.cli("--ap", package(self.path(), files), *args, watch=w)
        return code, out, w

    # --- writing
    def test_install_writes_every_image_to_its_partition(self):
        files = images(big=True)
        code, out, w = self.flash(files)
        self.assertEqual(code, 0, out)
        self.assertEqual(w.written, {safety.R800_PIT[n]: d for n, d in files.items()})
        self.assertEqual(w.total, sum(map(len, files.values())))
        self.assertTrue(w.rebooted)
        self.assertNotIn("verified", out)

    def test_update_touches_neither_bootloader_nor_rescue(self):
        files = {n: d for n, d in images().items() if n in ("dzImage", "csc.img", "user.img")}
        code, out, w = self.flash(files, "--mode", "update")
        self.assertEqual((code, set(w.written)), (0, {11, 15, 17}), out)

    def test_stock_leaves_cm_and_csa_out(self):
        files = dict(images(), **{"cm.bin": b"x", "csa.img": b"x", "R800.pit": b"x"})
        code, out, w = self.flash(files, "--mode", "stock")
        self.assertEqual(code, 0, out)
        self.assertEqual(set(w.written), set(safety.R800_PIT.values()))

    def test_stock_split_over_two_packages(self):
        a, b = {}, {}
        for i, (n, d) in enumerate(images().items()):
            (a if i % 2 else b)[n] = d
        w = FakeWatch(self.port)
        code, out = self.cli("--mode", "stock", "--ap", package(self.path("BL.tar.md5"), a),
                             "--ap", package(self.path("AP.tar.md5"), b), watch=w)
        self.assertEqual((code, len(w.written)), (0, 12), out)

    def test_write_error_and_lost_link_say_partly_written(self):
        for kw in ({"fail_at": 3}, {"drop_at": 3}):
            with self.subTest(kw):
                code, out, w = self.flash(images(), **kw)
                self.assertEqual(code, 3, out)
                self.assertIn("partly written", out)
                self.assertFalse(w.rebooted)

    # --- refusing before the first write
    def refused(self, files, *args, says="", **kw):
        code, out, w = self.flash(files, *args, **kw)
        self.assertEqual((code, w.written), (1, {}), out)
        self.assertIn("Nothing was written", out)
        self.assertIn(says, out)

    def test_bad_partition_tables(self):
        good = dict(safety.R800_PIT)
        tables = {
            "magic": pit(magic=0), "cut short": pit()[:-40], "cut short ": pit(count=60),
            "no user.img": pit({k: v for k, v in good.items() if k != "user.img"}),
            "wrong model": pit(dict(good, dzImage=30)), "twice": pit(list(good.items()) + [("dzImage", 99)]),
            "is used by": pit(list(good.items()) + [("other.img", 11)]), "0 bytes": b"",
        }
        for says, table in tables.items():
            with self.subTest(says):
                self.refused(images(), table=table, says=says.strip())

    def test_bad_answers(self):
        self.refused(images(), hello=b"NOPE", says="not a watch in download mode")
        self.refused(images(), pit_ack=0, says="unexpected answer")
        self.refused(images(), setup_status=-1, says="unexpected answer")

    def test_bad_packages_never_open_the_network(self):
        ok = images()
        same = dict(ok, **{"dzImage-recovery": ok["dzImage"]})
        cases = [
            ("cm.bin", dict(ok, **{"cm.bin": b"x"}), {}), ("csa.img", dict(ok, **{"csa.img": b"x"}), {}),
            ("does not belong", dict(ok, **{"../evil": b"x"}), {}), ("missing", {"dzImage": ok["dzImage"]}, {}),
            ("twice", list(ok.items()) + [("dzImage", b"NZIT")], {}), ("not a plain file", ok, {"kind": ("user.img", tarfile.SYMTYPE)}),
            ("is empty", dict(ok, **{"csc.img": b""}), {}), ("not a Tizen kernel", dict(ok, dzImage=b"zzzz"), {}),
            ("over Wi-Fi again", same, {}), ("damaged", ok, {"damage": True}), ("no MD5 line", ok, {"trailer": False}),
        ]
        for says, files, kw in cases:
            with self.subTest(says):
                code, out = self.cli("--ap", package(self.path(), files, **kw))
                self.assertEqual(code, 1, out)
                self.assertIn(says, out)
                self.assertNotIn("Waiting", out)
        code, out = self.cli("--mode", "update", "--ap", package(self.path(), ok))
        self.assertEqual(code, 1)
        self.assertIn("bootloader or rescue", out)
        zipped = self.path("R800-WearOS.zip")
        open(zipped, "wb").close()
        self.assertIn("Unzip", self.cli("--ap", zipped)[1])

    def test_model_must_be_confirmed(self):
        p = package(self.path(), images())
        self.assertIn("not confirmed", self.cli("--ap", p, confirm=False)[1])
        code, out = self.cli("--ap", p, "--confirm-model", "SM-R810", confirm=False)
        self.assertEqual(code, 1)
        self.assertNotIn("Waiting", out)

    def test_other_hosts_are_dropped_and_the_wait_ends(self):
        w = FakeWatch(self.port)
        code, out = self.cli("--probe", "--host", "127.0.0.1", watch=w, local=False, timeout="3")
        self.assertEqual(code, 1)
        self.assertIn("Dropped a connection from 127.0.0.1", out)
        self.assertIn("did not connect", out)

    # --- read-only modes
    def test_preflight_probe_and_reboot_write_nothing(self):
        code, out = self.cli("--preflight-only", "--ap", package(self.path(), images()), confirm=False)
        self.assertEqual(code, 0, out)
        self.assertNotIn("Waiting", out)
        w, saved = FakeWatch(self.port), self.path("watch.pit")
        code, out = self.cli("--probe", "--save-pit", saved, watch=w)
        self.assertEqual((code, w.written, w.total, w.rebooted), (0, {}, None, True), out)
        with open(saved, "rb") as f:
            self.assertEqual(f.read(), w.table)
        w = FakeWatch(self.port)
        code, out = self.cli("--reboot-only", watch=w)
        self.assertEqual((code, w.written, w.rebooted), (0, {}, True), out)


if __name__ == "__main__":
    unittest.main()
