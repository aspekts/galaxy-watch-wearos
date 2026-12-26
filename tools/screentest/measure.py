#!/usr/bin/env python3
"""Make a correction map for a worn screen from photos of the Screen Test app's plain pages.

    measure.py red.jpg green.jpg [blue.jpg] -o assets/gains [--preview look.png] [--level 0.5]

The screen should fill the photo's width and must not be overexposed. Each photo is lined up
by the page's five dots; the page's darker squares, of a known shade, give the camera's
curve. The outermost ring of the screen is taken as unworn: it sets the brightness and the
white that the rest is matched to. Without a blue photo, blue counts as gone inside the round
patch --patch and the rim is brought down to that. Needs numpy, scipy and opencv-python.
"""
import argparse
import itertools
import sys

import cv2
import numpy as np
from scipy.ndimage import gaussian_filter

N, GAMMA = 360, 2.2
DOTS = np.array([(80, 80), (280, 80), (80, 280), (280, 280), (105, 80)], np.float64)
SQUARES = [(130, 130), (230, 130), (130, 230), (230, 230)]
SHADE = 56 / 80
yy, xx = np.mgrid[:N, :N] + 0.5
RADIUS = np.hypot(xx - N / 2, yy - N / 2)


class Unusable(Exception):
    pass


def linear(img):
    c = img.astype(np.float64) / 255
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def find_dots(ch, name, other=None):
    """The homography from screen pixels to photo pixels. other: the brighter one of the
    other two colours, to tell the screen from a lit table."""
    k = max(1, round(max(ch.shape) / 1000))
    own = ch if other is None else np.clip(ch - 0.9 * other, 0, None)
    small = cv2.resize(own, None, fx=1 / k, fy=1 / k, interpolation=cv2.INTER_AREA)
    lit = (small > 0.35 * np.percentile(small, 98)).astype(np.uint8)
    lit = cv2.morphologyEx(lit, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))
    n, lab, st, _ = cv2.connectedComponentsWithStats(lit)
    if n < 2:
        raise Unusable(f"{name}: no lit screen found")
    blob = (lab == 1 + np.argmax(st[1:, 4])).astype(np.uint8)
    hull = cv2.convexHull(max(cv2.findContours(blob, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)[0], key=cv2.contourArea))
    (cx, cy), (a, b), _ = cv2.fitEllipse(hull)
    scale = (a + b) / 2 / N * k
    cx, cy = cx * k, cy * k
    if min(a, b) / max(a, b) < 0.85:
        raise Unusable(f"{name}: taken too much from the side, or something covers the screen")
    # how much darker each spot is than its surroundings
    f = cv2.GaussianBlur(ch, (0, 0), 2.5 * scale)
    ring = cv2.GaussianBlur(ch, (0, 0), 9 * scale)
    dark = np.clip(1 - f / np.maximum(ring, 1e-6), 0, None)
    size = int(8 * scale) * 2 + 1
    peak = (dark == cv2.dilate(dark, np.ones((size, size), np.uint8))) & (dark > 0.25)
    y, x = np.nonzero(peak)
    near = np.hypot(x - cx, y - cy) < 165 * scale
    pts = sorted(zip(x[near], y[near]), key=lambda p: -dark[p[1], p[0]])[:14]
    best = None
    for p, q in itertools.permutations(pts, 2):        # top left and top right dot
        v = np.array(q, float) - p
        if not 0.85 < np.hypot(*v) / (200 * scale) < 1.15:
            continue
        s, c = v[1] / 200, v[0] / 200
        guess = (DOTS - DOTS[0]) @ np.array([[c, s], [-s, c]]) + p
        got = [min(pts, key=lambda r: np.hypot(r[0] - g[0], r[1] - g[1])) for g in guess]
        err = max(np.hypot(r[0] - g[0], r[1] - g[1]) for r, g in zip(got, guess))
        if len(set(got)) == 5 and err < 14 * scale and (best is None or err < best[0]):
            best = (err, got)
    if not best:
        raise Unusable(f"{name}: the five dots were not found; is the whole screen in the photo, sharp?")
    fine = []
    for px, py in best[1]:                             # centre of each dot, better than a pixel
        r = int(9 * scale)
        w = dark[py - r:py + r + 1, px - r:px + r + 1]
        w = np.clip(w - 0.4 * w.max(), 0, None)
        gy, gx = np.mgrid[-r:r + 1, -r:r + 1]
        fine.append((px + (w * gx).sum() / w.sum(), py + (w * gy).sum() / w.sum()))
    H, _ = cv2.findHomography(DOTS, np.array(fine))
    off = cv2.perspectiveTransform(DOTS[None], H)[0] - fine
    return H, np.hypot(*off.T).max() / scale, scale


def flat(path, k, name):
    """Brightness of colour k at each screen pixel, 1 = the unworn ring."""
    img = cv2.imread(path, cv2.IMREAD_COLOR)
    if img is None:
        raise Unusable(f"{path}: not a picture")
    raw = img[:, :, 2 - k]
    ch = linear(raw)
    H, err, scale = find_dots(ch, name, linear(np.delete(img, 2 - k, 2).max(2)))
    m = 3                                              # three samples per pixel, then averaged
    up = H @ np.array([[1 / m, 0, 0.5 / m], [0, 1 / m, 0.5 / m], [0, 0, 1]])
    big = cv2.warpPerspective(cv2.GaussianBlur(ch, (0, 0), max(0.3, 0.4 * scale)), up, (N * m, N * m),
                              flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP)
    s = big.reshape(N, m, N, m).mean((1, 3))
    clip = cv2.warpPerspective((raw >= 253).astype(np.float32), up, (N * m, N * m),
                               flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP).reshape(N, m, N, m).mean((1, 3))
    over = (clip[RADIUS < 178] > 0.05).mean()
    if over > 0.02:
        raise Unusable(f"{name}: overexposed over {over:.0%} of the screen; darken the photo")
    # the black dots show what the glass reflects
    s = s - np.median([np.median(s[np.hypot(xx - x, yy - y) < 3]) for x, y in DOTS])
    hide, ratio = RADIUS > 179, []
    for x, y in DOTS:
        hide |= np.hypot(xx - x, yy - y) < 11
    for x, y in SQUARES:
        d = np.maximum(abs(xx - x), abs(yy - y))
        ratio.append(np.median(s[d < 8]) / np.median(s[(d > 16) & (d < 21)]))
        hide |= d < 16
    curve = GAMMA * np.log(SHADE) / np.log(np.median(ratio))
    if not 0.5 < curve < 2:
        raise Unusable(f"{name}: the darker squares look wrong (curve {curve:.2f})")
    s = np.maximum(s, 1e-6) ** curve
    keep = (~hide).astype(float)
    fill = gaussian_filter(s * keep, 6) / np.maximum(gaussian_filter(keep, 6), 1e-6)
    s = np.where(hide, fill, s)
    s = gaussian_filter(s, 1.0)
    ring = np.median(s[(RADIUS > 172) & (RADIUS < 177)])
    print(f"{name}: lined up within {err:.2f} px, {scale:.1f} photo pixels per screen pixel, camera curve {curve:.2f}, "
          f"middle at {np.median(s[RADIUS < 120]) / ring:.0%} of the ring's light")
    return s / ring


def gains(light, level):
    """light: N x N x 3. Returns the gain for each pixel and colour and the level used."""
    wear = np.clip(light, 0.01, None) ** (1 / GAMMA)   # in the picture's own scale
    seen = RADIUS < 178
    if level is None:                                  # as bright as nearly every pixel can follow
        level = np.percentile(wear.min(2)[seen], 5)
    g = np.clip(level / wear, 0.15, 1)
    g[RADIUS > 181] = level
    return g, level


def main():
    p = argparse.ArgumentParser(description="Correction map from photos of the plain pages")
    p.add_argument("photo", nargs="+", help="red, green and, if it still works, blue page, in this order")
    p.add_argument("--patch", default="165,5,-8,12", help="without blue: size, offset right, offset down, soft edge")
    p.add_argument("-o", "--out", required=True, help="map for the app: assets/gains")
    p.add_argument("--level", type=float, help="brightness of the result, 0..1 (default: what an even screen allows)")
    p.add_argument("--preview", help="picture: measured light and gain, red green blue")
    a = p.parse_args()
    if len(a.photo) not in (2, 3):
        p.error("two or three photos")
    try:
        light = np.dstack([flat(f, k, n) for k, (f, n) in enumerate(zip(a.photo, ("red", "green", "blue")))])
    except Unusable as e:
        print(f"[-] {e}", file=sys.stderr)
        return 1
    if len(a.photo) == 2:
        size, dx, dy, edge = map(float, a.patch.split(","))
        inside = np.clip((size + edge / 2 - np.hypot(xx - N / 2 - dx, yy - N / 2 - dy)) / max(edge, 1), 0, 1)
        light = np.dstack([light, light[:, :, 1]])     # stands in, so that only red and green set the level
    g, level = gains(light, a.level)
    if len(a.photo) == 2:
        g[:, :, 2] = 0.15 + 0.85 * inside
        light, g3 = light[:, :, :2], g
        g = g[:, :, :2]
    left = np.clip(light, 0, None) ** (1 / GAMMA) * g
    seen = RADIUS < 178
    print(f"level {level:.0%} of the picture's scale, {level ** GAMMA:.0%} of the light; "
          f"uneven before {np.std(light[seen] ** (1 / GAMMA), axis=0).max():.1%}, after {np.std(left[seen], axis=0).max():.1%} "
          "(by these photos)")
    if len(a.photo) == 2:
        g, light = g3, np.dstack([light, 0.01 + 0.99 * (1 - inside)])
    out = np.full((N, N, 4), 255, np.uint8)
    out[:, :, :3] = np.clip(np.round(g * 256) - 1, 0, 255)
    with open(a.out, "wb") as f:
        f.write(out.tobytes())
    if a.preview:
        row = lambda v: np.hstack([v[:, :, i] for i in range(3)])  # noqa: E731
        cv2.imwrite(a.preview, (np.vstack([row(np.clip(light, 0, 1.2) / 1.2), row(g)]) * 255).astype(np.uint8))
    return 0


if __name__ == "__main__":
    sys.exit(main())
