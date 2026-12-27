# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Sascha Pape
"""Bausteine der Bedienleiste"""
import math
import numpy as np
from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QConicalGradient, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QRadialGradient
from PySide6.QtWidgets import QCheckBox, QColorDialog, QComboBox, QDoubleSpinBox, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QToolButton, QVBoxLayout, QWidget
from ..engine import params as P, pipeline as PL
from ..i18n import T
from . import style as S


class Bar(QWidget):
    """Schlanker Regler; Doppelklick setzt zurueck, Umschalt = feiner"""
    moved = Signal(float); done = Signal()

    def __init__(self, lo, hi, dv, grad=None):
        super().__init__(); self.lo, self.hi, self.d, self.v, self.grad = lo, hi, dv, dv, grad; self.setFixedHeight(20); self.setMinimumWidth(90); self.setFocusPolicy(Qt.FocusPolicy.StrongFocus); self.setCursor(Qt.CursorShape.PointingHandCursor); self._drag = None

    def x(self, v): return 8 + (v - self.lo) / (self.hi - self.lo) * (self.width() - 16)

    def paintEvent(self, e):
        q = QPainter(self); q.setRenderHint(QPainter.RenderHint.Antialiasing); y = self.height() / 2; w = self.width(); on = self.isEnabled(); r = QRectF(8, y - 2, w - 16, 4)
        if self.grad:
            g = QLinearGradient(8, 0, w - 8, 0); [g.setColorAt(i / (len(self.grad) - 1), QColor(c)) for i, c in enumerate(self.grad)]; q.setBrush(g)
        else: q.setBrush(QColor(S.C["line"]))
        q.setPen(Qt.PenStyle.NoPen); q.drawRoundedRect(r, 2, 2); z = self.x(min(self.hi, max(self.lo, 0 if self.lo < 0 else self.d if self.d in (100,) and self.lo == 0 and self.hi == 200 else self.lo)))
        if not self.grad: q.setBrush(QColor(S.C["acc"] if on else S.C["dim"])); a, b = sorted((z, self.x(self.v))); q.drawRoundedRect(QRectF(a, y - 2, b - a, 4), 2, 2)
        q.setBrush(QColor(S.C["text"] if on else S.C["dim"])); q.setPen(QPen(QColor(S.C["acc2"]) if self.hasFocus() else QColor(S.C["panel"]), 2)); q.drawEllipse(QPointF(self.x(self.v), y), 6.5, 6.5)

    def _set(self, v, emit=True):
        v = min(self.hi, max(self.lo, v)); v = round(v) if self.hi - self.lo > 20 else round(v, 2)
        if v != self.v:
            self.v = v; self.update()
            if emit: self.moved.emit(v)

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            x = e.position().x()
            if abs(x - self.x(self.v)) > 10: self._set(self.lo + (x - 8) / (self.width() - 16) * (self.hi - self.lo))
            self._drag = (x, self.v)

    def mouseMoveEvent(self, e):
        if self._drag: k = .2 if e.modifiers() & Qt.KeyboardModifier.ShiftModifier else 1; self._set(self._drag[1] + (e.position().x() - self._drag[0]) * k / (self.width() - 16) * (self.hi - self.lo))

    def mouseReleaseEvent(self, e):
        if self._drag: self._drag = None; self.done.emit()

    def mouseDoubleClickEvent(self, e): self._set(self.d); self.done.emit()

    def keyPressEvent(self, e):
        st = (1 if self.hi - self.lo > 20 else .1) * (10 if e.modifiers() & Qt.KeyboardModifier.ShiftModifier else 1); k = {Qt.Key.Key_Right: st, Qt.Key.Key_Up: st, Qt.Key.Key_Left: -st, Qt.Key.Key_Down: -st}.get(e.key())
        if k: self._set(self.v + k); self.done.emit()
        else: super().keyPressEvent(e)

    def wheelEvent(self, e): e.ignore()


class NoWheelSpin(QDoubleSpinBox):
    def wheelEvent(self, e): e.ignore()


class NoWheelCombo(QComboBox):
    def wheelEvent(self, e): e.ignore()


class Row(QWidget):
    """Beschriftung, Zahl und Regler"""
    changed = Signal(object); done = Signal()

    def __init__(self, label, lo, hi, dv, tip="", grad=None):
        super().__init__(); l = QVBoxLayout(self); l.setContentsMargins(0, 2, 0, 2); l.setSpacing(0); t = QHBoxLayout(); t.setContentsMargins(0, 0, 0, 0); self.lab = QLabel(label); self.lab.setMinimumWidth(10); self.bar = Bar(lo, hi, dv, grad); self.bar.setAccessibleName(label); self.sp = NoWheelSpin(); self.sp.setObjectName("val"); self.sp.setButtonSymbols(QDoubleSpinBox.ButtonSymbols.NoButtons); self.sp.setAlignment(Qt.AlignmentFlag.AlignRight); self.sp.setDecimals(0 if hi - lo > 20 else 2); self.sp.setRange(lo, hi); self.sp.setValue(dv); self.sp.setFixedWidth(58); self.sp.setKeyboardTracking(False); self.sp.setAccessibleName(label)
        t.addWidget(self.lab, 1); t.addWidget(self.sp); l.addLayout(t); l.addWidget(self.bar)
        if tip: self.setToolTip(tip)
        self.bar.moved.connect(self._bar); self.bar.done.connect(self.done); self.sp.valueChanged.connect(self._sp)

    def _bar(self, v): self.sp.blockSignals(True); self.sp.setValue(v); self.sp.blockSignals(False); self.changed.emit(v)
    def _sp(self, v): self.bar.v = v; self.bar.update(); self.changed.emit(int(v) if self.sp.decimals() == 0 else v); self.done.emit()

    def set(self, v):
        self.bar.v = float(v); self.bar.update(); self.sp.blockSignals(True); self.sp.setValue(float(v)); self.sp.blockSignals(False)


class ColorButton(QPushButton):
    changed = Signal(object); done = Signal()

    def __init__(self, label, col): super().__init__(label); self.set(col); self.clicked.connect(self._pick)
    def set(self, c): self.c = c; p = S.svg_pix("more", "#00000000", 18); p.fill(QColor(c)); self.setIcon(p)

    def _pick(self):
        c = QColorDialog.getColor(QColor(self.c), self, self.text(), QColorDialog.ColorDialogOption.DontUseNativeDialog)
        if c.isValid(): self.set(c.name()); self.changed.emit(c.name()); self.done.emit()


def tool(icon, tip, fn=None, check=False):
    b = QToolButton(); b.setIcon(S.icon(icon)); b.setToolTip(tip); b.setAccessibleName(tip); b.setIconSize(QSize(20, 20)); b.setCheckable(check)
    if fn: (b.toggled if check else b.clicked).connect(fn if check else (lambda *_: fn()))
    return b


class Section(QWidget):
    """Aufklappbares Werkzeug mit Auge, Punkt fuer Aenderungen und Zuruecksetzen"""
    toggled = Signal(str, bool); reset = Signal(str); eye = Signal(str, bool)

    def __init__(self, sid, title, compact=False):
        super().__init__(); self.sid = sid; v = QVBoxLayout(self); v.setContentsMargins(0, 0, 0, 0); v.setSpacing(0); h = QHBoxLayout(); h.setContentsMargins(6, 2, 4, 2); h.setSpacing(2); self.btn = QToolButton(); self.btn.setText(title); self.btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon); self.btn.setCheckable(True); self.btn.setArrowType(Qt.ArrowType.RightArrow); self.btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed); self.btn.setStyleSheet("QToolButton{font-weight:600;text-align:left;padding:7px 4px;background:transparent}")
        self.dot = QLabel("●"); self.dot.setStyleSheet(f"color:{S.C['acc']}"); self.dot.setToolTip(T("Hier wurde etwas geändert", "Something was changed here")); self.dot.hide(); self.r = tool("reset", T("Werkzeug zurücksetzen", "Reset tool"), lambda: self.reset.emit(sid)); self.e = tool("eye", T("Werkzeug aus- und einschalten", "Turn tool off and on")); self.e.setCheckable(True); self.e.clicked.connect(lambda c: self.eye.emit(sid, not c)); self.r.setIconSize(QSize(16, 16)); self.e.setIconSize(QSize(16, 16))
        for w in (self.btn, self.dot, self.r, self.e): h.addWidget(w, 1 if w is self.btn else 0)
        v.addLayout(h); self.body = QWidget(); self.lay = QVBoxLayout(self.body); self.lay.setContentsMargins(14, 2, 12, 12); self.lay.setSpacing(4); v.addWidget(self.body); self.body.hide(); ln = QWidget(); ln.setFixedHeight(1); ln.setStyleSheet(f"background:{S.C['line']}"); v.addWidget(ln); self.btn.toggled.connect(self._t)

    def _t(self, on): self.body.setVisible(on); self.btn.setArrowType(Qt.ArrowType.DownArrow if on else Qt.ArrowType.RightArrow); self.toggled.emit(self.sid, on)

    def state(self, changed, off): self.dot.setVisible(changed); self.e.setChecked(off); self.e.setIcon(S.icon("eyeoff" if off else "eye")); self.body.setEnabled(not off)


class Curve(QWidget):
    """Punktkurve: klicken = Punkt setzen, ziehen, Rechtsklick/Doppelklick = loeschen"""
    changed = Signal(object); done = Signal()

    def __init__(self): super().__init__(); self.setFixedHeight(230); self.pts = [[0, 0], [1, 1]]; self.col = "#ffffff"; self.hist = None; self.k = None; self.extra = None; self.setMouseTracking(True); self.setCursor(Qt.CursorShape.CrossCursor); self.setToolTip(T("Klicken setzt einen Punkt, Doppelklick entfernt ihn.", "Click adds a point, double-click removes it."))
    def _r(self): s = min(self.width(), self.height()) - 12; return QRectF((self.width() - s) / 2, 6, s, s)
    def _to(self, p): r = self._r(); return QPointF(r.x() + p[0] * r.width(), r.bottom() - p[1] * r.height())
    def _fr(self, q): r = self._r(); return [min(1., max(0., (q.x() - r.x()) / r.width())), min(1., max(0., (r.bottom() - q.y()) / r.height()))]
    def set(self, pts, col): self.pts = [list(p) for p in pts]; self.col = col; self.update()

    def paintEvent(self, e):
        q = QPainter(self); q.setRenderHint(QPainter.RenderHint.Antialiasing); r = self._r(); q.fillRect(r, QColor(S.C["bg"])); q.setPen(QPen(QColor(S.C["line"]), 1))
        for i in range(5): x = r.x() + r.width() * i / 4; y = r.y() + r.height() * i / 4; q.drawLine(QPointF(x, r.y()), QPointF(x, r.bottom())); q.drawLine(QPointF(r.x(), y), QPointF(r.right(), y))
        if self.hist is not None:
            p = QPainterPath(QPointF(r.x(), r.bottom())); h = self.hist / (np.percentile(self.hist, 99) + 1e-6)
            for i, v in enumerate(h): p.lineTo(r.x() + r.width() * i / 255, r.bottom() - min(1, v) * r.height() * .9)
            p.lineTo(r.right(), r.bottom()); c = QColor(S.C["dim"]); c.setAlpha(60); q.fillPath(p, c)
        t = PL.curve_lut(self.pts); p = QPainterPath()
        for i in range(129): v = t[min(4095, i * 32)]; pt = self._to((i / 128, float(v))); p.moveTo(pt) if not i else p.lineTo(pt)
        q.setPen(QPen(QColor(self.col), 2)); q.drawPath(p)
        for i, z in enumerate(self.pts): q.setBrush(QColor(S.C["acc"] if i == self.k else self.col)); q.setPen(QPen(QColor("#111"), 1)); q.drawEllipse(self._to(z), 5, 5)

    def _hit(self, q): d = [(math.hypot(self._to(p).x() - q.x(), self._to(p).y() - q.y()), i) for i, p in enumerate(self.pts)]; m = min(d); return m[1] if m[0] < 13 else None

    def mousePressEvent(self, e):
        i = self._hit(e.position())
        if e.button() == Qt.MouseButton.RightButton: return self._del(i)
        if i is None and len(self.pts) < 14: p = self._fr(e.position()); self.pts.append(p); self.pts.sort(); i = self.pts.index(p); self.changed.emit(self.pts)
        self.k = i; self.update()

    def _del(self, i):
        if i is not None and 0 < i < len(self.pts) - 1: self.pts.pop(i); self.k = None; self.changed.emit(self.pts); self.done.emit(); self.update()

    def mouseDoubleClickEvent(self, e): self._del(self._hit(e.position()))

    def mouseMoveEvent(self, e):
        if self.k is not None and e.buttons() & Qt.MouseButton.LeftButton: p = self._fr(e.position()); lo = self.pts[self.k - 1][0] + .01 if self.k else 0; hi = self.pts[self.k + 1][0] - .01 if self.k < len(self.pts) - 1 else 1; self.pts[self.k] = [min(hi, max(lo, p[0])), p[1]]; self.changed.emit(self.pts); self.update()

    def mouseReleaseEvent(self, e):
        if self.k is not None: self.k = None; self.done.emit(); self.update()


class Wheel(QWidget):
    changed = Signal(object); done = Signal()

    def __init__(self, title): super().__init__(); self.v = [0, 0, 0]; self.title = title; self.setFixedHeight(150); self.setMinimumWidth(120); self.setCursor(Qt.CursorShape.CrossCursor); self.setToolTip(T("Punkt ziehen: Farbe. Balken darunter: Helligkeit. Doppelklick: zurücksetzen.", "Drag the dot for colour, the bar for brightness. Double-click resets.")); self.m = 0
    def _g(self): r = min(self.width() / 2 - 8, 50); return QPointF(self.width() / 2, 20 + r + 2), r
    def set(self, v): self.v = list(v); self.update()

    def paintEvent(self, e):
        q = QPainter(self); q.setRenderHint(QPainter.RenderHint.Antialiasing); c, r = self._g(); q.setPen(QColor(S.C["dim"])); q.drawText(QRectF(0, 0, self.width(), 18), Qt.AlignmentFlag.AlignCenter, self.title); g = QConicalGradient(c, 0); [g.setColorAt(i / 6, QColor.fromHsvF((i % 6) / 6, .75, .85)) for i in range(7)]; q.setPen(Qt.PenStyle.NoPen); q.setBrush(g); q.drawEllipse(c, r, r); f = QRadialGradient(c, r); a = QColor(S.C["panel"]); f.setColorAt(0, a); b = QColor(a); b.setAlpha(40); f.setColorAt(1, b); q.setBrush(f); q.drawEllipse(c, r, r)
        h = math.radians(self.v[0]); p = QPointF(c.x() + math.cos(h) * r * self.v[1] / 100, c.y() - math.sin(h) * r * self.v[1] / 100); q.setPen(QPen(QColor("#fff"), 2)); q.setBrush(QColor.fromHsvF((self.v[0] % 360) / 360, self.v[1] / 100, .95)); q.drawEllipse(p, 6, 6); y = c.y() + r + 14; x0, w = c.x() - r, 2 * r; g = QLinearGradient(x0, 0, x0 + w, 0); g.setColorAt(0, QColor("#000")); g.setColorAt(1, QColor("#fff")); q.setPen(Qt.PenStyle.NoPen); q.setBrush(g); q.drawRoundedRect(QRectF(x0, y - 2, w, 5), 2, 2); q.setBrush(QColor(S.C["text"])); q.setPen(QPen(QColor(S.C["panel"]), 2)); q.drawEllipse(QPointF(x0 + w * (self.v[2] + 100) / 200, y + .5), 6, 6)

    def _at(self, pos):
        c, r = self._g()
        if self.m == 2: self.v[2] = round(min(100, max(-100, (pos.x() - c.x()) / r * 100)))
        else: dx, dy = pos.x() - c.x(), c.y() - pos.y(); self.v[0] = round(math.degrees(math.atan2(dy, dx)) % 360); self.v[1] = round(min(100, math.hypot(dx, dy) / r * 100))
        self.update(); self.changed.emit(list(self.v))

    def mousePressEvent(self, e): c, r = self._g(); self.m = 2 if e.position().y() > c.y() + r + 5 else 1; self._at(e.position())
    def mouseMoveEvent(self, e): self.m and self._at(e.position())
    def mouseReleaseEvent(self, e): self.m = 0; self.done.emit()
    def mouseDoubleClickEvent(self, e): self.set([0, 0, 0]); self.changed.emit([0, 0, 0]); self.done.emit()


class Wheels(QWidget):
    changed = Signal(object); done = Signal()

    def __init__(self):
        super().__init__(); from PySide6.QtWidgets import QGridLayout; g = QGridLayout(self); g.setContentsMargins(0, 0, 0, 0); self.w = {}
        for i, (k, t) in enumerate((("sh", T("Tiefen", "Shadows")), ("mid", T("Mitten", "Midtones")), ("hi", T("Lichter", "Highlights")), ("all", T("Gesamt", "Global")))): w = Wheel(t); self.w[k] = w; g.addWidget(w, i // 2, i % 2); w.changed.connect(self._c); w.done.connect(self.done)

    def _c(self, *_): self.changed.emit({k: list(w.v) for k, w in self.w.items()})
    def set(self, d): [w.set(d[k]) for k, w in self.w.items()]


class Scope(QWidget):
    """Histogramm, Wellenform, Parade, Vektorskop"""
    KINDS = [("hist", "Histogramm", "Histogram"), ("wave", "Wellenform", "Waveform"), ("parade", "RGB-Parade", "RGB parade"), ("vec", "Vektorskop", "Vectorscope")]

    def __init__(self): super().__init__(); self.setFixedHeight(130); self.kind = "hist"; self.im = None; self.h = None; self.q = None; self.clip = (0, 0)
    def data(self, rgb8): self.im = rgb8[::max(1, rgb8.shape[0] // 300), ::max(1, rgb8.shape[1] // 420)]; self.calc()

    def calc(self):
        a = self.im
        if a is None: return
        f = a.reshape(-1, 3).astype(np.int32); self.clip = (float((f.max(1) >= 254).mean() * 100), float((f.min(1) <= 1).mean() * 100)); self.h = [np.bincount(f[:, i], minlength=256).astype(float) for i in range(3)]; self.lum = np.bincount((f @ np.array([54, 183, 19])) >> 8, minlength=256).astype(float); H = 128
        if self.kind in ("wave", "parade"):
            h, w = a.shape[:2]; W = 384; x = (np.arange(w) * (W if self.kind == "wave" else W // 3) // w)[None].repeat(h, 0).ravel(); o = np.zeros((H, W, 3))
            for c in range(3): xs = x + (c * (W // 3) if self.kind == "parade" else 0); b = np.bincount((H - 1 - (f[:, c] >> 1)) * W + xs, minlength=H * W).reshape(H, W); o[..., c] += b / max(1, h) * (9 if self.kind == "wave" else 6)
            self._img(1 - np.exp(-o * 2.2))
        elif self.kind == "vec": r, g, b = (f[:, i] / 255 for i in range(3)); y = .2126 * r + .7152 * g + .0722 * b; u = ((b - y) / 1.8556 * 118 + 64).astype(int).clip(0, 127); v = (64 - (r - y) / 1.5748 * 118).astype(int).clip(0, 127); k = v * 128 + u; n = np.bincount(k, minlength=16384); s = np.stack([np.bincount(k, f[:, i], 16384) for i in range(3)], -1) / np.maximum(1, n)[:, None] / 255; self._img((s * .7 + .3) * (1 - np.exp(-n / len(f) * 900))[:, None], (128, 128))
        self.update()

    def _img(self, o, sh=None):
        o = (np.clip(o, 0, 1) * 255).astype(np.uint8); o = o.reshape(*(sh or o.shape[:2]), 3).copy(); self.q = QImage(o.data, o.shape[1], o.shape[0], o.shape[1] * 3, QImage.Format.Format_RGB888).copy()

    def paintEvent(self, e):
        q = QPainter(self); q.setRenderHint(QPainter.RenderHint.Antialiasing); q.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform); r = QRectF(8, 4, self.width() - 16, self.height() - 8); q.fillRect(r, QColor("#0d0f11"))
        if self.h is None: return
        if self.kind == "hist":
            q.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus); m = max(np.percentile(h[2:-2], 99.3) for h in self.h) * 1.12 + 1e-6
            for h, c in zip(self.h, ("#a03030", "#2f8f3a", "#3050b8")):
                p = QPainterPath(QPointF(r.x(), r.bottom())); [p.lineTo(r.x() + r.width() * i / 255, r.bottom() - min(1, h[i] / m) * r.height()) for i in range(256)]; p.lineTo(r.right(), r.bottom()); q.fillPath(p, QColor(c))
            q.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
            for on, x in ((self.clip[1] > .1, r.x() + 7), (self.clip[0] > .1, r.right() - 7)): q.setPen(Qt.PenStyle.NoPen); q.setBrush(QColor(S.C["acc"] if on else "#30343a")); q.drawEllipse(QPointF(x, r.y() + 7), 4, 4)
        elif self.q is not None:
            if self.kind == "vec": s = r.height(); t = QRectF(r.center().x() - s / 2, r.y(), s, s); q.drawImage(t, self.q); q.setPen(QColor("#555")); q.setBrush(Qt.BrushStyle.NoBrush); q.drawEllipse(t.adjusted(3, 3, -3, -3)); a = math.radians(123); q.setPen(QColor("#c98f6a")); q.drawLine(t.center(), QPointF(t.center().x() + math.cos(a) * s / 2, t.center().y() - math.sin(a) * s / 2))
            else: q.drawImage(r, self.q); q.setPen(QColor(255, 255, 255, 40)); [q.drawLine(QPointF(r.x(), r.y() + r.height() * i / 4), QPointF(r.right(), r.y() + r.height() * i / 4)) for i in range(5)]
        self.setToolTip(T(f"Ausgefressen: {self.clip[0]:.1f} %   Abgesoffen: {self.clip[1]:.1f} %", f"Clipped highlights: {self.clip[0]:.1f} %   shadows: {self.clip[1]:.1f} %"))
