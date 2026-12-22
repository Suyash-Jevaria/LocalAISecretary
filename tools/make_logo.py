"""Draws the black hole logo: orbitary.ico, app/ui/logo.png and docs/img/logo.png.

Only needed to change the logo: py -m pip install pillow, then py tools/make_logo.py (takes about 20 seconds)
"""
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from math import cos, exp, hypot, radians, sin, sqrt

from PIL import Image

ROOT = sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GOLD, HOT, DEEP = (255, 190, 110), (255, 246, 228), (214, 104, 40)
COS, SIN = cos(radians(-14)), sin(radians(-14))                       # the whole picture leans a little


def mix(a, b, k):
    return [p + (q - p) * k for p, q in zip(a, b)]


def clip(v, lo=0., hi=1.):
    return lo if v < lo else hi if v > hi else v


def pixel(x, y, px, small, n):
    """Color of one point; x and y go from -1 to 1. small: 0 for big sizes, 1 at 16 px."""
    r, half = .44, .97                                                # the rounded tile
    q = hypot(max(abs(x) - half + r, 0), max(abs(y) - half + r, 0)) - r
    alpha = clip(-q * n / 2 + .5)
    if not alpha:
        return 0, 0, 0, 0
    u, w = x * COS - y * SIN, x * SIN + y * COS
    d = hypot(u, w)
    R, ring = .46 + .12 * small, .042 + .066 * small                  # the ring of light and its thickness
    side = 1 - .28 * clip(u / R, -1, 1)                               # one side is brighter, like the real thing
    light = 0.
    if d > R:                                                         # the glow around it, made of fine strands
        light = exp(-(d - R) / .16) * (.62 - .3 * small) * side
        light *= 1 + .30 * sin(d * 95) * exp(-((d - .6) / .2) ** 2) * (1 - small)
    light = max(light, exp(-(abs(d - R) / ring) ** 4) * side)
    L = .90                                                           # the disk crossing in front: a long thin lens
    t = 1 - (u / L) ** 2
    if t > 0:
        thick = (.062 + .062 * small) * sqrt(t) + 1e-6
        off = w - .10 * t * (1 - .5 * small)                          # it sags a little, so it reads as "in front"
        if d < R + ring * 1.6:                                        # a dark edge around the disk
            light *= 1 - .55 * exp(-min(abs(off) / (thick * 1.9), 9) ** 6)
        light = max(light, exp(-min(abs(off) / thick, 9) ** 3) * (.72 + .5 * exp(-(u / .5) ** 2)))
        if d > R:
            light += exp(-(off / .13) ** 2) * t * .30 * (1 - small)
    light = clip(light, 0, 1.25)
    col = mix(DEEP, GOLD, light / .55) if light < .55 else mix(GOLD, HOT, clip((light - .55) / .55))
    base = (2, 2, 3) if d < R else mix((10, 11, 14), (23, 23, 27), clip(1 - hypot(x, y + .5) / 1.6))
    rgb = mix(base, col, clip(light))
    edge = clip(1 - abs(q + 1.2 / px) * px / 1.6) * (.20 if px > 20 else .12)      # a hairline, for dark taskbars
    return (*(int(clip(c, 0, 255)) for c in mix(rgb, GOLD, edge)), int(alpha * 255))


def draw(px):
    """One size, drawn bigger and shrunk. Tiny sizes get thicker lines and no fine detail."""
    n = px * (3 if px > 128 else 4 if px > 32 else 8)
    small = clip((48 - px) / 32)
    im = Image.new("RGBA", (n, n))
    at = [(i + .5) / n * 2 - 1 for i in range(n)]
    im.putdata([pixel(x, y, px, small, n) for y in at for x in at])
    return im.resize((px, px), Image.LANCZOS)


if __name__ == "__main__":
    sizes = [16, 20, 24, 32, 40, 48, 64, 96, 128, 256]
    with ProcessPoolExecutor(min(6, os.cpu_count() or 1)) as pool:
        ims = list(pool.map(draw, sizes[::-1]))[::-1]                 # the big ones first
    ims[-1].save(os.path.join(ROOT, "orbitary.ico"), sizes=[(s, s) for s in sizes], append_images=ims[:-1])
    for p in ("app/ui/logo.png", "docs/img/logo.png"):
        os.makedirs(os.path.dirname(os.path.join(ROOT, p)), exist_ok=True)
        ims[-1].save(os.path.join(ROOT, p), optimize=True)
