# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Sascha Pape
"""Eigene Farblooks (rechnerisch erzeugt) und .cube-Tabellen."""
import json, os
from functools import lru_cache
import numpy as np
from . import kernel as K

# name: (gruppe, de, en, {kontrast, saettigung, schwarz_anheben, gamma, tiefen(rgb), lichter(rgb), farbtonkarte, matt})
_L = {}


def _add(i, grp, de, en, **k):
    _L[i] = (grp, de, en, k)


GROUPS = [("land", "Landschaft", "Landscape"), ("port", "Porträt", "Portrait"), ("film", "Analog", "Analog"), ("cine", "Kino", "Cinema"), ("season", "Jahreszeiten", "Seasons"), ("dia", "Diafilm", "Slide film"), ("neg", "Negativfilm", "Negative film"), ("instant", "Sofortbild", "Instant film"), ("fx", "Effekte", "Effects"), ("bw", "Schwarzweiß", "Black & white"), ("own", "Eigene", "Custom")]
_add("alpen", "land", "Alpenglühen", "Alpenglow", c=.25, s=.15, sh=(-.01, 0, .035), hi=(.05, .012, -.02), hue={30: (0, 1.25, 0), 250: (0, 1.1, -.02)})
_add("koenigssee", "land", "Königssee", "Emerald Lake", c=.2, s=.1, sh=(-.02, .015, .02), hi=(-.005, .01, .0), hue={200: (-12, 1.35, -.02), 140: (8, 1.1, -.02)})
_add("almwiese", "land", "Almwiese", "Mountain Meadow", c=.15, s=.12, hi=(.015, .012, -.02), hue={130: (-6, 1.3, .01), 100: (0, 1.15, .01)})
_add("weitblick", "land", "Weitblick", "Clear View", c=.35, s=.05, sh=(-.01, -.003, .012), hue={250: (0, 1.3, -.05)})
_add("nebelwald", "land", "Nebelwald", "Misty Forest", c=-.12, s=-.22, lift=.05, sh=(-.012, .01, .012), hue={135: (14, .8, -.02)})
_add("goldstunde", "land", "Goldene Stunde", "Golden Hour", c=.12, s=.08, sh=(.01, 0, -.01), hi=(.055, .025, -.05))
_add("sanft", "port", "Sanfte Haut", "Soft Skin", c=-.08, s=-.05, g=1.06, lift=.02, hi=(.018, .008, 0), hue={50: (2, .95, .015)})
_add("honig", "port", "Honig", "Honey", c=.06, s=.02, hi=(.035, .018, -.025), sh=(.012, 0, -.01))
_add("porzellan", "port", "Porzellan", "Porcelain", c=.02, s=-.18, g=1.1, hi=(0, .004, .014), hue={50: (0, .8, .02)})
_add("magazin", "port", "Magazin", "Magazine", c=.25, s=-.12, sh=(-.008, 0, .018))
_add("pastell", "port", "Pastell", "Pastel", c=-.2, s=-.12, g=1.14, lift=.05, hi=(.012, 0, .012))
_add("matt77", "film", "Matt 77", "Matte 77", c=-.05, s=-.12, lift=.075, sh=(.012, 0, .02), hi=(.03, .02, -.03))
_add("dia", "film", "Diafilm", "Slide Film", c=.38, s=.28, sh=(-.004, 0, .012), hue={250: (4, 1.15, -.03), 142: (0, 1.12, -.02)})
_add("negativ", "film", "Farbnegativ", "Color Negative", c=.05, s=-.02, lift=.03, sh=(-.012, .012, .01), hi=(.03, .014, -.012), hue={50: (-2, 1.03, .01)})
_add("kreuz", "film", "Crossentwicklung", "Cross Process", c=.35, s=.12, sh=(-.03, .012, .06), hi=(.03, .05, -.06))
_add("polaroid", "film", "Sofortbild", "Instant", c=-.1, s=-.15, lift=.09, sh=(.0, .012, .03), hi=(.035, .025, -.04))
_add("verblasst", "film", "Verblasst", "Faded", c=-.22, s=-.35, lift=.1, hi=(.02, .01, -.02))
_add("tealorange", "cine", "Petrol & Orange", "Teal & Orange", c=.2, s=.03, sh=(-.05, .012, .045), hi=(.05, .012, -.045), hue={50: (0, 1.2, 0), 142: (22, .7, 0)})
_add("nachtblau", "cine", "Nachtblau", "Night Blue", c=.15, s=-.2, g=.92, sh=(-.025, -.004, .05), hi=(-.012, .0, .02))
_add("bleach", "cine", "Silberbad", "Bleach Bypass", c=.45, s=-.5)
_add("neon", "cine", "Neon", "Neon", c=.22, s=.25, sh=(.02, -.025, .06), hi=(.015, -.01, .02), hue={195: (0, 1.3, 0), 330: (0, 1.3, 0)})
_add("wueste", "cine", "Wüste", "Desert", c=.15, s=-.08, sh=(.022, .004, -.016), hi=(.045, .025, -.035), hue={250: (-30, .6, 0)})
_add("fruehling", "season", "Frühling", "Spring", c=.03, s=.1, g=1.08, hi=(.01, .014, 0), hue={135: (-6, 1.2, .025), 345: (0, 1.15, .01)})
_add("sommer", "season", "Sommer", "Summer", c=.18, s=.18, hi=(.03, .018, -.025), hue={235: (-6, 1.2, -.01)})
_add("herbst", "season", "Herbst", "Autumn", c=.15, s=.06, sh=(.012, 0, -.01), hi=(.02, .006, -.018), hue={125: (-52, 1.12, .0), 60: (-6, 1.3, 0)})
_add("winter", "season", "Winter", "Winter", c=.12, s=-.28, g=1.06, sh=(-.014, 0, .03), hi=(-.012, .002, .02))
_add("swklar", "bw", "SW Klar", "B&W Clean", c=.15, bw=(.3, .55, .15))
_add("swdrama", "bw", "SW Dramatisch", "B&W Dramatic", c=.6, bw=(.62, .38, 0), g=.94)
_add("swweich", "bw", "SW Weich", "B&W Soft", c=-.12, bw=(.4, .45, .15), lift=.05, g=1.08)
_add("swsepia", "bw", "Sepia", "Sepia", c=.05, bw=(.35, .5, .15), sh=(.035, .008, -.03), hi=(.025, .008, -.045))
_add("swselen", "bw", "Selen", "Selenium", c=.25, bw=(.35, .5, .15), sh=(.018, -.008, .02))

user_dir = None


@lru_cache(1)
def _extra():
    """Mitgelieferte freie Looks (Urheber siehe LIZENZEN.txt)"""
    with np.load(os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "looks.npz")) as z: return z["luts"], json.loads(str(z["meta"]))


def _own_copy(path, names):
    """Bereits eingebauter Look, der frueher als Datei geladen wurde"""
    if os.path.basename(path)[:-5] not in names: return False
    try:
        with open(path, encoding="utf-8", errors="replace") as f: h = f.read(300)
        return "cyangraphics/clut" in h or "slaycamera/luts" in h
    except OSError: return False


def add_cube(path):
    """Eigene .cube-Datei pruefen und uebernehmen; gleiche Namen werden nummeriert statt ersetzt -> Kennung"""
    load_cube(path); os.makedirs(user_dir, exist_ok=True); b = os.path.splitext(os.path.basename(path))[0]; n = b; i = 2
    with open(path, "rb") as f: d = f.read()
    while os.path.exists(os.path.join(user_dir, n + ".cube")):
        with open(os.path.join(user_dir, n + ".cube"), "rb") as f:
            if f.read() == d: return "cube:" + n + ".cube"
        n = f"{b} {i}"; i += 1
    with open(os.path.join(user_dir, n + ".cube"), "wb") as f: f.write(d)
    lut.cache_clear(); return "cube:" + n + ".cube"


N = 33


def _grid(n=N):
    a = np.linspace(0, 1, n, dtype=np.float32)
    b, g, r = np.meshgrid(a, a, a, indexing="ij")
    return np.stack([r, g, b], -1).copy()


def hue_table(d, width=26.0):
    """d: {farbwinkel: (drehung_grad, saettigung, helligkeit)}"""
    h = np.arange(361, dtype=np.float32); t = np.zeros((361, 3), np.float32); t[:, 1] = 1
    for c, (dh, sm, dl) in d.items():
        dist = np.abs((h - c + 180) % 360 - 180); w = np.exp(-(dist / width) ** 2)
        t[:, 0] += w * np.deg2rad(dh); t[:, 1] *= 1 + (sm - 1) * w; t[:, 2] += w * dl
    return t


@lru_cache(64)
def lut(i):
    if i.startswith("cube:"):
        try: return load_cube(os.path.join(user_dir or "", os.path.basename(i[5:])))
        except (OSError, ValueError): return None   # geloeschte oder beschaedigte Datei: Foto ohne Look zeigen
    if i.startswith("x:"):
        m = [k for k, q in enumerate(_extra()[1]) if q[0] == i]
        return _extra()[0][m[0]].astype(np.float32) / 65535 if m else None
    if i not in _L:
        return None
    k = _L[i][3]
    a = _grid().reshape(1, -1, 3)
    if "bw" in k:
        y = np.clip(a @ np.float32(k["bw"]), 0, 1); a = np.repeat(y[..., None], 3, -1).copy()
    if k.get("hue"):
        K.hue(a, hue_table(k["hue"]))
    if k.get("s"):
        K.hue(a, None, vib=k["s"] * .6, sat=k["s"] * .55)
    L = K.luma(a)
    L2 = np.clip(L, 0, 1) ** (1 / k.get("g", 1.0)); L2 = L2 - k.get("c", 0) * .13 * np.sin(2 * np.pi * L2)
    lift = k.get("lift", 0); L2 = lift + L2 * (1 - lift * 1.25)
    K.relight(a, L, L2, .8)
    y = K.luma(a)[..., None]
    a = a + np.float32(k.get("sh", (0, 0, 0))) * (1 - y) ** 2 * np.minimum(1, y * 6 + .25) * 1.6 + np.float32(k.get("hi", (0, 0, 0))) * y * np.minimum(1, (1 - y) * 5) * 1.5
    return np.clip(a, 0, 1).reshape(N, N, N, 3).astype(np.float32)


def load_cube(path):
    """Liest 3D- und 1D-Tabellen im .cube-Format."""
    size, one, vals, lo, hi = None, False, [], np.zeros(3), np.ones(3)
    with open(path, encoding="utf-8", errors="replace") as f:
        for ln in f:
            w = ln.split("#")[0].split()
            if not w:
                continue
            u = w[0].upper()
            if u == "LUT_3D_SIZE":
                size = int(w[1])
            elif u == "LUT_1D_SIZE":
                size, one = int(w[1]), True
            elif u == "DOMAIN_MIN":
                lo = np.array(w[1:4], float)
            elif u == "DOMAIN_MAX":
                hi = np.array(w[1:4], float)
            elif u[0] in "0123456789-.+":
                if len(vals) > 129 ** 3:
                    raise ValueError("LUT zu gross")
                vals.append([float(v) for v in w[:3]])
    v = np.array(vals, np.float32)
    if not size or size < 2 or v.shape != ((size, 3) if one else (size ** 3, 3)):
        raise ValueError("Keine gültige .cube-Datei")
    g = _grid()
    if one:
        xs = [np.linspace(lo[c], hi[c], size) for c in range(3)]
        return np.stack([np.interp(g[..., c], xs[c], v[:, c]) for c in range(3)], -1).astype(np.float32)
    v = v.reshape(size, size, size, 3)
    if np.any(lo != 0) or np.any(hi != 1):
        q = ((g - lo) / (hi - lo)).astype(np.float32).reshape(1, -1, 3).copy(); K.lut3d(q, v); return q.reshape(N, N, N, 3)
    return v


def catalog():
    r = [(i, v[0], v[1], v[2]) for i, v in _L.items()] + [tuple(q) for q in _extra()[1]]; names = {q[2] for q in _extra()[1]}
    if user_dir and os.path.isdir(user_dir):
        for f in sorted(os.listdir(user_dir)):
            if f.lower().endswith(".cube") and not _own_copy(os.path.join(user_dir, f), names):
                r.append(("cube:" + f, "own", f[:-5], f[:-5]))
    return r
