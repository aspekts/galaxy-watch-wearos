#!/usr/bin/env python3
"""Make a correction map for a worn screen from photos of the Screen Test app's plain pages.

    measure.py --red r.jpg --green g.jpg --grey w.jpg [--blue b.jpg --dots "x,y x,y x,y x,y"]
               -o assets/gains [--preview look.png]

Any of them may be given several times. The screen should fill the photo's width and must
not be overexposed. Each photo is lined up by the page's five dots; the page's darker
squares, of a known shade, give the camera's curve, the black dots what the glass reflects.
Stripes from the camera's shutter are taken out, and photos of the same colour averaged.
The outermost ring of the screen is taken as unworn.

Blue is expected to be nearly gone inside the round patch --patch. A blue photo exposed for
the middle (the rim may glow) then evens out what blue is left; its dots are hard to see, so
their places can be given: top left, top right, bottom left, bottom right, in photo pixels.
Needs numpy, scipy and opencv-python.
"""
import argparse
import itertools
import sys

import cv2
import numpy as np
from scipy.ndimage import gaussian_filter, gaussian_filter1d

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
    if len(hull) < 12:
        raise Unusable(f"{name}: the screen was not found; is the table as bright as the screen?")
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


SQ = [np.maximum(abs(xx - x), abs(yy - y)) for x, y in SQUARES]
DOT = [np.hypot(xx - x, yy - y) for x, y in DOTS]
HIDE = (RADIUS > 178.5) | np.any([d < 11 for d in DOT], 0) | np.any([q < 15 for q in SQ], 0)
RING = (RADIUS > 168) & (RADIUS < 175)
MIDDLE = RADIUS < 110


def to_screen(ch, H):
    m = 3                                              # three samples per pixel, then averaged
    up = H @ np.array([[1 / m, 0, 0.5 / m], [0, 1 / m, 0.5 / m], [0, 0, 1]])
    big = cv2.warpPerspective(ch.astype(np.float64), up, (N * m, N * m), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP)
    return big.reshape(N, m, N, m).mean((1, 3))


def smooth(s, sigma):
    """Fill the marks from their surroundings, then smooth."""
    keep = (~HIDE).astype(float)
    s = np.where(HIDE, gaussian_filter(s * keep, 6) / np.maximum(gaussian_filter(keep, 6), 1e-6), s)
    return gaussian_filter(s, sigma)


def unstripe(v):
    """Take out straight stripes across the whole screen, near level: the camera's shutter."""
    ring = np.array([np.median(v[(RADIUS >= r) & (RADIUS < r + 4)]) for r in range(0, 184, 4)])
    flat = v - np.interp(RADIUS, np.arange(2, 186, 4), gaussian_filter1d(ring, 1))
    best = None
    for deg in np.arange(-8, 8.5, 1):
        t = yy * np.cos(np.radians(deg)) - (xx - N / 2) * np.sin(np.radians(deg))
        row = np.clip(t.astype(int), 0, N - 1)
        prof = np.array([np.median(flat[q]) if (q := (row == i) & (RADIUS < 172)).sum() > 60 else 0. for i in range(N)])
        prof = gaussian_filter1d(prof, 2)
        prof -= gaussian_filter1d(prof, 35)
        half = np.sqrt(np.maximum(0, 1 - ((np.arange(N) - N / 2) / 172) ** 2))
        prof *= np.clip((half - 0.35) / 0.2, 0, 1)     # near the top and bottom a row is short
        if best is None or prof.var() > best[0]:
            best = (prof.var(), deg, np.interp(t, np.arange(N) + 0.5, prof))
    return v - best[2], best[1], np.ptp(best[2])


def wear(path, colours, name):
    """How strongly each pixel shows these colours, in the picture's own scale, ring = 1."""
    img = cv2.imread(path, cv2.IMREAD_COLOR)
    if img is None:
        raise Unusable(f"{path}: not a picture")
    img = img[:, :, ::-1]
    lin = linear(img)
    main = colours[-1]
    other = None if len(colours) > 1 else np.delete(lin, main, 2).max(2)
    H, err, scale = find_dots(lin[:, :, main], name, other)
    out = {}
    for k in colours:
        over = to_screen(img[:, :, k] >= 253, H)
        if (over[RADIUS < 178] > 0.05).mean() > 0.02:
            raise Unusable(f"{name}: overexposed; darken the photo")
        s = to_screen(lin[:, :, k], H)
        s -= np.median(s[np.min(DOT, 0) < 3])
        near = np.median([np.median(s[q < 8]) / np.median(s[(q > 16) & (q < 21)]) for q in SQ])
        if not 0.1 < near < 0.75:
            raise Unusable(f"{name}: overexposed, or the darker squares are not there (ratio {near:.2f})")
        s = np.log(np.maximum(smooth(s, 1.0), 1e-5)) * np.log(SHADE) / np.log(near)
        s, deg, depth = unstripe(s)
        out[k] = s - np.median(s[RING & (yy > 240)])
        print(f"{name} {'red green blue'.split()[k]}: lined up within {err:.2f} px, {scale:.1f} photo pixels per screen pixel, "
              f"stripes {depth:.0%}, middle at {np.exp(np.median(out[k][MIDDLE])):.0%}")
    return out


def blue_detail(path, places, inside):
    """How much more than the weakest parts each pixel in the middle still shows."""
    img = cv2.imread(path, cv2.IMREAD_COLOR)
    if img is None:
        raise Unusable(f"{path}: not a picture")
    b = linear(img[:, :, 0])
    f, fine = cv2.GaussianBlur(b, (0, 0), 2.5), []
    for x, y in places:
        w = f[y - 14:y + 15, x - 14:x + 15]
        w = np.percentile(w, 90) - w
        w = np.clip(w - 0.4 * w.max(), 0, None)
        gy, gx = np.mgrid[-14:15, -14:15]
        fine.append((x + (w * gx).sum() / w.sum(), y + (w * gy).sum() / w.sum()))
    H = cv2.getPerspectiveTransform(DOTS[:4].astype(np.float32), np.array(fine, np.float32))
    err = np.hypot(*(cv2.perspectiveTransform(DOTS[None, :4], H)[0] - np.array(places)).T).max()
    s = to_screen(b, H)
    s -= np.median(s[np.min(DOT[:4], 0) < 3])
    s = smooth(np.maximum(s, 0), 1.5)
    ref = np.percentile(s[(inside > 0.99) & (RADIUS < 150)], 30)
    # the camera's curve is not known this far down: 0.68 is what the squares gave elsewhere
    d = np.clip(s / ref, 0.8, 8) ** (0.68 / GAMMA)
    # near the rim its glow in the photo hides what the middle shows
    away = cv2.distanceTransform((inside > 0.5).astype(np.uint8), cv2.DIST_L2, 5)
    d = 1 + (d - 1) * np.clip((away - 10) / 8, 0, 1)
    print(f"blue detail: dots {err:.1f} photo pixels from where they were given; strongest part {np.percentile(d[inside > 0.99], 99):.1f} times "
          "the weakest, in the picture's scale")
    return d


def middle(path):
    """Where blue is gone, from a grey photo: 1 in the middle, 0 on the rim."""
    lin = linear(cv2.imread(path, cv2.IMREAD_COLOR)[:, :, ::-1])
    H, _, _ = find_dots(lin[:, :, 1], "grey")
    s = [to_screen(lin[:, :, k], H) for k in range(3)]
    s = [smooth(v - np.median(v[np.min(DOT, 0) < 3]), 0.7) for v in s]
    # what the blue channel sees in the middle is mostly green light
    b = np.maximum(s[2] - s[1] * np.median(s[2][MIDDLE] / s[1][MIDDLE]), 0)
    b /= np.percentile(b[RING], 90)
    shows = np.clip(b, 0, 1) ** (0.68 / GAMMA)         # 0.68: the camera's curve, as below
    i = np.clip((1 - shows) / 0.75, 0, 1)
    i[RADIUS < 140] = 1
    pull = np.minimum(1, 175 / RADIUS)
    return i[((yy - N / 2) * pull + N / 2).astype(int), ((xx - N / 2) * pull + N / 2).astype(int)]


def main():
    p = argparse.ArgumentParser(description="Correction map from photos of the plain pages")
    for c in ("red", "green", "grey"):
        p.add_argument(f"--{c}", action="append", default=[])
    p.add_argument("--blue")
    p.add_argument("--dots", help="places of the four outer dots in the blue photo: \"x,y x,y x,y x,y\"")
    p.add_argument("--patch", default="165,5,-8,12", help="where blue is gone: size, offset right, offset down, soft edge")
    p.add_argument("-o", "--out", required=True, help="map for the app: assets/gains")
    p.add_argument("--preview", help="picture: red, green and blue gain, and where blue is gone")
    a = p.parse_args()
    size, dx, dy, edge = map(float, a.patch.split(","))
    inside = np.clip((size + edge / 2 - np.hypot(xx - N / 2 - dx, yy - N / 2 - dy)) / max(edge, 1), 0, 1)
    try:
        got = {0: [], 1: []}
        for f in a.red:
            got[0].append(wear(f, [0], "red")[0])
        for f in a.green:
            got[1].append(wear(f, [1], "green")[1])
        for f in a.grey:
            both = wear(f, [0, 1], "grey")
            for k in got:
                got[k].append(both[k])
        if not got[0] or not got[1]:
            p.error("red and green are needed, each from its own photo or from a grey one")
        if a.grey:
            inside = middle(a.grey[0])
        detail = blue_detail(a.blue, [tuple(int(v) for v in q.split(",")) for q in a.dots.split()], inside) if a.blue else 1
    except Unusable as e:
        print(f"[-] {e}", file=sys.stderr)
        return 1
    w = np.exp(np.dstack([np.mean(got[k], 0) for k in (0, 1)]))
    seen = RADIUS < 176
    level = np.percentile(w.min(2)[seen], 6)           # as bright as nearly every pixel can follow
    g = np.clip(level / w, 0.15, 1)
    # the last pixels are half hidden in the photos: go on with what is just inside them
    pull = np.minimum(1, 173 / RADIUS)
    gx, gy = ((xx - N / 2) * pull + N / 2).astype(int), ((yy - N / 2) * pull + N / 2).astype(int)
    g = g[gy, gx]
    left = np.log(w * g)
    print(f"red and green at {level:.0%} of the picture's scale, {level ** GAMMA:.0%} of the light; uneven before "
          f"{np.std(np.log(w)[seen], axis=0).max():.1%}, after {np.std(left[seen], axis=0).max():.1%} (by these photos)")
    out = np.full((N, N, 4), 255, np.uint8)
    out[:, :, :2] = np.clip(np.round(g * 256) - 1, 0, 255)
    out[:, :, 2] = np.clip(np.round(np.minimum(1, 1 / detail) * np.ones((N, N)) * 256) - 1, 0, 255)
    out[:, :, 3] = np.round(inside * 255)
    with open(a.out, "wb") as f:
        f.write(out.tobytes())
    if a.preview:
        cv2.imwrite(a.preview, np.hstack([out[:, :, i] for i in range(4)]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
