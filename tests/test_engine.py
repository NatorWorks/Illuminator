# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Sascha Pape
import sys, os, tempfile; sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import numpy as np, cv2, copy
from illuminator.engine import io, analyze as A, pipeline as PL, presets as PR, params as P, looks
IMG = sys.argv[1]; bad = 0
def check(n, ok, x=""):
    global bad; bad += not ok
    if not ok or x: print("ok " if ok else "FEHLER", n, x)
s = PL.Source(io.load(IMG + "/astronaut.png")[0]).analyze(); _m = np.zeros((512, 512), np.float32); _m[:200] = cv2.GaussianBlur(np.random.default_rng(0).random((200, 512), np.float32) * .3 + .7, (0, 0), 3); s.sky = (cv2.GaussianBlur(_m, (0, 0), 6), .4); R = PL.Renderer(s); o = R.render(P.defaults()); check("neutral = Original", np.abs(o - s.levels[0] / 65535.).max() < 1e-4)
extra = {"tone.strength": {"tone.exposure": 100}, "tone.face_aware": {"tone.exposure": 100}, "tone.depth_mode": {"tone.depth": 80}, "color.fid_mode": {"color.fidelity": 90}, "color.tint_mode": {"color.tint": 90}, "color.sky_recipe": {"color.sky": 90}, "color.sky_mask": {"color.sky": 90}, "color.greens_recipe": {"color.greens": 90}, "color.browns_recipe": {"color.browns": 90}, "color.filter_type": {"color.filter": 90},
         "sharp.radius": {"sharp.amount": 90}, "sharp.masking": {"sharp.amount": 90}, "noise.ai_power": {"noise.ai": 100}, "noise.hot": {}, "noise.detail": {"noise.luma": 90}, "eyes.catch_style": {"eyes.catch": 100}, "face.portrait": {"skin.smooth": 80}, "face.depth": {"face.light": 60}, "face.feather": {"face.light": 60}, "skin.area": {"skin.smooth": 90}, "skin.strength": {"skin.smooth": 90}, "makeup.tone_col": {"makeup.tone": 90}, "makeup.blush_col": {"makeup.blush": 90}, "makeup.lip_col": {"makeup.lip": 90},
         "look.strength": {"look.id": "herbst"}, "look.contrast": {"look.id": "herbst"}, "look.saturation": {"look.id": "herbst"}, "wheels.balance": {"wheels.data": {"sh": [200, 60, 0], "mid": [0, 0, 0], "hi": [30, 60, 0], "all": [0, 0, 0]}}, "bw.tone_col": {"bw.on": True, "bw.tone": 90}, "repair.size": {"repair.dust": 100}, "blur.pos": {"blur.tilt": 90}, "blur.width": {"blur.tilt": 90}, "blur.rot": {"blur.tilt": 90}, "eyes.red": {}, "edit.develop": {"tone.exposure": 100}}
s.run_ai("std"); low = {}; TINY = ("noise.hot", "noise.ai_power", "eyes.dark", "eyes.red", "color.tint", "color.tint_mode")
for k, sp in P.SPEC.items():
    if sp["t"] == "custom": continue
    ex = dict(extra.get(k, {}))
    if k.startswith("bw.") and k != "bw.on": ex["bw.on"] = True
    if k.startswith("vig.") and k != "vig.amount": ex["vig.amount"] = -70
    if k.startswith("grain.") and k != "grain.amount": ex["grain.amount"] = 70
    if k.startswith("skymask."): ex.update({"color.sky": 100, "color.sky_mask": True})
    if k.startswith("skyrep."): ex["skyrep.id"] = "abend"
    if k.startswith("frame.") and k != "frame.width": ex.update({"frame.width": 40, "frame.line": 40})
    b = R.render({**P.defaults(), **ex}, cache=True)
    vals = [sp["lo"], sp["hi"]] if sp["t"] == "slider" else [q[0] for q in sp["opts"]] if sp["t"] == "option" else [True, False] if sp["t"] == "bool" else ["#3060ff"]
    d = 0
    for v in vals:
        r = R.render({**P.defaults(), **ex, k: v}); check(k + str(v), np.isfinite(r).all() and r.min() >= -1e-3 and r.max() <= 1.001 and r.dtype == np.float32, "" if np.isfinite(r).all() and r.min() >= -1e-3 and r.max() <= 1.001 else f"{r.min()} {r.max()}")
        d = max(d, float(np.abs(r - b).max()) if r.shape == b.shape else 9)
    low[k] = d; lim = .002 if k in TINY else .01; check("Wirkung " + k, d > lim or k in ('eyes.red', 'noise.hot'), "" if d > lim else str(d))
for i, *_ in looks.catalog(): r = R.render({**P.defaults(), "look.id": i, "look.strength": 100}); check("Look " + i, np.isfinite(r).all() and np.abs(r - o).max() > .03)
for sh in ("linear", "radial", "sky"):
    for k, v in P.SIDE0.items():
        if k.endswith("_recipe"): continue
        g = P.new_grad(sh); g["a"] = copy.deepcopy(P.SIDE0); g["b"] = copy.deepcopy(P.SIDE0); g["a"][k] = {"sh": [0, 80, 10], "mid": [0, 0, 0], "hi": [0, 0, 0], "all": [0, 0, 0]} if k == "wheels" else 80; r = R.render({**P.defaults(), "grad.items": [g]}); check(f"Filter {sh} {k}", np.isfinite(r).all() and np.abs(r - o).max() > .01)
from illuminator.engine import ai
rg = np.random.default_rng(4); c = cv2.GaussianBlur(s.levels[0], (0, 0), 1.); nz = np.clip(c + rg.normal(0, 3300, c.shape), 0, 65535).astype(np.uint16); dn = ai.denoise(nz); ps = lambda a: -20 * np.log10(np.sqrt(((a.astype(float) - c) ** 2).mean()) / 65535); check("KI entrauscht", ps(dn) > ps(nz) + 6, f"{ps(nz):.1f} -> {ps(dn):.1f} dB"); check("KI Abbruch", ai.denoise(nz, progress=lambda q: False) is None)
for sh in ((33, 47), (9, 700), (513, 512)): check(f"KI Groesse {sh}", ai.denoise(np.full((*sh, 3), 30000, np.uint16)).shape == (*sh, 3))
cl = s.clone(); cl.run_ai("std"); pa = {**P.defaults(), "noise.ai": 60}; check("KI-Mischung", 0 < np.abs(PL.Renderer(cl).render(pa) - o).max()); k0 = PL.Renderer(s); s.ai = None; q0 = k0.render(pa); check("ohne Ergebnis = Original", np.abs(q0 - o).max() < 1e-4); s.ai = cl.ai; check("Ergebnis wird uebernommen", np.abs(k0.render(pa) - q0).max() > .005)
from illuminator.engine import hot
h = s.levels[0].copy(); rg = np.random.default_rng(6); hy, hx = rg.integers(6, 506, 60), rg.integers(6, 506, 60); h[hy, hx, rg.integers(0, 3, 60)] = 65535; sh = PL.Source(h); b0 = sh.base(0)[0]; b1 = sh.base(60)[0]; er = lambda q: np.abs(q[hy, hx].astype(int) - s.levels[0][hy, hx]).max(1); check("Hotpixel JPG/PNG", (er(b1) < er(b0) * .5).mean() > .55, f"{(er(b1) < er(b0) * .5).mean():.2f} behoben"); pq = s.levels[0].copy(); sq = PL.Source(pq); n_ = (sq.base(50)[0] != pq).any(2).mean(); check("sauberes Foto bleibt", n_ < .002, f"{n_ * 100:.3f} % veraendert")
import rawpy
rw = PL.Source(io.load(IMG + "/a.nef")[0], IMG + "/a.nef"); rw.base(50); check("Hotpixel RAW", rw.hot[1] and rw.hotlv[2] > 5, f"{rw.hotlv[2]} Stellen")
sa = PL.Source(h[:300, :300].copy()); sa.analyze(); sa.run_ai("std", None, 30); pp = {**P.defaults(), "noise.ai": 100, "noise.hot": 30}; r1 = PL.Renderer(sa).render(pp); r2 = PL.Renderer(sa).render({**pp, "noise.hot": 95}); check("KI + Hotpixel", sa.ai_ready(pp) and np.isfinite(r2).all())
# Kachel-Export = Einmal-Berechnung, mit allem eingeschaltet
a, info = io.load(IMG + "/b.cr2"); a = a[:2600, :3400]; big = PL.Source(a).analyze(); R = PL.Renderer(big); g = P.new_grad("linear"); g["a"]["exposure"] = -40; g2 = P.new_grad("radial"); g2["b"]["shadows"] = 50
p = PR.apply(P.defaults(), {**PR.workflow("vivid", "landscape"), "noise.auto": "medium", "geo.angle": 4, "geo.pv": 20, "geo.crop": [.1, .1, .8, .8], "vig.amount": -40, "grain.amount": 30, "grad.items": [g, g2], "tone.diffusion": 30, "look.id": "herbst"}); 
t1 = R.tiles(p, size=700); t2 = R.tiles(p, size=1536); check("Kacheln nahtlos", np.abs(t1 - t2).max() < .02, f"max {np.abs(t1 - t2).max():.4f}")
pv = R.render(p); q = cv2.resize(t2, (pv.shape[1], pv.shape[0]), interpolation=cv2.INTER_AREA); check("Vorschau = Export", np.abs(pv - q).mean() < .02, f"mittlere Abweichung {np.abs(pv - q).mean():.4f}")
# Formate hin und zurueck
from illuminator.engine import kernel as K
im = K.u16_to_f(io.load(IMG + "/astronaut.png")[0]); inf = io.load(IMG + "/aloeL.jpg")[1]; meta = dict(title="Tür & <Test>", creator="Sascha Pape", copyright="© 2026", keywords="a, b", city="Bad Reichenhall")
with tempfile.TemporaryDirectory() as d:
    for f in io.FORMATS:
        for sp in ("srgb", "p3", "adobe", "prophoto"):
            for bits in ((8, 16) if f in ("png", "tif", "jxl") else (8,)):
                if f in ("jxl", "dng") and sp != "srgb": continue
                fn = f"{d}/x.{f}"; io.save(fn, im, f, inf, meta, dict(bits=bits, quality=95, space=sp)); b, i2 = io.load(fn); e = np.abs(b.astype(float) / 65535 - im).mean() if b.shape == im.shape else 9
                check(f"{f} {bits} {sp}", e < (.02 if f != "dng" else .2), f"Fehler {e:.4f}")
                if f == "jpg" and sp == "srgb": check("XMP", b"Bad Reichenhall" in open(fn, "rb").read())
    nz = np.random.default_rng(0).random((700, 900, 3), np.float32)
    for f in io.FORMATS: io.save(f"{d}/n.{f}", nz, f, inf, meta, dict(quality=100)); check("Rauschbild " + f, io.load(f"{d}/n.{f}")[0].shape == nz.shape)
    io.save(d + "/s.jpg", im, "jpg", inf, meta, dict(strip_gps=True, strip_person=True, strip_camera=True)); z = open(d + "/s.jpg", "rb").read(); check("SafeShare", b"Reichenhall" not in z and b"Sascha Pape" not in z.replace(b"", b""))
print("FEHLER:", bad); sys.exit(bad > 0)
