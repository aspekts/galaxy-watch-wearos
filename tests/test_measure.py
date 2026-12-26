"""tools/screentest/measure.py on made-up photos of a made-up worn screen (needs OpenCV and SciPy)."""
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
try:
    import cv2
    import numpy as np
    sys.path.insert(0, os.path.join(ROOT, "tools", "screentest"))
    import measure as m
except ImportError:
    cv2 = None


def wear():
    """Light of each pixel and colour: a worn round middle, blue most, with ghosts."""
    d = np.hypot(m.xx - 185, m.yy - 172)
    inside = np.clip((165 + 6 - d) / 12, 0, 1)
    ghost = np.zeros((360, 360), np.uint8)
    cv2.line(ghost, (180, 180), (180, 60), 1, 6)
    cv2.putText(ghost, "Incoming", (110, 130), cv2.FONT_HERSHEY_SIMPLEX, 0.9, 1, 3)
    return np.dstack([1 - inside * a - ghost * b for a, b in ((.1, .06), (.2, .1), (.65, .1))])


def photo(light, ks, turn=4, gain=0.7, curve=1.15, table=0.3, stripes=0.08, mid=1.0):
    page = np.full((360, 360), 80.0)
    for x, y in m.DOTS:
        page[np.hypot(m.xx - x, m.yy - y) < 6] = 0
    for x, y in m.SQUARES:
        page[int(y) - 12:int(y) + 12, int(x) - 12:int(x) + 12] = 56
    s, t = 2.7, np.radians(turn)
    A = np.array([[s * np.cos(t), -s * np.sin(t), 80], [s * np.sin(t), s * np.cos(t), 420], [1.5e-5, -1e-5, 1]])
    one = lambda v: cv2.warpPerspective(np.kron(v, np.ones((3, 3))), A @ np.diag([1 / 3, 1 / 3, 1]), (1152, 2048),  # noqa: E731
                                        flags=cv2.INTER_AREA)
    lit = one(np.ones((360, 360)) * (m.RADIUS < 195))
    img = np.repeat(np.where(lit > .5, .01, table)[:, :, None], 3, 2)      # reflection, table
    shutter = 1 + stripes * np.sin(np.arange(2048) / 45)[:, None]
    for k in ks:
        lin = (page / 80) ** 2.2 * light[:, :, k] * (m.RADIUS < 180)
        img[:, :, k] += np.maximum(cv2.GaussianBlur(one(lin), (0, 0), 1.2) * gain * mid * shutter, 0) ** (1 / curve)
    img = np.clip(img + np.random.default_rng(ks[0]).normal(0, .004, img.shape), 0, 1)
    out = np.round(np.where(img < .0031308, img * 12.92, 1.055 * img ** (1 / 2.4) - .055) * 255).astype(np.uint8)
    dots = cv2.perspectiveTransform(m.DOTS[None, :4], A)[0]
    return out[:, :, ::-1], " ".join(f"{x:.0f},{y:.0f}" for x, y in dots)


@unittest.skipUnless(cv2, "needs opencv-python and scipy")
class Measure(unittest.TestCase):
    def run_it(self, blue=False, **kw):
        light = wear()
        light[:, :, 2] = 1 - (1 - light[:, :, 2]) * .98 / .65      # nearly gone in the middle
        light[:, :, 2] = np.maximum(light[:, :, 2], .01) * np.where(abs(m.xx - 250) + abs(m.yy - 200) < 30, 2.5, 1)
        with tempfile.TemporaryDirectory() as d:
            args = []
            for name, ks, turn in (("red", [0], 2), ("green", [1], -5), ("grey", [0, 1, 2], 0)):
                kw["table"] = .03 if name == "grey" else .3      # a lit table is told apart by its colour
                cv2.imwrite(f"{d}/{name}.jpg", photo(light, ks, turn, **kw)[0], [cv2.IMWRITE_JPEG_QUALITY, 90])
                args += [f"--{name}", f"{d}/{name}.jpg"]
            if blue:
                img, dots = photo(light, [2], 3, mid=20)
                cv2.imwrite(f"{d}/blue.jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 90])
                args += ["--blue", f"{d}/blue.jpg", "--dots", dots]
            r = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "screentest", "measure.py"), *args,
                                "-o", f"{d}/gains"], capture_output=True, text=True)
            if r.returncode:
                return r, None, None
            g = np.fromfile(f"{d}/gains", np.uint8).reshape(360, 360, 4)
        return r, light ** (1 / 2.2), (g.astype(float) + 1) / 256

    def test_evens_out_red_green_and_their_ghosts(self):
        r, w, g = self.run_it()
        self.assertIsNotNone(g, r.stderr)
        seen = m.RADIUS < 172
        left = (w[:, :, :2] * g[:, :, :2])[seen]
        print(r.stdout, f"true: uneven before {np.std(w[seen], axis=0)[:2].max():.3f}, after {np.std(left, axis=0).max():.3f}")
        self.assertLess(np.std(left, axis=0).max(), .02)
        self.assertLess(np.ptp(left.mean(0)), .02)
        self.assertLess(g[180, 5, 3], .1)                  # the rim still has its blue
        self.assertGreater(g[180, 180, 3], .99)

    def test_blue_detail(self):
        r, w, g = self.run_it(blue=True)
        self.assertIsNotNone(g, r.stderr)
        self.assertLess(g[200, 250, 2], .85)               # a stronger patch is held back
        self.assertGreater(g[230, 180, 2], .9)

    def test_overexposed_is_refused(self):
        r, _, _ = self.run_it(gain=1.6)
        self.assertEqual(r.returncode, 1)
        self.assertIn("overexposed", r.stderr)


if __name__ == "__main__":
    unittest.main()
