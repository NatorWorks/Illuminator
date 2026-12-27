# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Sascha Pape
"""Lokale Erkennung: Gesichter, Personen, Himmel, Motivart, Ausrichtung, Zuschnitt. Alles auf diesem Rechner."""
import math, os, threading
import numpy as np
import cv2
from . import kernel as K

os.environ.setdefault('OPENCV_LOG_LEVEL', 'ERROR')
try: cv2.setLogLevel(2)
except Exception: pass
D = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data")
_nets = {}; _lock = threading.Lock()
SCENES = {"portrait": ("Porträt", "Portrait"), "group": ("Gruppe", "Group"), "landscape": ("Landschaft", "Landscape"), "sunset": ("Sonnenuntergang", "Sunset"), "night": ("Nacht", "Night"),
          "snow": ("Schnee", "Snow"), "beach": ("Wasser & Strand", "Water & beach"), "forest": ("Wald & Grün", "Forest & green"), "city": ("Architektur", "Architecture"), "animal": ("Tier", "Animal"),
          "food": ("Essen", "Food"), "flower": ("Blume & Makro", "Flower & macro"), "underwater": ("Unterwasser", "Underwater"), "bw": ("Schwarzweiß", "Black & white"), "general": ("Allgemein", "General")}


def _net(n):
    if n not in _nets:
        t = os.path.join(D, n + ".tflite"); _nets[n] = cv2.dnn.readNetFromTFLite(t) if os.path.exists(t) else cv2.dnn.readNet(os.path.join(D, n + ".onnx"))
    return _nets[n]


def faces(rgb8):
    """-> Liste mit Punkten in 0..1 (bezogen auf Breite/Hoehe des Originals)"""
    H, W = rgb8.shape[:2]; res = []
    with _lock:
        for side in (640, 1280):
            s = min(1, side / max(H, W)); im = cv2.resize(rgb8, (max(32, round(W * s)), max(32, round(H * s))), interpolation=cv2.INTER_AREA)
            h, w = im.shape[:2]
            det = cv2.FaceDetectorYN.create(os.path.join(D, "face.onnx"), "", (w, h), 0.72, 0.3, 200)
            _, f = det.detect(cv2.cvtColor(im, cv2.COLOR_RGB2BGR))
            for r in ([] if f is None else f):
                x, y, bw, bh = [float(v) for v in r[:4]]
                if bw < 14: continue
                p = [(float(r[4 + 2 * i]) / w, float(r[5 + 2 * i]) / h) for i in range(5)]
                b = (x / w, y / h, bw / w, bh / h)
                if any(abs(b[0] + b[2] / 2 - q["box"][0] - q["box"][2] / 2) < .5 * max(b[2], q["box"][2]) and abs(b[1] + b[3] / 2 - q["box"][1] - q["box"][3] / 2) < .5 * max(b[3], q["box"][3]) for q in res):
                    continue
                res.append(dict(box=b, eyes=[p[0], p[1]], nose=p[2], mouth=[p[3], p[4]], score=float(r[14])))
            if s >= 1: break
    res.sort(key=lambda f: -f["box"][2] * f["box"][3])
    out = []
    for i, f in enumerate(res):
        if f["box"][2] * W > 28 and i < 40:
            sc = points(rgb8, f)
            if sc < .35 and f["score"] < .88: continue   # zweites Netz bestaetigt das Gesicht
        out.append(f)
    return out


def points(rgb8, f):
    """468 Gesichtspunkte (Augen, Brauen, Lippen, Umriss) ergaenzen -> Sicherheit 0..1"""
    H, W = rgb8.shape[:2]; e = np.array(f["eyes"]) * (W, H); x, y, w, h = np.array(f["box"]) * (W, H, W, H); a = float(np.degrees(np.arctan2(*(e[1] - e[0])[::-1]))); a = a if abs(a) < 90 else a - math.copysign(180, a); c = np.array([x + w / 2, y + h / 2]); s = max(w, h) * 1.5; sc = 0.
    for _ in range(2):   # zweiter Durchgang mit genauerem Ausschnitt
        M = cv2.getRotationMatrix2D((float(c[0]), float(c[1])), a, 192 / s); M[:, 2] += 96 - c; src = rgb8; k = 192 / s
        q = cv2.warpAffine(src, M, (192, 192), flags=cv2.INTER_AREA if k < .5 else cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE).astype(np.float32) / 255
        with _lock: n = _net("face_points"); n.setInput(q.transpose(2, 0, 1)[None].copy()); o = n.forward(n.getUnconnectedOutLayersNames())
        p = [z for z in o if z.size == 1404][0].reshape(468, 3)[:, :2]; v = float([z for z in o if z.size == 1][0].ravel()[0]); sc = 1 / (1 + math.exp(-max(-30, min(30, v)))); pt = (p - M[:, 2]) @ np.linalg.inv(M[:, :2]).T
        if sc < .5: break
        lo, hi = pt.min(0), pt.max(0); c = (lo + hi) / 2; s = float(max(hi - lo)) * 1.5; d = pt[263] - pt[33]; a = float(np.degrees(np.arctan2(d[1], d[0])))
    if sc >= .5:
        f["lm"] = pt / (W, H); f["eyes"] = [tuple(f["lm"][EYES[i]].mean(0)) for i in (0, 1)]; f["mouth"] = [tuple(f["lm"][61]), tuple(f["lm"][291])]
    return sc


EYES = ([33, 7, 163, 144, 145, 153, 154, 155, 133, 173, 157, 158, 159, 160, 161, 246], [263, 249, 390, 373, 374, 380, 381, 382, 362, 398, 384, 385, 386, 387, 388, 466])
BROWS = ([70, 63, 105, 66, 107, 55, 65, 52, 53, 46], [300, 293, 334, 296, 336, 285, 295, 282, 283, 276])
LIPS = [61, 146, 91, 181, 84, 17, 314, 405, 321, 375, 291, 409, 270, 269, 267, 0, 37, 39, 40, 185]
MOUTH = [78, 95, 88, 178, 87, 14, 317, 402, 318, 324, 308, 415, 310, 311, 312, 13, 82, 81, 80, 191]
OVAL = [10, 338, 297, 332, 284, 251, 389, 356, 454, 323, 361, 288, 397, 365, 379, 378, 400, 377, 152, 148, 176, 149, 150, 136, 172, 58, 132, 93, 234, 127, 162, 21, 54, 103, 67, 109]


def manual_face(cx, cy, w, aspect):
    """Von Hand gesetztes Gesicht mit durchschnittlichen Proportionen; aspect = Breite/Hoehe"""
    h = w * aspect * 1.3
    return dict(box=(cx - w / 2, cy - h / 2, w, h), eyes=[(cx - .2 * w, cy - .1 * h), (cx + .2 * w, cy - .1 * h)], nose=(cx, cy + .07 * h), mouth=[(cx - .16 * w, cy + .24 * h), (cx + .16 * w, cy + .24 * h)], score=1.0, manual=True)


def person(rgb8):
    """Personenmaske 0..1 (kleine Aufloesung)"""
    with _lock:
        im = cv2.resize(rgb8, (192, 192), interpolation=cv2.INTER_AREA).astype(np.float32) / 255
        n = _net("person"); n.setInput(((im - .5) / .5).transpose(2, 0, 1)[None].astype(np.float32)); o = n.forward()[0]
    return np.clip(o[1], 0, 1).astype(np.float32)   # das Netz liefert schon Wahrscheinlichkeiten


def sky_ok(rgb8, q, hard):
    """Zweite Stimme gegen Fehlalarme (Waende, dunkle Hintergruende, Wasser): eigenes Netz, bei Zweifel entscheidet das Motiv"""
    with _lock: n = _net("sky2"); n.setInput(np.ascontiguousarray(q).transpose(2, 0, 1)[None].copy()); v = float(n.forward()[0, 0][hard].mean())
    if v > .045: return True
    g = scene(rgb8, [], float(hard.mean()))[1]["nn"]; return g["landscape"] + g["beach"] + g["snow"] + g["city"] > .6


def sky(rgb8):
    """Himmelsmaske: Netz (Mittel aus Bild und Spiegelbild), danach kantentreue Verfeinerung -> float 0..1, max. 1024 px"""
    H, W = rgb8.shape[:2]; q = cv2.resize(rgb8, (384, 384), interpolation=cv2.INTER_AREA).astype(np.float32); q = (q / max(1., q.max()) - np.float32([.485, .456, .406])) / np.float32([.229, .224, .225])
    def two(k):
        r = []
        for f in (q, q[:, ::-1]):
            with _lock: n = _net(k); n.setInput(np.ascontiguousarray(f).transpose(2, 0, 1)[None].copy()); r.append(n.forward()[0, 0].copy())
        return (r[0] + r[1][:, ::-1]) / 2
    m = two("sky")
    if rgb8.mean() < 76:   # Nacht: das zweite Netz kennt Sternenhimmel und Polarlicht besser
        z = two("sky_nacht"); hard = z > .5
        if (m > .5).mean() >= .004 and not sky_ok(rgb8, q, m > .5): m = np.zeros_like(m)
        if hard.mean() >= .004 and sky_ok(rgb8, q, hard): m = np.maximum(m, z)
    frac = float((m > .5).mean())
    if frac < .004: return np.zeros((max(1, H * 384 // max(H, W)), max(1, W * 384 // max(H, W))), np.float32), 0.
    s = min(1, 1024 / max(H, W)); w, h = max(8, round(W * s)), max(8, round(H * s)); big = cv2.resize(rgb8, (w, h), interpolation=cv2.INTER_AREA); m = cv2.resize(m, (w, h), interpolation=cv2.INTER_LINEAR)
    G = K.lab(big.astype(np.float32) / 255); u = np.clip(guided(G[..., 0], m, max(3, max(w, h) // 160), 2e-5), 0, 1) * .5 + np.clip(guided(np.clip(.5 - G[..., 2] * 3, 0, 1), m, max(3, max(w, h) // 160), 2e-5), 0, 1) * .5
    e = np.clip(4 * m * (1 - m) * 1.5 + cv2.morphologyEx((m > .5).astype(np.uint8), cv2.MORPH_GRADIENT, np.ones((5, 5), np.uint8)), 0, 1); m = m * (1 - e) + u * e   # nur am Rand verfeinern
    return np.clip((m - .08) / .84, 0, 1).astype(np.float32), frac


def subject(rgb8):
    """Hauptmotiv (Menschen, Tiere, Gegenstaende) -> Maske 320x320"""
    r = []
    q = cv2.resize(rgb8, (320, 320), interpolation=cv2.INTER_AREA).astype(np.float32); q = (q / max(1., q.max()) - np.float32([.485, .456, .406])) / np.float32([.229, .224, .225])
    for f in (q, q[:, ::-1]):
        with _lock: n = _net("subject"); n.setInput(np.ascontiguousarray(f).transpose(2, 0, 1)[None].copy()); o = n.forward(n.getUnconnectedOutLayersNames()[0]); r.append(o.reshape(320, 320).copy())
    m = (r[0] + r[1][:, ::-1]) / 2; lo, hi = float(m.min()), float(m.max()); return np.clip((m - lo) / max(.25, hi - lo), 0, 1).astype(np.float32)


def guided(I, p, r, eps):
    k = (2 * r + 1, 2 * r + 1); B = lambda a: cv2.boxFilter(a, -1, k, borderType=cv2.BORDER_REFLECT)
    mI, mp = B(I), B(p); a = (B(I * p) - mI * mp) / (B(I * I) - mI * mI + eps); b = mp - a * mI
    return B(a) * I + B(b)


CITY = [483, 497, 663, 668, 698, 832, 888, 821, 839, 425, 873, 437, 449, 718, 540, 580, 582, 624, 743, 727, 877, 829, 920, 919]


def _soft(z): z = np.exp(z - z.max()); return z / z.sum()


NAMES = ["landscape", "snow", "forest", "city", "beach", "animal", "food", "flower", "general"]


def night_sky(rgb8, m):
    """Himmelsmaske -> (Nachthimmel?, Sterne je 10.000 Bildpunkte Himmel). Nachthimmel liegt gemessen unter 62, Taghimmel ueber 100"""
    s = min(1, 900 / max(rgb8.shape[:2])); g8 = cv2.cvtColor(cv2.resize(rgb8, None, fx=s, fy=s, interpolation=cv2.INTER_AREA), cv2.COLOR_RGB2GRAY); M = cv2.erode((cv2.resize(m, g8.shape[::-1]) > .6).astype(np.uint8), np.ones((9, 9))) > 0
    if M.mean() < .12: return False, 0.
    g = g8.astype(np.float32); d = g - cv2.medianBlur(g8, 9); sd = float(np.median(np.abs(d[M]))) * 1.48 + 1
    st = float(((d > max(9., 5 * sd)) & (g >= cv2.dilate(g, np.ones((5, 5)))) & M).sum() / M.sum() * 1e4); h = float(np.median(g[M])); rest = cv2.dilate(M.astype(np.uint8), np.ones((13, 13))) == 0
    if rest.mean() > .15 and np.median(g[rest]) > 85: return False, st   # heller Vordergrund: Tag mit tiefblauem Himmel
    return h < 62 or (st > 15 and h < 90), st


def scene(rgb8, fc=None, sky_frac=None, sky_mask=None):
    """-> (motivart, merkmale)"""
    fc = faces(rgb8) if fc is None else fc
    s = min(1, 256 / max(rgb8.shape[:2])); im = cv2.resize(rgb8, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
    lab = K.lab(im.astype(np.float32) / 255); L = lab[..., 0]; C = np.hypot(lab[..., 1], lab[..., 2]); h = np.degrees(np.arctan2(lab[..., 2], lab[..., 1])) % 360
    q = cv2.resize(rgb8, (224, 224), interpolation=cv2.INTER_AREA).astype(np.float32) / 255; q = (q - np.float32([.485, .456, .406])) / np.float32([.229, .224, .225]); lo, fe = 0, 0
    for z in (q, q[:, ::-1]):
        with _lock: n = _net("scene"); n.setInput(np.ascontiguousarray(z).transpose(2, 0, 1)[None].copy()); o = n.forward(n.getUnconnectedOutLayersNames())
        o = sorted((k.ravel() for k in o), key=len); fe, lo = fe + o[0] / 2, lo + o[1] / 2
    p = _soft(lo); names = NAMES; r1 = _soft(fe); g = dict(zip(names, r1)); S = lambda *i: float(sum(p[list(i)])); city = S(*CITY)
    g2 = dict(animal=float(p[:398].sum()), food=float(p[924:970].sum()) + S(987, 998), flower=S(985, 986), general=0.); g2["general"] = max(0., 1 - sum(g2.values()) - S(970, 972, 974, 975, 976, 977, 978, 979, 980) - city)
    for k, w in (("animal", 1.), ("food", 1.), ("flower", 1.), ("general", .6)): g[k] = float(g[k]) * .85 + g2[k] * .15 * w
    g["flower"] += S(991, 992, 738, 883) * .3; g["underwater"] = S(973) + float(p[107:109].sum()); g = {k: float(v) for k, v in g.items()}; top = max(names, key=lambda k: g[k])
    f = dict(green=float(((h > 100) & (h < 165) & (C > .045)).mean()), warm=float(((h > 15) & (h < 100) & (C > .07)).mean()), bright=float(np.median(L)), dark=float((L < .28).mean()),
             chroma=float(C.mean()), white=float(((L > .86) & (C < .03)).mean()), sky=sky_frac if sky_frac is not None else 0., faces=len(fc), nn=g)
    big = [q for q in fc if q["box"][2] * q["box"][3] > .004]
    ns, st = night_sky(rgb8, sky_mask) if sky_mask is not None and f["sky"] > .15 else (False, 0.); f["stars"] = st
    if f["chroma"] < .006 and not (ns and st > 5): r = "bw"
    elif len(big) >= 3: r = "group"
    elif fc and (fc[0]["box"][2] * fc[0]["box"][3] > .012): r = "portrait"
    elif ns and (st > 3 or top not in ("animal", "food", "flower")): r = "night"
    elif g["underwater"] > .35: r = "underwater"
    elif f["dark"] > .62 and f["bright"] < .27 and top not in ("animal", "food", "flower"): r = "night"
    elif f["warm"] > .33 and f["sky"] > .25 and top not in ("animal", "food", "flower"): r = "sunset"
    elif top == "general" and f["green"] > .45: r = "forest"
    elif top == "general" and f["sky"] > .35: r = "landscape"
    elif top == "snow" and f["white"] + f["bright"] < .75: r = "landscape"
    else: r = top
    return r, f


def auto_level(rgb8):
    """Neigungswinkel aus langen, fast waagerechten oder senkrechten Linien"""
    s = min(1, 1000 / max(rgb8.shape[:2])); g = cv2.cvtColor(cv2.resize(rgb8, None, fx=s, fy=s, interpolation=cv2.INTER_AREA), cv2.COLOR_RGB2GRAY)
    e = cv2.Canny(cv2.GaussianBlur(g, (0, 0), 1.2), 40, 120); m = max(g.shape)
    ln = cv2.HoughLinesP(e, 1, np.pi / 720, 60, minLineLength=m * .09, maxLineGap=m * .012)
    if ln is None: return None
    d = ln.reshape(-1, 4).astype(np.float32); a = np.degrees(np.arctan2(d[:, 3] - d[:, 1], d[:, 2] - d[:, 0])); l = np.hypot(d[:, 2] - d[:, 0], d[:, 3] - d[:, 1])
    a = (a + 45) % 90 - 45; k = np.abs(a) < 12
    if l[k].sum() < m * .35: return None
    a, l = a[k], l[k] ** 1.5; grid = np.arange(-12, 12.01, .1); sc = (np.exp(-((grid[:, None] - a) / .5) ** 2) * l).sum(1); t = grid[sc.argmax()]
    w = np.exp(-((a - t) / .5) ** 2) * l
    return float((a * w).sum() / w.sum()) if sc.max() > .22 * l.sum() else None


def auto_crop(rgb8, fc, ratio=None):
    """Vorschlaege [(x,y,w,h), de, en] aus Auffaelligkeit, Gesichtern und Bildregeln"""
    H, W = rgb8.shape[:2]; s = 160 / max(H, W); im = cv2.resize(rgb8, None, fx=s, fy=s, interpolation=cv2.INTER_AREA); lab = K.lab(im.astype(np.float32) / 255); h, w = lab.shape[:2]
    sal = np.zeros((h, w), np.float32)
    for sg in (3, 7, 15):
        for c, wt in ((0, 1.), (1, 2.), (2, 2.)): sal += wt * np.abs(cv2.GaussianBlur(lab[..., c], (0, 0), 1) - cv2.GaussianBlur(lab[..., c], (0, 0), sg))
    sal = cv2.GaussianBlur(sal, (0, 0), 3); sal = np.clip(sal - np.percentile(sal, 55), 0, None)
    for q in fc:
        x, y, bw, bh = q["box"]; cv2.ellipse(sal, (int((x + bw / 2) * w), int((y + bh * .8) * h)), (max(1, int(bw * w * .9)), max(1, int(bh * h * 1.3))), 0, 0, 360, float(sal.max() * 1.6 + 1e-3), -1)
    I = cv2.integral(sal); tot = I[-1, -1] + 1e-6; sm = lambda x0, y0, x1, y1: I[y1, x1] - I[y0, x1] - I[y1, x0] + I[y0, x0]
    yy, xx = np.mgrid[0:h, 0:w]; cx, cy = float((sal * xx).sum() / tot), float((sal * yy).sum() / tot); out = []
    ideas = [("Drittelregel", "Rule of thirds", None, (.33, .67)), ("Motiv mittig", "Centred subject", None, (.5,)), ("Eng am Motiv", "Tight on subject", None, (.4, .5, .6)),
             ("Quadrat", "Square", 1.0, (.4, .5, .6)), ("Breitbild 16:9", "Widescreen 16:9", 16 / 9, (.4, .5, .6)), ("Hochformat 4:5", "Portrait 4:5", .8, (.4, .5, .6))]
    for n, (de, en, rt, px) in enumerate(ideas):
        rt = ratio or rt or w / h; best = None
        for z in ((.55, .65) if n == 2 else (.75, .85, .95) if n < 2 else (.8, .9, 1.)):
            cw = w * z if rt >= w / h else h * z * rt; ch = cw / rt; cw, ch = int(min(w, cw)), int(min(h, ch))
            for x0 in np.unique(np.linspace(0, w - cw, 9).astype(int)):
                for y0 in np.unique(np.linspace(0, h - ch, 9).astype(int)):
                    v = sm(x0, y0, x0 + cw, y0 + ch) / tot
                    fx, fy = (cx - x0) / cw, (cy - y0) / ch
                    comp = min(abs(fx - t) for t in px) + .7 * min(abs(fy - t) for t in (.36, .5, .62))
                    cut = sum(1 for q in fc if not (x0 <= q["box"][0] * w and (q["box"][0] + q["box"][2]) * w <= x0 + cw and y0 <= q["box"][1] * h - q["box"][3] * h * .15 and (q["box"][1] + q["box"][3]) * h <= y0 + ch))
                    sc = v - .55 * comp - .8 * cut + .12 * cw * ch / (w * h)
                    if best is None or sc > best[0]: best = (sc, x0 / w, y0 / h, cw / w, ch / h)
        if best and not any(max(abs(best[i + 1] - q[0][i]) for i in range(4)) < .03 for q in out): out.append((tuple(float(v) for v in best[1:]), de, en, best[0]))
    return [q[:3] for q in sorted(out, key=lambda q: -q[3])]


def sharpness(rgb8, fc=()):
    """0..100: Schaerfe der schaerfsten Bereiche (bei Gesichtern: Augenpartie)"""
    g = cv2.cvtColor(rgb8, cv2.COLOR_RGB2GRAY).astype(np.float32); H, W = g.shape
    if fc:
        x, y, w, h = fc[0]["box"]; c = g[max(0, int(y * H)):int((y + h * .6) * H), max(0, int(x * W)):int((x + w) * W)]
        if c.size > 900: g = c
    l = np.abs(cv2.Laplacian(cv2.GaussianBlur(g, (0, 0), .7), cv2.CV_32F)); t = max(8, min(g.shape) // 12); b = cv2.blur(l, (t, t)); v = np.percentile(b, 97)
    return int(np.clip(100 * (1 - np.exp(-v / 9)), 0, 100))


def noise_sigma(u16):
    """Rauschen aus der Feinstruktur ruhiger Bereiche (voller Aufloesung), Helligkeit und Farbe"""
    H, W = u16.shape[:2]; r = []
    for fy in (.2, .5, .8):
        for fx in (.2, .5, .8):
            y, x = int(fy * H), int(fx * W); t = u16[max(0, y - 96):y + 96, max(0, x - 96):x + 96]
            if min(t.shape[:2]) < 32: continue
            c = K.ycc(K.u16_to_f(t)); k = np.float32([[1, -2, 1], [-2, 4, -2], [1, -2, 1]]) / 6
            r.append([np.median(np.abs(cv2.filter2D(c[..., i], -1, k))) / .6745 for i in range(3)])
    if not r: return 0., 0.
    r = np.sort(np.array(r), 0); q = r[:max(1, len(r) // 2)].mean(0); return float(q[0]), float(max(q[1:]))
