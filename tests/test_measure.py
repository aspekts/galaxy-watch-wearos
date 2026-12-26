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


def photo(light, k, turn=4, gain=0.7, curve=1.15):
    page = np.full((360, 360), 176.0)
    for x, y in m.DOTS:
        page[np.hypot(m.xx - x, m.yy - y) < 6] = 0
    for x, y in m.SQUARES:
        page[int(y) - 12:int(y) + 12, int(x) - 12:int(x) + 12] = 123
    lin = (page / 176) ** 2.2 * light[:, :, k] * (m.RADIUS < 180)
    s, t = 2.7, np.radians(turn)
    A = np.array([[s * np.cos(t), -s * np.sin(t), 80], [s * np.sin(t), s * np.cos(t), 420], [1.5e-5, -1e-5, 1]])
    out = cv2.warpPerspective(np.kron(lin, np.ones((3, 3))), A @ np.array([[1 / 3, 0, 0], [0, 1 / 3, 0], [0, 0, 1]]),
                              (1152, 2048), flags=cv2.INTER_AREA)
    out = (cv2.GaussianBlur(out, (0, 0), 1.2) * gain) ** (1 / curve)
    img = np.zeros((2048, 1152, 3))
    img[:, :, 2 - k] = out
    img = np.clip(img + np.random.default_rng(k).normal(0, .004, img.shape), 0, 1)
    return np.round(np.where(img < .0031308, img * 12.92, 1.055 * img ** (1 / 2.4) - .055) * 255).astype(np.uint8)


@unittest.skipUnless(cv2, "needs opencv-python and scipy")
class Measure(unittest.TestCase):
    def run_it(self, **kw):
        light = wear()
        with tempfile.TemporaryDirectory() as d:
            names = []
            for k, n in enumerate(("red", "green", "blue")):
                names.append(f"{d}/{n}.jpg")
                cv2.imwrite(names[-1], photo(light, k, **kw), [cv2.IMWRITE_JPEG_QUALITY, 88])
            r = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "screentest", "measure.py"), *names,
                                "-o", f"{d}/gains"], capture_output=True, text=True)
            if r.returncode:
                return r, None, None
            g = np.fromfile(f"{d}/gains", np.uint8).reshape(360, 360, 4)
        return r, light ** (1 / 2.2), (g[:, :, :3].astype(float) + 1) / 256

    def test_evens_out_the_screen_and_its_ghosts(self):
        for turn in (4, -12):
            r, w, g = self.run_it(turn=turn)
            self.assertIsNotNone(g, r.stderr)
            seen = m.RADIUS < 172
            left = (w * g)[seen]
            print(r.stdout, f"true: uneven before {np.std(w[seen], axis=0).max():.3f}, after {np.std(left, axis=0).max():.3f}; "
                  f"colours {left.mean(0).round(3)}")
            self.assertLess(np.std(left, axis=0).max(), .02)
            self.assertLess(np.ptp(left.mean(0)), .02)

    def test_overexposed_is_refused(self):
        r, _, _ = self.run_it(gain=1.6)
        self.assertEqual(r.returncode, 1)
        self.assertIn("overexposed", r.stderr)


if __name__ == "__main__":
    unittest.main()
