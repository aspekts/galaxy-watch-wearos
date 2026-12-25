import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "installer"))
import host_check  # noqa: E402

GOOD = {
    "adapters": [{"name": "WiFi", "desc": "Wi-Fi card", "status": "Disconnected", "media": "Native 802.11", "index": 18},
                 {"name": "Ethernet", "desc": "GbE", "status": "Up", "media": "802.3", "index": 11}],
    "virtual": ["Tailscale"], "routes": [{"index": 11, "name": "Ethernet"}], "auto": 0, "wlansvc": "Running",
    "radio": True, "rules": [{"action": "Allow", "profile": "Private, Public"}], "firewall": ["Public"],
    "sleep": "0x00000000", "addresses": ["192.168.0.5"], "port_free": True, "disk_gb": 100, "tailscale": {"ExitNodeID": ""},
}


class HostCheck(unittest.TestCase):
    def fixes(self, **change):
        return [t for level, t in host_check.evaluate(dict(GOOD, **change)) if level == "fix"]

    def test_good_host(self):
        self.assertEqual(self.fixes(), [])

    def test_each_blocker(self):
        for says, change in {
            "no Wi-Fi": {"adapters": GOOD["adapters"][1:]}, "switched off": {"radio": False},
            "exit node": {"tailscale": {"ExitNodeID": "n1", "ExitNodeAllowLANAccess": False}},
            "VPN": {"virtual": ["Mullvad"]}, "in use": {"port_free": False},
            "no firewall rule": {"rules": [{"action": "Allow", "profile": "Private"}]},
            "blocks this python": {"rules": GOOD["rules"] + [{"action": "Block", "profile": "Public"}]},
        }.items():
            with self.subTest(says):
                got = self.fixes(**change)
                self.assertEqual(len(got), 1, got)
                self.assertIn(says, got[0])


if __name__ == "__main__":
    unittest.main()
