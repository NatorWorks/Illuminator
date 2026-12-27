# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Sascha Pape
"""Rechnerisch erzeugte Himmel (keine fremden Fotos) und eigene Himmelbilder"""
from functools import lru_cache
import numpy as np
import cv2
W, H = 2400, 1350
SKIES = {"klar": ("Klarer Tag", "Clear day"), "schaefchen": ("Schäfchenwolken", "Fluffy clouds"), "schleier": ("Schleierwolken", "High cirrus"), "abend": ("Abendrot", "Sunset"), "gold": ("Goldenes Licht", "Golden light"), "blau": ("Blaue Stunde", "Blue hour"), "gewitter": ("Gewitter", "Storm"), "nacht": ("Sternennacht", "Starry night")}
_G = {"klar": ["#1d5fae", "#4f93d6", "#a9cdec", "#dbe9f3"], "schaefchen": ["#1f63b3", "#4d92d8", "#9cc5ea", "#dfeaf2"], "schleier": ["#2a68ad", "#5e9ad2", "#a7c9e6", "#e6e8e6"], "abend": ["#2a3a6b", "#7a5580", "#d9714f", "#f9b65a"], "gold": ["#5d7ba3", "#a9a6a0", "#efc27c", "#fbe0a4"], "blau": ["#0d1c44", "#1f3d78", "#4f6ea8", "#b08e9a"], "gewitter": ["#23292f", "#3a434b", "#5b646b", "#9aa09f"], "nacht": ["#04070f", "#080f22", "#101d3a", "#23304d"]}


def _fbm(seed, sx, sy, oct_=6, persp=True):
    r = np.random.default_rng(seed); o = np.zeros((H, W), np.float32); a = 1.
    for i in range(oct_):
        n = r.standard_normal((int(H / sy * 2 ** i) + 4, int(W / sx * 2 ** i) + 4)).astype(np.float32); o += a * cv2.resize(n, (W, H), interpolation=cv2.INTER_CUBIC); a *= .52
    if persp:  # Wolken werden zum Horizont kleiner und dichter
        y = np.linspace(0, 1, H, dtype=np.float32)[:, None].repeat(W, 1); x = np.linspace(-1, 1, W, dtype=np.float32)[None].repeat(H, 0); z = 1 / (1.18 - y * .98); mx = ((x * z * .32 + 1) % 2); mx = np.where(mx > 1, 2 - mx, mx) * (W - 1); my = z / 5.2 * (H - 1); o = cv2.remap(o, mx.astype(np.float32), my.astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
    return (o - o.mean()) / o.std()


@lru_cache(4)
def get(i):
    if i.startswith("file:"):
        from . import io
        try: a, _ = io.load(i[5:])
        except Exception: return None
        s = min(1, 4000 / max(a.shape[:2])); return cv2.resize(a, None, fx=s, fy=s, interpolation=cv2.INTER_AREA) if s < 1 else a
    if i not in _G: return None
    c = np.float32([[int(h[k:k + 2], 16) / 255 for k in (1, 3, 5)] for h in _G[i]]); y = np.linspace(0, 1, H); g = np.stack([np.interp(y, [0, .42, .8, 1], c[:, k]) for k in range(3)], -1).astype(np.float32)[:, None].repeat(W, 1); S = lambda a, b, x: (lambda t: t * t * (3 - 2 * t))(np.clip((x - a) / (b - a), 0, 1)); Y = y[:, None].astype(np.float32)

    def clouds(seed, sx, sy, lo, hi, lit, shade, op, persp=True):
        nonlocal g; n = _fbm(seed, sx, sy, 7, persp); a = S(lo, hi, n) * op; up = np.roll(cv2.GaussianBlur(n, (0, 0), 9), 26, 0); s = np.clip(.62 + (cv2.GaussianBlur(n, (0, 0), 4) - up) * -.55 - S(hi, hi + 1.8, n) * .38, 0, 1)[..., None]; col = np.float32(shade) * (1 - s) + np.float32(lit) * s; g = g * (1 - a[..., None]) + col * a[..., None]
    if i == "schaefchen": clouds(5, 420, 380, .25, 1.05, (1, .995, .98), (.66, .72, .80), .95, False)
    if i == "schleier": clouds(11, 1500, 210, -.1, 2.4, (1, .99, .97), (.86, .89, .93), .7)
    if i == "abend": clouds(8, 900, 240, .1, 1.3, (1., .62, .38), (.36, .25, .38), .85)
    if i == "gold": clouds(21, 800, 260, .2, 1.5, (1., .90, .68), (.62, .55, .52), .75)
    if i == "blau": clouds(4, 1300, 200, .3, 1.8, (.52, .46, .62), (.14, .19, .36), .7)
    if i == "gewitter": clouds(3, 700, 420, -1.3, .9, (.62, .65, .66), (.13, .155, .18), .92, False)
    if i in ("abend", "gold"): X = np.linspace(-1, 1, W, dtype=np.float32)[None]; d = np.hypot(X - .25, (Y - .97) * .8); g = 1 - (1 - g) * (1 - np.float32([1., .78, .42]) * np.exp(-(d / .28) ** 1.5)[..., None] * .75)
    if i == "nacht":
        r = np.random.default_rng(2); st = np.zeros((H, W, 3), np.float32); n = _fbm(9, 700, 500, 7, False); X = np.linspace(-1, 1, W, dtype=np.float32)[None]; band = np.exp(-(((X * .55 + (Y - .45)) + n * .05) / .17) ** 2) * (1 - Y * .5); g += (band * (.6 + .3 * n)).clip(0)[..., None] * np.float32([.20, .19, .25])
        for k, sz in ((5200, 0), (700, 1), (90, 2)):
            xs, ys = r.integers(3, W - 3, k), (r.random(k) ** 1.15 * (H - 8)).astype(int) + 3; b = r.random(k) ** 2.5 * .75 + .2; t = r.random(k)
            for x0, y0, q, u in zip(xs, ys, b, t): cv2.circle(st, (int(x0 * 16), int(y0 * 16)), 8 + sz * 9, (float(q * (.85 + .15 * u)), float(q * .93), float(q * (1.05 - .15 * u))), -1, cv2.LINE_AA, 4)
        g = 1 - (1 - g.clip(0, 1)) * (1 - (st + cv2.GaussianBlur(st, (0, 0), 2.2) * .8).clip(0, 1) * (1 - .6 * Y[..., None]))
    g += np.random.default_rng(1).normal(0, .004, g.shape[:2])[..., None]; return (np.clip(g, 0, 1) * 65535).astype(np.uint16)
