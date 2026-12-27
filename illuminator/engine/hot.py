# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Sascha Pape
"""Hotpixel und tote Pixel finden, ohne Sterne anzutasten.
RAW: Ein Sensorfehler sitzt auf genau einem Bildpunkt. Ein Stern wird vom Objektiv immer auf mehrere Nachbarn verteilt - auch auf die
anderer Farbe. Deshalb wird direkt in den Sensordaten geprueft, ob die Nachbarn mitleuchten.
Fertige Bilder: nur sehr kleine, reinfarbige oder einzelne Punkte ohne Hof gelten als Fehler."""
import numpy as np
import cv2


def _sigma(e, bg, white):
    """Rauschen in Abhaengigkeit von der Helligkeit, robust aus dem Bild geschaetzt"""
    b = np.minimum((np.sqrt(np.clip(bg / white, 0, 1)) * 31).astype(np.int32), 31); s = np.full(32, np.nan); st = max(1, e.size // 400000); ee, bb = np.abs(e.ravel()[::st]), b.ravel()[::st]
    for i in range(32):
        q = ee[bb == i]
        if len(q) > 150: s[i] = np.median(q) / .6745
    ok = np.isfinite(s)
    if not ok.any(): return np.full_like(e, max(1., float(np.median(ee)) / .6745))
    s = np.interp(np.arange(32), np.where(ok)[0], s[ok]); return np.maximum(s, white * 2e-4).astype(np.float32)[b]


def find_raw(raw, pattern, black, white, wb):
    """Bayer-Sensordaten -> Array [(y, x, Guete)]; Guete = wie eindeutig (in Rauschbreiten)"""
    H, W = raw.shape[0] // 2 * 2, raw.shape[1] // 2 * 2; raw = raw[:H, :W]; E = np.empty((H, W), np.float32); S = np.empty((H, W), np.float32); iso = np.zeros((H, W), bool); dead = np.zeros((H, W), bool); g = [w if w > 0 else 1. for w in wb]; g = [q / max(1e-6, g[1]) for q in g]
    for y in (0, 1):
        for x in (0, 1):
            c = int(pattern[y][x]); P = np.ascontiguousarray(raw[y::2, x::2]); bg = cv2.medianBlur(P, 5).astype(np.float32); bk = float(black[c]); rng = max(1., white - bk); e = P.astype(np.float32) - bg; s = _sigma(e, bg - bk, rng); K = np.ones((3, 3), np.uint8); K[1, 1] = 0
            lo = cv2.erode(e, K); th = np.maximum(.30 * e, 3.2 * s); n = np.zeros(e.shape, np.uint8); pad = cv2.copyMakeBorder(e, 1, 1, 1, 1, cv2.BORDER_REFLECT_101)
            for dy in (0, 1, 2):
                for dx in (0, 1, 2):
                    if (dy, dx) != (1, 1): n += (pad[dy:dy + e.shape[0], dx:dx + e.shape[1]] >= th)
            iso[y::2, x::2] = n <= 1   # hoechstens ein gleichfarbiger Nachbar leuchtet mit: manche Kameras kopieren defekte Punkte auf den Nachbarn
            dead[y::2, x::2] = (e < -.45 * np.maximum(bg - bk, 1)) & (lo > np.minimum(.30 * e, -3.2 * s)); E[y::2, x::2] = e * g[c]; S[y::2, x::2] = s * g[c]
    k = np.float32([[0, 1, 0], [1, 0, 1], [0, 1, 0]]) / 4; adj = cv2.filter2D(E, -1, k); an = np.sqrt(cv2.filter2D(S * S, -1, k * k)); z = E / S
    # Stern: die vier direkten Nachbarn leuchten deutlich mit
    k2 = np.float32([[1, 0, 1], [0, 0, 0], [1, 0, 1]]) / 4; dia = cv2.filter2D(E, -1, k2)
    hot = iso & (z > 5) & (adj < .07 * E + 2.0 * an) & (adj < .20 * E) & (dia < .16 * E + 2.0 * an); cold = dead & (z < -7) & (adj > .20 * E)
    y, x = np.nonzero(hot | cold); q = np.abs(z[y, x]); o = np.argsort(-q)[:60000]; return np.c_[y[o], x[o], q[o]].astype(np.float32)


def find_rgb(u16):
    """Fertig entwickelte Bilder -> [(y, x, Guete)]"""
    a = u16.astype(np.float32); bg = np.dstack([cv2.medianBlur(np.ascontiguousarray(u16[..., i]), 5) for i in range(3)]).astype(np.float32); e = a - bg; m = e.max(2); L = np.clip(bg.mean(2), 0, 65535); s = _sigma(m - np.median(m[::7, ::7]), L, 65535.)
    K = np.ones((3, 3), np.uint8); K[1, 1] = 0; peak = m >= cv2.dilate(m, K); srt = np.sort(e, 2); mid = srt[..., 1]; r1 = cv2.filter2D(m, -1, np.float32([[1, 1, 1], [1, 0, 1], [1, 1, 1]]) / 8); k = np.zeros((5, 5), np.float32); k[0, :] = k[-1, :] = k[:, 0] = k[:, -1] = 1; r2 = cv2.filter2D(np.maximum(m, 0), -1, k / 16)
    single = (r1 < .10 * m) & (cv2.dilate(m, K) < .28 * m); pure = (mid < .30 * m) & (r2 < .07 * m) & (r1 < .55 * m); z = m / s; hot = peak & (z > 9) & (m > 1300) & (single | pure); y, x = np.nonzero(hot); q = z[y, x] * .6; o = np.argsort(-q)[:60000]; return np.c_[y[o], x[o], q[o]].astype(np.float32)


def limit(sens): return 24. * (1 - sens / 100) ** 2.2 + 7.


def fix(u16, pts, sens):
    """Gefundene Stellen aus der Umgebung fuellen -> (Bild, Anzahl)"""
    p = pts[pts[:, 2] >= limit(sens)] if len(pts) else pts
    if not len(p): return u16, 0
    H, W = u16.shape[:2]; m = np.zeros((H, W), np.uint8); y, x = p[:, 0].astype(int), p[:, 1].astype(int); ok = (y >= 0) & (x >= 0) & (y < H) & (x < W); m[y[ok], x[ok]] = 1; core = cv2.dilate(m, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))); out = u16.copy(); T = 512; R = 8
    for ty in range(0, H, T):   # nur Kacheln mit Treffern anfassen
        for tx in range(0, W, T):
            if not m[ty:ty + T, tx:tx + T].any() and not core[ty:ty + T, tx:tx + T].any(): continue
            y0, x0, y1, x1 = max(0, ty - R), max(0, tx - R), min(H, ty + T + R), min(W, tx + T + R); a = u16[y0:y1, x0:x1].astype(np.float32); c = core[y0:y1, x0:x1].astype(np.float32); w = 1 - c; n = np.zeros_like(a); d = np.zeros_like(c)
            for sg in (1.1, 2.2): g = cv2.GaussianBlur(w, (0, 0), sg) + 1e-6; f = cv2.GaussianBlur(a * w[..., None], (0, 0), sg) / g[..., None]; t = np.clip(g * 8, 0, 1) * (1 - d); n += f * t[..., None]; d += t
            n /= d[..., None] + 1e-6; k = np.clip(cv2.GaussianBlur(c, (0, 0), .6) * 1.5, 0, 1)[..., None]; r = a + (n - a) * k; h, w_ = min(T, H - ty), min(T, W - tx); out[ty:ty + h, tx:tx + w_] = np.clip(r[ty - y0:ty - y0 + h, tx - x0:tx - x0 + w_] + .5, 0, 65535).astype(np.uint16)
    return out, int(ok.sum())


def scan(u16, path=None):
    """Sucht im Sensorbild, wenn es eine passende RAW-Datei ist, sonst im entwickelten Bild"""
    if path:
        try:
            import rawpy
            with rawpy.imread(path) as r:
                v = r.raw_image_visible; z = r.sizes
                if v is not None and v.ndim == 2 and r.raw_pattern is not None and r.raw_pattern.shape == (2, 2) and r.color_desc in (b"RGBG", b"RGGB") and v.shape == (z.iheight, z.iwidth) and z.pixel_aspect == 1:
                    P = find_raw(np.ascontiguousarray(v), r.raw_colors_visible[:2, :2], r.black_level_per_channel, r.white_level, r.camera_whitebalance); h, w = v.shape; y, x = P[:, 0].copy(), P[:, 1].copy()
                    if z.flip == 3: P[:, 0], P[:, 1] = h - 1 - y, w - 1 - x
                    elif z.flip == 5: P[:, 0], P[:, 1] = w - 1 - x, y; h, w = w, h
                    elif z.flip == 6: P[:, 0], P[:, 1] = x, h - 1 - y; h, w = w, h
                    if (h, w) == u16.shape[:2]: return P, True
        except Exception: pass
    return find_rgb(u16), False
