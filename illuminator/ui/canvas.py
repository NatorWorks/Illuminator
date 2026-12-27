# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Sascha Pape
"""Bildflaeche: Zoom, Vergleich und alle Werkzeuge direkt auf dem Foto"""
import math
import numpy as np
from PySide6.QtCore import QPointF, QRectF, QSizeF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import QWidget
from ..i18n import T
from . import style as S
from .work import qimg


class Canvas(QWidget):
    zoomed = Signal(); cropChanged = Signal(object); done = Signal(); clicked = Signal(object, object); spotMoved = Signal(int, str, float, float); stroke = Signal(object, float); gradMoved = Signal(object); hover = Signal(object); drop = Signal(list); faceClick = Signal(int); tiltMoved = Signal(float)

    def __init__(self):
        super().__init__(); self.setMouseTracking(True); self.setFocusPolicy(Qt.FocusPolicy.StrongFocus); self.setAcceptDrops(True); self.setMinimumSize(320, 240); self.clear()

    def clear(self):
        self.im = self.bf = self.roi = self.mask = None; self.roi_r = None; self.W = self.H = 1; self.M = self.Mi = np.eye(3); self.sw = self.sh = 1; self.faces = []; self.zoom = 0.; self.cen = QPointF(.5, .5); self.mode = ""; self.cmp = ""; self.split = .5; self.crop = [0, 0, 1, 1]; self.ratio = None; self.spots = []; self.sel = -1; self.grad = None; self.path = []; self.brush = .01; self.drag = None; self.mouse = None; self.samples = []; self.loupe = None; self.show_loupe = False; self.hold = False; self.off = []; self.tilt = None; self.guides = "thirds"; self.update()

    # Lage
    def fit(self): return min((self.width() - 28) / self.W, (self.height() - 28) / self.H) if self.W else 1
    def sc(self): return self.zoom or min(self.fit(), 4)

    def rect(self):
        s = self.sc(); w, h = self.W * s, self.H * s; cx, cy = self.width() / 2, self.height() / 2
        x = cx - w / 2 if w <= self.width() else min(0, max(self.width() - w, cx - self.cen.x() * w)); y = cy - h / 2 if h <= self.height() else min(0, max(self.height() - h, cy - self.cen.y() * h)); return QRectF(x, y, w, h)

    def visible(self):
        """Sichtbarer Bereich in Ergebnis-Pixeln"""
        r = self.rect(); s = self.sc(); x0, y0 = max(0, -r.x() / s), max(0, -r.y() / s); return x0, y0, min(self.W, (self.width() - r.x()) / s) - x0, min(self.H, (self.height() - r.y()) / s) - y0

    def to_out(self, q): r = self.rect(); s = self.sc(); return (q.x() - r.x()) / s, (q.y() - r.y()) / s
    def from_out(self, x, y): r = self.rect(); s = self.sc(); return QPointF(r.x() + x * s, r.y() + y * s)
    def to_orig(self, q): v = self.Mi @ (*self.to_out(q), 1); return v[0] / v[2] / self.sw, v[1] / v[2] / self.sh
    def from_orig(self, x, y): v = self.M @ (x * self.sw, y * self.sh, 1); return self.from_out(v[0] / v[2], v[1] / v[2])
    def orig_scale(self): return math.sqrt(abs(np.linalg.det(self.M[:2, :2]))) * max(self.sw, self.sh) * self.sc()

    def set_zoom(self, z, at=None):
        old = self.sc(); z = 0 if z and z <= self.fit() * 1.001 and z < 1 else z
        if at is not None and z: x, y = self.to_out(at); self.zoom = min(8, z); s = self.sc(); self.cen = QPointF((x * s + self.width() / 2 - at.x()) / (self.W * s), (y * s + self.height() / 2 - at.y()) / (self.H * s))
        else: self.zoom = min(8, z)
        self._clampcen(); self.roi = None; self.update(); self.zoomed.emit()

    def _clampcen(self): self.cen = QPointF(min(1, max(0, self.cen.x())), min(1, max(0, self.cen.y())))
    def resizeEvent(self, e): self.roi = None; self.zoomed.emit()

    # Zeichnen
    def paintEvent(self, e):
        q = QPainter(self); q.fillRect(self.rect_all(), QColor(S.C["canvas"])); q.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        if self.im is None:
            q.setPen(QColor(S.C["dim"])); q.drawPixmap(self.width() // 2 - 24, self.height() // 2 - 62, S.svg_pix("folder", S.C["dim"], 48)); q.drawText(self.rect_all(), Qt.AlignmentFlag.AlignCenter, T("Fotos oder Ordner hierher ziehen\noder oben auf „Öffnen“ klicken", "Drop photos or a folder here\nor click “Open” above")); return
        r = self.rect()
        if self.hold and self.bf is not None: q.drawImage(r, self.bf); return self._tag(q, T("Vorher", "Before"), r.topLeft())
        if self.cmp == "side" and self.bf is not None:
            w = self.width() / 2; s = min((w - 24) / self.W, (self.height() - 28) / self.H); a = QRectF(w / 2 - self.W * s / 2, self.height() / 2 - self.H * s / 2, self.W * s, self.H * s); q.drawImage(a, self.bf); q.drawImage(a.translated(w, 0), self.im); self._tag(q, T("Vorher", "Before"), a.topLeft()); self._tag(q, T("Nachher", "After"), a.translated(w, 0).topLeft()); return
        q.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, self.sc() < 3); q.drawImage(r, self.im)
        if self.roi is not None: x, y, w, h = self.roi_r; q.drawImage(QRectF(self.from_out(x, y), self.from_out(x + w, y + h)), self.roi)
        if self.cmp == "split" and self.bf is not None:
            x = r.x() + r.width() * self.split; q.save(); q.setClipRect(QRectF(r.x(), r.y(), x - r.x(), r.height())); q.drawImage(r, self.bf); q.restore(); q.setPen(QPen(QColor("#fff"), 2)); q.drawLine(QPointF(x, max(0, r.y())), QPointF(x, min(self.height(), r.bottom()))); q.setBrush(QColor(S.C["acc"])); q.drawEllipse(QPointF(x, self.height() / 2), 9, 9); self._tag(q, T("Vorher", "Before"), QPointF(max(0, r.x()), max(0, r.y()))); return
        if self.mask is not None: q.drawImage(r, self.mask)
        getattr(self, "_p_" + self.mode, lambda q: None)(q)
        for i, (x, y) in enumerate(self.samples):
            p = self.from_orig(x, y); q.setPen(QPen(QColor("#fff"), 2)); q.setBrush(Qt.BrushStyle.NoBrush); q.drawEllipse(p, 7, 7); c = self.pixel(p)
            if c: self._tag(q, f"{i + 1}   R {c[0]}  G {c[1]}  B {c[2]}", p + QPointF(12, -12), QColor(*c))
        if self.show_loupe and self.loupe is not None and self.mouse and not self.drag:
            m = self.mouse; n = 130; c = QPointF(min(self.width() - n - 4, max(n + 4, m.x())), m.y() - n - 26 if m.y() > 2 * n + 30 else m.y() + n + 26); pa = QPainterPath(); pa.addEllipse(c, n, n); q.save(); q.setClipPath(pa); q.drawImage(QRectF(c.x() - n, c.y() - n, 2 * n, 2 * n), self.loupe); q.restore(); q.setBrush(Qt.BrushStyle.NoBrush); q.setPen(QPen(QColor("#fff"), 3)); q.drawEllipse(c, n, n)

    def rect_all(self): return QRectF(0, 0, self.width(), self.height())

    def _tag(self, q, t, at, col=None):
        f = q.fontMetrics(); w = f.horizontalAdvance(t) + 16 + (18 if col else 0); r = QRectF(at.x() + 6, at.y() + 6, w, f.height() + 8); q.setPen(Qt.PenStyle.NoPen); q.setBrush(QColor(10, 11, 13, 205)); q.drawRoundedRect(r, 5, 5)
        if col: q.setBrush(col); q.drawRoundedRect(QRectF(r.x() + 6, r.y() + 6, 13, r.height() - 12), 2, 2)
        q.setPen(QColor("#f2f0ea")); q.drawText(r.adjusted(24 if col else 8, 0, 0, 0), Qt.AlignmentFlag.AlignVCenter, t)

    def pixel(self, p):
        r = self.rect(); x, y = (p.x() - r.x()) / r.width(), (p.y() - r.y()) / r.height()
        if self.im is None or not (0 <= x < 1 and 0 <= y < 1): return None
        c = self.im.pixelColor(int(x * self.im.width()), int(y * self.im.height())); return c.red(), c.green(), c.blue()

    def _cr(self): x, y, w, h = self.crop; return QRectF(self.from_out(x * self.W, y * self.H), self.from_out((x + w) * self.W, (y + h) * self.H))

    def _p_crop(self, q):
        r = self._cr(); p = QPainterPath(); p.addRect(self.rect_all()); i = QPainterPath(); i.addRect(r); q.fillPath(p - i, QColor(0, 0, 0, 150)); q.setBrush(Qt.BrushStyle.NoBrush); q.setPen(QPen(QColor(255, 255, 255, 90), 1)); fr = {"thirds": (1 / 3, 2 / 3), "golden": (.382, .618), "grid": [k / 8 for k in range(1, 8)], "none": ()}[self.guides]
        for t in fr: q.drawLine(QPointF(r.x() + r.width() * t, r.y()), QPointF(r.x() + r.width() * t, r.bottom())); q.drawLine(QPointF(r.x(), r.y() + r.height() * t), QPointF(r.right(), r.y() + r.height() * t))
        q.setPen(QPen(QColor("#fff"), 1.5)); q.drawRect(r); q.setPen(Qt.PenStyle.NoPen); q.setBrush(QColor(S.C["acc"]))
        for hx in (0, .5, 1):
            for hy in (0, .5, 1):
                if (hx, hy) != (.5, .5): q.drawRoundedRect(QRectF(r.x() + r.width() * hx - 5, r.y() + r.height() * hy - 5, 10, 10), 2, 2)
        self._tag(q, f"{round(self.crop[2] * self.W)} × {round(self.crop[3] * self.H)} px", r.bottomLeft() + QPointF(0, -40))

    def _p_spot(self, q):
        k = self.orig_scale()
        for i, s in enumerate(self.spots):
            a = QPolygonF([self.from_orig(*p) for p in s["pts"]]); b = QPolygonF([self.from_orig(p[0] + s["dx"], p[1] + s["dy"]) for p in s["pts"]]); r = max(4, s["r"] * k); on = i == self.sel; q.setBrush(Qt.BrushStyle.NoBrush); q.setPen(QPen(QColor(S.C["acc"] if on else "#ffffff"), 2)); q.drawEllipse(a[0], r, r); a.size() > 1 and q.drawPolyline(a)
            if on: q.setPen(QPen(QColor(S.C["acc2"]), 2, Qt.PenStyle.DashLine)); q.drawEllipse(b[0], r, r); b.size() > 1 and q.drawPolyline(b); q.drawLine(a[0], b[0])
        self._cursor(q)

    def _cursor(self, q):
        if self.path: q.setPen(QPen(QColor(242, 169, 59, 130), max(2, 2 * self.brush * self.orig_scale()), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)); q.drawPolyline(QPolygonF([self.from_orig(*p) for p in self.path]))
        if self.mouse: r = max(2, self.brush * self.orig_scale()); q.setBrush(Qt.BrushStyle.NoBrush); q.setPen(QPen(QColor(0, 0, 0, 160), 3)); q.drawEllipse(self.mouse, r, r); q.setPen(QPen(QColor("#fff"), 1.3)); q.drawEllipse(self.mouse, r, r)

    def _p_mask(self, q): self._cursor(q)

    def _p_face(self, q):
        for f in self.faces:
            c = self.from_out(*f["c"]); s = self.sc(); q.save(); q.translate(c); q.rotate(f["ang"]); q.setBrush(Qt.BrushStyle.NoBrush); q.setPen(QPen(QColor(S.C["line"] if f.get("off") else S.C["acc"]), 2, Qt.PenStyle.DashLine if f.get("off") else Qt.PenStyle.SolidLine)); q.drawEllipse(QPointF(0, 0), f["fw"] * s * .62, f["fh"] * s * .6); q.restore(); self._tag(q, str(f["i"] + 1), c + QPointF(f["fw"] * s * .45, -f["fh"] * s * .62))

    def _gh(self):
        """Griffe des Verlaufs: Mitte, Groesse, Drehung"""
        g = self.grad; c = self.from_orig(g["cx"], g["cy"]); a = math.radians(g["rot"]); k = self.orig_scale(); rot = c + QPointF(-math.sin(a), math.cos(a)) * -90
        if g["shape"] == "radial": asp = 2 ** (g["aspect"] / 100 * 1.6); r = .35 * g["size"] / 100 * k; return c, c + QPointF(math.cos(a), math.sin(a)) * r * asp, rot, (r * asp, r / asp)
        d = .30 * g["size"] / 100 * (.1 + g["feather"] / 100) * k; return c, c + QPointF(-math.sin(a), math.cos(a)) * d, rot, (d, d)

    def _p_grad(self, q):
        g = self.grad
        if not g or g["shape"] == "sky": return
        c, sz, rot, (rx, ry) = self._gh(); q.save(); q.translate(c); q.rotate(g["rot"]); q.setBrush(Qt.BrushStyle.NoBrush); q.setPen(QPen(QColor("#fff"), 1.6))
        if g["shape"] == "radial": q.drawEllipse(QPointF(0, 0), rx, ry)
        else:
            q.drawLine(-3000, 0, 3000, 0); q.setPen(QPen(QColor(255, 255, 255, 150), 1.2, Qt.PenStyle.DashLine)); q.drawLine(QPointF(-3000, -rx), QPointF(3000, -rx)); q.drawLine(QPointF(-3000, rx), QPointF(3000, rx)); q.setPen(QColor("#fff")); q.drawText(QPointF(10, -12), "A"); q.drawText(QPointF(10, 22), "B")
        q.restore(); q.setPen(QPen(QColor("#15171a"), 2))
        for p, col in ((c, S.C["acc"]), (sz, "#ffffff"), (rot, S.C["acc2"])): q.setBrush(QColor(col)); q.drawEllipse(p, 7, 7)

    def _p_vig(self, q): pass

    # Maus
    def mousePressEvent(self, e):
        p = e.position(); self.setFocus()
        if self.im is None: return
        if e.button() == Qt.MouseButton.MiddleButton or self._space or (e.button() == Qt.MouseButton.LeftButton and not self.mode and not (self.cmp == "split")): self.drag = ("pan", p, QPointF(self.cen)); self.setCursor(Qt.CursorShape.ClosedHandCursor); return
        if self.cmp == "split": self.drag = ("split",); return self.mouseMoveEvent(e)
        if e.button() != Qt.MouseButton.LeftButton: return
        if self.mode == "crop":
            r = self._cr(); hx = 0 if abs(p.x() - r.x()) < 14 else 1 if abs(p.x() - r.right()) < 14 else None; hy = 0 if abs(p.y() - r.y()) < 14 else 1 if abs(p.y() - r.bottom()) < 14 else None; inx, iny = r.x() - 14 < p.x() < r.right() + 14, r.y() - 14 < p.y() < r.bottom() + 14
            if (hx is not None and iny) or (hy is not None and inx): self.drag = ("cedge", hx if iny else None, hy if inx else None, list(self.crop))
            elif r.contains(p): self.drag = ("cmove", p, list(self.crop))
        elif self.mode == "spot":
            for i, s in reversed(list(enumerate(self.spots))):
                r = max(9, s["r"] * self.orig_scale()); a = self.from_orig(*s["pts"][0]); b = self.from_orig(s["pts"][0][0] + s["dx"], s["pts"][0][1] + s["dy"])
                if i == self.sel and math.hypot(p.x() - b.x(), p.y() - b.y()) < r: self.drag = ("sp", i, "src", self.to_orig(p)); return
                if math.hypot(p.x() - a.x(), p.y() - a.y()) < r: self.sel = i; self.drag = ("sp", i, "dst", self.to_orig(p)); self.spotMoved.emit(i, "sel", 0, 0); self.update(); return
            self.path = [self.to_orig(p)]; self.drag = ("paint",)
        elif self.mode == "mask": self.path = [self.to_orig(p)]; self.drag = ("paint",)
        elif self.mode == "grad" and self.grad and self.grad["shape"] != "sky":
            c, sz, rot, _ = self._gh(); d = [math.hypot(p.x() - z.x(), p.y() - z.y()) for z in (c, sz, rot)]; i = int(np.argmin(d)); self.drag = ("g", ("c", "s", "r")[i] if d[i] < 18 else "c", self.to_orig(p), dict(self.grad))
        elif self.mode == "face":
            for f in self.faces:
                c = self.from_out(*f["c"])
                if math.hypot(p.x() - c.x(), p.y() - c.y()) < f["fw"] * self.sc() * .62: self.faceClick.emit(f["i"]); return
            self.clicked.emit("face", self.to_orig(p))
        else: self.clicked.emit(self.mode, (self.to_orig(p), self.to_out(p), self.pixel(p)))
        self.update()

    _space = False

    def mouseMoveEvent(self, e):
        p = e.position(); self.mouse = p; d = self.drag
        if self.im is None: return
        if d:
            k = d[0]
            if k == "pan": r = self.rect(); self.cen = QPointF(d[2].x() - (p.x() - d[1].x()) / r.width(), d[2].y() - (p.y() - d[1].y()) / r.height()); self._clampcen()
            elif k == "split": r = self.rect(); self.split = min(1, max(0, (p.x() - r.x()) / r.width()))
            elif k == "cmove": x, y, w, h = d[2]; s = self.sc(); self.crop = [min(1 - w, max(0, x + (p.x() - d[1].x()) / s / self.W)), min(1 - h, max(0, y + (p.y() - d[1].y()) / s / self.H)), w, h]
            elif k == "cedge": self._edge(d, *self.to_out(p))
            elif k == "paint":
                o = self.to_orig(p); l = self.path[-1]
                if math.hypot((o[0] - l[0]) * self.sw, (o[1] - l[1]) * self.sh) > self.brush * max(self.sw, self.sh) * .35: self.path.append(o)
            elif k == "sp": o = self.to_orig(p); self.spotMoved.emit(d[1], d[2], o[0] - d[3][0], o[1] - d[3][1]); self.drag = ("sp", d[1], d[2], o)
            elif k == "g":
                g, g0 = self.grad, d[3]; o = self.to_orig(p)
                if d[1] == "c": g["cx"], g["cy"] = min(1.5, max(-.5, g0["cx"] + o[0] - d[2][0])), min(1.5, max(-.5, g0["cy"] + o[1] - d[2][1]))
                else:
                    c = self._gh()[0]; dx, dy = p.x() - c.x(), p.y() - c.y(); a = math.radians(g["rot"])
                    if d[1] == "r": g["rot"] = round(math.degrees(math.atan2(dx, -dy))) % 360
                    elif g["shape"] == "radial": g["size"] = min(200, max(2, math.hypot(dx, dy) / self.orig_scale() / .35 / 2 ** (g["aspect"] / 100 * 1.6) * 100))
                    else: g["size"] = min(200, max(1, abs(-dx * math.sin(a) + dy * math.cos(a)) / self.orig_scale() / .30 / (.1 + g["feather"] / 100) * 100))
                self.gradMoved.emit(g)
        elif self.mode == "crop": self.setCursor(Qt.CursorShape.SizeAllCursor)
        self.hover.emit((self.to_out(p), self.pixel(p))); self.update()

    def _edge(self, d, X, Y):
        _, hx, hy, (x, y, w, h) = d; x0, y0, x1, y1 = x, y, x + w, y + h; X, Y = min(1, max(0, X / self.W)), min(1, max(0, Y / self.H)); m = .02
        if hx == 0: x0 = min(X, x1 - m)
        elif hx == 1: x1 = max(X, x0 + m)
        if hy == 0: y0 = min(Y, y1 - m)
        elif hy == 1: y1 = max(Y, y0 + m)
        if self.ratio:
            r = self.ratio * self.H / self.W; w, h = x1 - x0, y1 - y0
            if hx is None: w = h * r
            else: h = w / r
            ax = x1 if hx == 0 else x0 if hx == 1 else (x0 + x1) / 2; ay = y1 if hy == 0 else y0 if hy == 1 else (y0 + y1) / 2; mw = ax if hx == 0 else 1 - ax if hx == 1 else 2 * min(ax, 1 - ax); mh = ay if hy == 0 else 1 - ay if hy == 1 else 2 * min(ay, 1 - ay); k = min(1, mw / w, mh / h); w, h = w * k, h * k; x0 = ax - w if hx == 0 else ax if hx == 1 else ax - w / 2; y0 = ay - h if hy == 0 else ay if hy == 1 else ay - h / 2; x1, y1 = x0 + w, y0 + h
        self.crop = [float(v) for v in (x0, y0, x1 - x0, y1 - y0)]

    def mouseReleaseEvent(self, e):
        d, self.drag = self.drag, None
        if not d: return
        if d[0] == "pan": self.unsetCursor(); self.roi = None; self.zoomed.emit()
        elif d[0] in ("cmove", "cedge"): self.cropChanged.emit(list(self.crop)); self.done.emit()
        elif d[0] == "paint": pts, self.path = self.path, []; self.stroke.emit(pts, self.brush)
        elif d[0] in ("sp", "g"): self.done.emit()
        self.update()

    def mouseDoubleClickEvent(self, e):
        if not self.mode: self.set_zoom(0 if self.zoom else 1. / self.devicePixelRatioF(), e.position())

    def wheelEvent(self, e):
        if self.im is None: return
        if self.mode in ("spot", "mask") and e.modifiers() & Qt.KeyboardModifier.ControlModifier: self.brush = min(.2, max(.0008, self.brush * 1.0015 ** e.angleDelta().y())); self.update(); return
        self.set_zoom(self.sc() * 1.0016 ** e.angleDelta().y(), e.position())

    def leaveEvent(self, e): self.mouse = None; self.update()

    def dragEnterEvent(self, e): e.mimeData().hasUrls() and e.acceptProposedAction()
    def dropEvent(self, e): self.drop.emit([u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()])
