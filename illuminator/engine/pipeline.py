# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Sascha Pape
"""Bearbeitungskette. Jede Ansicht (Vorschau, 1:1-Ausschnitt, Exportkachel) laeuft durch denselben Code;
weitraeumige Karten stammen immer aus der Gesamtansicht, darum stimmen Vorschau und Export ueberein."""
import json, math, threading
import numpy as np
import cv2
from . import ai, hot, kernel as K, looks, params as P, analyze as A, skies
from .analyze import guided

MARGIN = 72
X01 = np.linspace(0, 1, 4096, dtype=np.float32)


class Source:
    """Original mit Verkleinerungsstufen und Fleckenkorrektur"""

    def __init__(self, u16, raw=None):
        self.raw = raw; self.hot = None; self.hotlv = None
        self.h, self.w = u16.shape[:2]; self.levels = [np.ascontiguousarray(u16)]
        while max(self.levels[-1].shape[:2]) > 900:
            a = self.levels[-1]; self.levels.append(cv2.resize(a, ((a.shape[1] + 1) // 2, (a.shape[0] + 1) // 2), interpolation=cv2.INTER_AREA))
        self._heal = {}; self.lock = threading.RLock(); self.ai = None; self._mix = {}; a = self.small(1600); self.rgb8 = (a >> 8).astype(np.uint8)
        self.faces = None; self.sky = None; self.person = None; self.subj = None; self.sigma = None

    def small(self, side):
        i = 0
        while i + 1 < len(self.levels) and max(self.levels[i + 1].shape[:2]) >= side: i += 1
        a = self.levels[i]; s = side / max(a.shape[:2])
        return cv2.resize(a, (max(1, round(a.shape[1] * s)), max(1, round(a.shape[0] * s))), interpolation=cv2.INTER_AREA) if s < 1 else a

    def clone(self):
        c = Source.__new__(Source); c.__dict__.update(self.__dict__); c._heal = {}; c._mix = {}; return c

    def analyze(self):
        if self.faces is None: self.faces = A.faces(self.rgb8)
        if self.sigma is None: self.sigma = A.noise_sigma(self.levels[0])
        return self

    def get_sky(self):
        if self.sky is None: self.sky = A.sky(self.rgb8)
        return self.sky

    def get_person(self):
        if self.person is None: self.person = A.person(self.rgb8)
        return self.person

    def get_subject(self):
        if self.subj is None: self.subj = np.maximum(A.subject(self.rgb8), cv2.resize(self.get_person(), (320, 320))) if self.faces else A.subject(self.rgb8)
        return self.subj

    _aihot = None

    def _ailevels(self, sens):
        """Wird der Hotpixel-Regler nach der KI erhoeht, werden die weiteren Stellen nachgebessert statt alles neu zu rechnen"""
        if sens <= self.ai[2]: return self.ai[1]
        with self.lock:
            if self._aihot is None or self._aihot[0] != (sens, id(self.ai)): self._aihot = ((sens, id(self.ai)), self._pyr(hot.fix(self.ai[1][0], self.hot[0], sens)[0]))
            return self._aihot[1]

    def _pyr(self, a):
        L = [a]
        for b in self.levels[1:]: L.append(cv2.resize(L[-1], (b.shape[1], b.shape[0]), interpolation=cv2.INTER_AREA))
        return L

    def base(self, sens):
        """Bildstufen ohne Hotpixel; gesucht wird nur einmal je Foto"""
        if sens <= 0: return self.levels
        with self.lock:
            if self.hot is None: self.hot = hot.scan(self.levels[0], self.raw)
            if self.hotlv is None or self.hotlv[0] != sens:
                a, n = hot.fix(self.levels[0], self.hot[0], sens); self.hotlv = (sens, self._pyr(a) if n else self.levels, n)
            return self.hotlv[1]

    @staticmethod
    def ai_key(p): return p["noise.ai_power"], p["noise.hot"] > 0

    def ai_ready(self, p): return p["noise.ai"] > 0 and self.ai is not None and self.ai[0] == self.ai_key(p)

    def run_ai(self, power, progress=None, sens=0):
        """Netz einmal ueber das volle Original laufen lassen; Ergebnis bleibt mit allen Stufen im Speicher"""
        a = ai.denoise(self.base(sens)[0], power, progress)
        if a is None: return False
        self.ai = ((power, sens > 0), self._pyr(a), sens); self._aihot = None; return True

    def level(self, scale, spots, amt=0, sens=0):
        """Stufe, die mindestens die gewuenschte Aufloesung hat"""
        i = 0
        while i + 1 < len(self.levels) and self.levels[i + 1].shape[1] >= self.w * scale * .98: i += 1
        base = self.base(sens)[i]
        if amt and self.ai:
            k = (amt, self.ai[0], sens); al = self._ailevels(sens)
            if self._mix.get(i, ("",))[0] != k: self._mix[i] = (k, al[i] if amt >= 100 else cv2.addWeighted(al[i], amt / 100, base, 1 - amt / 100, 0))
            base = self._mix[i][1]
        if not spots: self._heal = {}; return base
        key = json.dumps([spots, amt and self.ai and self.ai[0], amt, sens])
        if self._heal.get(i, ("",))[0] != key: self._heal[i] = (key, heal(base, spots))
        return self._heal[i][1]


def _stroke(sp, W, H, pad):
    m = max(W, H); r = max(1.0, sp["r"] * m); pt = np.array(sp["pts"], np.float32) * (W, H); e = r * pad + 3
    x0, y0 = np.floor(pt.min(0) - e).astype(int); x1, y1 = np.ceil(pt.max(0) + e).astype(int); return r, pt, x0, y0, x1, y1


def heal(a, spots):
    """Flecken nacheinander heilen oder stempeln"""
    a = a.copy(); H, W = a.shape[:2]
    for sp in spots:
        r, pt, x0, y0, x1, y1 = _stroke(sp, W, H, 2.0); w, h = x1 - x0, y1 - y0
        if w > 2 * W or h > 2 * H: continue
        M = np.zeros((h, w), np.uint8); q = np.round((pt - (x0, y0)) * 16).astype(np.int32)
        if len(q) == 1: cv2.circle(M, tuple(int(v) for v in q[0]), int(r * 16), 255, -1, cv2.LINE_AA, 4)
        else: cv2.polylines(M, [q.reshape(-1, 1, 2)], False, 255, max(1, int(round(2 * r))), cv2.LINE_AA, 4)
        core = M.astype(np.float32) / 255; f = sp.get("feather", 40) / 100
        mask = np.clip(cv2.GaussianBlur(cv2.dilate(core, np.ones((3, 3))) if r > 2 else core, (0, 0), max(.5, r * .32 * f + .4)), 0, 1)
        if r > 3: mask = np.maximum(mask, cv2.erode(core, np.ones((3, 3))) * (1 - .4 * f)) if f < 1 else mask
        T = lambda ox, oy: cv2.remap(a, np.arange(x0 + ox, x1 + ox, dtype=np.float32)[None].repeat(h, 0)[:h, :w], np.arange(y0 + oy, y1 + oy, dtype=np.float32)[:, None].repeat(w, 1)[:h, :w], cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT_101).astype(np.float32)
        d = T(0, 0); s = T(sp["dx"] * W, sp["dy"] * H)
        if sp.get("mode", "heal") == "heal":
            ring = np.clip(1 - cv2.GaussianBlur(cv2.dilate(core, np.ones((3, 3))), (0, 0), max(.6, r * .12)) * 1.6, 0, 1) + 1e-6
            k = min(1.0, 96 / max(w, h)); z = (max(4, round(w * k)), max(4, round(h * k)))
            wr = cv2.resize(ring, z, interpolation=cv2.INTER_AREA); df = cv2.resize((d - s) * ring[..., None], z, interpolation=cv2.INTER_AREA); acc = np.zeros_like(df); cov = np.zeros_like(wr)
            for sg in (.35, .7, 1.4):   # nahe Randwerte zuerst, entfernte fuellen den Rest
                g = max(.6, r * k * sg); n = cv2.GaussianBlur(wr, (0, 0), g); v = cv2.GaussianBlur(df, (0, 0), g); t = (1 - cov) * np.clip(n * 6, 0, 1); acc += v / (n[..., None] + 1e-6) * t[..., None]; cov += t
            s = s + cv2.resize(acc / (cov[..., None] + 1e-6), (w, h), interpolation=cv2.INTER_LINEAR)
        o = d + (s - d) * (mask * sp.get("opacity", 100) / 100)[..., None]
        X0, Y0, X1, Y1 = max(0, x0), max(0, y0), min(W, x1), min(H, y1)
        if X1 > X0 and Y1 > Y0: a[Y0:Y1, X0:X1] = np.clip(o[Y0 - y0:Y1 - y0, X0 - x0:X1 - x0] + .5, 0, 65535).astype(np.uint16)
    return a


def find_source(src, sp):
    """Sucht eine saubere, aehnliche Stelle als Quelle -> (dx, dy) in 0..1"""
    a = src.small(1600).astype(np.float32) / 65535; H, W = a.shape[:2]; r, pt, x0, y0, x1, y1 = _stroke(sp, W, H, 1.8); w, h = x1 - x0, y1 - y0
    M = np.zeros((h, w), np.uint8); q = np.round(pt - (x0, y0)).astype(np.int32)
    if len(q) == 1: cv2.circle(M, tuple(int(v) for v in q[0]), int(math.ceil(r * 1.15)), 1, -1)
    else: cv2.polylines(M, [q.reshape(-1, 1, 2)], False, 1, int(2 * r * 1.15) + 1)
    pad = cv2.copyMakeBorder(a, h, h, w, w, cv2.BORDER_REFLECT_101); d = pad[y0 + h:y1 + h, x0 + w:x1 + w]; ring = M == 0; best = (1e9, r * 3 / W, 0.)
    if d.shape[:2] != (h, w): return best[1:]
    for k in (2.3, 3.0, 4.0, 5.5, 7.5):
        for t in range(20):
            ox, oy = int(round(math.cos(t * math.pi / 10) * r * k)), int(round(math.sin(t * math.pi / 10) * r * k))
            sh = np.roll(M, (-oy, -ox), (0, 1))
            if x0 + ox < 0 or y0 + oy < 0 or x1 + ox > W or y1 + oy > H: continue
            if len(q) > 1 or k < 2.5:  # Quelle darf den Strich nicht beruehren
                Z = np.zeros((h + 2 * abs(oy), w + 2 * abs(ox)), np.uint8); Z[abs(oy):abs(oy) + h, abs(ox):abs(ox) + w] = M
                if (Z[abs(oy) + oy:abs(oy) + oy + h, abs(ox) + ox:abs(ox) + ox + w] & M).any(): continue
            s = pad[y0 + oy + h:y1 + oy + h, x0 + ox + w:x1 + ox + w]
            e = ((s - d)[ring] ** 2).mean() + .8 * max(0., float(s[M > 0].var(0).mean() - d[ring].var(0).mean())) + 1e-6 * k
            if e < best[0]: best = (e, ox / W, oy / H)
    return best[1], best[2]


# ---------------------------------------------------------------- Geometrie
def frame_matrix(p, w, h):
    """Original (Pixel) -> gedrehter/entzerrter Rahmen; (3x3, W, H). Leere Ecken werden stets weggezoomt."""
    r = int(p["geo.rot90"]) % 4; M = np.eye(3)
    for _ in range(r): M = np.array([[0, -1, h], [1, 0, 0], [0, 0, 1.]]) @ M; w, h = h, w
    if p["geo.fliph"]: M = np.array([[-1, 0, w], [0, 1, 0], [0, 0, 1.]]) @ M
    if p["geo.flipv"]: M = np.array([[1, 0, 0], [0, -1, h], [0, 0, 1.]]) @ M
    a, ph, pv = math.radians(p["geo.angle"]), p["geo.ph"] / 100 * .45, p["geo.pv"] / 100 * .45
    if a or ph or pv:
        s = max(w, h) / 2; T = np.array([[1 / s, 0, -w / 2 / s], [0, 1 / s, -h / 2 / s], [0, 0, 1]]); R = np.array([[math.cos(a), -math.sin(a), 0], [math.sin(a), math.cos(a), 0], [0, 0, 1.]])
        Q = R @ np.array([[1, 0, 0], [0, 1, 0], [ph, pv, 1.]]); cx, cy = w / 2 / s, h / 2 / s
        inv = np.linalg.inv(Q)

        def ok(z, ox, oy):
            for x in (-cx, cx):
                for y in (-cy, cy):
                    v = inv @ (x / z + ox, y / z + oy, 1); v = v / v[2]
                    if abs(v[0]) > cx + 1e-6 or abs(v[1]) > cy + 1e-6: return False
            return True
        c = np.array([(Q @ (x, y, 1))[:2] / (Q @ (x, y, 1))[2] for x in (-cx, cx) for y in (-cy, cy)]).mean(0); lo, hi = .5, 6.
        for _ in range(30):
            z = (lo + hi) / 2
            if ok(z, *c): hi = z
            else: lo = z
        M = np.linalg.inv(T) @ np.array([[hi, 0, -hi * c[0]], [0, hi, -hi * c[1]], [0, 0, 1]]) @ Q @ T @ M
    return M, w, h


class View:
    """Ausschnitt des Ergebnisses: Skalierung und Lage in Ergebnis-Pixeln"""

    def __init__(self, W, H, scale=1., x=0, y=0, w=None, h=None):
        self.W, self.H, self.s, self.x, self.y = W, H, scale, x, y
        self.w = w or max(1, round(W * scale)); self.h = h or max(1, round(H * scale)); self.full = w is None


def lin(a, b, x):
    return a + (b - a) * x


def smooth(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1); return t * t * (3 - 2 * t)


def tone_curve(B, exposure=0, contrast=0, highlights=0, shadows=0, whites=0, blacks=0):
    """Reine Helligkeitskurve der sechs Lichtregler (ohne Belichtung), Werte -100..100"""
    c, h, s, w, k = (v / 100 for v in (contrast, highlights, shadows, whites, blacks)); y = B.copy()
    if s: y = y + s * .27 * np.where(y < .75, np.sin(np.clip(y / .75, 0, 1) ** .7 * np.pi), 0) * (1 - y) ** .7
    if h: y = y + h * .24 * np.where(y > .3, np.sin(np.clip((y - .3) / .7, 0, 1) ** 1.35 * np.pi), 0) * .95 + (h * .07 * smooth(.7, 1, y) if h < 0 else 0)
    if k: y = y + k * .11 * (1 - y) ** 4 * (1 if k > 0 else np.minimum(1, y * 14 + .1)) - 0
    if w: y = y * (1 + w * .16 * smooth(.25, 1, y))
    if c: y = np.clip(y, 0, 1); y = y - c * (.11 if c > 0 else .085) * np.sin(2 * np.pi * y)
    return y


def mono(t):
    return np.clip(np.maximum.accumulate(t), 0, 1).astype(np.float32)


def level_lut(v):
    ib, g, iw, ob, ow = v; x = np.clip((X01 * 255 - ib) / max(1, iw - ib), 0, 1) ** (1 / max(.05, g)); return ((ob + x * (ow - ob)) / 255).astype(np.float32)


def curve_lut(pts):
    """Monotone kubische Interpolation durch die Punkte"""
    q = sorted((float(a), float(b)) for a, b in pts); x = np.array([a for a, _ in q]); y = np.array([b for _, b in q]); k = np.r_[True, np.diff(x) > 1e-4]; x, y = x[k], y[k]
    if len(x) == 1: return np.full(4096, y[0], np.float32)
    d = np.diff(y) / np.diff(x); m = np.r_[d[0], [0 if a * b <= 0 else 2 * a * b / (a + b) for a, b in zip(d, d[1:])], d[-1]]
    i = np.clip(np.searchsorted(x, X01, "right") - 1, 0, len(x) - 2); h = x[i + 1] - x[i]; t = np.clip((X01 - x[i]) / h, 0, 1)
    return np.clip((2 * t ** 3 - 3 * t ** 2 + 1) * y[i] + (t ** 3 - 2 * t ** 2 + t) * h * m[i] + (-2 * t ** 3 + 3 * t ** 2) * y[i + 1] + (t ** 3 - t ** 2) * h * m[i + 1], 0, 1).astype(np.float32)


def param_curve(p):
    y = X01.copy()
    for k, c, w in (("p_sh", .12, .12), ("p_da", .33, .16), ("p_li", .66, .16), ("p_hi", .88, .12)):
        v = p["curves." + k] / 100
        if v: y = y + v * .14 * np.exp(-((X01 - c) / w) ** 2) * np.minimum(1, np.minimum(X01, 1 - X01) * 8)
    return mono(y)


def wheel_rgb(d):
    """[Winkel, Staerke 0..100, Helligkeit] je Bereich -> Farbversatz"""
    col, lum = [], []
    for k in ("sh", "mid", "hi", "all"):
        h, s, l = d[k]; a = math.radians(h); v = np.array([math.cos(a), math.cos(a - 2.0944), math.cos(a + 2.0944)]); v = v - v @ (.2126, .7152, .0722)
        col += list(v * s / 100 * .22); lum.append(l / 100 * .22)
    return col, lum


def temp_gain(t, m):
    r, g, b = 2 ** (.55 * t), 2 ** (-.42 * m + .02 * abs(t)), 2 ** (-.75 * t); r, b = r * 2 ** (.12 * m), b * 2 ** (.12 * m); y = .2126 * r + .7152 * g + .0722 * b; return r / y, g / y, b / y


def hexrgb(h):
    return tuple(int(h[i:i + 2], 16) / 255 for i in (1, 3, 5))


def sky_table(rec):
    _, _, hue, sm, dl = P.SKIES[rec]; h = np.arange(361, dtype=np.float32); t = np.zeros((361, 3), np.float32)
    if rec == "sunset": w = np.exp(-(((h - 50 + 180) % 360 - 180) / 48) ** 2)
    else: w = smooth(195, 225, h) * (1 - smooth(280, 305, h))
    t[:, 0] = np.deg2rad(np.clip((hue - h + 180) % 360 - 180, -40, 40)) * w * .6; t[:, 1] = 1 + (sm - 1) * w; t[:, 2] = dl * w; return t


def foliage_table(tab, rec, lo, hi):
    _, _, hue, sm, dl = tab[rec]; h = np.arange(361, dtype=np.float32); w = smooth(lo - 14, lo + 8, h) * (1 - smooth(hi - 8, hi + 14, h)); t = np.zeros((361, 3), np.float32)
    t[:, 0] = np.deg2rad(np.clip(hue - h, -45, 45)) * w * .65; t[:, 1] = 1 + (sm - 1) * w; t[:, 2] = dl * w; return t


def scale_table(t, k):
    t = t.copy(); t[:, 0] *= k; t[:, 1] = np.maximum(0, 1 + (t[:, 1] - 1) * k); t[:, 2] *= k; return t


BW_ = 26.0


def band_table(vals, hs=30., ss=1., ls=.16):
    """8 Farbbaender mit weichen, lueckenlosen Uebergaengen"""
    h = np.arange(361, dtype=np.float32); cs = [c for *_, c in P.BANDS]; t = np.zeros((361, 3), np.float32); W = band_weights(h, cs)
    for i, (k, *_r) in enumerate(P.BANDS):
        a, b, c = vals[k]; t[:, 0] += W[i] * np.deg2rad(a / 100 * hs); t[:, 1] += W[i] * b / 100 * ss; t[:, 2] += W[i] * c / 100 * ls
    t[:, 1] = np.maximum(0, 1 + t[:, 1]); return t


def band_weights(h, cs):
    W = []; n = len(cs)
    for i, c in enumerate(cs):
        l = (c - cs[i - 1]) % 360; r = (cs[(i + 1) % n] - c) % 360; d = (h - c + 180) % 360 - 180
        W.append(np.where(d < 0, smooth(-l, 0, d), 1 - smooth(0, r, d)))
    return np.array(W, np.float32)


class Renderer:
    """Haelt Karten und Zwischenstaende fuer ein Bild"""
    FULL = 1600

    def __init__(self, src):
        self.src = src; self.maps = {}; self.stats = {}; self.cache = {}; self.p = P.defaults(); self.geo_off = False; self.sig = None

    @property
    def sigma(self):
        """Restrauschen nach der KI-Entrauschung"""
        s = self.src.sigma
        return s if not s or not self.src.ai_ready(self.p) else tuple(x * (1 - .92 * self.p["noise.ai"] / 100) for x in s)

    # ---- Ansicht
    def setup(self, p, ignore_crop=False):
        off = set(p["edit.disabled"]); q = dict(p)
        for k, d in P.DEFAULTS.items():
            if k.split(".")[0] in off: q[k] = d
        self.p = q; F, W1, H1 = frame_matrix(q, self.src.w, self.src.h); x, y, w, h = (0, 0, 1, 1) if ignore_crop else q["geo.crop"]
        self.W, self.H = max(1, round(w * W1)), max(1, round(h * H1)); self.M = np.array([[1, 0, -x * W1], [0, 1, -y * H1], [0, 0, 1.]]) @ F; self.frame = (W1, H1); self.Mi = np.linalg.inv(self.M)
        m = max(self.src.w, self.src.h); fs = [dict(f, i=i) for i, f in enumerate((self.src.faces or []) + [A.manual_face(*v, self.src.w / self.src.h) for v in q["faces.manual"]])]
        self.faces = [self._face(f) for f in fs if f["i"] not in q["faces.off"]]; return self

    def out(self, pts):
        """Punkte 0..1 des Originals -> Ergebnis-Pixel"""
        v = np.c_[np.array(pts, float).reshape(-1, 2) * (self.src.w, self.src.h), np.ones(np.size(pts) // 2)] @ self.M.T; return v[:, :2] / v[:, 2:]

    def orig(self, pts):
        v = np.c_[np.array(pts, float).reshape(-1, 2), np.ones(np.size(pts) // 2)] @ self.Mi.T; return v[:, :2] / v[:, 2:] / (self.src.w, self.src.h)

    def _face(self, f):
        x, y, w, h = f["box"]; a = self.out([*f["eyes"], f["nose"], *f["mouth"], (x + w / 2, y + h / 2), (x, y + h / 2), (x + w, y + h / 2), (x + w / 2, y), (x + w / 2, y + h)])
        e0, e1 = a[0], a[1]; ang = math.degrees(math.atan2(e1[1] - e0[1], e1[0] - e0[0])); ang = ang if abs(ang) < 90 else ang - math.copysign(180, ang)
        fw, fh = np.hypot(*(a[7] - a[6])), np.hypot(*(a[9] - a[8]))
        return dict(i=f["i"], lm=self.out(f["lm"]) if f.get("lm") is not None else None, eyes=[e0, e1], nose=a[2], mouth=[a[3], a[4]], c=a[5], fw=float(fw), fh=float(fh), u=float(max(fw * .34, np.hypot(*(e1 - e0)))), ang=ang)

    def view(self, side=None, scale=None, rect=None):
        if rect: return View(self.W, self.H, scale or 1., *rect)
        return View(self.W, self.H, min(1., (side or self.FULL) / max(self.W, self.H)))

    # ---- Karten
    def lowmap(self, v, name, fn):
        """fn wird nur in der Gesamtansicht berechnet; Ausschnitte lesen daraus"""
        if v.full: self.maps[name] = fn()
        return self.sample(v, self.maps[name])

    def stat(self, v, name, fn):
        if v.full: self.stats[name] = fn()
        return self.stats[name]

    def sample(self, v, m):
        h, w = m.shape[:2]
        if v.full and (h, w) == (v.h, v.w): return m
        sx, sy = w / (v.W * v.s), h / (v.H * v.s); A_ = np.float32([[sx, 0, (v.x * v.s + .5) * sx - .5], [0, sy, (v.y * v.s + .5) * sy - .5]])
        return cv2.warpAffine(m, A_, (v.w, v.h), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_REPLICATE)

    @staticmethod
    def shrinkto(a, side=640):
        s = side / max(a.shape[:2]); return cv2.resize(a, (max(4, round(a.shape[1] * s)), max(4, round(a.shape[0] * s))), interpolation=cv2.INTER_AREA) if s < 1 else a

    def base(self, v, name, L, rad, eps):
        """Kantentreue Grundhelligkeit ueber gefilterte Koeffizienten: L*a+b"""
        def fn():
            l = self.shrinkto(L, 900); r = max(2, round(max(l.shape) * rad)); k = (2 * r + 1,) * 2; B = lambda q: cv2.boxFilter(q, -1, k, borderType=cv2.BORDER_REFLECT)
            m = B(l); var = np.maximum(0, B(l * l) - m * m); a = var / (var + eps); return np.dstack([B(a), B(m * (1 - a))]).astype(np.float32)
        ab = self.lowmap(v, name, fn); return ab[..., 0] * L + ab[..., 1]

    def origmap(self, v, m):
        """Maske in Originallage -> Ansicht"""
        h, w = m.shape[:2]; S1 = np.array([[1 / v.s, 0, v.x + .5 / v.s - .5 / v.s], [0, 1 / v.s, v.y], [0, 0, 1.]]); S2 = np.diag([w / self.src.w, h / self.src.h, 1.])
        return cv2.warpPerspective(m, S2 @ self.Mi @ S1, (v.w, v.h), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_REPLICATE)

    # ---- Quelle holen
    def fetch(self, v):
        p = self.p; a = self.src.level(v.s, p["spots.items"], p["noise.ai"] if self.src.ai_ready(p) else 0, p["noise.hot"]); h, w = a.shape[:2]; c = .5
        S1 = np.array([[1 / v.s, 0, v.x + c / v.s], [0, 1 / v.s, v.y + c / v.s], [0, 0, 1.]]); S2 = np.array([[w / self.src.w, 0, -c], [0, h / self.src.h, -c], [0, 0, 1.]])
        k = p["face.portrait"] / 100; con, big = p["face.contour"] / 100 * k, p["eyes.enlarge"] / 100 * k
        if self.faces and (con or big):
            ys, xs = np.mgrid[0:v.h, 0:v.w].astype(np.float32); X = (xs + .5) / v.s + v.x; Y = (ys + .5) / v.s + v.y; Xo, Yo = X.copy(), Y.copy()
            for f in self.faces:
                ax = np.array([math.cos(math.radians(f["ang"])), math.sin(math.radians(f["ang"]))]); up = np.array([-ax[1], ax[0]])
                if con:  # Wangen und Kinn leicht nach innen
                    ce = (f["mouth"][0] + f["mouth"][1]) / 2 * .55 + f["nose"] * .45; r = f["fw"] * .85
                    b = self._box(v, ce, r)
                    if b:
                        dx, dy = X[b] - ce[0], Y[b] - ce[1]; s, t = dx * ax[0] + dy * ax[1], dx * up[0] + dy * up[1]
                        g = np.exp(-(t / (f["fh"] * .3)) ** 2) * np.clip(1 - np.hypot(dx, dy) / r, 0, 1) ** .7; q = s / (f["fw"] * .5); d = .085 * con * f["fw"] * q * np.exp(1 - np.abs(q)) * np.minimum(1, np.abs(q)) * g
                        Xo[b] += d * ax[0]; Yo[b] += d * ax[1]
                if big:
                    for e in f["eyes"]:
                        r = f["u"] * .42; b = self._box(v, e, r)
                        if b:
                            dx, dy = X[b] - e[0], Y[b] - e[1]; t = np.clip(1 - (dx * dx + dy * dy) / (r * r), 0, 1) ** 2 * .22 * big; Xo[b] -= dx * t; Yo[b] -= dy * t
            H = S2 @ self.Mi; d = H[2, 0] * Xo + H[2, 1] * Yo + H[2, 2]
            mx = ((H[0, 0] * Xo + H[0, 1] * Yo + H[0, 2]) / d).astype(np.float32); my = ((H[1, 0] * Xo + H[1, 1] * Yo + H[1, 2]) / d).astype(np.float32)
            return K.u16_to_f(cv2.remap(a, mx, my, cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE))
        M = S2 @ self.Mi @ S1
        if np.allclose(M, np.array([[1, 0, round(M[0, 2])], [0, 1, round(M[1, 2])], [0, 0, 1]]), atol=1e-6):
            x, y = round(M[0, 2]), round(M[1, 2])
            if x >= 0 and y >= 0 and x + v.w <= w and y + v.h <= h: return K.u16_to_f(a[y:y + v.h, x:x + v.w])
        zoom = math.sqrt(abs(np.linalg.det(M[:2, :2])))
        return K.u16_to_f(cv2.warpPerspective(a, M, (v.w, v.h), flags=(cv2.INTER_LINEAR if zoom > 1.15 else cv2.INTER_CUBIC) | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_REPLICATE))

    @staticmethod
    def _box(v, c, r):
        x0, x1 = int((c[0] - r - v.x) * v.s), int((c[0] + r - v.x) * v.s) + 2; y0, y1 = int((c[1] - r - v.y) * v.s), int((c[1] + r - v.y) * v.s) + 2
        x0, y0, x1, y1 = max(0, x0), max(0, y0), min(v.w, x1), min(v.h, y1); return (slice(y0, y1), slice(x0, x1)) if x1 > x0 + 1 and y1 > y0 + 1 else None

    def ell(self, v, c, rx, ry, ang, feather=.5):
        """Weiche Ellipse -> (Ausschnitt, Maske) oder None"""
        b = self._box(v, c, max(rx, ry) * 1.02)
        if not b: return None
        ys = ((np.arange(b[0].start, b[0].stop, dtype=np.float32) + .5) / v.s + v.y - c[1])[:, None]; xs = ((np.arange(b[1].start, b[1].stop, dtype=np.float32) + .5) / v.s + v.x - c[0])[None]
        a = math.radians(ang); u, w = (xs * math.cos(a) + ys * math.sin(a)) / rx, (-xs * math.sin(a) + ys * math.cos(a)) / ry; return b, (1 - smooth(1 - feather, 1, np.sqrt(u * u + w * w))).astype(np.float32)

    def poly(self, v, pts, feather, grow=0.):
        """Weicher Vielecksbereich; feather und grow in Ergebnis-Pixeln"""
        c = (pts.min(0) + pts.max(0)) / 2; r = float((pts.max(0) - pts.min(0)).max()) / 2 + feather * 2 + abs(grow) + 2; b = self._box(v, c, r)
        if not b: return None
        q = (pts - (v.x, v.y)) * v.s - (b[1].start, b[0].start); m = np.zeros((b[0].stop - b[0].start, b[1].stop - b[1].start), np.uint8); z = np.round(q * 16).astype(np.int32).reshape(-1, 1, 2); cv2.fillPoly(m, [z], 255, cv2.LINE_AA, 4)
        if grow > 0: cv2.polylines(m, [z], True, 255, max(1, round(2 * grow * v.s)), cv2.LINE_AA, 4)
        m = m.astype(np.float32) / 255; f = feather * v.s; return b, cv2.GaussianBlur(m, (0, 0), f, borderType=cv2.BORDER_REPLICATE) if f > .3 else m

    def eyemask(self, v, f, i, grow=.05):
        """Augenbereich: genaue Lidkontur, sonst Ellipse"""
        if f["lm"] is None: return self.ell(v, f["eyes"][i], .33 * f["u"], .19 * f["u"], f["ang"], .6)
        return self.poly(v, f["lm"][A.EYES[i]], .035 * f["u"], grow * f["u"])

    # ---- Stufen
    def st_base(self, v, _):
        im = self.fetch(v)
        if self.p["edit.invert"]: im = 1 - im
        return self.denoise(v, im)

    def denoise(self, v, im):
        p = self.p; ty, tc = p["noise.luma"] / 100 * .05, p["noise.chroma"] / 100 * .07; m = {"off": 0, "low": .7, "medium": 1.15, "high": 1.8}[p["noise.auto"]]
        if m and self.sigma:
            sy, sc = self.sigma; ty += m * sy * 1.1 if sy > .0025 else 0; tc += m * sc * 2.2 if sc > .002 else 0
        if ty < 1e-4 and tc < 1e-4: return im
        cur = K.ycc(im); acc = np.zeros_like(cur); shift = max(0, math.log2(1 / v.s)); n = max(1, round(5 - shift)); keep = p["noise.detail"] / 100 * .45
        for i in range(n):
            lv = i + shift; lo = cv2.GaussianBlur(cur, (0, 0), .85 * 2 ** i, borderType=cv2.BORDER_REFLECT); K.shrink(acc, cur, lo, ty * .62 ** lv, tc * .78 ** lv, keep); cur = lo
        return K.ycc(acc + cur, True)

    def skinmask(self, v, im, body=True):
        """Haut: Farbbereich, auf Personen/Gesichter begrenzt; Augen, Brauen und Mund ausgespart"""
        def fn():
            s = self.shrinkto(im, 900); m = cv2.GaussianBlur(K.skin(s), (0, 0), 1.6); vv = View(v.W, v.H, s.shape[1] / v.W); vv.w, vv.h = s.shape[1], s.shape[0]; area = np.zeros(m.shape, np.float32)
            for f in self.faces:
                e = self.poly(vv, f["lm"][A.OVAL], .06 * f["u"], .10 * f["u"]) if f["lm"] is not None else self.ell(vv, f["c"], f["fw"] * .68, f["fh"] * .66, f["ang"], .3)
                if e: area[e[0]] = np.maximum(area[e[0]], e[1])
            fa = area.copy()
            if body: area = np.maximum(area, np.clip(cv2.GaussianBlur(self.origmap(vv, self.src.get_person()), (0, 0), 2) * 1.5 - .3, 0, 1)) if self.faces else np.ones_like(area)
            q = guided(cv2.cvtColor(s, cv2.COLOR_RGB2GRAY), m * area, max(3, max(m.shape) // 150), 1e-3); return np.dstack([np.clip(q, 0, 1), np.clip(q, 0, 1) * fa]).astype(np.float32)
        q = self.lowmap(v, "skin" + str(body), fn); m = q[..., 0].copy(); face = q[..., 1].copy()
        for f in self.faces:
            if f["lm"] is not None:
                for pts, fe, gr in [(f["lm"][q], .05, .05) for q in A.EYES] + [(f["lm"][q], .05, .03) for q in A.BROWS] + [(f["lm"][A.LIPS], .04, .02)]:
                    e = self.poly(v, pts, fe * f["u"], gr * f["u"])
                    if e: k = 1 - np.clip(e[1] * 1.15, 0, 1); m[e[0]] *= k; face[e[0]] *= k
                continue
            u = f["u"]; mw = np.hypot(*(f["mouth"][1] - f["mouth"][0])); mc = (f["mouth"][0] + f["mouth"][1]) / 2; a = math.radians(f["ang"]); up = np.array([math.sin(a), -math.cos(a)])
            for c, rx, ry in [(e, .36 * u, .2 * u) for e in f["eyes"]] + [(e + up * .3 * u, .42 * u, .13 * u) for e in f["eyes"]] + [(mc, .72 * mw, .36 * mw), (f["nose"] - up * .1 * u, .27 * u, .1 * u)]:
                e = self.ell(v, c, rx, ry, f["ang"], .45)
                if e: m[e[0]] *= 1 - e[1]; face[e[0]] *= 1 - e[1]
        return m, face

    def st_repair(self, v, im):
        p = self.p; d, fd = p["repair.dust"] / 100, p["repair.fade"] / 100
        if d:
            r = p["repair.size"] / 6000 * max(v.W, v.H) * v.s; k = min(61, max(1, int(round(r))) * 2 + 1); im = im.copy(); L = (K.luma(im) * 255).astype(np.uint8)
            o, c = cv2.morphologyEx(L, cv2.MORPH_OPEN, np.ones((k, k), np.uint8)), cv2.morphologyEx(L, cv2.MORPH_CLOSE, np.ones((k, k), np.uint8)); e = np.maximum(cv2.subtract(L, o), cv2.subtract(c, L)).astype(np.float32) / 255
            bz = cv2.blur(e, (k * 6 + 1,) * 2); t = lin(.30, .055, d); w = smooth(t, t * 1.6, e - bz * 2.2)  # unruhige Bereiche (echte Struktur) bleiben verschont
            w = np.clip(cv2.GaussianBlur(cv2.dilate(w.astype(np.float32), np.ones((3, 3))), (0, 0), .8) * 1.4, 0, 1); q = K.to_u8(im); m = np.dstack([cv2.medianBlur(q[..., i], min(61, k * 2 + 1)) for i in range(3)]); K.mix(im, m.astype(np.float32) / 255, w)
        if fd:
            def ch(): s = self.shrinkto(im, 400).reshape(-1, 3); return [[float(np.quantile(s[:, i], a)) for a in (.006, .5, .992)] for i in range(3)]
            r = self.stat(v, "fade", ch); t = []; md = np.mean([(m - lo) / max(.05, hi - lo) for lo, m, hi in r])
            for lo, m, hi in r:
                lo, hi = min(.42, lo), max(.55, hi); y = np.clip((X01 - lo) / (hi - lo), 0, 1); g = np.clip(math.log(np.clip(md, .1, .9)) / math.log(np.clip((m - lo) / (hi - lo), .05, .95)), .7, 1.45); t.append(lin(X01, y ** (1 + (g - 1) * .4), fd).astype(np.float32))
            im = im.copy(); K.lut3(im, *t); K.hue(im, None, vib=.35 * fd)
        return im

    def st_sky(self, v, im):
        """Himmel ersetzen: Bild liegt im Originalrahmen, Unterkante am Horizont der Maske"""
        p = self.p; tex = skies.get(p["skyrep.id"]) if p["skyrep.id"] else None
        if tex is None or self.src.get_sky()[1] < .004 and not p["skymask.strokes"]: return im
        m = self.skymap(v); full = self.stats["_sky"][1]; row = np.where(full.max(1) > .5)[0]; bot = (row.max() + 1) / full.shape[0] if len(row) else 1.; h, w = tex.shape[:2]; W, H = self.src.w, self.src.h; k = max(w and W / w, bot * H / h * 1.02) * p["skyrep.scale"] / 100; k = max(k, W / w); dy = bot * H - h * k + p["skyrep.shift"] / 100 * h * k * .5; dx = (W - w * k) / 2; F = np.array([[-1, 0, w], [0, 1, 0], [0, 0, 1.]]) if p["skyrep.flip"] else np.eye(3)
        S1 = np.array([[1 / v.s, 0, v.x], [0, 1 / v.s, v.y], [0, 0, 1.]]); T_ = F @ np.linalg.inv(np.array([[k, 0, dx], [0, k, dy], [0, 0, 1.]])); sk = K.u16_to_f(cv2.warpPerspective(tex, T_ @ self.Mi @ S1, (v.w, v.h), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_REFLECT)); a = p["skyrep.blend"] / 100; im = im.copy(); mt = p["skyrep.match"] / 100 * a
        if mt:
            t = cv2.resize(tex, (64, 64), interpolation=cv2.INTER_AREA).astype(np.float32).mean((0, 1)) / 65535; y = float(t @ np.float32([.2126, .7152, .0722])); c = np.clip((t / y) ** 1.1, .6, 1.6); own = self.stat(v, "skyown", lambda: float((K.luma(im) * m).sum() / (m.sum() + 1e-3))); g = np.clip((y / max(.08, own)) ** 1.2, .25, 1.35); o = im.copy(); K.lin_gain(o, *[float(q) for q in c ** .8 * g]); K.mix(im, o, 1 - m, mt)
        K.mix(im, sk, m, a); return im

    def st_blur(self, v, im):
        p = self.p; bg, ti = p["blur.bg"] / 100, p["blur.tilt"] / 100
        if not bg and not ti: return im
        im = im.copy()
        if bg:
            pm = self.src.get_subject()
            if "_pers" not in self.stats: s = cv2.resize(self.src.rgb8, None, fx=min(1, 900 / max(self.src.rgb8.shape)), fy=min(1, 900 / max(self.src.rgb8.shape)), interpolation=cv2.INTER_AREA); q = cv2.resize(pm, (s.shape[1], s.shape[0]), interpolation=cv2.INTER_LINEAR); self.stats["_pers"] = np.clip((guided(cv2.cvtColor(s, cv2.COLOR_RGB2GRAY).astype(np.float32) / 255, q, 8, 5e-5) - .25) * 2, 0, 1).astype(np.float32)
            m = self.origmap(v, self.stats["_pers"])
            def fn():
                s = self.shrinkto(im, 900); w = cv2.resize(1 - m, (s.shape[1], s.shape[0]), interpolation=cv2.INTER_AREA) ** 2 + 1e-3; r = max(s.shape) * .022 * bg; n = cv2.GaussianBlur(w, (0, 0), r); return cv2.GaussianBlur(s * w[..., None], (0, 0), r) / n[..., None]
            K.mix(im, self.lowmap(v, "bgblur", fn), (1 - m) * min(1, bg * 6))
        if ti:
            def fn2(): s = self.shrinkto(im, 900); return cv2.GaussianBlur(s, (0, 0), max(s.shape) * .012 * ti + .3)
            b = self.lowmap(v, "tilt", fn2); a = math.radians(p["blur.rot"]); X = (np.arange(v.w, dtype=np.float32) / v.s + v.x - v.W / 2)[None] / v.H; Y = ((np.arange(v.h, dtype=np.float32) / v.s + v.y) / v.H - p["blur.pos"] / 100)[:, None]; d = np.abs(Y * math.cos(a) - X * math.sin(a)); w = p["blur.width"] / 200; K.mix(im, b, smooth(w * .6, w * 1.2 + .12, d).astype(np.float32) * min(1, ti * 5))
        return im

    def st_skin(self, v, im):
        p = self.p; k = p["face.portrait"] / 100; sm, bl, sh = (min(1.6, p["skin." + n] / 100 * k) for n in ("smooth", "blemish", "shine")); tb, tw, tl = p["skintone.balance"] / 100 + p["smart.skin"] / 100, p["skintone.warmth"] / 100, p["skintone.light"] / 100
        if not any((sm, bl, sh, tb, tw, tl, p["skintone.cast"])): return im
        im = im.copy(); body, face = self.skinmask(v, im)
        if p["skintone.cast"]:
            def cast():
                s = self.shrinkto(im, 400); w = self.shrinkto(body, 400)[..., None]; n = w.sum()
                if n < s.shape[0] * s.shape[1] * .004: return [1., 1., 1.]
                m = np.clip((s * w).sum((0, 1)) / n, .02, 1) ** 2.2; t = np.float32([1.0, .60, .43]); t = t * (m @ (.2126, .7152, .0722)) / (t @ np.float32([.2126, .7152, .0722])); g = np.clip(t / m, .7, 1.4); return [float(q) for q in g / (g @ (.2126, .7152, .0722))]
            g = self.stat(v, "skincast", cast); K.lin_gain(im, *[q ** (p["skintone.cast"] / 100) for q in g])
        fw = max([f["fw"] for f in self.faces] or [max(v.W, v.H) * .12])
        if bl and self.faces:
            def med():
                s = self.shrinkto(im, 1600); d = max(3, int(fw * s.shape[1] / v.W * .11)) | 1; d = min(d, 41); a = K.to_u16(s)
                return np.dstack([cv2.medianBlur((a[..., i] >> 8).astype(np.uint8), d).astype(np.float32) / 255 for i in range(3)])
            q = cv2.GaussianBlur(self.lowmap(v, "med", med), (0, 0), 1.5); L, Lq = K.luma(im), K.luma(q); fine = cv2.GaussianBlur(L, (0, 0), max(.6, fw * v.s * .004)); red = cv2.GaussianBlur((im[..., 0] - im[..., 1]) - (q[..., 0] - q[..., 1]), (0, 0), max(.6, fw * v.s * .006))
            w = np.maximum(smooth(.03, .08, Lq - fine), smooth(.04, .09, red)); w = cv2.GaussianBlur(cv2.dilate(w, np.ones((3, 3))), (0, 0), max(.7, fw * v.s * .006)); w = np.clip(w * 1.5 * min(1, bl * 1.25), 0, 1) * face; K.mix(im, q + (im - cv2.GaussianBlur(im, (0, 0), max(.7, 1.2 * v.s))), w)
        if sm:
            st = {"subtle": .55, "std": .8, "super": 1.0}[p["skin.strength"]]
            def ab2():
                s = self.shrinkto(im, 1600); r = min(24, max(2, round(fw * s.shape[1] / v.W * .035))); k2 = (2 * r + 1,) * 2; B = lambda a: cv2.boxFilter(a, -1, k2, borderType=cv2.BORDER_REFLECT); m = B(s); g = K.luma(s); mg = B(g); var = np.maximum(0, B(g * g) - mg * mg)[..., None]; a = var / (var + {"subtle": .0006, "std": .0014, "super": .003}[p["skin.strength"]]); return np.dstack([B(a), B(m * (1 - a))]).astype(np.float32)
            q = self.lowmap(v, "smooth", ab2); o = im * q[..., :1] + q[..., 1:]; hf = im - cv2.GaussianBlur(im, (0, 0), max(.5, 1.6 * v.s)); K.mix(im, o + hf * (1 - st) * .9, body if p["skin.area"] == "body" else face, min(1, sm * 1.15))
        if sh and self.faces:
            ref = self.stat(v, "shine", lambda: self._skinref(im, face)); L = K.luma(im); t = ref[3] + .07
            if t < .97:
                e = np.maximum(0, L - t); L2 = L - e * (1 - 1 / (1 + e * 9)) * min(1, sh * 1.2) - e * .35 * min(1, sh); w = smooth(0, .12, e) * face * min(1, sh); col = np.float32(ref[:3])[None, None] * (L2 / max(.05, ref[3]))[..., None]; o = im.copy(); K.relight(o, L, L2, 1.); o = o * .55 + np.clip(col, 0, 1) * .45; K.mix(im, o, w)
        if tb or tw or tl:
            def ang():
                q = K.lab(self.shrinkto(im, 300)); w = self.shrinkto(body, 300); n = w.sum(); return [float((q[..., i] * w).sum() / n) for i in range(3)] if n > w.size * .003 else None
            r = self.stat(v, "skinhue", ang); t = np.zeros((361, 3), np.float32); t[:, 1] = 1; dl = tl * .1
            if r and tb:
                h = math.degrees(math.atan2(r[2], r[1])) % 360; c = math.hypot(r[1], r[2]); d = np.clip((54 - h + 180) % 360 - 180, -22, 22); t[:, 0] += math.radians(d) * min(1, tb * .75); t[:, 1] *= 1 + (np.clip(.088 / max(.02, c), .72, 1.35) - 1) * min(1, tb * .6)
            t[:, 0] += math.radians(9 * tw); t[:, 1] *= 1 + .12 * tw; t[:, 2] += dl; K.hue(im, t, mask=body)
        return im

    def _skinref(self, im, m):
        s = self.shrinkto(im, 500).reshape(-1, 3); w = self.shrinkto(m, 500).ravel() > .5
        if w.sum() < 30: return [.8, .6, .5, .95]
        c = np.median(s[w], 0); return [float(q) for q in c] + [float(c @ np.float32([.2126, .7152, .0722]))]

    def st_tone(self, v, im):
        p = self.p; en = p["smart.enhance"] / 100; ex = p["tone.exposure"] / 100 * {"low": .6, "medium": 1., "high": 1.35}[p["tone.strength"]] + en * .85; sc = p["tone.contrast"] / 50 + en * .32; dp = p["tone.depth"] / 100 + en * .22; tx, cl, at = (p["presence." + k] / 100 for k in ("texture", "clarity", "atmosphere"))
        li = {k: p["light." + k] for k in ("exposure", "contrast", "highlights", "shadows", "whites", "blacks")}; wp, bp, df = p["tone.white"] / 100, p["tone.black"] / 100, p["tone.diffusion"] / 100
        if not any((ex, sc, dp, tx, cl, at, wp, bp, df, *li.values())): return im
        im = im.copy()
        if at: im = self.atmosphere(v, im, at, "at")
        if li["exposure"]:
            g = 2 ** (li["exposure"] / 40); K.lin_gain(im, g, g, g, soft=False)
            if g > 1: L = K.luma(im); K.relight(im, L, np.where(L > .8, .8 + .2 * (1 - np.exp(-(L - .8) / .2)), L).astype(np.float32))
        L = K.luma(im); st = self.stat(v, "tone", lambda: self._tonestat(v, L))
        B = self.base(v, "B1", L, .045, .012); f = X01.copy(); black, white, med = st["lo"], st["hi"], st["med"]; fm = st["face"]
        if ex:
            a = min(1.6, ex); lo, hi = min(.14, black) * min(1, .8 * a), 1 - min(.28, max(0, .985 - white)) * min(1, .75 * a); f = np.clip((f - lo) / (hi - lo), 0, 1); m = np.clip((med - lo) / (hi - lo), .02, .98)
            if fm and p["tone.face_aware"]: fm = np.clip((fm - lo) / (hi - lo), .02, .98); m = lin(m, np.clip(m + (fm - .58), .05, .95), .75)
            g = np.clip(math.log(.46) / math.log(m), .42, 1.55); g = 1 + (g - 1) * (.62 if g < 1 else .4) * a
            if st["night"]: g = 1 + (g - 1) * .35
            sh = f ** max(.3, g); f = lin(sh, f, smooth(.72, 1, f)) if g < 1 else sh; f = f + .075 * a * (.4 if st["night"] else 1) * np.sin(np.clip(f / .55, 0, 1) * np.pi) * (f < .55) * float(np.clip((.5 - st["p25"]) * 2.5, 0, 1))
        if sc: piv = float(np.interp(med, X01, f)); piv = min(.6, max(.35, piv)); q = np.where(f < piv, f / piv * .5, .5 + (f - piv) / (1 - piv) * .5); q = q - min(1.4, sc) * .075 * np.sin(2 * np.pi * q); f = np.where(q < .5, q * 2 * piv, piv + (q - .5) * 2 * (1 - piv))
        f = tone_curve(f, **li)
        if wp: hi = max(.5, 1 - wp * (.05 + max(0, 1 - st["hi"]) + .12)); f = f / hi
        if bp: lo = bp * (min(.25, st["lo"]) + .10); f = (f - lo) / (1 - lo)
        f = mono(f); B2 = K.lut1(B, f); D = L - B; gain = np.clip((B2 + .06) / (B + .06), .55, 1.9)
        if dp and p["tone.depth_mode"] == "definition": Bf = self.base(v, "B3", L, .006, .004); D = D + (L - Bf) * dp * 1.25; dp = 0
        o = B2 + D * gain * (1 + dp * 1.0 + min(1.4, sc) * .12)
        if cl: Bc = self.base(v, "B2", L, .016, .02); w = np.clip(1.15 - 1.9 * np.abs(o - .5) ** 1.3, .15, 1); o = o + (L - Bc) * cl * (1.35 if cl > 0 else .85) * w
        if tx:
            s = v.s; hi_ = cv2.GaussianBlur(L, (0, 0), .75 * s) if s > .5 else L; b = hi_ - cv2.GaussianBlur(L, (0, 0), max(.8, 5.5 * s)); n = max(.004, (self.sigma or (0, 0))[0] * 2.5); b = b * (b * b / (b * b + n * n)) if tx > 0 else b; o = o + b * tx * (1.5 if tx > 0 else .9)
        K.relight(im, L, np.clip(o, 0, 1).astype(np.float32), .86)
        if df:
            def blur(): s = self.shrinkto(im, 400); return cv2.GaussianBlur(s, (0, 0), max(s.shape) * .012)
            b = self.lowmap(v, "diff", blur); scr = 1 - (1 - im) * (1 - b * .75); mu = im * .35 + b * .65; o = scr * .5 + mu * .5; K.mix(im, np.clip(o * (1 - .04 * df), 0, 1), None, df * .75)
        return im

    def _tonestat(self, v, L):
        s = np.sort(self.shrinkto(L, 500).ravel()); q = lambda a: float(s[int(a * (len(s) - 1))]); fm = None; r = []
        for f in self.faces:
            e = self.ell(v, f["c"], f["fw"] * .4, f["fh"] * .4, f["ang"], .2)
            if e and e[1].size > 30: r.append((float((L[e[0]] * e[1]).sum() / (e[1].sum() + 1e-6)), f["fw"] * f["fh"]))
        if r: fm = sum(a * b for a, b in r) / sum(b for _, b in r)
        return dict(lo=q(.004), p25=q(.25), med=q(.5), hi=q(.996), face=fm, night=q(.5) < .13 and q(.8) < .34)

    def atmosphere(self, v, im, a, name):
        def fn():
            s = self.shrinkto(im, 600); d = s.min(2); r = max(3, max(d.shape) // 60); d = cv2.erode(d, np.ones((r, r))); k = d >= np.quantile(d, .995); A_ = s[k].reshape(-1, 3).mean(0) if k.any() else np.float32([.9] * 3); A_ = np.clip(A_, .55, .98); self.stats[name + "A"] = [float(q) for q in A_]
            return np.clip(guided(K.luma(s), d, r * 2, 5e-4), 0, 1)
        d = self.lowmap(v, name, fn); A_ = np.float32(self.stats[name + "A"])
        if a > 0: return K.dehaze(im.copy(), np.maximum(.28, 1 - .82 * a * np.clip(d / A_.min(), 0, 1)).astype(np.float32), A_)
        w = (np.clip(d * 1.2, .12, 1) * -a * .62)[..., None]; h = A_ * .35 + .57; return (im * (1 - w) + h * w).astype(np.float32)

    def st_levels(self, v, im):
        p = self.p; n = 0; L_ = p["levels.data"]; C = p["curves.data"]; idc = [[0, 0], [1, 1]]; idl = [0, 1, 255, 0, 255]
        pc = any(p["curves." + k] for k in ("p_hi", "p_li", "p_da", "p_sh"))
        if all(list(L_[k]) == idl for k in L_) and all(C[k] == idc for k in C) and not pc: return im
        im = im.copy(); m = level_lut(L_["rgb"]); cm = curve_lut(C["rgb"]); ch = [np.interp(np.interp(level_lut(L_[k]), X01, m), X01, cm) for k in "rgb"]; ch = [np.interp(q, X01, curve_lut(C[k])).astype(np.float32) for q, k in zip(ch, "rgb")]; K.lut3(im, *ch)
        if C["l"] != idc or pc: L = K.luma(im); K.relight(im, L, K.lut1(L, np.interp(param_curve(p), X01, curve_lut(C["l"])).astype(np.float32)), .7)
        return im

    def tintstat(self, im):
        """Farbstich: robuste Schaetzung aus wenig gesaettigten, nicht ueberbelichteten Flaechen"""
        s = self.shrinkto(im, 300).reshape(-1, 3); y = s @ np.float32([.2126, .7152, .0722]); q = K.lab(s[None].copy())[0]; C = np.hypot(q[:, 1], q[:, 2]); k = (s.max(1) < .97) & (y > .08)
        if k.sum() < 100: return [1., 1., 1.], 0.
        t = np.quantile(C[k], .35); g = k & (C <= t); e = s[g].mean(0) ** 2.2; w = s[k] ** 2.2; e2 = (w ** 5).mean(0) ** (1 / 5); e = e / e.mean() * .7 + e2 / e2.mean() * .3; c = float(np.hypot(q[g, 1].mean(), q[g, 2].mean())); r = np.clip(e.mean() / e, .6, 1.7); r = r / (r @ np.float32([.2126, .7152, .0722])); return [float(z) for z in r], c

    def st_color(self, v, im):
        p = self.p; sc = p["smart.color"] / 100; q = {k: p["color." + k] / 100 for k in ("contrast", "fidelity", "vibrancy", "tint", "sky", "greens", "browns", "filter", "nd")}; vb, sa = p["presence.vibrance"] / 100, p["presence.saturation"] / 100
        if not any((sc, vb, sa, *q.values())): return im
        im = im.copy(); ti = q["tint"] * {"min": .35, "std": .65, "strong": .9, "max": 1.15}[p["color.tint_mode"]] + sc * .3
        if ti:
            g, c = self.stat(v, "tint", lambda: self.tintstat(im)); k = ti * float(smooth(.004, .02, np.float32(c))) * (1 if c < .06 else .06 / c)
            if k > .01: K.lin_gain(im, *[z ** k for z in g])
        if q["contrast"]:
            def ch(): s = self.shrinkto(im, 400).reshape(-1, 3); return [[float(np.quantile(s[:, i], a)) for a in (.005, .995)] for i in range(3)]
            r = self.stat(v, "chan", ch); a = q["contrast"] / 2; t = []
            for lo, hi in r: lo, hi = min(.3, lo) * a, 1 - (1 - max(.6, hi)) * a; y = np.clip((X01 - lo) / (hi - lo), 0, 1); t.append((y - .035 * a * np.sin(2 * np.pi * y)).astype(np.float32))
            K.lut3(im, *t); K.hue(im, None, vib=.25 * a, sat=.10 * a)
        T = np.zeros((361, 3), np.float32); T[:, 1] = 1; any_t = False
        def add(t):
            nonlocal any_t; T[:, 0] += t[:, 0]; T[:, 1] *= t[:, 1]; T[:, 2] += t[:, 2]; any_t = True
        h = np.arange(361, dtype=np.float32)
        if q["fidelity"] or sc:
            fd = q["fidelity"] + sc * .12; w = smooth(266, 284, h) * (1 - smooth(300, 322, h)); t = np.zeros((361, 3), np.float32); t[:, 0] = np.deg2rad(-16 * fd) * w; t[:, 1] = 1 + (.16 * q["fidelity"] if p["color.fid_mode"] == "vivid" else 0); add(t)
        if q["greens"]: add(scale_table(foliage_table(P.GREENS, p["color.greens_recipe"], 100, 165), q["greens"]))
        if q["browns"]: add(scale_table(foliage_table(P.BROWNS, p["color.browns_recipe"], 28, 88), q["browns"]))
        if q["sky"] and not p["color.sky_mask"]: add(scale_table(sky_table(p["color.sky_recipe"]), q["sky"]))
        K.hue(im, T if any_t else None, vib=q["vibrancy"] + vb + sc * .3, sat=sa, nd=q["nd"])
        if q["sky"] and p["color.sky_mask"]: self.tone_sky(im, p["color.sky_recipe"], q["sky"], self.skymap(v, im))
        if q["filter"]:
            a = q["filter"] * .5; f = [c ** 2.2 for c in P.FILTERS[p["color.filter_type"]][2]]; y = .2126 * f[0] + .7152 * f[1] + .0722 * f[2]; K.lin_gain(im, *[(c / y) ** a for c in f])
        return im

    @staticmethod
    def tone_sky(im, rec, k, m):
        _, _, hue, sm, dl = P.SKIES[rec]; h = np.arange(361, dtype=np.float32); t = np.zeros((361, 3), np.float32); near = 1 - smooth(55, 130, np.abs((h - hue + 180) % 360 - 180)); t[:, 0] = np.deg2rad((hue - h + 180) % 360 - 180) * .6 * near; t[:, 1] = 1 + (sm - 1) * near; t[:, 2] = dl * near
        t = scale_table(t, k); K.hue(im, t, mask=m); lab = [q * .055 for q in (math.cos(math.radians(hue)), math.sin(math.radians(hue)))]; r = K.unlab(np.float32([[[.75, lab[0], lab[1]]]]))[0, 0]; y = r @ np.float32([.2126, .7152, .0722]); L = K.luma(im)[..., None]; K.mix(im, np.clip(im * (r / y), 0, 1), m * .45 * min(1, k) * (1 - smooth(.985, 1., L[..., 0]) * .5))

    def skymap(self, v, im=None):
        """Himmelsmaske mit Pinselkorrektur und Verfeinerung"""
        p = self.p; key = json.dumps([p[k] for k in P.DEFAULTS if k.startswith("skymask.")]); c = self.stats.get("_sky")
        if not c or c[0] != key:
            m = self.src.get_sky()[0]; h, w = m.shape; q = 1024 / max(h, w); m = cv2.resize(m, (round(w * q), round(h * q)), interpolation=cv2.INTER_LINEAR); h, w = m.shape; small = cv2.resize(self.src.rgb8, (w, h), interpolation=cv2.INTER_AREA)
            if p["skymask.clouds"] < 100: lab = K.lab(small.astype(np.float32) / 255); cloud = 1 - smooth(.025, .065, np.hypot(lab[..., 1], lab[..., 2])); m = m * (1 - cloud * (1 - p["skymask.clouds"] / 100))
            lo, hi = p["skymask.black"] / 255, p["skymask.white"] / 255; m = np.clip((m - lo) / max(.004, hi - lo), 0, 1) ** (1 / p["skymask.mid"]); s = p["skymask.shift"] / 100
            if s: r = max(1, round(abs(s) * w * .02)); el = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1,) * 2); m = cv2.dilate(m, el) if s > 0 else cv2.erode(m, el)
            if p["skymask.feather"]: m = cv2.GaussianBlur(m, (0, 0), p["skymask.feather"] / 100 * w * .2 + .1)
            m = paint(m.astype(np.float32), p["skymask.strokes"]); c = self.stats["_sky"] = (key, m)
        return self.origmap(v, c[1])

    def st_face(self, v, im):
        p = self.p; k = p["face.portrait"] / 100
        if not self.faces or not k: return im
        G = lambda s: p[s] / 100 * k
        ee, dk, ca, te, li, fl, mt, mb, ml, rd_ = (G(q) for q in ("eyes.enhance", "eyes.dark", "eyes.catch", "face.teeth", "face.lips", "face.light", "makeup.tone", "makeup.blush", "makeup.lip", "eyes.red"))
        if not any((ee, dk, ca, te, li, fl, mt, mb, ml, rd_)): return im
        im = im.copy(); s = v.s
        if mt: _, fm = self.skinmask(v, im); c = np.float32(hexrgb(p["makeup.tone_col"])); L = K.luma(im)[..., None]; o = c * (L / (c @ np.float32([.2126, .7152, .0722]))); K.mix(im, np.clip(o * .8 + im * .2, 0, 1), fm, min(1, mt * .7))
        for f in self.faces:
            u, a = f["u"], math.radians(f["ang"]); dn = np.array([-math.sin(a), math.cos(a)]); ax = np.array([math.cos(a), math.sin(a)]); mc = (f["mouth"][0] + f["mouth"][1]) / 2; mw = float(np.hypot(*(f["mouth"][1] - f["mouth"][0]))); pf = p["face.per_face"].get(str(f["i"]), {})
            if fl and pf.get("on", True):
                e = self.ell(v, f["c"], f["fw"] * .95, f["fh"] * .85, f["ang"], .45 + .55 * p["face.feather"] / 100)
                if e:
                    b, m = e; q = np.ascontiguousarray(im[b]); o = q.copy(); g = 2 ** (fl * .6 * pf.get("light", 100) / 100); K.lin_gain(o, g, g, g); d = p["face.depth"] / 100
                    if d: L = K.luma(o); K.relight(o, L, np.clip(L - d * .06 * np.sin(2 * np.pi * L), 0, 1))
                    K.mix(q, o, m); im[b] = q
            if dk:
                for ey in f["eyes"]:
                    c = ey + dn * .27 * u; e = self.ell(v, c, .36 * u, .2 * u, f["ang"], .8); r = self.ell(v, ey + dn * .62 * u, .22 * u, .13 * u, f["ang"], .5)
                    if not e: continue
                    b, m = e; q = np.ascontiguousarray(im[b]); ref = self.stat(v, f"dk{f['i']}{ey[0]:.0f}", lambda: [float(z) for z in (im[r[0]] * r[1][..., None]).sum((0, 1)) / (r[1].sum() + 1e-6)] if r else [.7, .55, .47]); lo = cv2.GaussianBlur(q, (0, 0), max(1, .05 * u * s)); d = np.clip(np.float32(ref) * .96 - lo, 0, .3); out = self.ell(v, ey, .34 * u, .17 * u, f["ang"], .4); K.mix(q, np.clip(q + d, 0, 1), m * min(1, dk)); im[b] = q
            if rd_:
                for i_, ey in enumerate(f["eyes"]):
                    e = self.eyemask(v, f, i_, .03)
                    if e: b, m = e; q = np.ascontiguousarray(im[b]); g = np.maximum(q[..., 1], q[..., 2]); w = smooth(.10, .22, q[..., 0] - g) * smooth(1.45, 1.9, q[..., 0] / (g + .03)) * m; w = np.clip(cv2.GaussianBlur(w, (0, 0), max(.6, .012 * u * s)) * 1.4, 0, 1); K.mix(q, np.repeat((q[..., 1:].mean(2) * .6)[..., None], 3, 2), w, min(1, rd_)); im[b] = q
            if ee:
                for i_, ey in enumerate(f["eyes"]):
                    e = self.eyemask(v, f, i_)
                    if not e: continue
                    b, m = e; q = np.ascontiguousarray(im[b]); L = K.luma(q); bl = cv2.GaussianBlur(L, (0, 0), max(.6, .035 * u * s)); L2 = L + (L - bl) * 1.1 * min(1.5, ee); L2 = L2 + .10 * ee * np.sin(np.clip(L2, 0, 1) * np.pi) * smooth(.12, .4, L); o = q.copy(); K.relight(o, L, np.clip(L2, 0, 1)); K.hue(o, None, vib=.35 * ee); K.mix(q, o, m); im[b] = q
            if te:
                e = self.poly(v, f["lm"][A.MOUTH], .012 * mw, .01 * mw) if f["lm"] is not None else self.ell(v, mc, .56 * mw, .34 * mw, f["ang"], .35)
                if e: b, m = e; q = np.ascontiguousarray(im[b]); z = K.lab(q); C = np.hypot(z[..., 1], z[..., 2]); w = smooth(.52, .66, z[..., 0]) * (1 - smooth(.06, .095, C)) * (1 - smooth(.02, .045, z[..., 1])) * m if f["lm"] is None else smooth(.36, .56, z[..., 0]) * (1 - smooth(.085, .13, C)) * (1 - smooth(.04, .07, z[..., 1])) * m; w = cv2.GaussianBlur(w, (0, 0), max(.5, .012 * mw * s)); z[..., 2] = z[..., 2] * .25; z[..., 1] *= .5; z[..., 0] = np.minimum(1, z[..., 0] + .055); K.mix(q, K.unlab(z), np.clip(w, 0, 1), min(1.3, te)); im[b] = q
            if li or ml:
                e = self.poly(v, f["lm"][A.LIPS], .025 * mw, .0) if f["lm"] is not None else self.ell(v, mc, .70 * mw, .42 * mw, f["ang"], .35)
                if e:
                    b, m = e; q = np.ascontiguousarray(im[b]); z = K.lab(q); ref = self.stat(v, f"lip{f['i']}", lambda: float(np.median((z[..., 1] - z[..., 2] * .35)[m < .35])) if (m < .35).any() else .02); rd = z[..., 1] - z[..., 2] * .35 - ref; w = smooth(.010, .032, rd) * m
                    if f["lm"] is not None:
                        w = m.copy(); e2 = self.poly(v, f["lm"][A.MOUTH], .012 * mw)
                        if e2: t = np.zeros((v.h, v.w), np.float32); t[e2[0]] = e2[1]; w *= 1 - t[b]
                    w = cv2.GaussianBlur(w, (0, 0), max(.5, .02 * mw * s))
                    if li: o = q + (q - cv2.GaussianBlur(q, (0, 0), max(.6, .022 * mw * s))) * 1.6 * li; K.mix(q, np.clip(o, 0, 1), w)
                    if ml: c = K.lab(np.float32([[hexrgb(p["makeup.lip_col"])]]))[0, 0]; z = K.lab(q); z[..., 1] = c[1]; z[..., 2] = c[2]; z[..., 0] = z[..., 0] * .72 + c[0] * .28; K.mix(q, K.unlab(z), w, min(1, ml * .85))
                    im[b] = q
            if mb:
                c = np.float32(hexrgb(p["makeup.blush_col"]))
                for i, ey in enumerate(f["eyes"]):
                    sg = np.sign((ey - f["nose"]) @ ax) or 1; e = self.ell(v, ey + dn * .62 * u + ax * sg * .16 * u, .40 * u, .28 * u, f["ang"] - 18 * sg, 1.)
                    if e: b, m = e; q = np.ascontiguousarray(im[b]); L = K.luma(q)[..., None]; o = c * (L / (c @ np.float32([.2126, .7152, .0722]))); K.mix(q, np.clip(o, 0, 1), m * smooth(.15, .4, L[..., 0]), min(1, mb * .5)); im[b] = q
            if ca:
                for ey in f["eyes"]: self.catch(v, im, f, ey, ca)
        return im

    def catch(self, v, im, f, ey, k):
        def pupil():
            e = self.ell(v, ey, .16 * f["u"], .08 * f["u"], f["ang"], .01)
            if not e or e[1].size < 12: return [float(ey[0]), float(ey[1])]
            b, m = e; g = cv2.GaussianBlur(K.luma(np.ascontiguousarray(im[b])), (0, 0), max(.8, .045 * f["u"] * v.s)); g = g + (1 - m) * 9; i, j = np.unravel_index(g.argmin(), g.shape); return [(b[1].start + j + .5) / v.s + v.x, (b[0].start + i + .5) / v.s + v.y]
        c = np.array(self.stat(v, f"pu{f['i']}{ey[0]:.0f}", pupil)); u = f["u"]; st = self.p["eyes.catch_style"]; r = .042 * u; at = c + np.array([-.028, -.030]) * u
        if st == "ring": at = c; r = .062 * u
        b = self._box(v, at, r * 1.6)
        if not b: return
        X = (((np.arange(b[1].start, b[1].stop) + .5) / v.s + v.x - at[0]) / r)[None].astype(np.float32); Y = (((np.arange(b[0].start, b[0].stop) + .5) / v.s + v.y - at[1]) / r)[:, None].astype(np.float32); R = np.hypot(X, Y); e = max(.12, .7 / (r * v.s)); S = lambda d: 1 - smooth(-e, e, d)
        if st == "ring": m = S(np.abs(R - .8) - .14)
        elif st == "softbox": m = S(np.maximum(np.abs(X) - .62, np.abs(Y) - .8))
        elif st == "dish": m = np.clip(S(R - .85) - .55 * S(R - .28), 0, 1)
        elif st == "outdoor": m = S(np.maximum(R - 1.1, Y + .05)) * .8
        else: m = S(np.cos((np.arctan2(Y, X) % (math.pi / 4)) - math.pi / 8) * R - .85)
        q = np.ascontiguousarray(im[b]); K.mix(q, np.ones_like(q), (m * .85).astype(np.float32), min(1, k)); im[b] = q

    def st_grade(self, v, im):
        p = self.p; sel = p["sel.data"]; W = p["wheels.data"]; tab = looks.lut(p["look.id"]) if p["look.id"] else None; hs = any(any(x) for x in sel.values()); hw = any(x[1] or x[2] for x in W.values())
        if not (hs or p["bw.on"] or tab is not None or hw): return im
        im = im.copy()
        if hs: K.hue(im, band_table(sel))
        if p["bw.on"]:
            t = band_table({k[0]: [0, 0, p["bw." + k[0]]] for k in P.BANDS}, ls=.34); t[:, 1] = 1; K.hue(im, t); y = K.luma(im); im = np.repeat(y[..., None], 3, 2).copy()
            if p["bw.tone"]: c = np.float32(hexrgb(p["bw.tone_col"])); c = c - c @ np.float32([.2126, .7152, .0722]); im = np.clip(im + c * (4 * y * (1 - y))[..., None] * p["bw.tone"] / 100 * .6, 0, 1).astype(np.float32)
        if tab is not None:
            o = im.copy(); K.lut3d(o, tab); c, s = p["look.contrast"] / 100, p["look.saturation"] / 100
            if c: L = K.luma(o); K.relight(o, L, K.lut1(L, mono(X01 - c * .10 * np.sin(2 * np.pi * X01))))
            if s: K.hue(o, None, sat=s)
            K.mix(im, o, None, p["look.strength"] / 100)
        if hw: c, l = wheel_rgb(W); K.wheels(im, c, l, p["wheels.balance"] / 100)
        return im

    def adjust(self, v, im, a, name, sky=None):
        """Regler einer Filterseite bzw. der Nachbearbeitung"""
        G = lambda k: a.get(k, 0); im = im.copy()
        if G("atmosphere"): im = self.atmosphere(v, im, G("atmosphere") / 100, name + "at")
        if G("temp") or G("tint") or G("exposure"): g = 2 ** (G("exposure") / 40); r = temp_gain(G("temp") / 100, G("tint") / 100); K.lin_gain(im, *[g * q for q in r])
        t = {k: G(k) for k in ("contrast", "highlights", "shadows", "whites", "blacks")}; tx, cl = G("texture") / 100, G("clarity") / 100
        if any(t.values()) or tx or cl:
            L = K.luma(im)
            if t["highlights"] or t["shadows"]: B = self.base(v, name + "b", L, .03, .012); o = K.lut1(B, mono(tone_curve(X01, **t))) + (L - B)
            else: o = K.lut1(L, mono(tone_curve(X01, **t)))
            if cl: o = o + (L - self.base(v, name + "c", L, .016, .02)) * cl * 1.3
            if tx: o = o + (L - cv2.GaussianBlur(L, (0, 0), max(.8, 5.5 * v.s))) * tx * 1.2
            K.relight(im, L, np.clip(o, 0, 1).astype(np.float32), .9)
        T = np.zeros((361, 3), np.float32); T[:, 1] = 1; u = False
        for k, tb, lo, hi in (("greens", P.GREENS, 100, 165), ("browns", P.BROWNS, 28, 88)):
            if G(k): q = scale_table(foliage_table(tb, a[k + "_recipe"], lo, hi), G(k) / 100); T[:, 0] += q[:, 0]; T[:, 1] *= q[:, 1]; T[:, 2] += q[:, 2]; u = True
        if G("sky"):
            if sky is not None: self.tone_sky(im, a["sky_recipe"], G("sky") / 100, sky)
            else: q = scale_table(sky_table(a["sky_recipe"]), G("sky") / 100); T[:, 0] += q[:, 0]; T[:, 1] *= q[:, 1]; T[:, 2] += q[:, 2]; u = True
        if u or G("saturation") or G("vibrance"): K.hue(im, T if u else None, vib=G("vibrance") / 100, sat=G("saturation") / 100)
        W = a.get("wheels")
        if W and any(x[1] or x[2] for x in W.values()): K.wheels(im, *wheel_rgb(W))
        return im

    def gradmask(self, v, g):
        """Maske der Seite A; Lage bezieht sich auf das Originalfoto"""
        if g["shape"] == "sky": m = self.skymap(v)
        else:
            k = 6; w, h = max(2, v.w // k), max(2, v.h // k); xs = (np.arange(w, dtype=np.float32) + .5) * v.w / w / v.s + v.x; ys = (np.arange(h, dtype=np.float32) + .5) * v.h / h / v.s + v.y; X, Y = np.meshgrid(xs, ys); c = self.out([(g["cx"], g["cy"])])[0]; S = max(self.W, self.H) if self.geo_off else math.sqrt(abs(np.linalg.det(self.M[:2, :2]))) * max(self.src.w, self.src.h); dx, dy = (X - c[0]) / S, (Y - c[1]) / S; a = math.radians(g["rot"]); u, w_ = dx * math.cos(a) + dy * math.sin(a), -dx * math.sin(a) + dy * math.cos(a); f = max(.01, g["feather"] / 100)
            if g["shape"] == "radial": asp = 2 ** (g["aspect"] / 100 * 1.6); r = max(.004, .35 * g["size"] / 100); d = np.sqrt((u / asp) ** 2 + (w_ * asp) ** 2) / r; m = 1 - smooth(1 - f, 1 + f * .6 + .01, d)
            else: q = max(.004, .30 * g["size"] / 100 * (.1 + f)); m = 1 - smooth(-q, q, w_)
            m = cv2.resize(m.astype(np.float32), (v.w, v.h), interpolation=cv2.INTER_LINEAR)
        return 1 - m if g["invert"] else m

    def st_local(self, v, im):
        p = self.p; F = {k: p["finish." + k] for k in ("temp", "tint", "exposure", "contrast")}
        for i, g in enumerate(p["grad.items"]):
            if not g["on"] or not g["blend"]: continue
            m = None
            for side in "ab":
                a = g[side]
                if any(x != P.SIDE0[k] for k, x in a.items() if not k.endswith("_recipe")):
                    m = self.gradmask(v, g) if m is None else m; w = m if side == "a" else 1 - m; q = self.adjust(v, im, a, f"g{i}{side}", self.skymap(v) if g["shape"] == "sky" else None); im = im.copy() if im is not None else im; K.mix(im, q, w, g["blend"] / 100)
        return self.adjust(v, im, F, "fin") if any(F.values()) else im

    def st_sharp(self, v, im):
        p = self.p; a = p["sharp.amount"] / 100
        if not a: return im
        s = p["sharp.radius"] * v.s
        if s < .28: return im
        im = im.copy(); L = K.luma(im); d = L - cv2.GaussianBlur(L, (0, 0), max(.35, s)); n = max(.0025, (self.sigma or (0, 0))[0] * 1.2); d = d * (d * d / (d * d + n * n)); w = self.edgemask(L, p["sharp.masking"], v.s); lim = .16; d = lim * np.tanh(d * a * 2.1 / lim); L2 = L + d * w * np.where(d > 0, .82, 1.); K.relight(im, L, np.clip(L2, 0, 1).astype(np.float32), 1.); return im

    @staticmethod
    def edgemask(L, mk, s=1.):
        if not mk: return np.ones_like(L)
        g = cv2.GaussianBlur(L, (0, 0), max(.6, 1.1 * s)); e = np.hypot(cv2.Sobel(g, cv2.CV_32F, 1, 0), cv2.Sobel(g, cv2.CV_32F, 0, 1)); e = cv2.GaussianBlur(e, (0, 0), max(.8, 2 * s)); t = .004 + (mk / 100) ** 1.6 * .16; return (lin(1., smooth(t * .35, t * 1.4, e), min(1, mk / 30))).astype(np.float32)

    def effects(self, v, im):
        p = self.p; a = p["vig.amount"] / 100; g = p["grain.amount"] / 100
        if a:
            k = 4; w, h = max(2, v.w // k), max(2, v.h // k); X = ((np.arange(w) + .5) * v.w / w / v.s + v.x) / v.W - p["vig.cx"] / 100; Y = ((np.arange(h) + .5) * v.h / h / v.s + v.y) / v.H - (1 - p["vig.cy"] / 100); d = np.sqrt((X[None] * 1.414) ** 2 + (Y[:, None] * 1.414) ** 2); m0 = .25 + .75 * p["vig.mid"] / 100; f = .12 + .9 * p["vig.feather"] / 100; m = cv2.resize(smooth(m0 - f * .5, m0 + f * .5 + .05, d).astype(np.float32), (v.w, v.h), interpolation=cv2.INTER_LINEAR); im = im.copy(); o = im.copy(); q = 2 ** (a * (2.4 if a < 0 else 1.6)); K.lin_gain(o, q, q, q); K.mix(im, o, m)
        if g: im = im.copy(); K.grain(im, self.grainfield(v), g * .85, p["grain.tone"] / 100, int(p["grain.blend"]))
        w = p["frame.width"]
        if w:
            im = im.copy(); m = min(v.W, v.H); b = w / 100 * .14 * m; bb = b * (1 + p["frame.bottom"] / 100 * 2); ln = p["frame.line"] / 100 * .01 * m; X = np.arange(v.w) / v.s + v.x + .5 / v.s; Y = np.arange(v.h) / v.s + v.y + .5 / v.s; dx = np.minimum(X, v.W - X)[None]; dy = np.where(Y < v.H / 2, Y, v.H - Y - (bb - b))[:, None]; d = np.minimum(dx, dy); e = 1 / v.s
            for t, c in ((b + ln, p["frame.line_col"]), (b, p["frame.color"])): K.mix(im, np.broadcast_to(np.float32(hexrgb(c)), im.shape), np.clip((t - d) / e + .5, 0, 1).astype(np.float32)) if t > b or c == p["frame.color"] else None
        return im

    def grainfield(self, v):
        p = self.p; key = (p["grain.size"], p["grain.rough"], p["grain.color"]); c = getattr(self, "_gr", None)
        if not c or c[0] != key:
            r = np.random.default_rng(7); N = 1024; n = r.standard_normal((N, N, 4)).astype(np.float32); s = .45 + 2.4 * (p["grain.size"] / 100) ** 1.5; pad = lambda a, q: cv2.GaussianBlur(cv2.copyMakeBorder(a, 32, 32, 32, 32, cv2.BORDER_WRAP), (0, 0), q)[32:-32, 32:-32]; a = pad(n, s); a /= a.std((0, 1)); b = pad(np.roll(n, 311, 0), s * 2.6); b /= b.std((0, 1)); k = p["grain.rough"] / 100; a = a * (1 - .45 * k) + b * k * .7 + (a * a - 1) * .18 * k; c_ = p["grain.color"] / 100; f = a[..., :3] * c_ + a[..., 3:] * (1 - c_ * .6); c = self._gr = (key, (f / f.std() * .17).astype(np.float32))
        # Korn haengt am Ergebnis-Pixel; feste Bezugsgroesse 24 MP
        z = max(.35, max(v.W, v.H) / 6000) * v.s; N = 1024; f = c[1]; att = 1.
        if z < 1:  # beim Verkleinern mitteln wie das Auge
            f = cv2.GaussianBlur(cv2.copyMakeBorder(f, 16, 16, 16, 16, cv2.BORDER_WRAP), (0, 0), min(5, .5 / z * .7))[16:-16, 16:-16] if z < .8 else f; att = min(1.8, 1 + .25 * (1 / z - 1))
        X = ((np.arange(v.w, dtype=np.float32) + v.x * v.s) / z) % N; Y = ((np.arange(v.h, dtype=np.float32) + v.y * v.s) / z) % N; f = cv2.copyMakeBorder(f, 0, 2, 0, 2, cv2.BORDER_WRAP); return np.ascontiguousarray(cv2.remap(f, np.repeat(X[None], v.h, 0), np.repeat(Y[:, None], v.w, 1), cv2.INTER_LINEAR)) * att

    STAGES = [("base", "st_base", ("spots", "geo", "noise", "faces"), ("edit.invert", "face.contour", "face.portrait", "eyes.enlarge")), ("repair", "st_repair", ("repair",), ()), ("sky", "st_sky", ("skyrep", "skymask"), ()), ("skin", "st_skin", ("skin", "skintone"), ("smart.skin",)), ("tone", "st_tone", ("tone", "light"), ("smart.enhance", "presence.texture", "presence.clarity", "presence.atmosphere")),
              ("levels", "st_levels", ("levels", "curves"), ()), ("color", "st_color", ("color", "skymask"), ("smart.color", "presence.vibrance", "presence.saturation")), ("face", "st_face", ("eyes", "face", "makeup"), ()), ("grade", "st_grade", ("look", "wheels", "sel", "bw"), ()),
              ("local", "st_local", ("grad", "finish"), ()), ("sharp", "st_sharp", ("sharp",), ()), ("blur", "st_blur", ("blur",), ())]
    KEYS = [[k for k in P.DEFAULTS if k.split(".")[0] in secs or k in ex] for _, _, secs, ex in STAGES]

    def render(self, p, v=None, side=None, rect=None, scale=None, ignore_crop=False, stop=None, before=False, cache=True):
        """-> float32 RGB. Ausschnitte erwarten, dass vorher die Gesamtansicht mit denselben Werten lief."""
        self.setup(p, ignore_crop); v = v or self.view(side, scale, rect); q = self.p
        if before:
            keep = self.p; self.p = {**P.DEFAULTS, **{k: x for k, x in q.items() if k.startswith("geo.")}}; r = self.fetch(v); self.p = keep; return r
        im = None; sig = repr((v.w, v.h, ignore_crop, len(self.src.faces or []), self.src.ai_ready(q))); start = 0; use = cache and v.full; sigs = []
        for i, ks in enumerate(self.KEYS): sig = str(hash(sig + json.dumps([q[k] for k in ks]))); sigs.append(sig)
        if use:
            for i in range(len(self.STAGES) - 1, -1, -1):
                c = self.cache.get((v.w > 1000, i))
                if c is not None and c[0] == sigs[i]: im = c[1]; self.maps.update(c[2]); self.stats.update(c[3]); start = i + 1; break
        for i in range(start, len(self.STAGES)):
            im = getattr(self, self.STAGES[i][1])(v, im)
            if im.max() > 1 or im.min() < 0: im = np.clip(im, 0, 1)
            if use: self.cache[(v.w > 1000, i)] = (sigs[i], im, dict(self.maps), dict(self.stats))
            if stop and stop(): return None
        d = q["edit.develop"] / 100
        if d != 1: o = self.fetch(v); im = np.clip(o + (im - o) * d, 0, 1).astype(np.float32)
        return self.effects(v, im)

    def region(self, p, rect, scale, ignore_crop=False):
        """Scharfer Ausschnitt (x, y, w, h in Ergebnis-Pixeln); Gesamtansicht muss vorher gerechnet sein"""
        x, y, w, h = rect; m = MARGIN / scale; x0, y0 = max(0, int(x - m)), max(0, int(y - m)); x1, y1 = min(self.W, x + w + m), min(self.H, y + h + m)
        t = self.render(p, rect=(x0, y0, max(1, round((x1 - x0) * scale)), max(1, round((y1 - y0) * scale))), scale=scale, ignore_crop=ignore_crop)
        a, b = round((x - x0) * scale), round((y - y0) * scale); return np.ascontiguousarray(t[b:b + max(1, round(h * scale)), a:a + max(1, round(w * scale))])

    def tiles(self, p, progress=None, size=1536, ignore_crop=False):
        """Volle Aufloesung in Kacheln (speicherschonend)"""
        full = self.render(p, side=self.FULL, ignore_crop=ignore_crop); W, H = self.W, self.H
        if max(W, H) <= self.FULL: return full
        out = np.empty((H, W, 3), np.float32); n = math.ceil(W / size) * math.ceil(H / size); i = 0
        for y in range(0, H, size):
            for x in range(0, W, size):
                x0, y0, x1, y1 = max(0, x - MARGIN), max(0, y - MARGIN), min(W, x + size + MARGIN), min(H, y + size + MARGIN); t = self.render(p, rect=(x0, y0, x1 - x0, y1 - y0), scale=1., ignore_crop=ignore_crop); w, h = min(size, W - x), min(size, H - y); out[y:y + h, x:x + w] = t[y - y0:y - y0 + h, x - x0:x - x0 + w]; i += 1
                if progress and progress(i / n) is False: return None
        return out


def paint(m, strokes):
    """Pinselstriche {pts, r, soft, flow, add} auf eine Maske in Originallage"""
    h, w = m.shape
    for s in strokes:
        r = max(1., s["r"] * max(w, h)); so = s.get("soft", 50) / 100; q = np.round(np.array(s["pts"], np.float32) * (w, h) * 16).astype(np.int32); t = np.zeros((h, w), np.uint8); core = r * (1 - .5 * so)
        if len(q) == 1: cv2.circle(t, tuple(int(z) for z in q[0]), int(core * 16), 255, -1, cv2.LINE_AA, 4)
        else: cv2.polylines(t, [q.reshape(-1, 1, 2)], False, 255, max(1, int(2 * core)), cv2.LINE_AA, 4)
        t = t.astype(np.float32) / 255; t = cv2.GaussianBlur(t, (0, 0), max(.4, r * so * .35)) if so else t; t *= s.get("flow", 100) / 100; m = m + (1 - m) * t if s.get("add", True) else m * (1 - t)
    return m
