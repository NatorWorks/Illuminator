# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Sascha Pape
"""Hintergrundarbeit: Laden, Vorschau, Look-Bilder, Export"""
import copy, os, threading, traceback
import numpy as np
from PySide6.QtCore import QObject, QThread, Signal
from PySide6.QtGui import QImage
from ..engine import analyze as A, io, kernel as K, params as P, pipeline as PL, presets as PR


def qimg(a8):
    a8 = np.ascontiguousarray(a8); return QImage(a8.data, a8.shape[1], a8.shape[0], a8.shape[1] * 3, QImage.Format.Format_RGB888).copy()


class RenderThread(QThread):
    """Rechnet immer nur den neuesten Auftrag"""
    ready = Signal(object); failed = Signal(str); busy = Signal(bool)

    def __init__(self): super().__init__(); self.cv = threading.Condition(); self.job = None; self.quit_ = False; self.loupe = None

    def ask(self, **job):
        with self.cv: self.job = job; self.cv.notify()

    def ask_loupe(self, **job):
        with self.cv: self.loupe = job; self.cv.notify()

    def stop(self):
        with self.cv: self.quit_ = True; self.cv.notify()
        self.wait(5000)

    def run(self):
        last = None
        while True:
            with self.cv:
                while not (self.job or self.loupe or self.quit_): self.cv.wait()
                if self.quit_: return
                j, self.job = self.job, None; lo, self.loupe = self.loupe, None
            try:
                if j:
                    self.busy.emit(True); R = j["R"]; stop = lambda: self.job is not None or self.quit_
                    im = R.render(j["p"], side=j["side"], ignore_crop=j["nocrop"], stop=stop)
                    if im is None: continue
                    a = K.to_u8(im); out = dict(id=j["id"], rgb=a, W=R.W, H=R.H, frame=R.frame, M=R.M, Mi=R.Mi, faces=R.faces, tag=j["tag"])
                    if j.get("before"): out["before"] = K.to_u8(PL.Renderer(j["src"]).render(j["cmp"] or j["p"], side=j["side"], ignore_crop=j["nocrop"], before=j["cmp"] is None))
                    if j.get("focus"): out["focus"] = PL.Renderer.edgemask(K.luma(im), 45, 1.)
                    if j.get("sky"): out["sky"] = R.skymap(R.view(j["side"]))
                    self.ready.emit(out); last = j
                    if j.get("roi") and not stop():
                        r, sc = j["roi"]; x, y, w, h = r; x, y = max(0, int(x)), max(0, int(y)); w, h = min(R.W - x, int(w)), min(R.H - y, int(h))
                        if w > 4 and h > 4:
                            t = R.region(j["p"], (x, y, w, h), sc, j["nocrop"]); o2 = dict(id=j["id"], roi=(x, y, w, h), rgb=K.to_u8(t), tag=j["tag"])
                            if j.get("focus"): o2["focus"] = PL.Renderer.edgemask(K.luma(t), 45, sc)
                            self.ready.emit(o2)
                    self.busy.emit(False)
                if lo and last and last["R"] is lo["R"] and not self.job:
                    R = lo["R"]; R.render(last["p"], side=last["side"], ignore_crop=last["nocrop"]); n = lo["n"]; x, y = (int(min(max(0, c - n // 2), max(0, m - n))) for c, m in ((lo["x"], R.W), (lo["y"], R.H))); t = R.region(last["p"], (x, y, min(n, R.W), min(n, R.H)), 1., last["nocrop"]); self.ready.emit(dict(id=lo["id"], loupe=K.to_u8(t)))
            except Exception as e: traceback.print_exc(); self.busy.emit(False); self.failed.emit(f"{type(e).__name__}: {e}")


class Loader(QThread):
    done = Signal(object); failed = Signal(str, str)

    def __init__(self, path, parent=None): super().__init__(parent); self.path = path

    def run(self):
        try:
            a, info = io.load(self.path)
            if min(a.shape[:2]) < 8: raise ValueError("Bild zu klein")
            s = PL.Source(a, self.path if info["raw"] else None).analyze(); sky = s.get_sky()[1]; sc, feat = A.scene(s.rgb8, s.faces, *s.get_sky()[1::-1]); self.done.emit(dict(path=self.path, src=s, info=info, scene=sc, feat=feat, sharp=A.sharpness(s.rgb8, s.faces)))
        except Exception as e: traceback.print_exc(); self.failed.emit(self.path, str(e) or type(e).__name__)


class ThumbThread(QThread):
    ready = Signal(str, object)

    def __init__(self): super().__init__(); self.cv = threading.Condition(); self.q = []; self.quit_ = False
    def add(self, paths):
        with self.cv: self.q += paths; self.cv.notify()
    def clear(self):
        with self.cv: self.q = []
    def stop(self):
        with self.cv: self.quit_ = True; self.cv.notify()
        self.wait(5000)

    def run(self):
        while True:
            with self.cv:
                while not self.q and not self.quit_: self.cv.wait()
                if self.quit_: return
                p = self.q.pop(0)
            try: self.ready.emit(p, qimg(io.thumb(p, 320)))
            except Exception: self.ready.emit(p, None)


class AiThread(QThread):
    """KI-Entrauschung fuer das offene Foto"""
    step = Signal(float); done = Signal(object, object, str)

    def __init__(self, src, key, sens, parent=None): super().__init__(parent); self.src, self.power, self.sens, self.go = src, key, sens, True

    def run(self):
        try: ok = self.src.run_ai(self.power[0], lambda q: (self.step.emit(q), self.go)[1], self.sens); self.done.emit(self.src if ok else None, self.power, "")
        except Exception as e: traceback.print_exc(); self.done.emit(None, self.power, str(e) or type(e).__name__)


class LookThread(QThread):
    """Kleine Vorschau je Look oder Arbeitsweise"""
    ready = Signal(int, str, object)

    def __init__(self, gen, src, sets, parent=None): super().__init__(parent); self.gen, self.src, self.sets, self.go = gen, src, sets, True

    def run(self):
        try:
            c = PL.Source(self.src.small(300)); c.faces, c.sigma = self.src.faces, self.src.sigma; c.sky, c.person = self.src.sky, self.src.person; R = PL.Renderer(c)
            for k, p in self.sets:
                if not self.go: return
                self.ready.emit(self.gen, k, qimg(K.to_u8(R.render(p, side=200))))
        except Exception: traceback.print_exc()


def watermark(rgb, w):
    """Text oder Logo auf uint8-Bild; w: text, logo, size, opacity, pos, color"""
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter
    q = qimg(rgb).convertToFormat(QImage.Format.Format_RGBA8888_Premultiplied); W, H = q.width(), q.height(); m = min(W, H); pad = m * .03; pt = QPainter(q); pt.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform); pt.setOpacity(w.get("opacity", 60) / 100)

    def place(bw, bh): v, h = w.get("pos", "br"); return QRectF({"l": pad, "c": (W - bw) / 2, "r": W - bw - pad}[h], {"t": pad, "m": (H - bh) / 2, "b": H - bh - pad}[v], bw, bh)
    if w.get("logo") and os.path.exists(w["logo"]):
        l = QImage(w["logo"])
        if not l.isNull(): k = m * w.get("size", 20) / 100; pt.drawImage(place(k * l.width() / max(l.width(), l.height()), k * l.height() / max(l.width(), l.height())), l)
    if w.get("text"):
        f = QFont(w.get("font") or "Sans"); f.setPixelSize(max(6, int(m * w.get("size", 20) / 100 * .18))); fm = QFontMetricsF(f); r = place(fm.horizontalAdvance(w["text"]) + 2, fm.height()); pt.setFont(f); pt.setPen(QColor(0, 0, 0, 130)); o = max(1, f.pixelSize() * .05); pt.drawText(r.translated(o, o), Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextDontClip, w["text"]); pt.setPen(QColor(w.get("color", "#ffffff"))); pt.drawText(r, Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextDontClip, w["text"])
    pt.end(); q = q.convertToFormat(QImage.Format.Format_RGB888); return np.frombuffer(q.constBits(), np.uint8).reshape(q.height(), q.bytesPerLine())[:, :W * 3].reshape(H, W, 3).copy()


def finish(im, o):
    """Groesse, Ausgabeschaerfe, Wasserzeichen"""
    import cv2
    h, w = im.shape[:2]; mode, v = o.get("size_mode", "orig"), o.get("size", 2048); k = {"orig": 1., "long": v / max(h, w), "short": v / min(h, w), "width": v / w, "height": v / h, "pct": v / 100, "mp": (v * 1e6 / (h * w)) ** .5}[mode]
    if o.get("no_enlarge", True): k = min(1., k)
    if abs(k - 1) > 1e-4: im = np.clip(cv2.resize(im, (max(1, round(w * k)), max(1, round(h * k))), interpolation=cv2.INTER_AREA if k < 1 else {"lanczos": cv2.INTER_LANCZOS4, "cubic": cv2.INTER_CUBIC, "linear": cv2.INTER_LINEAR}[o.get("interp", "lanczos")]), 0, 1)
    s = {"none": 0, "low": .3, "std": .6, "high": 1.}[o.get("out_sharp", "none")]
    if s: im = im.copy(); L = K.luma(im); d = L - cv2.GaussianBlur(L, (0, 0), .7 if k <= 1 else .7 * k); K.relight(im, L, np.clip(L + d * s, 0, 1).astype(np.float32))
    wm = o.get("wm")
    if wm and wm.get("on") and (wm.get("text") or wm.get("logo")):
        a = K.to_u8(im); b = watermark(a, wm); d = (b.astype(np.int16) - a).astype(np.float32) / 255
        im = np.where(np.abs(d) > 1.5 / 255, im + d, im).astype(np.float32); im = np.clip(im, 0, 1)
    return np.ascontiguousarray(im)


def outname(path, o, n, ext):
    from datetime import datetime
    b = os.path.splitext(os.path.basename(path))[0]; t = o.get("name") or "{name}_illuminator"; s = t.replace("{name}", b).replace("{nr}", f"{n:03d}").replace("{datum}", datetime.now().strftime("%Y-%m-%d")).replace("{date}", datetime.now().strftime("%Y-%m-%d")); s = "".join("_" if c in '/\\:*?"<>|\0' else c for c in s).strip() or b
    d = o.get("folder") or os.path.join(os.path.dirname(path), "Illuminator"); os.makedirs(d, exist_ok=True); f = os.path.join(d, s + "." + ext); i = 2
    while os.path.exists(f) and (not o.get("overwrite") or os.path.abspath(f) == os.path.abspath(path)): f = os.path.join(d, f"{s}-{i}.{ext}"); i += 1
    return f


def export_one(job, o, n, progress=None, target=None):
    """job: path, params|None (Automatik), meta, rating, src?, info?"""
    if job.get("src"): s, info = job["src"].clone(), job["info"]
    else: a, info = io.load(job["path"]); s = PL.Source(a, job["path"] if info["raw"] else None).analyze()
    p = job.get("params")
    if p is None: p = PR.apply(P.defaults(), PR.workflow(job.get("auto") or "natural", A.scene(s.rgb8, s.faces, *s.get_sky()[1::-1])[0]))
    if job.get("hot"): p["noise.hot"] = float(job["hot"])
    if job.get("ki"): p["noise.ai"] = float(job["ki"])
    if p["noise.ai"] > 0 and "noise" not in p["edit.disabled"] and not s.ai_ready(p):
        if not s.run_ai(p["noise.ai_power"], (lambda q: progress(q * .7)) if progress else None, p["noise.hot"]): return None
        im = PL.Renderer(s).tiles(p, (lambda q: progress(.7 + q * .3)) if progress else None)
    else: im = PL.Renderer(s).tiles(p, progress)
    if im is None: return None
    im = finish(im, o); f = target or outname(job["path"], o, n, o["fmt"]); io.save(f, im, o["fmt"], info, job.get("meta"), {**o, "rating": job.get("rating", 0)}); return f


class Exporter(QThread):
    step = Signal(int, float, str); done = Signal(list, list)

    def __init__(self, jobs, opt, parent=None): super().__init__(parent); self.jobs, self.o, self.go = jobs, opt, True

    def run(self):
        ok, bad = [], []
        for i, j in enumerate(self.jobs):
            if not self.go: break
            self.step.emit(i, 0., os.path.basename(j["path"]))
            try:
                f = export_one(j, self.o, i + 1, lambda q: (self.step.emit(i, q, os.path.basename(j["path"])), self.go)[1])
                if f: ok.append(f)
            except Exception as e: traceback.print_exc(); bad.append((j["path"], str(e)))
        self.done.emit(ok, bad)
