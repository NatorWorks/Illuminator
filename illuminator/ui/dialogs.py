# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Sascha Pape
"""Dialoge: Speichern, Metadaten, Einstellungen, Kopieren, Arbeitsbereiche, Info"""
import glob, os
from PySide6.QtCore import QMarginsF, QRectF, QSizeF, Qt
from PySide6.QtGui import QColor, QFontDatabase, QIcon, QKeySequence, QPageLayout, QPageSize, QPainter, QPdfWriter, QPixmap
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout, QGridLayout, QGroupBox, QHBoxLayout, QKeySequenceEdit, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPlainTextEdit, QPushButton, QScrollArea, QSlider, QSpinBox, QTabWidget, QVBoxLayout, QWidget)
from .. import __about__ as AB
from ..engine import io, params as P
from ..engine.gpu import GPU
from ..i18n import T
from . import files as FD, style as S


def buttons(d, ok=None):
    b = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel); o = b.button(QDialogButtonBox.StandardButton.Ok); o.setText(ok or "OK"); o.setObjectName("go"); b.button(QDialogButtonBox.StandardButton.Cancel).setText(T("Abbrechen", "Cancel")); [x.setIcon(QIcon()) for x in b.buttons()]; b.accepted.connect(d.accept); b.rejected.connect(d.reject); return b


def combo(items, cur=None):
    c = QComboBox(); [c.addItem(t, k) for k, t in items]; i = c.findData(cur); c.setCurrentIndex(max(0, i)); return c


def spin(lo, hi, v, suf="", dec=0):
    s = QDoubleSpinBox() if dec else QSpinBox(); s.setRange(lo, hi); s.setValue(v); s.setSuffix(suf); return s


class PathRow(QWidget):
    def __init__(self, v, folder=False, flt=""):
        super().__init__(); h = QHBoxLayout(self); h.setContentsMargins(0, 0, 0, 0); self.e = QLineEdit(v or ""); b = QPushButton(T("Wählen …", "Choose…")); h.addWidget(self.e, 1); h.addWidget(b); b.clicked.connect(lambda: self._go(folder, flt))

    def _go(self, folder, flt):
        f = FD.open_dir(self, "", self.e.text()) if folder else FD.open_file(self, "", self.e.text(), flt)
        if f: self.e.setText(f)

    def text(self): return self.e.text().strip()


class SaveDialog(QDialog):
    """Ein Dialog fuer einzelne Fotos und Stapel"""

    def __init__(self, parent, o, n=1):
        super().__init__(parent); self.setWindowTitle(T("Speichern", "Save") if n == 1 else T(f"{n} Fotos speichern", f"Save {n} photos")); self.resize(560, 620); v = QVBoxLayout(self); t = QTabWidget(); v.addWidget(t, 1); o = dict(o)
        a = QWidget(); f = QFormLayout(a); self.fmt = combo(io.FORMATS.items(), o.get("fmt", "jpg")); self.q = spin(10, 100, o.get("quality", 92), " %"); self.bits = combo([(8, "8 Bit"), (16, "16 Bit")], o.get("bits", 8)); self.space = combo([(k, x[0]) for k, x in io.SPACES.items()], o.get("space", "srgb"))
        self.note = QLabel(); self.note.setObjectName("dim"); self.note.setWordWrap(True); f.addRow(T("Format", "Format"), self.fmt); f.addRow(T("Qualität", "Quality"), self.q); f.addRow(T("Farbtiefe", "Bit depth"), self.bits); f.addRow(T("Farbraum", "Colour space"), self.space); f.addRow(self.note)
        self.folder = PathRow(o.get("folder", ""), True); self.folder.e.setPlaceholderText(T("Ordner „Illuminator“ neben dem Original", "“Illuminator” folder next to the original")); self.name = QLineEdit(o.get("name", "{name}_illuminator")); self.name.setToolTip(T("Platzhalter: {name}, {nr}, {datum}", "Placeholders: {name}, {nr}, {date}")); self.over = QCheckBox(T("Vorhandene Dateien ersetzen (nie das Original)", "Replace existing files (never the original)")); self.over.setChecked(o.get("overwrite", False)); f.addRow(T("Ordner", "Folder"), self.folder); f.addRow(T("Dateiname", "File name"), self.name); f.addRow(self.over)
        self.sm = combo([("orig", T("Originalgröße", "Original size")), ("long", T("Lange Kante", "Long edge")), ("short", T("Kurze Kante", "Short edge")), ("width", T("Breite", "Width")), ("height", T("Höhe", "Height")), ("pct", T("Prozent", "Percent")), ("mp", T("Megapixel", "Megapixels"))], o.get("size_mode", "orig")); self.sz = spin(1, 60000, int(o.get("size", 2048))); self.noen = QCheckBox(T("Nicht vergrößern", "Do not enlarge")); self.noen.setChecked(o.get("no_enlarge", True)); self.ip = combo([("lanczos", "Lanczos"), ("cubic", T("Kubisch", "Cubic")), ("linear", "Linear")], o.get("interp", "lanczos")); self.dpi = spin(36, 2400, o.get("dpi", 300), " dpi"); self.os = combo([("none", T("Keine", "None")), ("low", T("Leicht", "Low")), ("std", "Standard"), ("high", T("Stark", "High"))], o.get("out_sharp", "none"))
        f.addRow(T("Größe", "Size"), self.sm); f.addRow("", self.sz); f.addRow("", self.noen); f.addRow(T("Vergrößern mit", "Enlarge with"), self.ip); f.addRow(T("Auflösung", "Resolution"), self.dpi); f.addRow(T("Ausgabeschärfe", "Output sharpening"), self.os); t.addTab(a, T("Datei", "File"))
        w = dict(o.get("wm", {})); b = QWidget(); f = QFormLayout(b); self.wm = QCheckBox(T("Wasserzeichen verwenden", "Use watermark")); self.wm.setChecked(w.get("on", False)); self.wt = QLineEdit(w.get("text", "")); self.wl = PathRow(w.get("logo", ""), flt="PNG, SVG, JPG (*.png *.svg *.jpg *.jpeg *.webp)"); self.wl.setToolTip(T("Logo oder eingescannte Unterschrift, am besten PNG mit Transparenz", "Logo or scanned signature, ideally a transparent PNG")); self.wf = combo([(x, x) for x in ["Sans"] + QFontDatabase.families()], w.get("font", "Sans")); self.ws = spin(2, 100, w.get("size", 22), " %"); self.wo = spin(5, 100, w.get("opacity", 60), " %"); self.wp = combo([(a_ + b_, x) for a_, b_, x in (("t", "l", T("Oben links", "Top left")), ("t", "c", T("Oben Mitte", "Top centre")), ("t", "r", T("Oben rechts", "Top right")), ("m", "c", T("Mitte", "Centre")), ("b", "l", T("Unten links", "Bottom left")), ("b", "c", T("Unten Mitte", "Bottom centre")), ("b", "r", T("Unten rechts", "Bottom right")))], w.get("pos", "br"))
        for l, x in (("", self.wm), ("Text", self.wt), (T("Schrift", "Font"), self.wf), ("Logo", self.wl), (T("Größe", "Size"), self.ws), (T("Deckkraft", "Opacity"), self.wo), (T("Position", "Position"), self.wp)): f.addRow(l, x)
        t.addTab(b, T("Wasserzeichen", "Watermark")); c = QWidget(); l = QVBoxLayout(c); l.addWidget(QLabel(T("Was darf in der gespeicherten Datei stehen?", "What may the saved file contain?"))); self.ck = {}
        for k, x, d in (("exif", T("Aufnahmedaten übernehmen", "Keep shooting data"), True), ("makernote", T("Herstellernotizen der Kamera behalten", "Keep camera maker notes"), False), ("strip_gps", T("Aufnahmeort entfernen", "Remove location"), True), ("strip_camera", T("Kameradaten entfernen", "Remove camera details"), False), ("strip_person", T("Namen, Beschreibung und Stichwörter entfernen", "Remove names, description and keywords"), False)): q = QCheckBox(x); q.setChecked(o.get(k, d)); self.ck[k] = q; l.addWidget(q)
        h = QLabel(T("JPEG XL und DNG speichern keine Aufnahmedaten.", "JPEG XL and DNG do not store shooting data.")); h.setObjectName("dim"); h.setWordWrap(True); l.addWidget(h); l.addStretch(1); t.addTab(c, T("Privatsphäre", "Privacy")); v.addWidget(buttons(self, T("Speichern", "Save"))); self.o = o; self.fmt.currentIndexChanged.connect(self._up); self.sm.currentIndexChanged.connect(self._up); self._up()

    def _up(self):
        f = self.fmt.currentData(); self.q.setEnabled(f in ("jpg", "webp", "avif", "jxl")); self.bits.setEnabled(f in ("png", "tif", "jxl")); self.space.setEnabled(f not in ("dng", "jxl")); self.sz.setEnabled(self.sm.currentData() != "orig"); self.note.setText({"dng": T("DNG ist das offene RAW-Format. Gespeichert wird ein fertig entwickeltes 16-Bit-DNG, das Lightroom, darktable und RawTherapee weiterbearbeiten können.", "DNG is the open RAW format. A developed 16-bit DNG is saved that Lightroom, darktable and RawTherapee can edit further."), "jxl": T("100 % speichert verlustfrei.", "100% saves losslessly.")}.get(f, ""))

    def opts(self): return dict(fmt=self.fmt.currentData(), quality=self.q.value(), bits=self.bits.currentData(), space=self.space.currentData(), folder=self.folder.text(), name=self.name.text(), overwrite=self.over.isChecked(), size_mode=self.sm.currentData(), size=self.sz.value(), no_enlarge=self.noen.isChecked(), interp=self.ip.currentData(), dpi=self.dpi.value(), out_sharp=self.os.currentData(), wm=dict(on=self.wm.isChecked(), text=self.wt.text(), logo=self.wl.text(), font=self.wf.currentData(), size=self.ws.value(), opacity=self.wo.value(), pos=self.wp.currentData()), **{k: q.isChecked() for k, q in self.ck.items()})


class MetaDialog(QDialog):
    def __init__(self, parent, m, info, card):
        super().__init__(parent); self.setWindowTitle(T("Metadaten", "Metadata")); self.resize(480, 520); v = QVBoxLayout(self); f = QFormLayout(); v.addLayout(f); self.w = {}
        for k, de, en in io.IPTC: e = QLineEdit(m.get(k, "")); self.w[k] = e; f.addRow(T(de, en), e)
        self.ai = QCheckBox(T("Kennzeichnen: nicht für KI-Training verwenden", "Mark as: not for AI training")); self.ai.setChecked(m.get("no_ai", False)); f.addRow(self.ai); h = QHBoxLayout(); a = QPushButton(T("Als Vorlage merken", "Save as template")); b = QPushButton(T("Vorlage einsetzen", "Use template")); h.addWidget(a); h.addWidget(b); v.addLayout(h); a.clicked.connect(lambda: card.update(self.data())); b.clicked.connect(lambda: [self.w[k].setText(card.get(k, "")) for k in self.w if card.get(k)])
        x = io.exif_summary(info); t = [(T("Kamera", "Camera"), x["camera"]), (T("Objektiv", "Lens"), x["lens"]), (T("Belichtung", "Exposure"), "  ".join(str(q) for q in (x["time"], x["f"], f"ISO {x['iso']}" if x["iso"] else "", x["focal"]) if q)), (T("Datum", "Date"), x["date"]), (T("Aufnahmeort", "Location"), T("gespeichert", "stored") if x["gps"] else T("keiner", "none"))]; g = QGroupBox(T("Aus der Kamera", "From the camera")); q = QFormLayout(g); [q.addRow(a_, QLabel(str(b_) or "–")) for a_, b_ in t]; v.addWidget(g); v.addStretch(1); v.addWidget(buttons(self))

    def data(self): return {**{k: e.text().strip() for k, e in self.w.items()}, "no_ai": self.ai.isChecked()}


class PickDialog(QDialog):
    """Welche Werkzeuge uebertragen?"""

    def __init__(self, parent, p, n):
        super().__init__(parent); self.setWindowTitle(T("Einstellungen übertragen", "Copy settings")); self.resize(420, 560); v = QVBoxLayout(self); v.addWidget(QLabel(T(f"Auf {n} Fotos übertragen:", f"Apply to {n} photos:"))); self.l = QListWidget(); v.addWidget(self.l, 1)
        for i, de, en, g, _ in P.SECTIONS:
            if g == "hidden": continue
            it = QListWidgetItem(T(de, en) + ("  ●" if P.changed(p, i) else "")); it.setData(256, i); it.setCheckState(Qt.CheckState.Checked if P.changed(p, i) and i not in ("spots", "geo", "faces", "skymask") else Qt.CheckState.Unchecked); self.l.addItem(it)
        v.addWidget(buttons(self, T("Übertragen", "Apply")))

    def secs(self): return [self.l.item(i).data(256) for i in range(self.l.count()) if self.l.item(i).checkState() == Qt.CheckState.Checked]


class SpacesDialog(QDialog):
    """Arbeitsbereiche: Werkzeuge waehlen und durch Ziehen ordnen"""

    def __init__(self, parent, ws, defaults):
        super().__init__(parent); self.setWindowTitle(T("Arbeitsbereiche", "Workspaces")); self.resize(520, 600); self.ws = {k: list(v) for k, v in ws.items()}; self.df = defaults; v = QVBoxLayout(self); h = QHBoxLayout(); self.c = QComboBox(); h.addWidget(self.c, 1); self.new = QLineEdit(); self.new.setPlaceholderText(T("Neuer Name", "New name")); h.addWidget(self.new)
        for t, f in ((T("Anlegen", "Create"), self._add), (T("Löschen", "Delete"), self._del), (T("Zurücksetzen", "Reset"), self._res)): b = QPushButton(t); b.clicked.connect(f); h.addWidget(b)
        v.addLayout(h); self.l = QListWidget(); self.l.setDragDropMode(QListWidget.DragDropMode.InternalMove); v.addWidget(self.l, 1); v.addWidget(buttons(self)); self.cur = None; self._fill(); self.c.currentIndexChanged.connect(self._show); self._show()

    def _fill(self): self.c.blockSignals(True); self.c.clear(); [self.c.addItem(k, k) for k in self.ws]; self.c.blockSignals(False)
    def _keep(self):
        if self.cur in self.ws: self.ws[self.cur] = [self.l.item(i).data(256) for i in range(self.l.count()) if self.l.item(i).checkState() == Qt.CheckState.Checked]

    def _show(self, *_):
        self._keep(); self.cur = self.c.currentData(); self.l.clear(); on = self.ws.get(self.cur, []); nm = {s[0]: T(s[1], s[2]) for s in P.SECTIONS if s[3] != "hidden"}
        for i in on + [k for k in nm if k not in on]: it = QListWidgetItem(nm[i]); it.setData(256, i); it.setCheckState(Qt.CheckState.Checked if i in on else Qt.CheckState.Unchecked); self.l.addItem(it)

    def _add(self):
        n = self.new.text().strip()
        if n and n not in self.ws: self._keep(); self.ws[n] = list(self.ws.get(self.cur, [])); self._fill(); self.c.setCurrentIndex(self.c.count() - 1); self._show(); self.new.clear()

    def _del(self):
        if len(self.ws) > 1 and self.cur not in self.df: self.ws.pop(self.cur); self.cur = None; self._fill(); self._show()

    def _res(self):
        if self.cur in self.df: self.ws[self.cur] = list(self.df[self.cur]); k = self.cur; self.cur = None; self._show()

    def result_(self): self._keep(); return self.ws


class SettingsDialog(QDialog):
    def __init__(self, parent, st, acts):
        super().__init__(parent); self.setWindowTitle(T("Einstellungen", "Settings")); self.resize(560, 560); v = QVBoxLayout(self); t = QTabWidget(); v.addWidget(t, 1); a = QWidget(); f = QFormLayout(a)
        self.lang = combo([("de", "Deutsch"), ("en", "English")], st.get("lang", "de")); self.theme = combo([("dark", T("Dunkel", "Dark")), ("light", T("Hell", "Light"))], st.get("theme", "dark")); self.fs = spin(7, 18, st.get("font", 10), " pt"); self.auto = QCheckBox(T("Fotos beim Öffnen automatisch verbessern", "Enhance photos automatically when opened")); self.auto.setChecked(st.get("auto", True)); self.side = QCheckBox(T("Bearbeitung zusätzlich neben dem Foto ablegen (.illuminator, .xmp)", "Also store edits next to the photo (.illuminator, .xmp)")); self.side.setChecked(st.get("sidecar", False))
        self.gpu = combo([("auto", T("Automatisch", "Automatic"))] + [(n, n) for n in GPU.names] + [("off", T("Nicht verwenden", "Do not use"))], st.get("gpu", "auto")); s = GPU.speed; used = [k for k, u in GPU.use.items() if u]
        gt = (f"{GPU.name}\n" + "\n".join(f"{T(*n)}: {T('Prozessor', 'CPU')} {s[k][0] * 1000:.0f} ms, {T('Grafikkarte', 'GPU')} {s[k][1] * 1000:.0f} ms → {T('Grafikkarte', 'GPU') if GPU.use[k] else T('Prozessor', 'CPU')}" for k, n in (("hue", ("Farben", "Colours")), ("lin_gain", ("Licht", "Light")), ("lut3d", ("Looks", "Looks")), ("wheels", ("Farbräder", "Color wheels"))) if k in s)) if GPU.ok else T("Keine nutzbare Grafikkarte gefunden, es rechnet der Prozessor.", "No usable graphics card found, the processor is used.") + (f"\n({GPU.err})" if GPU.err else "")
        g = QLabel(gt); g.setObjectName("dim"); g.setWordWrap(True); g.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        for l, x in ((T("Sprache", "Language"), self.lang), (T("Aussehen", "Appearance"), self.theme), (T("Schriftgröße", "Font size"), self.fs), ("", self.auto), ("", self.side), (T("Grafikkarte", "Graphics card"), self.gpu), ("", g)): f.addRow(l, x)
        t.addTab(a, T("Allgemein", "General")); b = QScrollArea(); b.setWidgetResizable(True); w = QWidget(); f = QFormLayout(w); self.k = {}
        for i, ac in acts.items():
            if not ac.text(): continue
            e = QKeySequenceEdit(ac.shortcut()); e.setClearButtonEnabled(True); self.k[i] = e; f.addRow(ac.text().replace("&", ""), e)
        b.setWidget(w); t.addTab(b, T("Tastenkürzel", "Shortcuts")); v.addWidget(buttons(self))

    def values(self): return dict(lang=self.lang.currentData(), theme=self.theme.currentData(), font=self.fs.value(), auto=self.auto.isChecked(), sidecar=self.side.isChecked(), gpu=self.gpu.currentData()), {k: e.keySequence().toString() for k, e in self.k.items()}


class ProofDialog(QDialog):
    def __init__(self, parent, cur):
        super().__init__(parent); self.setWindowTitle(T("Softproof", "Soft proof")); self.resize(480, 220); v = QVBoxLayout(self); f = QFormLayout(); v.addLayout(f); self.p = PathRow((cur or {}).get("icc", ""), flt="ICC (*.icc *.icm)"); fs = sorted({x for d in ("/usr/share/color/icc", os.path.expanduser("~/.local/share/icc")) for e in ("icc", "icm") for x in glob.glob(d + "/**/*." + e, recursive=True)}); c = QComboBox(); c.addItem(T("Installierte Profile …", "Installed profiles…"), ""); [c.addItem(os.path.basename(x), x) for x in fs]; c.currentIndexChanged.connect(lambda *_: c.currentData() and self.p.e.setText(c.currentData())); self.i = combo([(1, T("Relativ farbmetrisch", "Relative colorimetric")), (0, T("Wahrnehmung", "Perceptual"))], (cur or {}).get("intent", 1)); self.g = QCheckBox(T("Nicht druckbare Farben markieren", "Mark out-of-gamut colours")); self.g.setChecked((cur or {}).get("gamut", False))
        f.addRow("", c); f.addRow(T("Druckprofil", "Printer profile"), self.p); f.addRow(T("Umrechnung", "Intent"), self.i); f.addRow(self.g); v.addWidget(buttons(self))

    def value(self): return dict(icc=self.p.text(), intent=self.i.currentData(), gamut=self.g.isChecked()) if self.p.text() else None


class SheetDialog(QDialog):
    def __init__(self, parent, n): super().__init__(parent); self.setWindowTitle(T("Kontaktabzug", "Contact sheet")); v = QVBoxLayout(self); f = QFormLayout(); v.addLayout(f); self.c = spin(1, 10, 4); self.r = spin(1, 14, 5); self.t = QLineEdit(); self.n = QCheckBox(T("Dateinamen anzeigen", "Show file names")); self.n.setChecked(True); f.addRow(T("Spalten", "Columns"), self.c); f.addRow(T("Zeilen", "Rows"), self.r); f.addRow(T("Titel", "Title"), self.t); f.addRow(self.n); v.addWidget(buttons(self, T("PDF erstellen", "Create PDF")))


def sheet(path, items, cols, rows, title, names):
    """items: [(QImage, Name)]"""
    w = QPdfWriter(path); w.setPageLayout(QPageLayout(QPageSize(QPageSize.PageSizeId.A4), QPageLayout.Orientation.Portrait, QMarginsF(10, 10, 10, 10), QPageLayout.Unit.Millimeter)); w.setResolution(300); w.setTitle(title or AB.NAME); q = QPainter(w); W, H = w.width(), w.height(); top = 170 if title else 0; cw, ch = W / cols, (H - top) / rows
    for i, (im, n) in enumerate(items):
        k = i % (cols * rows)
        if not k and i: w.newPage()
        if not k and title: f = q.font(); f.setPointSize(16); q.setFont(f); q.drawText(QRectF(0, 0, W, 130), Qt.AlignmentFlag.AlignCenter, title)
        f = q.font(); f.setPointSize(7); q.setFont(f); r = QRectF((k % cols) * cw + 15, top + (k // cols) * ch + 15, cw - 30, ch - 30 - (50 if names else 0)); z = im.size().scaled(r.size().toSize(), Qt.AspectRatioMode.KeepAspectRatio); q.drawImage(QRectF(r.center().x() - z.width() / 2, r.center().y() - z.height() / 2, z.width(), z.height()), im)
        if names: q.drawText(QRectF(r.x(), r.bottom() + 4, r.width(), 46), Qt.AlignmentFlag.AlignCenter, q.fontMetrics().elidedText(n, Qt.TextElideMode.ElideMiddle, int(r.width())))
    q.end()


class About(QDialog):
    def __init__(self, parent):
        super().__init__(parent); self.setWindowTitle(T("Über Illuminator", "About Illuminator")); v = QVBoxLayout(self); v.setSpacing(8); l = QLabel(); from PySide6.QtSvg import QSvgRenderer; p = QPixmap(192, 192); p.fill(Qt.GlobalColor.transparent); q = QPainter(p); QSvgRenderer(S.LOGO.encode()).render(q); q.end(); p.setDevicePixelRatio(2); l.setPixmap(p); l.setAlignment(Qt.AlignmentFlag.AlignCenter); v.addWidget(l)
        x = QLabel(f"<h2 align=center>{AB.NAME} {AB.VERSION}</h2><p align=center><b>{T(*AB.BY)}</b><br>{AB.COPY}</p><p>{T('Fotobearbeitung mit Motiverkennung. Alles läuft auf diesem Rechner, kein Foto wird hochgeladen.', 'Photo editing with scene detection. Everything runs on this computer, no photo is uploaded.')}</p><p>{T('Freie Software unter der GNU GPL, Version 3 oder später. Ohne Garantie.', 'Free software under the GNU GPL, version 3 or later. No warranty.')}</p><p>{T('Verwendet', 'Uses')}: Qt, OpenCV, LibRaw, NumPy, Pillow, libheif, libjxl. {T('Erkennungsmodelle', 'Detection models')}: YuNet, PP-HumanSeg, MobileNetV2, U²-Net, MediaPipe, Sky Segmentation (xiongzhu666), FFDNet (Kai Zhang).</p><p>{T('Zusätzliche Looks', 'Additional looks')}: Pat David, Marc Roovers (CC BY-SA 4.0), slay (CC BY 4.0).</p>"); x.setWordWrap(True); x.setMinimumWidth(420); v.addWidget(x); b = QPushButton(T("Schließen", "Close")); b.clicked.connect(self.accept); v.addWidget(b)
