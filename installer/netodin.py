#!/usr/bin/env python3
"""Flash a Samsung Galaxy Watch 46 mm (SM-R800) over its own Wi-Fi.

Speaks the protocol of Samsung's NetOdin3 (LOKE over TCP port 13579), worked out
from NetOdin3.exe. Needs only Python 3.8+; runs on Windows, macOS and Linux.

    netodin.py --ap R800-WearOS.tar.md5 --preflight-only   check the file, no network
    netodin.py --probe                                     read the watch, write nothing
    netodin.py --ap R800-WearOS.tar.md5                    install

Exit status: 0 done, 1 refused or failed with nothing written, 3 failed after
writing had started (see the message for what to do).
"""
import argparse
import contextlib
import ipaddress
import os
import socket
import struct
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import r800_safety as safety  # noqa: E402
from r800_safety import SafetyError  # noqa: E402

ODIN_PORT = 13579
CHUNK_SIZE = 131072       # 128 KB blocks
WINDOW_SIZE = 31457280    # 30 MB (240 blocks) per commit, as NetOdin3 does
WATCH_NET = "192.168.49.0/24"   # the watch's own access point
MODEL = "SM-R800"

CMD_SETUP, CMD_PIT, CMD_FILE, CMD_END = 100, 101, 102, 103

HOW_TO_CONNECT = """\
  1. On the watch: hold the bottom button ~10 s until "Select REBOOT MODE", short-press
     to reach "Download (Wireless)", long-press to select it.
  2. Double-press the bottom button to switch from WPS to AP mode.
  3. Join this computer's Wi-Fi to the open network SM-R800-xxxx. It must get the
     address 192.168.49.20; keep phones away from that network."""

HALF_WRITTEN = """\
[-] The watch is partly written. This is recoverable as a rule:
    - act before the battery runs down;
    - bring it back to Download (Wireless) (hold the bottom button ~10 s);
    - run the same command again. It starts from the beginning.
    See docs/RECOVERY.md if Download (Wireless) no longer starts."""


class WriteError(Exception):
    """Failed after the first byte of an image was sent."""


def control_packet(cmd, sub, data=()):
    pkt = bytearray(1024)
    struct.pack_into("<II", pkt, 0, cmd, sub)
    for i, val in enumerate(data):
        struct.pack_into("<I", pkt, 8 + i * 4, val & 0xFFFFFFFF)
    return bytes(pkt)


def recv_exact(sock, length):
    buf = bytearray()
    while len(buf) < length:
        chunk = sock.recv(length - len(buf))
        if not chunk:
            raise ConnectionError(f"the watch closed the connection ({length - len(buf)} bytes short)")
        buf.extend(chunk)
    return bytes(buf)


def failed(status):
    return bool(status & 0x80000000)


def command(sock, cmd, sub, data=()):
    """Send a control packet, return the watch's (command, status) answer."""
    sock.sendall(control_packet(cmd, sub, data))
    return struct.unpack("<II", recv_exact(sock, 8))


def checked(sock, cmd, sub, data=(), what=""):
    """command() for the steps before anything is written: any oddity stops us."""
    ack, status = command(sock, cmd, sub, data)
    if ack != cmd or failed(status):
        raise SafetyError(f"unexpected answer to {what}: command {ack}, status {status:#010x}")
    return status


def accept_watch(host, port, networks, timeout):
    """Wait for the watch. Connections from anywhere else are dropped."""
    with contextlib.closing(socket.socket(socket.AF_INET, socket.SOCK_STREAM)) as srv:
        if os.name == "nt":     # SO_REUSEADDR on Windows would let two programs share the port
            srv.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            srv.bind((host, port))
        except OSError as e:
            raise SafetyError(f"cannot listen on {host}:{port}: {e}") from None
        srv.listen(1)
        print(f"[*] Waiting up to {timeout:.0f} s for the watch on port {port} "
              f"(from {', '.join(map(str, networks))} only)", flush=True)
        end = time.monotonic() + timeout
        while True:
            left = end - time.monotonic()
            if left <= 0:
                raise SafetyError("the watch did not connect. Check that this computer has the address "
                                  "192.168.49.20, and that no firewall or VPN blocks incoming TCP "
                                  f"{port} (installer/host_check.py looks for both)")
            srv.settimeout(left)
            try:
                sock, peer = srv.accept()
            except socket.timeout:
                continue
            if any(ipaddress.ip_address(peer[0]) in n for n in networks):
                break
            print(f"[!] Dropped a connection from {peer[0]}: not the watch's network")
            sock.close()
    print(f"[+] Connected: {peer[0]}")
    sock.settimeout(300)
    sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
    return sock


def handshake(sock):
    sock.sendall(b"ODIN")
    resp = recv_exact(sock, 4)
    if resp != b"LOKE":
        raise SafetyError(f"this is not a watch in download mode (answered {resp!r})")
    status = checked(sock, CMD_SETUP, 0, [3, 0, 0], "session setup")
    print(f"[+] Download mode answers, protocol version {status >> 16}")


def read_pit(sock):
    size = checked(sock, CMD_PIT, 1, what="the partition table request")
    if not 0 < size < 100000:
        raise SafetyError(f"the watch reports a partition table of {size} bytes")
    data = bytearray()
    for i in range((size + 499) // 500):
        sock.sendall(control_packet(CMD_PIT, 2, [i]))
        data += recv_exact(sock, min(500, size - len(data)))
    checked(sock, CMD_PIT, 3, what="the end of the partition table")
    return bytes(data)


def progress(name, done, total, start):
    speed = done / 1048576 / max(time.monotonic() - start, 0.001)
    bar = ("=" * int(30 * done // total)).ljust(30)
    sys.stdout.write(f"\r  {name:21s} [{bar}] {done / total * 100:5.1f}% "
                     f"({done / 1048576:6.1f}/{total / 1048576:6.1f} MB) {speed:5.1f} MB/s")
    sys.stdout.flush()


def send_image(sock, image, part_id):
    """Send one image in 30 MB windows of 128 KB blocks. Once writing has begun, only
    a status the watch marks as an error stops us: giving up is the riskier choice."""
    start, sent = time.monotonic(), 0
    tar, stream = image.open()
    with tar:
        while sent < image.size:
            window = min(WINDOW_SIZE, image.size - sent)
            blocks = (window + CHUNK_SIZE - 1) // CHUNK_SIZE
            for sub, data in ((0, []), (2, [blocks * CHUNK_SIZE])):
                _, status = command(sock, CMD_FILE, sub, data)
                if failed(status):
                    raise IOError(f"the watch refused {image.name} (step {sub}, status {status:#010x})")
            for i in range(blocks):
                want = min(CHUNK_SIZE, window - i * CHUNK_SIZE)
                chunk = stream.read(want)
                if len(chunk) != want:
                    raise IOError(f"{image.name}: the package ended early")
                sock.sendall(chunk.ljust(CHUNK_SIZE, b"\0"))
                seq, status = struct.unpack("<II", recv_exact(sock, 8))
                if failed(status):
                    raise IOError(f"{image.name}: block {seq} refused (status {status:#010x})")
                progress(image.name, sent + i * CHUNK_SIZE + want, image.size, start)
            sent += window
            # [0, bytes, 0, 0, partition ID, last window?, 0, 0], as NetOdin3 sends it
            _, status = command(sock, CMD_FILE, 3, [0, window, 0, 0, part_id, int(sent >= image.size), 0, 0])
            if failed(status):
                raise IOError(f"{image.name}: writing to the watch's storage failed (status {status:#010x})")
    print("\n  [+] the watch acknowledged the write (it is not read back)")


def end_session(sock, reboot):
    command(sock, CMD_END, 0)
    if reboot:
        command(sock, CMD_END, 1)


@contextlib.contextmanager
def stay_awake():
    """Keep Windows from sleeping while this runs. Changes no setting."""
    if os.name != "nt":
        yield
        return
    import ctypes
    ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)
    try:
        yield
    finally:
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000000)


def confirm(mode, given):
    print(f"""
This {'puts back Samsung firmware on' if mode == 'stock' else 'replaces the system on'} the watch{'' if mode == 'update' else ' and erases everything on it'}. Before going on:
  - the back of the watch says {MODEL} (46 mm, Bluetooth). The software cannot tell it
    from the 42 mm SM-R810, and no other model works;
  - Reactivation Lock is off and the Samsung account is removed, in the watch's settings;
  - the battery is above 50 %.""")
    if given is None:
        try:
            given = input("Type the model printed on the back of the watch: ")
        except EOFError:
            raise SafetyError(f"not confirmed: add --confirm-model {MODEL}") from None
    if given.strip().upper() != MODEL:
        raise SafetyError(f"this package is for the {MODEL} only")


def report(images, skipped, packages, mode):
    print(f"[+] Package checks passed for --mode {mode}: {len(images)} images, "
          f"{sum(i.size for i in images) / 1048576:.1f} MB")
    for i in images:
        print(f"      {i.name:22s} {i.size / 1048576:8.2f} MB -> partition ID {safety.R800_PIT[i.name]}")
    for name in skipped:
        print(f"      {name:22s} left out, never written")
    for p in packages:
        print(f"[*] SHA-256 {safety.sha256(p)}  {os.path.basename(p)}")


def run(args):
    images = []
    if args.ap:
        print("[*] Checking the package (no connection yet)...", flush=True)
        images, skipped = safety.preflight(args.ap, args.mode)
        report(images, skipped, args.ap, args.mode)
    if args.preflight_only:
        print("[+] Preflight only: nothing was sent. MD5 finds damage, not tampering: compare the\n"
              "    SHA-256 with the one published where you got the file.")
        return
    networks = [ipaddress.ip_network(n) for n in (args.allow_from or [WATCH_NET])]
    writing = bool(images)
    if writing:
        confirm(args.mode, args.confirm_model)
    else:
        print("[*] Nothing will be written to the watch.")
    print(HOW_TO_CONNECT)

    with stay_awake(), contextlib.closing(accept_watch(args.host, args.port, networks, args.timeout)) as sock:
        handshake(sock)
        if args.reboot_only:
            end_session(sock, True)
            print("[+] The watch is restarting. Nothing was written.")
            return
        checked(sock, CMD_SETUP, 5, [CHUNK_SIZE], "the block size")
        if writing:
            total = sum(i.size for i in images)
            checked(sock, CMD_SETUP, 2, [total, total >> 32], "the total size")
        data = read_pit(sock)
        if args.save_pit:
            with open(args.save_pit, "xb") as f:
                f.write(data)
            print(f"[+] Partition table saved to {args.save_pit}")
        pit = safety.parse_pit(data)
        safety.check_pit(pit, [i.name for i in images] if writing else None)
        print(f"[+] The watch's partition table matches the {MODEL} layout ({len(pit)} files)")
        if not writing:
            end_session(sock, not args.no_reboot)
            print("[+] Probe finished. Nothing was written.")
            return
        try:
            for n, image in enumerate(images, 1):
                print(f"[*] {n}/{len(images)} {image.name} -> partition ID {pit[image.name]}")
                send_image(sock, image, pit[image.name])
        except (OSError, KeyboardInterrupt) as e:
            raise WriteError(str(e) or "interrupted") from None
        print("[+] All images sent.")
        try:
            end_session(sock, not args.no_reboot)
        except OSError as e:    # everything is written; the watch may drop the link as it restarts
            print(f"[!] The watch did not confirm the end of the session ({e}). If it does not "
                  "restart, hold the bottom button until it does.")
            return
        print("[+] Done." + ("" if args.no_reboot else " The watch is restarting."))


def main(argv=None):
    p = argparse.ArgumentParser(description=f"Flash a Galaxy Watch {MODEL} over its own Wi-Fi",
                                epilog="docs/INSTALL-CHECKLIST.md has the steps in order.")
    p.add_argument("--ap", action="append", metavar="FILE",
                   help="firmware package (.tar.md5); repeat it for split Samsung firmware")
    p.add_argument("--mode", choices=sorted(safety.PROFILES), default="install",
                   help="install: the full package (default). update: only the Wear OS kernel, vendor and "
                        "user images. stock: Samsung's own firmware")
    what = p.add_mutually_exclusive_group()
    what.add_argument("--preflight-only", action="store_true", help="check the package offline and stop")
    what.add_argument("--probe", action="store_true", help="read the watch's partition table, write nothing")
    what.add_argument("--reboot-only", action="store_true", help="restart a watch in download mode, write nothing")
    p.add_argument("--confirm-model", metavar="MODEL", help=f"answer the model question ({MODEL})")
    p.add_argument("--save-pit", metavar="FILE", help="keep a copy of the watch's partition table")
    p.add_argument("--allow-from", action="append", metavar="NET",
                   help=f"accept the watch from this network (default {WATCH_NET}; for WPS mode, your own LAN)")
    p.add_argument("--host", default="0.0.0.0", help="address to listen on (default: all)")
    p.add_argument("--port", type=int, default=ODIN_PORT)
    p.add_argument("--timeout", type=float, default=900, help="seconds to wait for the watch (default 900)")
    p.add_argument("--no-reboot", action="store_true", help="leave the watch in download mode afterwards")
    args = p.parse_args(argv)
    if (args.probe or args.reboot_only) and args.ap:
        p.error("--ap does not go with --probe or --reboot-only")
    if not (args.ap or args.probe or args.reboot_only):
        p.error("give --ap FILE, --probe or --reboot-only")
    try:
        run(args)
    except WriteError as e:
        print(f"\n[-] {e}\n{HALF_WRITTEN}", file=sys.stderr)
        return 3
    except (SafetyError, OSError, ValueError) as e:
        print(f"\n[-] {e}\n[-] Stopped. Nothing was written to the watch.", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\n[-] Stopped. Nothing was written to the watch.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
