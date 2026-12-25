"""Offline checks for SM-R800 packages, and strict reading of the watch's PIT.

Nothing here opens a socket or writes to a device. Everything refuses when in
doubt: there is no built-in partition map to fall back on. Based on the checks
proposed by vorlocsev in upstream PR #5.

What these checks cannot do: MD5 finds a damaged download, not a tampered one, and
the partition table is the same on the 42 mm SM-R810, so neither proves which watch
is connected. That is why the flasher also asks for the model.
"""
import hashlib
import os
import re
import struct
import tarfile


class SafetyError(ValueError):
    """The package or the watch is not what we expect; do not write."""


# File name in the package -> partition ID in the SM-R800's PIT. The live PIT must
# agree with this for every file sent. It is never used in place of the live PIT.
R800_PIT = {
    "sboot.bin": 80,
    "param.bin": 9,
    "dzImage": 11,
    "dzImage-recovery": 12,
    "ramdisk.img": 8,
    "ramdisk-recovery.img": 7,
    "rootfs.img": 18,
    "system-data.img": 16,
    "user.img": 17,
    "csc.img": 15,
    "nad_refer.bin": 3,
    "nad_fw.bin": 13,
}
# Files of the Wireless-Download recovery and the bootloader. If one of these is
# damaged the watch can no longer be flashed over Wi-Fi, so an update leaves them out.
RESCUE = {"sboot.bin", "param.bin", "dzImage-recovery", "ramdisk-recovery.img"}

# What a package may contain, by --mode. "required" must be there; "optional" may be.
PROFILES = {
    # the complete install, as in v1.0
    "install": {"required": set(R800_PIT), "optional": set()},
    # Wear OS -> newer Wear OS: never the bootloader or the rescue system
    "update": {"required": {"dzImage"}, "optional": {"csc.img", "user.img"}},
    # Samsung's Tizen firmware. The names come from the owner's package.
    "stock": {"required": {"sboot.bin", "dzImage", "dzImage-recovery", "rootfs.img"},
              "optional": set(R800_PIT) - {"sboot.bin", "dzImage", "dzImage-recovery", "rootfs.img"}},
}
# Never sent, in any mode. CM is tied to the secure storage of the watch it came
# from; CSA/EFS hold the factory Bluetooth/Wi-Fi addresses and calibration.
FORBIDDEN = re.compile(r"^(cm|csa|efs|cm[-_.].*|csa[-_.].*|efs[-_.].*)$", re.I)

# Upstream release v1.0 (24 November 2026), as published on its release page.
KNOWN_ZIPS = {
    "0c081e7ee9935d130b9d4ec0e30a5d6bcc6bb2c49de7851bc270eacead10f7b8": "upstream v1.0 R800-WearOS.zip",
}

PIT_MAGIC = 0x12349876
PIT_HEADER = 28
PIT_ENTRY = 132
MAX_PIT_ENTRIES = 128
MAX_TOTAL = 4 * 1024 ** 3
NZIT_MAGIC = b"NZIT"


def parse_pit(data):
    """PIT bytes -> {file name: partition ID}. Raises on anything irregular."""
    if len(data) < PIT_HEADER:
        raise SafetyError("the partition table is missing or cut short")
    magic, count = struct.unpack_from("<II", data)
    if magic != PIT_MAGIC:
        raise SafetyError(f"not a partition table (magic {magic:#010x})")
    if not 1 <= count <= MAX_PIT_ENTRIES:
        raise SafetyError(f"implausible partition count {count}")
    if len(data) < PIT_HEADER + count * PIT_ENTRY:
        raise SafetyError(f"partition table cut short: {len(data)} bytes for {count} entries")
    names, ids = {}, {}
    for i in range(count):
        entry = data[PIT_HEADER + i * PIT_ENTRY:PIT_HEADER + (i + 1) * PIT_ENTRY]
        part_id = struct.unpack_from("<I", entry, 8)[0]
        raw = entry[68:100].split(b"\0", 1)[0]
        if not raw or raw == b"-":
            continue
        try:
            name = raw.decode("ascii")
        except UnicodeDecodeError:
            raise SafetyError("partition table has a non-ASCII file name") from None
        if name in names:
            raise SafetyError(f"partition table lists {name} twice")
        if part_id in ids:
            raise SafetyError(f"partition ID {part_id} is used by {ids[part_id]} and {name}")
        names[name], ids[part_id] = part_id, name
    return names


def check_pit(pit, files=None):
    """The live PIT must place each file where the SM-R800 has it."""
    for name in sorted(files if files is not None else R800_PIT):
        if name not in pit:
            raise SafetyError(f"this watch's partition table has no {name}: not an SM-R800 layout")
        if pit[name] != R800_PIT[name]:
            raise SafetyError(f"this watch has {name} at ID {pit[name]}, an SM-R800 has it at "
                              f"{R800_PIT[name]}: wrong model")


def verify_md5_trailer(path):
    """Check the 'md5  name.tar' line at the end of a .tar.md5. Returns the tar size."""
    size = os.path.getsize(path)
    if size < 1024:
        raise SafetyError("the package is too small to be firmware")
    with open(path, "rb") as f:
        tail_len = min(512, size)
        f.seek(size - tail_len)
        m = re.search(rb"([0-9a-fA-F]{32}) [ *]([^\r\n\0/\\]+)[\r\n]*\Z", f.read(tail_len))
        if not m:
            raise SafetyError("no MD5 line at the end of the package: it is incomplete, or not a .tar.md5")
        tar_size = size - tail_len + m.start()
        f.seek(0)
        h, left = hashlib.md5(), tar_size
        while left:
            block = f.read(min(left, 4 << 20))
            if not block:
                raise SafetyError("the package ended early")
            h.update(block)
            left -= len(block)
    if h.hexdigest() != m.group(1).decode().lower():
        raise SafetyError("MD5 does not match: the package is damaged. Download it again")
    return tar_size


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(4 << 20), b""):
            h.update(block)
    return h.hexdigest()


class Image:
    """One file to send: where it is and what the watch calls it."""

    def __init__(self, name, size, package, member):
        self.name, self.size, self.package, self.member = name, size, package, member

    def open(self):
        """(tar, stream); the caller closes the tar."""
        tar = tarfile.open(self.package, "r:")
        return tar, tar.extractfile(self.member)

    def sha256(self):
        tar, f = self.open()
        with tar:
            h = hashlib.sha256()
            for block in iter(lambda: f.read(4 << 20), b""):
                h.update(block)
        return h.hexdigest()


def select_images(packages, mode):
    """Images to send, in package order, and the names left out (stock mode only)."""
    profile = PROFILES[mode]
    allowed = profile["required"] | profile["optional"]
    send, skipped, seen, total = [], [], set(), 0
    for package in packages:
        with tarfile.open(package, "r:") as tar:
            members = tar.getmembers()
        for m in members:
            name = m.name[2:] if m.name.startswith("./") else m.name
            if not m.isfile():
                raise SafetyError(f"{m.name!r} in the package is not a plain file")
            if name in seen:
                raise SafetyError(f"{name} is in the package twice")
            seen.add(name)
            if FORBIDDEN.match(name):
                if mode != "stock":
                    raise SafetyError(f"{name} must never be written to a watch; this package is not safe")
                skipped.append(name)
                continue
            if name not in allowed:
                if mode == "stock" and re.fullmatch(r"[\w.-]+\.pit", name):
                    skipped.append(name)
                    continue
                extra = " (it belongs to the bootloader or rescue system)" if name in RESCUE else ""
                raise SafetyError(f"{name!r} does not belong in a package for --mode {mode}{extra}")
            if m.size <= 0:
                raise SafetyError(f"{name} is empty")
            total += m.size
            if total > MAX_TOTAL:
                raise SafetyError("the package is larger than the watch's storage")
            send.append(Image(name, m.size, package, m))
    missing = profile["required"] - {i.name for i in send}
    if missing:
        raise SafetyError(f"missing from the package for --mode {mode}: {', '.join(sorted(missing))}")
    return send, skipped


def check_kernels(images, mode):
    """Catch swapped or mislabelled kernels."""
    kernels = {i.name: i for i in images if i.name in ("dzImage", "dzImage-recovery")}
    for name, image in kernels.items():
        tar, f = image.open()
        with tar:
            if f.read(4) != NZIT_MAGIC:
                raise SafetyError(f"{name} is not a Tizen kernel image")
    if mode == "install" and kernels["dzImage"].sha256() == kernels["dzImage-recovery"].sha256():
        raise SafetyError("dzImage-recovery is the Wear OS kernel: after this install the watch could "
                          "not be flashed over Wi-Fi again")


def preflight(packages, mode):
    """All offline checks. Returns (images, names left out)."""
    for path in packages:
        if not os.path.isfile(path):
            raise SafetyError(f"no such file: {path}")
        if not path.lower().endswith(".tar.md5"):
            hint = " Unzip it first." if path.lower().endswith(".zip") else ""
            raise SafetyError(f"{path}: expected a .tar.md5 package.{hint}")
        verify_md5_trailer(path)
    try:
        images, skipped = select_images(packages, mode)
        check_kernels(images, mode)
    except tarfile.TarError as e:
        raise SafetyError(f"unreadable package: {e}") from None
    return images, skipped
