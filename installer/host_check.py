#!/usr/bin/env python3
"""Is this Windows PC ready to flash the watch? Only looks; changes nothing.

    python installer/host_check.py

The PC joins the watch's own Wi-Fi network and the watch then connects back to
netodin.py on TCP 13579. Most failed installs are that connection being blocked.
Run it with the same python that will run netodin.py: Windows Firewall rules are
tied to the program. Exit status 1 if something needs fixing first.
"""
import ipaddress
import json
import os
import shutil
import socket
import subprocess
import sys

PORT = 13579
WATCH = ipaddress.ip_network("192.168.49.0/24")
FACTS = r"""
$ErrorActionPreference = 'SilentlyContinue'; $ProgressPreference = 'SilentlyContinue'
$exe = $env:R800_PY
$rules = @(Get-NetFirewallApplicationFilter -Program $exe | Get-NetFirewallRule |
  Where-Object { $_.Direction -eq 'Inbound' -and $_.Enabled -eq 'True' } |
  ForEach-Object { @{ action = "$($_.Action)"; profile = "$($_.Profile)" } })
$wlan = (netsh wlan show interfaces) -join "`n"
@{
  adapters = @(Get-NetAdapter -Physical | ForEach-Object { @{ name = $_.Name; desc = $_.InterfaceDescription; status = "$($_.Status)"; media = "$($_.PhysicalMediaType)"; index = $_.ifIndex } })
  virtual  = @(Get-NetAdapter | Where-Object { -not $_.HardwareInterface -and $_.Status -eq 'Up' } | ForEach-Object { "$($_.Name)" })
  routes   = @(Get-NetRoute -DestinationPrefix '0.0.0.0/0' | ForEach-Object { @{ index = $_.ifIndex; name = $_.InterfaceAlias } })
  auto     = @(Get-ChildItem "$env:ProgramData\Microsoft\Wlansvc\Profiles\Interfaces" -Recurse -Filter *.xml | Select-String -SimpleMatch '<connectionMode>auto').Count
  wlansvc  = "$((Get-Service WlanSvc).Status)"
  radio    = -not ($wlan -match '(Hardware|Software) Off')
  rules    = $rules
  firewall = @(Get-NetFirewallProfile | Where-Object { $_.Enabled -eq 'True' } | ForEach-Object { "$($_.Name)" })
  sleep    = "$((powercfg /query SCHEME_CURRENT SUB_SLEEP STANDBYIDLE | Select-String '0x[0-9a-f]+$' | Select-Object -First 1).Matches.Value)"
} | ConvertTo-Json -Depth 4 -Compress
"""


def run(*cmd, **kw):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=60, **kw).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""


def evaluate(f):
    """Facts -> list of (level, text); level is ok, note or fix."""
    out = []
    add = lambda level, text: out.append((level, text))  # noqa: E731
    wifi = [a for a in f["adapters"] if "802.11" in a["media"]]
    if not wifi:
        add("fix", "no Wi-Fi adapter: this PC cannot join the watch's network")
    elif any(a["status"] == "Disabled" for a in wifi) or f["wlansvc"] != "Running" or not f["radio"]:
        add("fix", "Wi-Fi is there but switched off")
    else:
        add("ok", f"Wi-Fi: {wifi[0]['desc']} ({wifi[0]['status']})")
    wired = {a["index"] for a in f["adapters"] if a["media"] == "802.3" and a["status"] == "Up"}
    if any(r["index"] in wired for r in f["routes"]):
        add("ok", "Ethernet carries the internet route; it stays usable while Wi-Fi is on the watch")
    else:
        add("note", "no internet over Ethernet: this PC goes offline while it is on the watch's network")
    if f["auto"]:
        add("note", f"{f['auto']} saved Wi-Fi networks connect by themselves: if one is in range, Windows may "
                    "leave the watch's network in the middle. Turn off 'Connect automatically' for it first")
    if any(ipaddress.ip_address(a) in WATCH for a in f["addresses"]):
        add("note", "this PC has a 192.168.49.x address: right if it is on the watch's network now, a conflict if not")
    ts = f.get("tailscale") or {}
    if (ts.get("ExitNodeID") or ts.get("ExitNodeIP")) and not ts.get("ExitNodeAllowLANAccess"):
        add("fix", "Tailscale uses an exit node without LAN access, which cuts off the watch. For the flash: "
                   "'tailscale set --exit-node-allow-lan-access', or disconnect Tailscale")
    vpns = [v for v in f["virtual"] if any(w in v.lower() for w in
            ("vpn", "mullvad", "proton", "wireguard", "nord", "warp", "wg", "tun", "tap"))]
    if vpns:
        add("fix", f"VPN connected ({', '.join(vpns)}): disconnect it for the flash")
    blocks = [r for r in f["rules"] if r["action"] == "Block"]
    allowed = " ".join(r["profile"] for r in f["rules"] if r["action"] == "Allow")
    if blocks:
        add("fix", "Windows Firewall blocks this python (someone clicked Cancel once). A block beats every allow "
                   "rule: remove it in 'Allow an app through firewall'")
    elif not f["firewall"]:
        add("note", "Windows Firewall is off")
    elif "Any" in allowed or "Public" in allowed:
        add("ok", "Windows Firewall lets this python receive connections on public networks")
    else:
        add("fix", "no firewall rule for this python on public networks, which is what Windows makes of the "
                   "watch's. Allow both boxes when Windows asks at the first 'netodin.py --probe'")
    add(*(("ok", f"TCP port {PORT} is free") if f["port_free"] else ("fix", f"TCP port {PORT} is in use")))
    if f["sleep"] and int(f["sleep"], 16):
        add("note", f"the PC sleeps after {int(f['sleep'], 16) // 60} min; netodin.py keeps it awake while it runs")
    if f["disk_gb"] < 6:
        add("note", f"{f['disk_gb']:.0f} GB free here: the unzipped package needs about 3 GB, building one 10 GB")
    return out


def facts():
    raw = run("powershell", "-NoProfile", "-NonInteractive", "-Command", FACTS,
              env=dict(os.environ, R800_PY=os.path.realpath(sys.executable)))
    try:
        f = json.loads(raw)
    except ValueError:
        raise SystemExit("[-] could not read the network settings from PowerShell") from None
    exe = shutil.which("tailscale") or r"C:\Program Files\Tailscale\tailscale.exe"
    try:
        f["tailscale"] = json.loads(run(exe, "debug", "prefs"))
        if not f["tailscale"].get("WantRunning"):
            f["tailscale"] = None
    except ValueError:
        f["tailscale"] = None
    f["addresses"] = socket.gethostbyname_ex(socket.gethostname())[2]
    with socket.socket() as s:
        try:
            s.bind(("0.0.0.0", PORT))
            f["port_free"] = True
        except OSError:
            f["port_free"] = False
    f["disk_gb"] = shutil.disk_usage(".").free / 1e9
    return f


def main():
    if os.name != "nt":
        print("This check is for Windows. Elsewhere: allow incoming TCP 13579 and disconnect VPNs.")
        return 0
    print(f"Python: {os.path.realpath(sys.executable)}\n        Use this one for netodin.py too.")
    result = evaluate(facts())
    for level, text in result:
        print({"ok": "[ok]   ", "note": "[note] ", "fix": "[FIX]  "}[level] + text)
    bad = sum(level == "fix" for level, _ in result)
    print(f"\n{bad} to fix before connecting." if bad else "\nNothing in the way that can be seen from here. "
          "'netodin.py --probe' is the real test; it writes nothing.")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
