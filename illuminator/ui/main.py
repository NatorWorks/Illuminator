# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Sascha Pape
"""Hauptfenster"""
import copy, hashlib, json, os, sys, time
import numpy as np
from PySide6.QtCore import QEvent, QMimeData, QPointF, QRectF, QSettings, QSize, QStandardPaths, Qt, QTimer, QUrl
from PySide6.QtGui import QAction, QColor, QDesktopServices, QGuiApplication, QIcon, QImage, QKeySequence, QPainter, QPixmap
from PySide6.QtWidgets import (QApplication, QButtonGroup, QCheckBox, QComboBox, QGridLayout, QHBoxLayout, QInputDialog, QLabel, QListView, QListWidget, QListWidgetItem, QMainWindow, QMenu, QMessageBox, QProgressBar, QPushButton, QScrollArea, QSizePolicy, QSplitter, QStackedWidget, QTabWidget, QToolButton, QVBoxLayout, QWidget)
from .. import __about__ as AB, i18n
from ..engine import analyze as A, io, kernel as K, looks, params as P, pipeline as PL, presets as PR, skies
from ..engine.gpu import GPU
from ..i18n import T
from . import dialogs as DL, files as FD, style as S, work
from .canvas import Canvas
from .widgets import ColorButton, Curve, NoWheelCombo, Row, Scope, Section, Wheels, tool

DATA = os.path.join((os.environ.get("APPDATA") if sys.platform == "win32" else os.environ.get("XDG_DATA_HOME")) or os.path.expanduser("~/.local/share"), "illuminator")
HUES = ["#d94f4a", "#e08a3c", "#d9c23c", "#58a84e", "#3fa9a5", "#4a78d0", "#8b5cc4", "#c653a5"]
RATIOS = [("free", "Frei", "Free", None), ("orig", "Original", "Original", 0), ("1:1", "1:1", "1:1", 1), ("3:2", "3:2", "3:2", 1.5), ("4:3", "4:3", "4:3", 4 / 3), ("5:4", "5:4", "5:4", 1.25), ("7:5", "7:5", "7:5", 1.4), ("16:9", "16:9", "16:9", 16 / 9), ("2:1", "2:1", "2:1", 2), ("a4", "A4", "A4", 2 ** .5), ("2:3", "2:3 hoch", "2:3 portrait", 2 / 3), ("4:5", "4:5 hoch", "4:5 portrait", .8), ("9:16", "9:16 hoch", "9:16 portrait", 9 / 16)]


def default_spaces():
    by = lambda *g: [s[0] for s in P.SECTIONS if s[3] in g]
    return {T("Schnell", "Quick"): ["smart", "light", "color", "noise", "look", "geo"], T("Entwickeln", "Develop"): by("quick", "develop"), T("Porträt", "Portrait"): ["smart"] + by("portrait") + ["blur"], T("Farbe", "Color"): ["color"] + by("color"), T("Gezielt", "Targeted"): by("target"), T("Abschluss", "Finishing"): by("finish"), T("Alle", "All"): by("quick", "develop", "portrait", "color", "target", "finish")}


class Doc:
    """Ein geoeffnetes Foto mit Bearbeitungsverlauf"""

    def __init__(self, d): self.path, self.src, self.info, self.scene, self.feat, self.sharp = d["path"], d["src"], d["info"], d["scene"], d["feat"], d["sharp"]; self.R = PL.Renderer(self.src); self.p = P.defaults(); self.hist = []; self.pos = -1; self.cmp = None

    def commit(self):
        if self.pos >= 0 and self.hist[self.pos] == self.p: return False
        self.hist = self.hist[:self.pos + 1][-80:] + [copy.deepcopy(self.p)]; self.pos = len(self.hist) - 1; return True


class Main(QMainWindow):
    def __init__(self, st):
        super().__init__(); self.st = st; self.setWindowTitle(AB.NAME); self.setAcceptDrops(True); self.doc = None; self.files = []; self.meta = {}; self.items = {}; self.loader = None; self.lookT = None; self.gen = 0; self.expT = None; self.aiT = None; self.wanted = None; self.clip = None; self.proof = None; self.lastrgb = None; self.plugin = None; self.nocrop = False; self.tag = 0; self.card = self.st.setdefault("card", {}); self.store = PR.Store(os.path.join(DATA, "presets.json")); self.toolp = PR.Store(os.path.join(DATA, "werkzeug-presets.json")); looks.user_dir = os.path.join(DATA, "luts"); looks.lut.cache_clear()
        self.rt = work.RenderThread(); self.rt.ready.connect(self._rendered); self.rt.failed.connect(lambda m: self.say(T("Fehler bei der Berechnung: ", "Rendering error: ") + m)); self.rt.busy.connect(lambda b: self.busyL.setVisible(b)); self.tt = work.ThumbThread(); self.tt.ready.connect(self._thumb); self.save_t = QTimer(self); self.save_t.setSingleShot(True); self.save_t.setInterval(900); self.save_t.timeout.connect(self._store); self.full_t = QTimer(self); self.full_t.setSingleShot(True); self.full_t.setInterval(140); self.full_t.timeout.connect(lambda: self.render(True)); self.look_t = QTimer(self); self.look_t.setSingleShot(True); self.look_t.setInterval(500); self.look_t.timeout.connect(self._looks)
        self._acts(); self._ui(); self.rt.start(); self.tt.start(); self._enable()

    # ================= Aufbau
    def _acts(self):
        self.ac = {}

        def a(k, de, en, fn, key="", ic=None, check=False):
            x = QAction(T(de, en), self); x.setCheckable(check); (x.toggled if check else x.triggered).connect(fn if check else (lambda *_: fn())); x.setShortcut(QKeySequence(self.st.get("keys", {}).get(k, key))); ic and x.setIcon(S.icon(ic)); x.setToolTip(T(de, en) + (f"  ({x.shortcut().toString()})" if x.shortcut().toString() else "")); self.ac[k] = x; self.addAction(x); return x
        a("open", "Fotos öffnen …", "Open photos…", self.open_files, "Ctrl+O", "open"); a("folder", "Ordner öffnen …", "Open folder…", self.open_folder, "Ctrl+Shift+O", "folder"); a("save", "Speichern …", "Save…", self.save, "Ctrl+S", "save"); a("batch", "Ausgewählte Fotos speichern …", "Save selected photos…", self.save_batch, "Ctrl+Shift+S"); a("quit", "Beenden", "Quit", self.close, "Ctrl+Q")
        a("undo", "Rückgängig", "Undo", lambda: self.step(-1), "Ctrl+Z", "undo"); a("redo", "Wiederholen", "Redo", lambda: self.step(1), "Ctrl+Shift+Z", "redo"); a("copy", "Einstellungen kopieren", "Copy settings", self.copy_set, "Ctrl+C", "copy"); a("paste", "Einstellungen einfügen", "Paste settings", self.paste_set, "Ctrl+V", "paste"); a("sync", "Auf Auswahl übertragen …", "Apply to selection…", self.sync, "Ctrl+Shift+V"); a("autoall", "Automatik für Auswahl", "Auto enhance selection", self.auto_all, "Ctrl+Shift+A"); a("resetall", "Alles zurücksetzen", "Reset everything", self.reset_all, "Ctrl+R", "reset"); a("clipimg", "Bild in die Zwischenablage", "Copy image to clipboard", self.clipimg, "Ctrl+Alt+C")
        a("split", "Teilvergleich", "Split view", lambda on: self.set_cmp("split" if on else ""), "Y", "compare", True); a("side", "Nebeneinander", "Side by side", lambda on: self.set_cmp("side" if on else ""), "Shift+Y", None, True); a("keepA", "Stand als Vergleich merken", "Remember state for comparison", self.keep_a, "Ctrl+Alt+A"); a("fit", "Einpassen", "Fit", lambda: self.cv.set_zoom(0), "Ctrl+0", "fit"); a("one", "Originalgröße 100 %", "Actual size 100%", lambda: self.cv.set_zoom(1 / self.devicePixelRatioF()), "Ctrl+1", "one"); a("zin", "Vergrößern", "Zoom in", lambda: self.cv.set_zoom(self.cv.sc() * 1.25), "Ctrl++"); a("zout", "Verkleinern", "Zoom out", lambda: self.cv.set_zoom(self.cv.sc() / 1.25), "Ctrl+-"); a("grid", "Raster", "Grid", self.toggle_grid, "G", "grid", True); a("full", "Vollbild-Sichtung", "Full-screen review", self.review, "F11", None, True)
        a("loupe", "Lupe", "Magnifier", self._loupe, "L", "loupe", True); a("focus", "Fokusmaske", "Focus mask", lambda on: self.render(), "F", "target", True); a("eyezoom", "Zum Auge springen", "Jump to the eye", self.eyezoom, "E"); a("sample", "Farbmesspunkte", "Color sampler", self._sample, "I", "pick", True); a("proof", "Softproof …", "Soft proof…", self._proof, ""); a("auto", "Automatik neu anwenden", "Re-apply auto", lambda: self.workflow(self.doc.p["edit.workflow"] or "natural"), "A", "auto")
        a("next", "Nächstes Foto", "Next photo", lambda: self.go(1), "Right"); a("prev", "Voriges Foto", "Previous photo", lambda: self.go(-1), "Left"); [a(f"r{i}", f"{i} Sterne" if i else "Keine Sterne", f"{i} stars" if i else "No stars", (lambda i=i: self.rate(i)), str(i)) for i in range(6)]; a("pick", "Als Auswahl markieren", "Pick", lambda: self.flag(1), "P"); a("reject", "Verwerfen", "Reject", lambda: self.flag(-1), "X"); a("unflag", "Markierung entfernen", "Remove flag", lambda: self.flag(0), "U")
        a("meta", "Metadaten …", "Metadata…", self.metadlg, "Ctrl+I", "info"); a("metacopy", "Metadaten auf Auswahl übertragen", "Copy metadata to selection", self.metacopy, ""); a("print", "Drucken …", "Print…", self.print_, "Ctrl+P", "print"); a("sheet", "Kontaktabzug …", "Contact sheet…", self.sheet, "", "sheet"); a("lut", "Eigene .cube-Dateien hinzufügen …", "Add your own .cube files…", self.load_lut, "", "plus"); a("by", *AB.BY, lambda: DL.About(self).exec(), ""); a("coffee", "Projekt mit einem Kaffee unterstützen", "Support the project with a coffee", self.coffee, "", "cup"); a("spaces", "Arbeitsbereiche verwalten …", "Manage workspaces…", self.spaces, "", "sliders"); a("prefs", "Einstellungen …", "Settings…", self.prefs, "Ctrl+,", "gear"); a("about", "Über Illuminator", "About Illuminator", lambda: DL.About(self).exec(), ""); a("help", "Kurzanleitung", "Quick guide", self.help, "F1")

    def _menu(self):
        m = self.menuBar(); m.clear()
        if not m.cornerWidget(Qt.Corner.TopLeftCorner):  # Symbol und Name links neben dem Menü
            w = QWidget(m); w.setObjectName("appname"); h = QHBoxLayout(w); h.setContentsMargins(8, 0, 8, 0); h.setSpacing(7); i = QLabel(); i.setPixmap(QApplication.windowIcon().pixmap(QSize(20, 20), self.devicePixelRatioF())); h.addWidget(i); h.addWidget(QLabel(AB.NAME)); m.setCornerWidget(w, Qt.Corner.TopLeftCorner); w.show()
        for t, ks in ((T("&Datei", "&File"), "open folder - save batch clipimg - print sheet - quit"), (T("&Bearbeiten", "&Edit"), "undo redo - copy paste sync autoall - resetall - spaces prefs"), (T("&Ansicht", "&View"), "split side keepA - fit one zin zout - grid full - loupe focus eyezoom sample proof"), (T("&Foto", "&Photo"), "auto - prev next - r0 r1 r2 r3 r4 r5 - pick reject unflag - meta metacopy - lut"), (T("&Hilfe", "&Help"), "help - by about coffee")):
            u = m.addMenu(t); [u.addSeparator() if k == "-" else u.addAction(self.ac[k]) for k in ks.split()]

    def _ui(self):
        self._menu(); root = QWidget(); root.setObjectName("root"); self.setCentralWidget(root); V = QVBoxLayout(root); V.setContentsMargins(0, 0, 0, 0); V.setSpacing(0); bar = QHBoxLayout(); bar.setContentsMargins(8, 4, 8, 4); bar.setSpacing(3)

        def b(k): q = QToolButton(); q.setDefaultAction(self.ac[k]); q.setIconSize(QSize(20, 20)); q.setAccessibleName(self.ac[k].text()); bar.addWidget(q); return q
        o = b("open"); o.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon); o.setText(T("Öffnen", "Open")); [b(k) for k in ("folder", "undo", "redo", "auto", "copy", "paste")]; bar.addSpacing(14); self.dev = Row(T("Entwickeln", "Develop"), 0, 200, 100, T("Stärke der gesamten Bearbeitung. 0 zeigt das Original, 100 das Ergebnis.", "Strength of the whole edit. 0 shows the original, 100 the result.")); self.dev.setFixedWidth(230); self.dev.changed.connect(lambda v: self.set("edit.develop", v)); self.dev.done.connect(self.commit); bar.addWidget(self.dev); self.inv = QCheckBox(T("Negativ umkehren", "Invert negative")); self.inv.clicked.connect(lambda c: (self.set("edit.invert", c), self.commit())); bar.addWidget(self.inv); bar.addStretch(1); [b(k) for k in ("split", "loupe", "focus", "sample", "fit", "one", "grid")]; self.zl = QLabel("–"); self.zl.setObjectName("dim"); self.zl.setMinimumWidth(48); bar.addWidget(self.zl); b("coffee"); self.goB = QPushButton(T("Speichern …", "Save…")); self.goB.setObjectName("go"); self.goB.clicked.connect(lambda: self.save()); bar.addWidget(self.goB); V.addLayout(bar)
        self.sp = QSplitter(Qt.Orientation.Horizontal); V.addWidget(self.sp, 1); self.left = self._left(); self.sp.addWidget(self.left); mid = QSplitter(Qt.Orientation.Vertical); self.mid = mid; self.stack = QStackedWidget(); self.cv = Canvas(); self.stack.addWidget(self.cv); self.gridhost = QWidget(); QVBoxLayout(self.gridhost).setContentsMargins(0, 0, 0, 0); self.stack.addWidget(self.gridhost); mid.addWidget(self.stack); mid.addWidget(self._film()); mid.setStretchFactor(0, 1); mid.setSizes([700, 150]); mid.setCollapsible(0, False); self.sp.addWidget(mid); self.right = self._right(); self.sp.addWidget(self.right); self.sp.setStretchFactor(1, 1); self.sp.setSizes([270, 900, 350]); self.sp.setCollapsible(1, False)
        c = self.cv; c.zoomed.connect(self._zoomed); c.cropChanged.connect(lambda v: self.set("geo.crop", v, False)); c.done.connect(self.commit); c.clicked.connect(self._click); c.spotMoved.connect(self._spot); c.stroke.connect(self._stroke); c.gradMoved.connect(lambda g: self._gradput(g)); c.hover.connect(self._hover); c.drop.connect(self.add); c.faceClick.connect(self._face)
        sb = self.statusBar(); self.msg = QLabel(); sb.addWidget(self.msg, 1); self.pos = QLabel(); sb.addPermanentWidget(self.pos); self.busyL = QLabel(T("Rechnet …", "Working…")); self.busyL.hide(); sb.addPermanentWidget(self.busyL); self.bar = QProgressBar(); self.bar.setFixedWidth(180); self.bar.hide(); sb.addPermanentWidget(self.bar); self.stopB = QPushButton(T("Abbrechen", "Cancel")); self.stopB.hide(); self.stopB.clicked.connect(lambda: self.expT and setattr(self.expT, "go", False)); sb.addPermanentWidget(self.stopB); self.resize(1360, 860)

    def _left(self):
        t = QTabWidget(); t.setObjectName("panel"); t.setMinimumWidth(230); a = QScrollArea(); a.setObjectName("panel"); a.setWidgetResizable(True); a.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff); w = QWidget(); v = QVBoxLayout(w); v.setContentsMargins(12, 12, 12, 12); v.setSpacing(8); a.setWidget(w); self.scL = QLabel("–"); self.scL.setObjectName("scene"); h = QHBoxLayout(); l = QLabel(T("Erkanntes Motiv", "Detected scene")); l.setObjectName("dim"); v.addWidget(l); self.scC = NoWheelCombo(); [self.scC.addItem(T(*x), k) for k, x in A.SCENES.items()]; self.scC.setToolTip(T("Falsch erkannt? Hier das richtige Motiv wählen.", "Wrong? Choose the right scene here.")); self.scC.activated.connect(self._scene); v.addWidget(self.scC); self.scL.setWordWrap(True); v.addWidget(self.scL); l = QLabel(T("Arbeitsweise", "Workflow")); l.setObjectName("h"); v.addWidget(l); g = QGridLayout(); g.setSpacing(6); v.addLayout(g); self.wf = {}
        for i, (k, x) in enumerate(PR.WORKFLOWS.items()): b = QToolButton(); b.setText(T(x[0], x[1]).replace("&", "&&")); b.setToolTip(T(x[2], x[3])); b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon); b.setIconSize(QSize(98, 66)); b.setCheckable(True); b.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed); b.clicked.connect(lambda _, k=k: self.workflow(k)); self.wf[k] = b; g.addWidget(b, i // 2, i % 2)
        h = QHBoxLayout(); l = QLabel(T("Meine Presets", "My presets")); l.setObjectName("h"); h.addWidget(l, 1); h.addWidget(tool("plus", T("Aktuelle Bearbeitung als Preset speichern", "Save current edit as preset"), self.add_preset)); v.addLayout(h); self.pl = QListWidget(); self.pl.setMinimumHeight(120); self.pl.itemClicked.connect(lambda i: self.use_preset(i.text())); self.pl.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu); self.pl.customContextMenuRequested.connect(self._pmenu); v.addWidget(self.pl, 1); self._plist(); t.addTab(a, T("Presets", "Presets")); q = QWidget(); q.setObjectName("panel"); v = QVBoxLayout(q); v.setContentsMargins(8, 8, 8, 8); h = QHBoxLayout(); self.lg = NoWheelCombo(); self.lg.addItem(T("Alle Looks", "All looks"), ""); [self.lg.addItem(T(a_, b_), k) for k, a_, b_ in looks.GROUPS]; self.lg.currentIndexChanged.connect(self._lfilter); h.addWidget(self.lg, 1); v.addLayout(h); ab = QPushButton(S.icon("plus"), T("Eigene .cube-Dateien …", "Your own .cube files…")); ab.setToolTip(T("Hinzufügen per Klick oder die Dateien einfach ins Fenster ziehen. Rechtsklick auf einen eigenen Look: umbenennen oder löschen.", "Click to add, or drop the files onto the window. Right-click one of your looks to rename or delete it.")); ab.clicked.connect(lambda: self.load_lut()); v.addWidget(ab); self.ll = QListWidget(); self.ll.setViewMode(QListView.ViewMode.IconMode); self.ll.setIconSize(QSize(102, 68)); self.ll.setGridSize(QSize(112, 96)); self.ll.setResizeMode(QListView.ResizeMode.Adjust); self.ll.setMovement(QListView.Movement.Static); self.ll.setWordWrap(True); self.ll.itemClicked.connect(self._look); self.ll.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu); self.ll.customContextMenuRequested.connect(self._lmenu); v.addWidget(self.ll, 1); self.ls = Row(T("Stärke", "Strength"), 0, 100, 70); self.ls.changed.connect(lambda x: self.set("look.strength", x)); self.ls.done.connect(self.commit); v.addWidget(self.ls); self._lfill(); t.addTab(q, T("Looks", "Looks")); return t

    def _film(self):
        w = QWidget(); v = QVBoxLayout(w); v.setContentsMargins(6, 4, 6, 4); v.setSpacing(2); h = QHBoxLayout(); self.cnt = QLabel(); self.cnt.setObjectName("dim"); h.addWidget(self.cnt); h.addStretch(1); self.flt = NoWheelCombo(); [self.flt.addItem(t, k) for k, t in (("all", T("Alle Fotos", "All photos")), ("pick", T("Nur Auswahl", "Picks only")), ("nrej", T("Ohne Verworfene", "Without rejected")), ("s1", "★ +"), ("s3", "★★★ +"), ("s5", "★★★★★"), ("ed", T("Bearbeitet", "Edited")))]; self.flt.currentIndexChanged.connect(self._filter); self.srt = NoWheelCombo(); [self.srt.addItem(t, k) for k, t in (("name", T("Nach Name", "By name")), ("date", T("Nach Datum", "By date")), ("rate", T("Nach Sternen", "By rating")))]; self.srt.currentIndexChanged.connect(self._sort); h.addWidget(self.flt); h.addWidget(self.srt); v.addLayout(h); self.fl = QListWidget(); self.fl.setViewMode(QListView.ViewMode.IconMode); self.fl.setMovement(QListView.Movement.Static); self.fl.setSelectionMode(QListWidget.SelectionMode.ExtendedSelection); self.fl.currentItemChanged.connect(lambda i, _: i and self.load(i.data(256))); self.fl.itemDoubleClicked.connect(lambda _: self.ac["grid"].setChecked(False)); self.fl.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu); self.fl.customContextMenuRequested.connect(self._fmenu); v.addWidget(self.fl, 1); self.filmw = w; self.filmv = v; self._filmsize(False); return w

    def _filmsize(self, big): self.fl.setIconSize(QSize(210, 150) if big else QSize(110, 74)); self.fl.setGridSize(QSize(226, 190) if big else QSize(122, 104)); self.fl.setFlow(QListView.Flow.LeftToRight); self.fl.setWrapping(big); self.fl.setResizeMode(QListView.ResizeMode.Adjust); self.fl.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded if big else Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

    def _right(self):
        w = QWidget(); w.setObjectName("panel"); w.setAttribute(Qt.WidgetAttribute.WA_StyledBackground); w.setMinimumWidth(310); v = QVBoxLayout(w); v.setContentsMargins(0, 6, 0, 0); v.setSpacing(4); h = QHBoxLayout(); h.setContentsMargins(10, 0, 6, 0); self.sk = NoWheelCombo(); [self.sk.addItem(T(b, c), a) for a, b, c in Scope.KINDS]; self.sk.currentIndexChanged.connect(self._scope); h.addWidget(self.sk, 1); self.shL = QLabel(); self.shL.setObjectName("dim"); self.shL.setToolTip(T("Schärfewert der schärfsten Stellen, bei Gesichtern der Augenpartie", "Sharpness of the sharpest areas, or of the eyes for faces")); h.addWidget(self.shL); v.addLayout(h); self.scope = Scope(); v.addWidget(self.scope); h = QHBoxLayout(); h.setContentsMargins(10, 0, 6, 0); self.wsC = NoWheelCombo(); self.wsC.setToolTip(T("Arbeitsbereich", "Workspace")); h.addWidget(self.wsC, 1); self.onlyC = tool("mask", T("Nur geänderte Werkzeuge zeigen", "Show changed tools only"), lambda on: self._layout_secs(), True); h.addWidget(self.onlyC); h.addWidget(tool("sliders", T("Arbeitsbereiche verwalten", "Manage workspaces"), self.spaces)); v.addLayout(h); self.sa = QScrollArea(); self.sa.setObjectName("panel"); self.sa.setWidgetResizable(True); self.sa.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff); q = QWidget(); self.sv = QVBoxLayout(q); self.sv.setContentsMargins(4, 0, 4, 0); self.sv.setSpacing(0); self.sa.setWidget(q); v.addWidget(self.sa, 1); self.secs = {}; self.ctl = {}
        for sid, de, en, grp, cs in P.SECTIONS:
            if grp == "hidden": continue
            s = Section(sid, T(de, en).replace('&', '&&')); self.secs[sid] = s; s.toggled.connect(self._sec); s.reset.connect(self.reset_sec); s.eye.connect(self._eye); getattr(self, "_x_" + sid, lambda s: None)(s)
            for c in cs: self._control(s, sid, c)
            getattr(self, "_y_" + sid, lambda s: None)(s); self.sv.addWidget(s)
        self.sv.addStretch(1); self.spc = self.st.get("spaces") or default_spaces(); self._spfill(); self.wsC.currentIndexChanged.connect(self._layout_secs); self._layout_secs(); return w

    def _control(self, s, sid, c):
        k = f"{sid}.{c['k']}"; tip = T(c["tde"], c["ten"])
        if c["t"] == "slider":
            gr = {"finish.temp": ["#4a78d0", "#888", "#e0a03c"], "finish.tint": ["#58a84e", "#888", "#c653a5"], "skintone.warmth": ["#d98a9a", "#c9a27f", "#d9b04f"]}.get(k); gr = ["#222", HUES[[b[0] for b in P.BANDS].index(c["k"])]] if sid == "bw" and c["k"] in [b[0] for b in P.BANDS] else gr
            w = Row(T(c["de"], c["en"]), c["lo"], c["hi"], c["d"], tip, gr); w.changed.connect(lambda v, k=k: self.set(k, v)); w.done.connect(self.commit)
        elif c["t"] == "option":
            w = QWidget(); h = QHBoxLayout(w); h.setContentsMargins(0, 2, 0, 4); l = QLabel(T(c["de"], c["en"])); l.setObjectName("dim"); b = NoWheelCombo(); [b.addItem(T(q[1], q[2]), q[0]) for q in c["opts"]]; b.setAccessibleName(l.text()); h.addWidget(l); h.addWidget(b, 1); w.setToolTip(tip); b.activated.connect(lambda _, k=k, b=b: (self.set(k, b.currentData()), self.commit())); w.set = lambda v, b=b: b.setCurrentIndex(max(0, b.findData(v)))
        elif c["t"] == "bool": w = QCheckBox(T(c["de"], c["en"])); w.setToolTip(tip); w.clicked.connect(lambda v, k=k: (self.set(k, v), self.commit())); w.set = w.setChecked
        elif c["t"] == "color": w = ColorButton(T(c["de"], c["en"]), c["d"]); w.changed.connect(lambda v, k=k: self.set(k, v)); w.done.connect(self.commit)
        else: return
        self.ctl[k] = w; s.lay.addWidget(w)

    def _btns(self, s, *xs):
        h = QHBoxLayout(); r = []
        for t, f, *c in xs: b = QPushButton(t); b.setCheckable(bool(c)); (b.toggled if c else b.clicked).connect(f if c else (lambda *_, f=f: f())); h.addWidget(b); r.append(b)
        s.lay.addLayout(h); return r

    # --- besondere Werkzeuge
    def _x_smart(self, s): self._btns(s, (T("Automatik", "Auto"), lambda: self.workflow(self.doc.p["edit.workflow"] or "natural")))

    def _x_levels(self, s):
        self.lvc = NoWheelCombo(); [self.lvc.addItem(t, k) for k, t in (("rgb", "RGB"), ("r", T("Rot", "Red")), ("g", T("Grün", "Green")), ("b", T("Blau", "Blue")))]; s.lay.addWidget(self.lvc); self.lvc.currentIndexChanged.connect(lambda: self.sync_ui("levels")); self.lvr = []
        for i, (de, en, lo, hi, d) in enumerate((("Schwarz", "Black", 0, 254, 0), ("Mitte", "Midtone", .1, 9.99, 1.), ("Weiß", "White", 1, 255, 255), ("Ausgabe Schwarz", "Output black", 0, 255, 0), ("Ausgabe Weiß", "Output white", 0, 255, 255))): r = Row(T(de, en), lo, hi, d); self.lvr.append(r); s.lay.addWidget(r); r.changed.connect(lambda v, i=i: self._lvl(i, v)); r.done.connect(self.commit)
        self._btns(s, (T("Auto Ton", "Auto tone"), lambda: self._autolev(False)), (T("Auto Farbe", "Auto colour"), lambda: self._autolev(True)))

    def _lvl(self, i, v): d = copy.deepcopy(self.doc.p["levels.data"]); d[self.lvc.currentData()][i] = v; self.set("levels.data", d)

    def _autolev(self, per):
        a = self.doc.src.small(500).reshape(-1, 3) / 257.; d = copy.deepcopy(P.DEFAULTS["levels.data"]); y = a @ np.array([.2126, .7152, .0722]); q = lambda z: (float(np.quantile(z, .003)), float(np.quantile(z, .997)))
        if per:
            for i, k in enumerate("rgb"): lo, hi = q(a[:, i]); m = np.clip((np.median(a[:, i]) - lo) / max(1, hi - lo), .05, .95); mm = np.clip((np.median(y) - q(y)[0]) / max(1, q(y)[1] - q(y)[0]), .05, .95); d[k] = [round(min(120, lo)), round(float(np.clip(1 + (np.log(m) / np.log(mm) - 1) * .6, .6, 1.6)), 2), round(max(135, hi)), 0, 255]
        else: lo, hi = q(y); d["rgb"] = [round(min(120, lo)), 1.0, round(max(135, hi)), 0, 255]
        self.set("levels.data", d); self.commit(); self.sync_ui()

    def _x_curves(self, s):
        self.cc = NoWheelCombo(); [self.cc.addItem(t, k) for k, t in (("l", T("Helligkeit", "Luminosity")), ("rgb", "RGB"), ("r", T("Rot", "Red")), ("g", T("Grün", "Green")), ("b", T("Blau", "Blue")))]; self.cc.setCurrentIndex(1); s.lay.addWidget(self.cc); self.cw = Curve(); s.lay.addWidget(self.cw); self.cc.currentIndexChanged.connect(lambda: self.sync_ui("curves")); self.cw.changed.connect(self._curve); self.cw.done.connect(self.commit); pr = {"lin": [[0, 0], [1, 1]], "s1": [[0, 0], [.25, .2], [.75, .8], [1, 1]], "s2": [[0, 0], [.25, .14], [.75, .86], [1, 1]], "matt": [[0, .08], [.25, .24], [.75, .79], [1, .96]], "hell": [[0, 0], [.5, .6], [1, 1]], "dunkel": [[0, 0], [.5, .4], [1, 1]]}; self._combo(s, [("", T("Kurven-Presets", "Curve presets")), ("lin", "Linear"), ("s1", T("Leichter Kontrast", "Light contrast")), ("s2", T("Starker Kontrast", "Strong contrast")), ("matt", "Matt"), ("hell", T("Aufhellen", "Brighten")), ("dunkel", T("Abdunkeln", "Darken"))], lambda k: k and (self._curve(copy.deepcopy(pr[k])), self.commit(), self.sync_ui()))

    def _combo(self, s, items, fn): c = NoWheelCombo(); [c.addItem(t, k) for k, t in items]; c.activated.connect(lambda _: (fn(c.currentData()), items[0][0] == "" and c.setCurrentIndex(0))); s.lay.addWidget(c); return c
    def _curve(self, pts): d = copy.deepcopy(self.doc.p["curves.data"]); d[self.cc.currentData()] = [list(map(float, p)) for p in pts]; self.set("curves.data", d)

    def _y_color(self, s): self.skyL = QLabel(); self.skyL.setObjectName("dim"); self.skyL.setWordWrap(True); s.lay.addWidget(self.skyL)
    def _y_sharp(self, s): self._btns(s, (T("Schärfemaske zeigen", "Show mask"), lambda on: self.ac["focus"].setChecked(on), 1), (T("Zum Auge", "To the eye"), self.eyezoom))

    def _x_noise(self, s): self.aiB = self._btns(s, (T("KI-Entrauschung starten", "Start AI denoise"), self._aigo))[0]; self.hoB = self._btns(s, (T("Hotpixel entfernen", "Remove hot pixels"), self._hotgo))[0]; self.hoL = QLabel(); self.hoL.setObjectName("dim"); self.hoL.setWordWrap(True); self.hoL.hide(); s.lay.addWidget(self.hoL); self.aiP = QProgressBar(); self.aiP.setRange(0, 100); self.aiP.hide(); s.lay.addWidget(self.aiP); self.aiL = QLabel(); self.aiL.setObjectName("dim"); self.aiL.setWordWrap(True); self.aiL.hide(); s.lay.addWidget(self.aiL)

    def _hotgo(self): self.set("noise.hot", 0 if self.doc.p["noise.hot"] else 50); self.commit()

    def _hotinfo(self):
        d = self.doc; v = d.p["noise.hot"]; self.hoB.setText(T("Hotpixel wieder zeigen", "Show hot pixels again") if v else T("Hotpixel entfernen", "Remove hot pixels")); h = d.src.hotlv; ok = bool(v and h and h[0] == v); self.hoL.setVisible(ok)
        if ok: self.hoL.setText((T("Keine Hotpixel gefunden.", "No hot pixels found.") if not h[2] else T(f"{h[2]} Hotpixel entfernt", f"{h[2]} hot pixels removed")) + (T(" (in den Sensordaten gesucht)", " (searched in sensor data)") if d.src.hot[1] and h[2] else ""))

    def _aigo(self): self.set("noise.ai", 0 if self.doc.p["noise.ai"] else 85); self.commit()

    def _aicheck(self):
        """Startet oder stoppt das Netz passend zu den Reglern"""
        d = self.doc; p = d.p if d else None; need = bool(d and p["noise.ai"] > 0 and "noise" not in p["edit.disabled"] and not d.src.ai_ready(p)); self.aiB.setText(T("KI-Entrauschung entfernen", "Remove AI denoise") if d and p["noise.ai"] else T("KI-Entrauschung starten", "Start AI denoise"))
        if self.aiT:
            if not need or self.aiT.src is not d.src or self.aiT.power != d.src.ai_key(p): self.aiT.go = False
            return
        if need and self.aierr != (id(d.src), d.src.ai_key(p)):
            self.aiT = work.AiThread(d.src, d.src.ai_key(p), p["noise.hot"], self); self.aiT.step.connect(lambda q: (self.aiP.setValue(int(q * 100)), self.aiL.setText(T(f"KI entrauscht … {q * 100:.0f} %", f"AI denoising… {q * 100:.0f}%")))); self.aiT.done.connect(self._aidone); self.aiT.finished.connect(self._aiend); self.aiP.setValue(0); self.aiP.show(); self.aiL.setText(T("KI entrauscht …", "AI denoising…")); self.aiL.show(); self.say(T("KI entrauscht das Foto. Du kannst währenddessen weiterarbeiten.", "AI is denoising the photo. You can keep working.")); self.aiT.start()

    aierr = None

    def _aidone(self, src, power, err):
        if err: self.aierr = (id(self.aiT.src), power); QMessageBox.warning(self, AB.NAME, T("Die KI-Entrauschung ist fehlgeschlagen: ", "AI denoise failed: ") + err)
        elif src is not None and self.doc and src is self.doc.src: self.render(True); self.say(T("KI-Entrauschung fertig. Mit dem Regler bestimmst du, wie stark sie wirkt.", "AI denoise finished. The slider sets how strongly it applies."))

    def _aiend(self):
        from ..engine import ai; self.aiT.deleteLater(); self.aiT = None; self.aiP.hide(); self.aiL.setText(T("Gerechnet mit: ", "Computed on: ") + ai.info); self._aicheck()

    def _x_faces(self, s): l = QLabel(T("Klick auf ein Gesicht nimmt es aus oder wieder auf. Klick daneben markiert ein übersehenes Gesicht.", "Click a face to exclude or include it. Click elsewhere to mark a missed face.")); l.setWordWrap(True); l.setObjectName("dim"); s.lay.addWidget(l); self.faL = QLabel(); s.lay.addWidget(self.faL); self.faB, _ = self._btns(s, (T("Auf dem Foto wählen", "Choose on photo"), lambda on: self.mode("face" if on else ""), 1), (T("Eigene entfernen", "Remove manual"), lambda: (self.set("faces.manual", []), self.commit())))
    def _y_face(self, s): self.pfw = QWidget(); QVBoxLayout(self.pfw).setContentsMargins(0, 6, 0, 0); s.lay.addWidget(self.pfw); self.pfn = None

    def _perface(self):
        d = self.doc; n = tuple(f["i"] for f in d.R.faces) if d else ()
        if n == self.pfn: return
        self.pfn = n; l = self.pfw.layout()
        while l.count(): x = l.takeAt(0).widget(); x and x.deleteLater()
        if len(n) < 2: return
        for i in n: r = Row(T(f"Gesichtslicht Person {i + 1}", f"Face light person {i + 1}"), 0, 100, 100); r.set(d.p["face.per_face"].get(str(i), {}).get("light", 100)); r.changed.connect(lambda v, i=i: self.set("face.per_face", {**self.doc.p["face.per_face"], str(i): {"on": v > 0, "light": v}})); r.done.connect(self.commit); l.addWidget(r)

    def _x_look(self, s): self.lkL = QLabel(); s.lay.addWidget(self.lkL); self._btns(s, (T("Looks öffnen", "Open looks"), lambda: self.left.setCurrentIndex(1)), (T("Look entfernen", "Remove look"), lambda: (self.set("look.id", ""), self.commit())))
    def _x_wheels(self, s): self.ww = Wheels(); s.lay.addWidget(self.ww); self.ww.changed.connect(lambda d: self.set("wheels.data", d)); self.ww.done.connect(self.commit)

    def _x_sel(self, s):
        h = QHBoxLayout(); h.setSpacing(3); self.sg = QButtonGroup(self)
        for i, (k, de, en, _) in enumerate(P.BANDS): b = QToolButton(); b.setCheckable(True); b.setFixedSize(30, 26); b.setToolTip(T(de, en)); b.setAccessibleName(T(de, en)); b.setStyleSheet(f"QToolButton{{background:{HUES[i]};border-radius:6px;border:2px solid transparent}}QToolButton:checked{{border:2px solid {S.C['text']}}}"); self.sg.addButton(b, i); h.addWidget(b)
        self.sg.button(0).setChecked(True); s.lay.addLayout(h); self.sgl = QLabel(); s.lay.addWidget(self.sgl); self.sr = []; self.sg.idClicked.connect(lambda _: self.sync_ui("sel"))
        for i, (de, en) in enumerate((("Farbton", "Hue"), ("Sättigung", "Saturation"), ("Luminanz", "Luminance"))): r = Row(T(de, en), -100, 100, 0); self.sr.append(r); s.lay.addWidget(r); r.changed.connect(lambda v, i=i: self._sel(i, v)); r.done.connect(self.commit)
        self.iso, _ = self._btns(s, (T("Isolieren", "Isolate"), lambda on: self.show_im(), 1), (T("Farbe im Foto wählen", "Pick from photo"), lambda: self.mode("bandpick")))

    def _sel(self, i, v): d = copy.deepcopy(self.doc.p["sel.data"]); d[P.BANDS[self.sg.checkedId()][0]][i] = v; self.set("sel.data", d)

    def _x_grad(self, s):
        self._btns(s, (T("Linear", "Linear"), lambda: self._gadd("linear")), (T("Radial", "Radial"), lambda: self._gadd("radial")), (T("Himmel", "Sky"), lambda: self._gadd("sky"))); h = QHBoxLayout(); self.gc = NoWheelCombo(); self.gc.activated.connect(lambda _: (self.sync_ui("grad"), self.mode("grad"))); h.addWidget(self.gc, 1); h.addWidget(tool("copy", T("Filter verdoppeln", "Duplicate filter"), self._gdup)); h.addWidget(tool("trash", T("Filter löschen", "Delete filter"), self._gdel)); s.lay.addLayout(h); self.gw = QWidget(); v = QVBoxLayout(self.gw); v.setContentsMargins(0, 0, 0, 0); v.setSpacing(3); s.lay.addWidget(self.gw); self.gr = {}; self.gon = QCheckBox(T("Eingeschaltet", "Enabled")); self.ginv = QCheckBox(T("Seiten tauschen", "Swap sides")); [v.addWidget(x) for x in (self.gon, self.ginv)]; self.gon.clicked.connect(lambda c: self._gset("on", c, 1)); self.ginv.clicked.connect(lambda c: self._gset("invert", c, 1))
        for k, de, en, lo, hi, d in (("blend", "Deckkraft", "Blend", 0, 100, 100), ("size", "Größe", "Size", 0, 200, 100), ("feather", "Weiche Kante", "Feather", 0, 100, 50), ("aspect", "Form", "Shape", -100, 100, 0), ("rot", "Drehung", "Rotation", 0, 359, 0)): r = Row(T(de, en), lo, hi, d); self.gr[k] = r; v.addWidget(r); r.changed.connect(lambda x, k=k: self._gset(k, x)); r.done.connect(self.commit)
        h = QHBoxLayout(); self.gs = QButtonGroup(self); self.gsb = []
        for i in (0, 1): b = QPushButton(); b.setCheckable(True); self.gs.addButton(b, i); h.addWidget(b); self.gsb.append(b)
        self.gsb[0].setChecked(True); self.gs.idClicked.connect(lambda _: self.sync_ui("grad")); v.addLayout(h); self.ga = {}
        for k, de, en, lo in (("exposure", "Belichtung", "Exposure", -100), ("contrast", "Kontrast", "Contrast", -100), ("highlights", "Lichter", "Highlights", -100), ("shadows", "Tiefen", "Shadows", -100), ("whites", "Weiß", "Whites", -100), ("blacks", "Schwarz", "Blacks", -100), ("temp", "Farbtemperatur", "Temperature", -100), ("tint", "Tönung", "Tint", -100), ("saturation", "Sättigung", "Saturation", -100), ("vibrance", "Dynamik", "Vibrance", -100), ("texture", "Textur", "Texture", -100), ("clarity", "Klarheit", "Clarity", -100), ("atmosphere", "Atmosphäre", "Atmosphere", -100), ("sky", "Himmel verstärken", "Sky enhance", 0), ("greens", "Grüntöne", "Greens", 0), ("browns", "Brauntöne", "Browns", 0)):
            r = Row(T(de, en), lo, 200 if lo == 0 else 100, 0); self.ga[k] = r; v.addWidget(r); r.changed.connect(lambda x, k=k: self._gadj(k, x)); r.done.connect(self.commit)
            if lo == 0: c = NoWheelCombo(); [c.addItem(T(x[0], x[1]), q) for q, x in {"sky": P.SKIES, "greens": P.GREENS, "browns": P.BROWNS}[k].items()]; self.ga[k + "_recipe"] = c; v.addWidget(c); c.activated.connect(lambda _, k=k, c=c: (self._gadj(k + "_recipe", c.currentData()), self.commit()))
        self.gww = Wheels(); v.addWidget(self.gww); self.gww.changed.connect(lambda d: self._gadj("wheels", d)); self.gww.done.connect(self.commit)

    def _g(self): i = self.gc.currentIndex(); L = self.doc.p["grad.items"] if self.doc else []; return (i, L[i]) if 0 <= i < len(L) else (-1, None)

    def _gput(self, i, g, commit=False):
        L = copy.deepcopy(self.doc.p["grad.items"]); L[i] = g; self.set("grad.items", L)
        if commit: self.commit()

    def _gradput(self, g):
        i, o = self._g()
        if o is not None: self._gput(i, copy.deepcopy(g))

    def _gset(self, k, v, commit=False):
        i, g = self._g()
        if g: self._gput(i, {**copy.deepcopy(g), k: v}, commit)

    def _gadj(self, k, v):
        i, g = self._g()
        if g: g = copy.deepcopy(g); g["ab"[self.gs.checkedId()]][k] = v; self._gput(i, g)

    def _gadd(self, shape): self.set("grad.items", copy.deepcopy(self.doc.p["grad.items"]) + [P.new_grad(shape)]); self.sync_ui(); self.gc.setCurrentIndex(self.gc.count() - 1); self.sync_ui(); self.commit(); self.mode("grad"); self._skysay() if shape == "sky" else None

    def _gdup(self):
        i, g = self._g()
        if g: self.set("grad.items", copy.deepcopy(self.doc.p["grad.items"]) + [copy.deepcopy(g)]); self.sync_ui(); self.gc.setCurrentIndex(self.gc.count() - 1); self.sync_ui(); self.commit()

    def _gdel(self):
        i, g = self._g()
        if g: L = copy.deepcopy(self.doc.p["grad.items"]); L.pop(i); self.set("grad.items", L); self.sync_ui(); self.commit()

    def _x_skymask(self, s):
        self.smL = QLabel(); self.smL.setObjectName("dim"); self.smL.setWordWrap(True); s.lay.addWidget(self.smL); self.smB, self.smE = self._btns(s, (T("Hinzumalen", "Paint in"), lambda on: self._brush(on, True), 1), (T("Wegradieren", "Erase"), lambda on: self._brush(on, False), 1)); self.br = {}
        for k, de, en, lo, hi, d in (("size", "Pinselgröße", "Brush size", 1, 100, 20), ("soft", "Weichheit", "Softness", 0, 100, 50), ("flow", "Deckkraft", "Flow", 1, 100, 100)): r = Row(T(de, en), lo, hi, d); self.br[k] = r; s.lay.addWidget(r); r.changed.connect(lambda *_: self._bsize())
        self._btns(s, (T("Pinselstriche löschen", "Clear strokes"), lambda: (self.set("skymask.strokes", []), self.commit())))

    def _bsize(self): self.cv.brush = (self.br["size"].bar.v / 100) ** 1.7 * .16 + .002; self.cv.update()
    def _brush(self, on, add):
        o = self.smE if add else self.smB
        if on: o.blockSignals(True); o.setChecked(False); o.blockSignals(False)
        self.badd = add; self._bsize(); self.mode("mask" if on or o.isChecked() else "")

    def _x_skyrep(self, s):
        self.srl = QListWidget(); self.srl.setViewMode(QListView.ViewMode.IconMode); self.srl.setIconSize(QSize(82, 48)); self.srl.setGridSize(QSize(92, 74)); self.srl.setMovement(QListView.Movement.Static); self.srl.setResizeMode(QListView.ResizeMode.Adjust); self.srl.setFixedHeight(236); s.lay.addWidget(self.srl)
        for k, x in [("", ("Original", "Original"))] + list(skies.SKIES.items()): it = QListWidgetItem(T(*x)); it.setData(256, k); self.srl.addItem(it)
        self.srl.itemClicked.connect(lambda i: (self.set("skyrep.id", i.data(256)), self.commit(), self._skysay())); self._btns(s, (T("Eigenes Himmelfoto …", "Own sky photo…"), self._ownsky)); self.srdone = False

    def _ownsky(self):
        f = FD.open_file(self, "", self.st.get("dir", ""), self._filter_str())
        if f: self.set("skyrep.id", "file:" + f); self.commit(); self._skysay()

    def _skysay(self):
        fr = self.doc.src.get_sky()[1]; self.say(T(f"Himmel erkannt: {fr * 100:.0f} % des Fotos.", f"Sky found: {fr * 100:.0f}% of the photo.") if fr > .004 else T("Kein Himmel erkannt. Unter „Himmelsmaske“ lässt er sich aufmalen.", "No sky found. You can paint it under “Sky Mask”."))

    def _x_spots(self, s):
        l = QLabel(T("Klick entfernt einen Fleck, Ziehen eine Linie. Der gestrichelte Kreis ist die Quelle und lässt sich verschieben.", "Click removes a spot, drag removes a line. The dashed circle is the source and can be moved.")); l.setWordWrap(True); l.setObjectName("dim"); s.lay.addWidget(l); self.spB, = self._btns(s, (T("Flecken auf dem Foto entfernen", "Remove spots on photo"), lambda on: (self._spbrush(), self.mode("spot" if on else "")), 1)); self.spm = self._combo(s, [("heal", T("Heilen (passt sich an)", "Heal (blends in)")), ("clone", T("Stempeln (genaue Kopie)", "Clone (exact copy)"))], lambda k: self._spset("mode", k)); self.spr = {}
        for k, de, en, lo, hi, d in (("r", "Größe", "Size", 1, 100, 18), ("feather", "Weiche Kante", "Feather", 0, 100, 40), ("opacity", "Deckkraft", "Opacity", 0, 100, 100)): r = Row(T(de, en), lo, hi, d); self.spr[k] = r; s.lay.addWidget(r); r.changed.connect(lambda v, k=k: self._spset(k, v)); r.done.connect(self.commit)
        self._btns(s, (T("Neue Quelle", "New source"), self._spsrc), (T("Fleck löschen", "Delete spot"), self._spdel))

    def _rad(self): return (self.spr["r"].bar.v / 100) ** 1.8 * .12 + .0012
    def _spbrush(self): self.cv.brush = self._rad()

    def _spset(self, k, v):
        if k == "r": self._spbrush(); v = self._rad(); self.cv.update()
        i = self.cv.sel; L = self.doc.p["spots.items"] if self.doc else []
        if 0 <= i < len(L) and self.cv.mode == "spot": L = copy.deepcopy(L); L[i][k] = v; self.set("spots.items", L)

    def _spsrc(self):
        i = self.cv.sel; L = copy.deepcopy(self.doc.p["spots.items"])
        if 0 <= i < len(L): a = L[i]; o = (a["dx"], a["dy"]); a["dx"], a["dy"] = -o[1] * self.doc.src.h / self.doc.src.w, o[0] * self.doc.src.w / self.doc.src.h; self.set("spots.items", L); self.commit()

    def _spdel(self):
        i = self.cv.sel; L = copy.deepcopy(self.doc.p["spots.items"])
        if 0 <= i < len(L): L.pop(i); self.cv.sel = -1; self.set("spots.items", L); self.commit()

    def _y_vig(self, s): self._btns(s, (T("Mitte im Foto setzen", "Set centre on photo"), lambda: self.mode("vig")))
    def _x_grain(self, s): self._combo(s, [("", T("Filmart wählen …", "Choose film type…"))] + [(k, T(v[0], v[1])) for k, v in P.GRAIN_PRESETS.items()], lambda k: k and (self.setmany(dict(zip(("grain.amount", "grain.size", "grain.rough", "grain.color", "grain.tone"), P.GRAIN_PRESETS[k][2:]))), self.commit()))

    def _x_geo(self, s):
        self.crB, = self._btns(s, (T("Zuschneiden", "Crop"), lambda on: self.mode("crop" if on else ""), 1)); h = QHBoxLayout(); self.rc = NoWheelCombo(); [self.rc.addItem(T(a, b), k) for k, a, b, _ in RATIOS]; self.rc.activated.connect(lambda _: self._ratio()); h.addWidget(self.rc, 1); self.gdc = NoWheelCombo(); [self.gdc.addItem(t, k) for k, t in (("thirds", T("Drittel", "Thirds")), ("golden", T("Goldener Schnitt", "Golden ratio")), ("grid", T("Gitter", "Grid")), ("none", T("Ohne Linien", "No lines")))]; self.gdc.activated.connect(lambda _: (setattr(self.cv, "guides", self.gdc.currentData()), self.cv.update())); h.addWidget(self.gdc, 1); s.lay.addLayout(h); self._btns(s, (T("Automatisch gerade", "Auto level"), self._level), (T("Automatisch zuschneiden", "Auto crop"), self._autocrop)); self.acw = QListWidget(); self.acw.setFixedHeight(130); self.acw.hide(); self.acw.itemClicked.connect(lambda i: self._setcrop(i.data(256))); s.lay.addWidget(self.acw); h = QHBoxLayout(); h.addWidget(tool("undo", T("90° nach links", "90° left"), lambda: self._rot(-1))); h.addWidget(tool("redo", T("90° nach rechts", "90° right"), lambda: self._rot(1))); h.addStretch(1); s.lay.addLayout(h)

    def _rot(self, d): x, y, w, h = self.doc.p["geo.crop"]; self.setmany({"geo.rot90": (self.doc.p["geo.rot90"] + d) % 4, "geo.crop": [1 - y - h, x, h, w] if d > 0 else [y, 1 - x - w, h, w]}); self.commit()

    def _ratval(self):
        r = {k: v for k, _, _, v in RATIOS}[self.rc.currentData()]; F = self.doc.R.frame if self.doc and hasattr(self.doc.R, "frame") else (3, 2); return F[0] / F[1] if r == 0 else r

    def _ratio(self):
        r = self._ratval(); self.cv.ratio = r; self.set("geo.ratio", self.rc.currentData())
        if r: W, H = self.doc.R.frame; x, y, w, h = self.doc.p["geo.crop"]; cx, cy = x + w / 2, y + h / 2; k = r * H / W; w2, h2 = (w, w / k) if w / k <= h else (h * k, h); self._setcrop((cx - w2 / 2, cy - h2 / 2, w2, h2))
        else: self.commit()

    def _setcrop(self, c): x, y, w, h = [float(v) for v in c]; w, h = min(1, w), min(1, h); self.set("geo.crop", [min(1 - w, max(0, x)), min(1 - h, max(0, y)), w, h]); self.commit()

    def _level(self):
        a = A.auto_level(K.to_u8(PL.Renderer(self.doc.src).render({**P.DEFAULTS, **{k: self.doc.p[k] for k in ("geo.rot90", "geo.fliph", "geo.flipv")}}, side=1000, before=True)))
        if a is None: self.say(T("Keine eindeutigen Linien zum Ausrichten gefunden.", "No clear lines found to level by."))
        else: self.set("geo.angle", max(-45, min(45, round(-a)))) if abs(a) >= .5 else None; self.commit(); self.say(T(f"Neigung gemessen: {a:.1f}°", f"Measured tilt: {a:.1f}°"))

    def _autocrop(self):
        R = PL.Renderer(self.doc.src); im = K.to_u8(R.render(self.doc.p, side=600, ignore_crop=True, before=True)); W, H = R.W, R.H; fc = [dict(box=((f["c"][0] - f["fw"] / 2) / W, (f["c"][1] - f["fh"] / 2) / H, f["fw"] / W, f["fh"] / H)) for f in R.faces]; r = self._ratval() if self.rc.currentData() != "free" else None; self.acw.clear()
        for c, de, en in A.auto_crop(im, fc, r): it = QListWidgetItem(T(de, en) + f"   {round(c[2] * W)} × {round(c[3] * H)}"); it.setData(256, c); x, y, w, h = c; q = work.qimg(im[int(y * im.shape[0]):int((y + h) * im.shape[0]), int(x * im.shape[1]):int((x + w) * im.shape[1])]); it.setIcon(QIcon(QPixmap.fromImage(q.scaled(120, 80, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)))); self.acw.addItem(it)
        self.acw.setIconSize(QSize(60, 40)); self.acw.show()
        if self.acw.count(): self.acw.setCurrentRow(0); self._setcrop(self.acw.item(0).data(256))

    # ================= Arbeitsbereiche
    def _spfill(self): c = self.st.get("space", 0); self.wsC.blockSignals(True); self.wsC.clear(); [self.wsC.addItem(k) for k in self.spc]; self.wsC.setCurrentIndex(min(c, len(self.spc) - 1)); self.wsC.blockSignals(False)

    def _layout_secs(self, *_):
        i = max(0, self.wsC.currentIndex()); self.st["space"] = i; ids = list(self.spc.values())[i] if self.spc else []
        for s in self.secs.values(): self.sv.removeWidget(s); s.setParent(s.parent())
        n = 0
        for k in ids + [k for k in self.secs if k not in ids]:
            s = self.secs.get(k)
            if not s: continue
            self.sv.insertWidget(n, s); n += 1; s.setVisible(k in ids and (not self.onlyC.isChecked() or bool(self.doc and P.changed(self.doc.p, k))))
        if not any(self.secs[k].btn.isChecked() for k in ids if k in self.secs) and ids: self.secs[ids[0]].btn.setChecked(True)

    def spaces(self):
        d = DL.SpacesDialog(self, self.spc, default_spaces())
        if d.exec(): self.spc = d.result_(); self.st["spaces"] = self.spc; self._spfill(); self._layout_secs()

    def _sec(self, sid, on):
        m = {"spots": "spot", "grad": "grad", "faces": "face"}.get(sid)
        if m and self.doc: (self.spB if sid == "spots" else self.faB if sid == "faces" else self.gsb[0]).setChecked(on) if sid != "grad" else None; self.mode(m if on else "" if self.cv.mode == m else self.cv.mode)
        elif not on and {"geo": "crop", "skymask": "mask"}.get(sid) == self.cv.mode and self.cv.mode: self.mode("")
        if sid == "skyrep" and on and not self.srdone:
            self.srdone = True
            for i in range(1, self.srl.count()): t = skies.get(self.srl.item(i).data(256)); self.srl.item(i).setIcon(QIcon(QPixmap.fromImage(work.qimg((t[::16, ::16] >> 8).astype(np.uint8)))))
        if on and self.doc and sid in ("skymask", "skyrep"): self._skysay()

    # ================= Werte
    def set(self, k, v, render=True):
        d = self.doc
        if not d: return
        d.p = dict(d.p); d.p[k] = v
        if render: self.render(False); self.full_t.start()
        self._state()

    def setmany(self, m): d = self.doc; d.p = {**d.p, **copy.deepcopy(m)}; self.sync_ui(); self.render(True)

    def commit(self):
        if self.doc and self.doc.commit(): self.sync_ui(); self.save_t.start(); self.look_t.start(); self._mark(self.doc.path)
        self.full_t.start()

    def step(self, n):
        d = self.doc
        if d and 0 <= d.pos + n < len(d.hist): d.pos += n; d.p = copy.deepcopy(d.hist[d.pos]); self.sync_ui(); self.render(True); self.save_t.start()

    def reset_sec(self, sid):
        if self.doc: self.doc.p = {**self.doc.p, **{k: copy.deepcopy(v) for k, v in P.DEFAULTS.items() if k.startswith(sid + ".")}}; self.sync_ui(); self.render(True); self.commit()

    def reset_all(self):
        if self.doc: self.doc.p = P.defaults(); self.sync_ui(); self.render(True); self.commit(); self.say(T("Alles zurückgesetzt. Mit „Rückgängig“ kommt die Bearbeitung wieder.", "Everything reset. Undo brings the edit back."))

    def _eye(self, sid, on):
        if self.doc: o = [x for x in self.doc.p["edit.disabled"] if x != sid] + ([] if on else [sid]); self.set("edit.disabled", o); self.commit()

    def _state(self):
        d = self.doc
        for k, s in self.secs.items(): s.state(bool(d and P.changed(d.p, k)), bool(d and k in d.p["edit.disabled"]))
        if d: self.ac["undo"].setEnabled(d.pos > 0); self.ac["redo"].setEnabled(d.pos < len(d.hist) - 1); [b.setChecked(k == d.p["edit.workflow"]) for k, b in self.wf.items()]

    def sync_ui(self, only=None):
        d = self.doc
        if not d: return
        p = d.p
        if only is None:
            for k, w in self.ctl.items(): w.set(p[k])
            self.dev.set(p["edit.develop"]); self.inv.setChecked(p["edit.invert"]); self.ls.set(p["look.strength"]); self.ww.set(p["wheels.data"]); self.rc.setCurrentIndex(max(0, self.rc.findData(p["geo.ratio"]))); self.cv.ratio = self._ratval(); self.cv.crop = list(p["geo.crop"]); self.cv.spots = p["spots.items"]; n = [T(x[2], x[3]) for x in looks.catalog() if x[0] == p["look.id"]] if p["look.id"] else []; self.lkL.setText(T("Look: ", "Look: ") + (n[0] if n else T("keiner", "none"))); nf = len(d.R.faces) if hasattr(d.R, "faces") else 0; nn = len(d.src.faces) + len(p["faces.manual"]); self.faL.setText(T("1 Gesicht gefunden" if nn == 1 else f"{nn} Gesichter gefunden", "1 face found" if nn == 1 else f"{nn} faces found")); fr = d.src.get_sky()[1]; self.skyL.setText(T(f"Himmel im Foto: {fr * 100:.0f} %", f"Sky in photo: {fr * 100:.0f}%")); self.smL.setText(T("Gilt für „Himmel tönen“, „Himmel ersetzen“ und den Verlaufsfilter „Himmel“.", "Used by Sky toning, Replace Sky and the Sky filter.")); self._perface()
        if only in (None, "levels"): [r.set(v) for r, v in zip(self.lvr, p["levels.data"][self.lvc.currentData()])]
        if only in (None, "curves"): k = self.cc.currentData(); self.cw.set(p["curves.data"][k], {"l": S.C["text"], "rgb": S.C["acc"], "r": "#e0605a", "g": "#5cb458", "b": "#5a86e0"}[k])
        if only in (None, "sel"): b = P.BANDS[self.sg.checkedId()]; self.sgl.setText(T(b[1], b[2])); [r.set(v) for r, v in zip(self.sr, p["sel.data"][b[0]])]; self.iso.isChecked() and self.show_im()
        if only in (None, "grad"):
            i = self.gc.currentIndex(); L = p["grad.items"]; self.gc.blockSignals(True); self.gc.clear(); [self.gc.addItem(f"{n + 1}  " + {"linear": T("Linear", "Linear"), "radial": T("Radial", "Radial"), "sky": T("Himmel", "Sky")}[g["shape"]]) for n, g in enumerate(L)]; self.gc.setCurrentIndex(min(max(0, i), len(L) - 1)); self.gc.blockSignals(False); _, g = self._g(); self.gw.setVisible(g is not None); self.gc.setEnabled(g is not None)
            if g:
                sh = g["shape"]; self.gon.setChecked(g["on"]); self.ginv.setChecked(g["invert"]); [r.set(g[k]) for k, r in self.gr.items()]; [self.gr[k].setVisible(sh != "sky") for k in ("size", "feather", "rot")]; self.gr["aspect"].setVisible(sh == "radial"); [b.setText(t) for b, t in zip(self.gsb, {"linear": (T("Oben", "Top"), T("Unten", "Bottom")), "radial": (T("Innen", "Inside"), T("Außen", "Outside")), "sky": (T("Himmel", "Sky"), T("Nicht Himmel", "Not sky"))}[sh])]; a = g["ab"[self.gs.checkedId()]]
                for k, r in self.ga.items(): r.setCurrentIndex(max(0, r.findData(a[k]))) if k.endswith("_recipe") else r.set(a[k])
                self.gww.set(a["wheels"])
            self.cv.grad = copy.deepcopy(g)
        self._state(); self.cv.update()

    # ================= Rechnen und Anzeigen
    def render(self, full=True):
        d = self.doc
        if not d: return
        if full: self._aicheck()
        c = self.cv; dpr = self.devicePixelRatioF(); side = min(2000, max(700, int(max(c.width(), c.height()) * dpr))); side = side if full else min(side, 900); self.tag += 1; roi = None; W = c.W * c.sc() * dpr
        if full and c.zoom and c.im is not None: s = min(1., c.sc() * dpr); s > side / max(c.W, c.H) * 1.05 and (roi := (c.visible(), s))
        self.rt.ask(id=id(d), R=d.R, src=d.src, p=d.p, side=side, nocrop=c.mode == "crop", tag=self.tag, before=bool(c.cmp or c.hold), cmp=d.cmp, roi=roi, focus=self.ac["focus"].isChecked(), sky=c.mode == "mask")

    def _rendered(self, o):
        d = self.doc
        if not d or o["id"] != id(d): return
        c = self.cv
        if "loupe" in o: c.loupe = self._disp(o["loupe"]); c.update(); return
        if "roi" in o:
            if o["tag"] == self.tag: c.roi = self._disp(o["rgb"], o.get("focus")); c.roi_r = o["roi"]; c.update()
            return
        c.W, c.H, c.M, c.Mi = o["W"], o["H"], o["M"], o["Mi"]; c.sw, c.sh = d.src.w, d.src.h; self.lastrgb = o["rgb"]; self.lastfocus = o.get("focus"); al = [dict(f, off=f["i"] in d.p["faces.off"]) for f in o["faces"]]
        if c.mode == "face" and d.p["faces.off"]: R = PL.Renderer(d.src); R.setup({**d.p, "faces.off": []}, False); al = [dict(f, off=f["i"] in d.p["faces.off"]) for f in R.faces]
        c.faces = al; c.roi = None if o["tag"] != self.tag or not c.zoom else c.roi; c.roi = None; c.mask = None
        if "sky" in o: m = (np.clip(o["sky"], 0, 1) * 120).astype(np.uint8); a = np.zeros((*m.shape, 4), np.uint8); a[..., 0] = m; a[..., 2] = m // 5; a[..., 3] = m; c.mask = QImage(a.data, a.shape[1], a.shape[0], a.shape[1] * 4, QImage.Format.Format_RGBA8888_Premultiplied).copy()
        if "before" in o: c.bf = work.qimg(o["before"])
        self.show_im(); self.scope.data(o["rgb"]); self.cw.hist = self.scope.lum; self.cw.update(); self._zl(); self._perface(); self._hotinfo()

    def _disp(self, a, focus=None):
        if self.proof:
            try: a = io.soft_proof(np.ascontiguousarray(a), self.proof["icc"], self.proof["intent"], self.proof["gamut"])
            except Exception as e: self.proof = None; self.say(T("Dieses Profil lässt sich nicht verwenden: ", "This profile cannot be used: ") + str(e))
        if focus is not None: m = np.clip(focus, 0, 1)[..., None]; a = (a * (1 - m * .75) + np.array([255, 60, 40]) * m * .75).astype(np.uint8)
        if self.iso.isChecked():
            z = K.lab(a.astype(np.float32) / 255); h = np.degrees(np.arctan2(z[..., 2], z[..., 1])) % 360; C = np.hypot(z[..., 1], z[..., 2]); i = self.sg.checkedId(); cs = [b[3] for b in P.BANDS]; w = (PL.band_weights(h, cs)[i] * np.clip(C * 25, 0, 1))[..., None]; g = a.mean(2, keepdims=True) * .55; a = (a * w + g * (1 - w)).astype(np.uint8)
        return work.qimg(a)

    def show_im(self):
        if self.lastrgb is not None: self.cv.im = self._disp(self.lastrgb, self.lastfocus if self.ac["focus"].isChecked() else None); self.cv.update()

    def _zl(self): self.zl.setText(f"{self.cv.sc() * self.devicePixelRatioF() * 100:.0f} %")
    def _zoomed(self): self._zl(); self.doc and self.full_t.start()

    def _hover(self, o):
        (x, y), c = o; self.pos.setText(f"{x:.0f}, {y:.0f}" + (f"   R {c[0]}  G {c[1]}  B {c[2]}" if c else ""))
        if self.cv.show_loupe and self.doc: self.rt.ask_loupe(id=id(self.doc), R=self.doc.R, x=x, y=y, n=int(260 * self.devicePixelRatioF()))

    def _loupe(self, on): self.cv.show_loupe = on; self.cv.loupe = None; self.cv.update()
    def _scope(self): self.scope.kind = self.sk.currentData(); self.scope.calc()
    def _sample(self, on): self.mode("sample" if on else ""); self.cv.samples = self.cv.samples if on else []; self.cv.update(); on and self.say(T("Klick setzt bis zu 6 Messpunkte.", "Click sets up to 6 sample points."))

    def _proof(self):
        d = DL.ProofDialog(self, self.proof)
        if d.exec(): self.proof = d.value(); self.show_im(); self.say(T("Softproof an.", "Soft proof on.") if self.proof else T("Softproof aus.", "Soft proof off."))

    def set_cmp(self, m):
        for k in ("split", "side"):
            if k != m: self.ac[k].blockSignals(True); self.ac[k].setChecked(False); self.ac[k].blockSignals(False)
        self.cv.cmp = m; self.cv.zoom = 0 if m == "side" else self.cv.zoom; self.render()

    def keep_a(self):
        if self.doc: self.doc.cmp = copy.deepcopy(self.doc.p); self.say(T("Stand gemerkt. Der Vergleich zeigt jetzt diesen Stand statt des Originals.", "State remembered. Compare now shows it instead of the original."))

    def eyezoom(self):
        d = self.doc
        if d and d.R.faces: f = d.R.faces[0]; e = f["eyes"][0]; self.cv.zoom = 1 / self.devicePixelRatioF(); self.cv.cen = QPointF(e[0] / self.cv.W, e[1] / self.cv.H); self.cv.update(); self._zoomed()
        else: self.say(T("Kein Gesicht gefunden.", "No face found."))

    def mode(self, m):
        c = self.cv; old = c.mode; c.mode = m; c.sel = -1; c.path = []; c.drag = None
        for b, k in ((self.crB, "crop"), (self.spB, "spot"), (self.faB, "face")): b.blockSignals(True); b.setChecked(m == k); b.blockSignals(False)
        if m != "mask": [(b.blockSignals(True), b.setChecked(False), b.blockSignals(False)) for b in (self.smB, self.smE)]
        if m != "sample": self.ac["sample"].blockSignals(True); self.ac["sample"].setChecked(False); self.ac["sample"].blockSignals(False)
        if m == "crop": c.zoom = 0
        c.setCursor(Qt.CursorShape.BlankCursor if m in ("spot", "mask") else Qt.CursorShape.CrossCursor if m in ("sample", "vig", "bandpick", "face") else Qt.CursorShape.ArrowCursor)
        if self.doc and ({old, m} & {"crop", "mask", "face"}): self.render()
        c.update()

    def _click(self, m, v):
        d = self.doc
        if m == "face": (x, y) = v; w = d.src.faces[0]["box"][2] if d.src.faces else .12; f = A.manual_face(x, y, w, d.src.w / d.src.h); self.set("faces.manual", d.p["faces.manual"] + [[float(x), float(y), float(w)]]); self.commit(); return
        o, out, col = v
        if m == "sample": self.cv.samples = (self.cv.samples + [o])[-6:]; self.cv.update()
        elif m == "vig": self.setmany({"vig.cx": round(min(100, max(0, out[0] / self.cv.W * 100))), "vig.cy": round(min(100, max(0, 100 - out[1] / self.cv.H * 100)))}); d.p["vig.amount"] or self.setmany({"vig.amount": -35}); self.commit(); self.mode("")
        elif m == "bandpick" and col: z = K.lab(np.float32([[col]]) / 255)[0, 0]; h = np.degrees(np.arctan2(z[2], z[1])) % 360; self.sg.button(int(np.argmax(PL.band_weights(np.array([h]), [b[3] for b in P.BANDS])[:, 0]))).setChecked(True); self.sync_ui("sel"); self.mode("")

    def _face(self, i): o = list(self.doc.p["faces.off"]); o.remove(i) if i in o else o.append(i); self.set("faces.off", o); self.commit()

    def _spot(self, i, what, dx, dy):
        L = copy.deepcopy(self.doc.p["spots.items"]); a = L[i]
        if what == "sel": self.spr["r"].set(round(max(1, min(100, ((a["r"] - .0012) / .12) ** (1 / 1.8) * 100)))); self.spr["feather"].set(a["feather"]); self.spr["opacity"].set(a["opacity"]); self.spm.setCurrentIndex(self.spm.findData(a["mode"])); self.cv.brush = a["r"]; return
        if what == "src": a["dx"] += dx; a["dy"] += dy
        else: a["pts"] = [[x + dx, y + dy] for x, y in a["pts"]]
        self.set("spots.items", L); self.cv.spots = L

    def _stroke(self, pts, r):
        d = self.doc; pts = [[float(a), float(b)] for a, b in pts]
        if self.cv.mode == "spot":
            s = dict(pts=pts, r=r, mode=self.spm.currentData(), feather=self.spr["feather"].bar.v, opacity=self.spr["opacity"].bar.v); s["dx"], s["dy"] = (float(v) for v in PL.find_source(d.src, s)); L = copy.deepcopy(d.p["spots.items"]) + [s]; self.set("spots.items", L); self.commit(); self.cv.sel = len(L) - 1
        elif self.cv.mode == "mask": self.set("skymask.strokes", d.p["skymask.strokes"] + [dict(pts=pts, r=r, soft=self.br["soft"].bar.v, flow=self.br["flow"].bar.v, add=self.badd)]); self.commit()

    # ================= Dateien
    def _filter_str(self): e = " ".join(f"*.{x} *.{x.upper()}" for x in sorted(io.ALL)); return T("Alle Fotos", "All photos") + f" ({e});;" + T("RAW-Dateien", "RAW files") + " (" + " ".join(f"*.{x} *.{x.upper()}" for x in sorted(io.RAW)) + ");;" + T("Alle Dateien", "All files") + " (*)"

    def open_files(self):
        f = FD.open_files(self, T("Fotos öffnen", "Open photos"), self.st.get("dir", QStandardPaths.writableLocation(QStandardPaths.StandardLocation.PicturesLocation)), self._filter_str())
        if f: self.add(f, True)

    def open_folder(self):
        f = FD.open_dir(self, T("Ordner öffnen", "Open folder"), self.st.get("dir", ""))
        if f: self.add([f])

    def add(self, paths, force=False):
        cu = [p for p in paths if p.lower().endswith(".cube") and os.path.isfile(p)]
        if cu: self.add_luts(cu); paths = [p for p in paths if p not in cu]
        if cu and not paths: return
        new = []
        for p in paths:
            p = os.path.abspath(p)
            if os.path.isdir(p):
                try: new += [os.path.join(p, f) for f in sorted(os.listdir(p), key=str.lower) if io.is_photo(f)]
                except OSError as e: self.say(str(e))
            elif os.path.isfile(p) and (io.is_photo(p) or force): new.append(p)
        if not new: return self.say(T("Hier sind keine lesbaren Fotos.", "No readable photos here."))
        self.st["dir"] = os.path.dirname(new[0]); blank = QPixmap(110, 74); blank.fill(QColor(S.C["raised"])); add = [p for p in new if p not in self.items]; self.fl.blockSignals(True)
        for p in add: it = QListWidgetItem(QIcon(blank), ""); it.setData(256, p); it.setToolTip(p); self.fl.addItem(it); self.items[p] = it; self.meta.setdefault(p, self._readmeta(p)); self._mark(p)
        self.fl.blockSignals(False); self.tt.add(add); self._count(); self.fl.setCurrentItem(self.items[new[0]]); (self.doc is None or self.doc.path != new[0]) and self.load(new[0])

    def _efile(self, p): return os.path.join(DATA, "edits", hashlib.sha1(p.encode("utf-8", "surrogateescape")).hexdigest() + ".json")

    def _readmeta(self, p):
        for f in (self._efile(p), p + ".illuminator"):
            try:
                with open(f, encoding="utf-8") as h: d = json.load(h); return dict(rating=int(d.get("rating", 0)), flag=int(d.get("flag", 0)), edit=d.get("edit"), auto=d.get("auto"), iptc=d.get("iptc", {}), scene=d.get("scene"))
            except (OSError, ValueError, TypeError, AttributeError): continue
        return dict(rating=0, flag=0, edit=None, auto=None, iptc={}, scene=None)

    def _write(self, p):
        m = self.meta[p]; d = dict(version=1, path=p, **m)
        for f in [self._efile(p)] + ([p + ".illuminator"] if self.st.get("sidecar") else []):
            try:
                os.makedirs(os.path.dirname(f), exist_ok=True); t = f + ".neu"
                with open(t, "w", encoding="utf-8") as h: json.dump(d, h, ensure_ascii=False)
                os.replace(t, f)
            except OSError as e: self.say(T("Bearbeitung konnte nicht gesichert werden: ", "Edit could not be stored: ") + str(e))
        if self.st.get("sidecar"):
            x = io.make_xmp(m["iptc"], m["rating"]); f = os.path.splitext(p)[0] + ".xmp"
            if x and not (os.path.exists(f) and b"Illuminator" not in open(f, "rb").read()):   # fremde XMP-Dateien nie ueberschreiben
                with open(f, "wb") as h: h.write(x.replace(b"<x:xmpmeta ", b"<x:xmpmeta x:xmptk='Illuminator' ", 1))

    def _store(self):
        if self.doc and self.doc.path in self.meta: m = self.meta[self.doc.path]; m["edit"] = P.diff(self.doc.p); m["auto"] = None; m["scene"] = self.doc.scene; self._write(self.doc.path)

    def load(self, p):
        if self.doc and self.doc.path == p or self.wanted == p and self.loader: return
        if self.save_t.isActive(): self.save_t.stop(); self._store()
        self.wanted = p
        if self.loader: return
        self.loader = work.Loader(p, self); self.loader.done.connect(self._loaded); self.loader.failed.connect(self._loadfail); self.loader.finished.connect(self._loadend); self.busyL.show(); self.say(T("Lädt ", "Loading ") + os.path.basename(p) + " …"); self.loader.start()

    def _loadend(self):
        p = self.loader.path; self.loader.deleteLater(); self.loader = None; self.busyL.hide()
        if self.wanted and self.wanted != p: w, self.wanted = self.wanted, None; self.load(w)
        else: self.wanted = None

    def _loadfail(self, p, m): self.say(T("Konnte nicht geöffnet werden: ", "Could not be opened: ") + os.path.basename(p) + " – " + m)

    def _loaded(self, o):
        if self.wanted != o["path"]: return
        d = Doc(o); m = self.meta.setdefault(d.path, self._readmeta(d.path)); d.scene = m.get("scene") or d.scene; self.doc = d; keep = self.cv.cmp; self.cv.clear(); self.cv.cmp = keep; self.pfn = None
        if m.get("auto"): d.p = PR.apply(d.p, PR.workflow(m["auto"], d.scene))
        elif m.get("edit") is not None: d.p = P.clean(m["edit"])
        elif self.st.get("auto", True): d.commit(); d.p = PR.apply(d.p, PR.workflow(self.st.get("wf", "natural"), d.scene))
        d.commit(); self.cv.show_loupe = self.ac["loupe"].isChecked(); self._enable(); R = d.R.setup(d.p); self.cv.W, self.cv.H = R.W, R.H; self.sync_ui(); self._scinfo(); self.mode(""); self.render(True); self.look_t.start(); self.shL.setText(T(f"Schärfe {d.sharp}", f"Sharpness {d.sharp}")); self.setWindowTitle(f"{os.path.basename(d.path)} – {AB.NAME}"); x = io.exif_summary(d.info); self.say("   ".join(str(q) for q in (os.path.basename(d.path), f"{d.src.w} × {d.src.h}", x["camera"], x["time"], x["f"], f"ISO {x['iso']}" if x["iso"] else "", x["focal"]) if q))
        for s in ("spots", "grad", "faces"):
            if self.secs[s].btn.isChecked() and self.secs[s].isVisible(): self._sec(s, True)

    def _scinfo(self): d = self.doc; self.scC.setCurrentIndex(self.scC.findData(d.scene)); n = len(d.src.faces); fr = d.src.get_sky()[1]; self.scL.setText("   ".join(q for q in (T(f"{n} Gesicht" + ("er" if n != 1 else ""), f"{n} face" + ("s" if n != 1 else "")) if n else "", T(f"{fr * 100:.0f} % Himmel", f"{fr * 100:.0f}% sky") if fr > .01 else "", T("schwache Schärfe", "soft focus") if d.sharp < 30 else "") if q)); self.scL.setVisible(bool(self.scL.text()))

    def _scene(self, *_):
        if self.doc: self.doc.scene = self.scC.currentData(); self.workflow(self.doc.p["edit.workflow"] or "natural")

    def workflow(self, k):
        d = self.doc
        if not d: return
        d.p = PR.apply(d.p, PR.workflow(k, d.scene)); self.st["wf"] = k; self.sync_ui(); self.render(True); self.commit()

    def _enable(self):
        on = self.doc is not None
        for k in ("save", "batch", "undo", "redo", "copy", "paste", "sync", "autoall", "resetall", "clipimg", "split", "side", "keepA", "fit", "one", "zin", "zout", "loupe", "focus", "eyezoom", "sample", "proof", "auto", "meta", "metacopy", "print", "sheet", "next", "prev"): self.ac[k].setEnabled(on)
        for w in (self.dev, self.inv, self.goB, self.sa, self.scC, self.ll, self.ls): w.setEnabled(on)
        [b.setEnabled(on) for b in self.wf.values()]

    # Filmstreifen
    def _thumb(self, p, im):
        it = self.items.get(p)
        if it is None: return
        if im is None: it.setToolTip(p + "\n" + T("Nicht lesbar", "Not readable")); im = QImage(8, 8, QImage.Format.Format_RGB888); im.fill(QColor("#5a2020"))
        it.setData(257, im); it.setIcon(QIcon(QPixmap.fromImage(im)))

    def _mark(self, p):
        m, it = self.meta[p], self.items.get(p)
        if it: it.setText(("✓ " if m["flag"] > 0 else "✕ " if m["flag"] < 0 else "") + ("★" * m["rating"] or os.path.splitext(os.path.basename(p))[0][:14]) + (" •" if m["edit"] or m["auto"] else ""))

    def _count(self): n = sum(not self.fl.item(i).isHidden() for i in range(self.fl.count())); self.cnt.setText(T(f"{n} von {self.fl.count()} Fotos", f"{n} of {self.fl.count()} photos"))

    def _filter(self, *_):
        k = self.flt.currentData()
        for p, it in self.items.items(): m = self.meta[p]; it.setHidden(not {"all": True, "pick": m["flag"] > 0, "nrej": m["flag"] >= 0, "s1": m["rating"] >= 1, "s3": m["rating"] >= 3, "s5": m["rating"] >= 5, "ed": bool(m["edit"] or m["auto"])}[k])
        self._count()

    def _sort(self, *_):
        k = self.srt.currentData(); mt = lambda p: os.path.getmtime(p) if os.path.exists(p) else 0; f = {"name": lambda p: os.path.basename(p).lower(), "date": mt, "rate": lambda p: -self.meta[p]["rating"]}[k]; self.fl.blockSignals(True); cur = self.fl.currentItem(); L = [self.fl.takeItem(0) for _ in range(self.fl.count())]; L.sort(key=lambda i: f(i.data(256))); [self.fl.addItem(i) for i in L]; self.fl.blockSignals(False); self._filter(); cur and self.fl.setCurrentItem(cur)

    def sel(self): s = [i.data(256) for i in self.fl.selectedItems()]; return s or ([self.doc.path] if self.doc else [])

    def go(self, n):
        i = self.fl.currentRow() + n
        while 0 <= i < self.fl.count():
            if not self.fl.item(i).isHidden(): self.fl.setCurrentRow(i); return
            i += n

    def rate(self, n):
        for p in self.sel(): self.meta[p]["rating"] = n; self._mark(p); self._write(p)
        self.say("★" * n or T("Keine Sterne", "No stars"))

    def flag(self, n):
        for p in self.sel(): self.meta[p]["flag"] = n; self._mark(p); self._write(p)

    def _fmenu(self, pos): m = QMenu(self); [m.addSeparator() if k == "-" else m.addAction(self.ac[k]) for k in "batch sync autoall - pick reject unflag - metacopy sheet".split()]; m.addSeparator(); m.addAction(T("Aus der Liste nehmen", "Remove from list"), self._remove); m.addAction(T("Ordner im Dateimanager zeigen", "Show in file manager"), lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(self.sel()[0])))); m.exec(self.fl.mapToGlobal(pos))

    def _remove(self):
        for p in self.sel():
            if self.doc and p == self.doc.path: continue
            it = self.items.pop(p); self.fl.takeItem(self.fl.row(it))
        self._count()

    def toggle_grid(self, on):
        if on: self.gridhost.layout().addWidget(self.filmw); self.stack.setCurrentIndex(1)
        else: self.mid.addWidget(self.filmw); self.stack.setCurrentIndex(0); self.mid.setSizes([700, 150])
        self.filmw.show(); self._filmsize(on)

    def review(self, on): [w.setVisible(not on) for w in (self.left, self.right, self.menuBar())]; self.showFullScreen() if on else self.showMaximized(); on and self.say(T("Sichten: ← → blättern, 0–5 Sterne, P Auswahl, X verwerfen, F11 beenden", "Review: ← → browse, 0–5 stars, P pick, X reject, F11 exit"))

    # Uebertragen
    def copy_set(self): self.doc and (setattr(self, "clip", copy.deepcopy(self.doc.p)), self.say(T("Einstellungen kopiert.", "Settings copied.")))

    def paste_set(self):
        if self.clip and self.doc: self.doc.p = {**copy.deepcopy(self.clip), **{k: v for k, v in self.doc.p.items() if k.startswith(PR.KEEP)}}; self.sync_ui(); self.render(True); self.commit()

    def sync(self):
        if not self.doc: return
        ps = [p for p in self.sel() if p != self.doc.path]
        if not ps: return self.say(T("Wähle zuerst weitere Fotos im Filmstreifen (Strg oder Umschalt + Klick).", "First select more photos in the filmstrip (Ctrl or Shift + click)."))
        d = DL.PickDialog(self, self.doc.p, len(ps))
        if d.exec():
            ss = d.secs()
            for p in ps:
                m = self.meta[p]; q = P.clean(PR.workflow(m["auto"], m.get("scene") or "general") if m["auto"] else m["edit"]); [q.__setitem__(k, copy.deepcopy(self.doc.p[k])) for k in q if k.split(".")[0] in ss]; m["edit"] = P.diff(q); m["auto"] = None; self._write(p); self._mark(p)
            self.say(T(f"Auf {len(ps)} Fotos übertragen.", f"Applied to {len(ps)} photos."))

    def auto_all(self):
        k = self.st.get("wf", "natural")
        for p in self.sel():
            if self.doc and p == self.doc.path: self.workflow(k); continue
            m = self.meta[p]; m["edit"], m["auto"] = None, k; self._write(p); self._mark(p)
        self.say(T(f"Automatik „{T(*PR.WORKFLOWS[k][:2])}“ für {len(self.sel())} Fotos gesetzt.", f"Auto “{T(*PR.WORKFLOWS[k][:2])}” set for {len(self.sel())} photos."))

    # Presets und Looks
    def _plist(self): self.pl.clear(); [self.pl.addItem(k) for k in sorted(self.store.d, key=str.lower)]

    def add_preset(self):
        if not self.doc: return
        n, ok = QInputDialog.getText(self, T("Preset speichern", "Save preset"), T("Name:", "Name:"))
        if ok and n.strip(): self.store.d[n.strip()] = {k: v for k, v in P.diff(self.doc.p).items() if not k.startswith(PR.KEEP) and k != "edit.workflow"}; self.store.save(); self._plist()

    def use_preset(self, n):
        if self.doc and n in self.store.d: self.doc.p = PR.apply(self.doc.p, self.store.d[n]); self.sync_ui(); self.render(True); self.commit()

    def _pmenu(self, pos):
        i = self.pl.itemAt(pos)
        if not i: return
        m = QMenu(self); r = m.addAction(T("Umbenennen …", "Rename…")); u = m.addAction(T("Mit aktueller Bearbeitung überschreiben", "Overwrite with current edit")); x = m.addAction(T("Löschen", "Delete")); a = m.exec(self.pl.mapToGlobal(pos)); n = i.text()
        if a == r:
            t, ok = QInputDialog.getText(self, T("Umbenennen", "Rename"), T("Name:", "Name:"), text=n)
            if ok and t.strip() and t.strip() not in self.store.d: self.store.d[t.strip()] = self.store.d.pop(n)
        elif a == u and self.doc: self.store.d[n] = {k: v for k, v in P.diff(self.doc.p).items() if not k.startswith(PR.KEEP) and k != "edit.workflow"}
        elif a == x and QMessageBox.question(self, AB.NAME, T(f"Preset „{n}“ löschen?", f"Delete preset “{n}”?")) == QMessageBox.StandardButton.Yes: self.store.d.pop(n)
        self.store.save(); self._plist()

    def _lfill(self):
        self.ll.clear(); it = QListWidgetItem(T("Ohne Look", "No look")); it.setData(256, ""); it.setData(258, ""); self.ll.addItem(it); self.lit = {"": it}
        for i, g, de, en in looks.catalog(): it = QListWidgetItem(T(de, en)); it.setData(256, i); it.setData(258, g); self.ll.addItem(it); self.lit[i] = it

    def _lfilter(self): g = self.lg.currentData(); [self.ll.item(i).setHidden(bool(g) and self.ll.item(i).data(258) not in (g, "")) for i in range(self.ll.count())]
    def _look(self, it): self.doc and (self.set("look.id", it.data(256)), self.commit())

    def _looks(self):
        d = self.doc
        if not d: return
        if self.lookT: self.lookT.go = False; self.lookT.wait(3000)
        self.gen += 1; b = {**d.p, "geo.crop": [0, 0, 1, 1], "spots.items": []}; sets = [("w:" + k, PR.apply(d.p, PR.workflow(k, d.scene))) for k in PR.WORKFLOWS] + [("l:" + i, {**b, "look.id": i, "look.strength": 100}) for i in self.lit]; self.lookT = work.LookThread(self.gen, d.src, sets, self); self.lookT.ready.connect(self._lready); self.lookT.start(QThreadLow)

    def _lready(self, g, k, im):
        if g != self.gen: return
        i = QIcon(QPixmap.fromImage(im)); self.wf[k[2:]].setIcon(i) if k[0] == "w" else self.lit[k[2:]].setIcon(i)

    def load_lut(self):
        fs = FD.open_files(self, T("Eigene .cube-Dateien hinzufügen", "Add your own .cube files"), self.st.get("lutdir", self.st.get("dir", "")), "LUT (*.cube *.CUBE)")
        if fs: self.st["lutdir"] = os.path.dirname(fs[0]); self.add_luts(fs)

    def add_luts(self, fs):
        ok, bad = [], []
        for f in fs:
            try: ok.append(looks.add_cube(f))
            except Exception as e: bad.append(f"{os.path.basename(f)}: {e}")
        if ok: self._lrefill("own"); self.left.setCurrentIndex(1); self.say(T(f"{len(ok)} eigene Looks hinzugefügt, zu finden unter „Eigene“." if len(ok) > 1 else "Look hinzugefügt, zu finden unter „Eigene“.", f"{len(ok)} looks added under “Custom”."))
        if bad: QMessageBox.warning(self, AB.NAME, T("Diese Dateien sind keine gültigen .cube-Looks:", "These files are not valid .cube looks:") + "\n\n" + "\n".join(bad[:15]))

    def _lrefill(self, group=None):
        looks.lut.cache_clear(); g = group if group is not None else self.lg.currentData(); self._lfill(); self.lg.setCurrentIndex(max(0, self.lg.findData(g))); self._lfilter(); self.look_t.start()

    def _lmenu(self, pos):
        it = self.ll.itemAt(pos)
        if not it or it.data(258) != "own": return
        m = QMenu(self); r = m.addAction(T("Umbenennen …", "Rename…")); x = m.addAction(T("Löschen", "Delete")); a = m.exec(self.ll.mapToGlobal(pos)); i = it.data(256); f = os.path.join(looks.user_dir, i[5:]); new = ""
        if a == r:
            t, ok = QInputDialog.getText(self, T("Umbenennen", "Rename"), T("Name:", "Name:"), text=it.text()); t = "".join(c for c in t if c not in '/\\:*?"<>|\0').strip(". ")
            if not ok or not t or t == it.text(): return
            if os.path.exists(os.path.join(looks.user_dir, t + ".cube")): return self.say(T("Diesen Namen gibt es schon.", "This name already exists."))
            new = "cube:" + t + ".cube"; os.rename(f, os.path.join(looks.user_dir, t + ".cube"))
        elif a == x and QMessageBox.question(self, AB.NAME, T(f"Look „{it.text()}“ löschen? Fotos, die ihn benutzen, erscheinen dann ohne Look.", f"Delete look “{it.text()}”? Photos using it will appear without a look.")) == QMessageBox.StandardButton.Yes: os.remove(f)
        else: return
        for p, q in self.meta.items():
            if (q["edit"] or {}).get("look.id") == i: q["edit"]["look.id"] = new; self._write(p)
        for q in self.store.d.values():
            if q.get("look.id") == i: q["look.id"] = new
        self.store.save()
        if self.doc and self.doc.p["look.id"] == i: self.set("look.id", new); self.commit()
        self._lrefill()

    def coffee(self):
        if not QDesktopServices.openUrl(QUrl(AB.DONATE, QUrl.ParsingMode.StrictMode)): QGuiApplication.clipboard().setText(AB.DONATE); self.say(T("Der Browser ließ sich nicht öffnen. Der Link liegt in der Zwischenablage.", "The browser could not be opened. The link is on the clipboard."))

    # Speichern
    def job(self, p):
        m = self.meta[p]; j = dict(path=p, meta=m["iptc"], rating=m["rating"])
        if self.doc and p == self.doc.path: j.update(params=copy.deepcopy(self.doc.p), src=self.doc.src, info=self.doc.info)
        elif m["auto"] or m["edit"] is None: j.update(params=None if m["auto"] or self.st.get("auto", True) else P.defaults(), auto=m["auto"] or self.st.get("wf", "natural"))
        else: j["params"] = P.clean(m["edit"])
        return j

    def save(self): self.doc and (self.plug_save() if self.plugin else self._save([self.doc.path]))
    def save_batch(self): self.doc and self._save(self.sel())

    def _save(self, ps):
        if self.expT: return self.say(T("Es wird gerade noch gespeichert.", "Still saving."))
        d = DL.SaveDialog(self, self.st.get("export", {}), len(ps))
        if not d.exec(): return
        o = d.opts(); self.st["export"] = o; self.run_export([self.job(p) for p in ps], o)

    def run_export(self, jobs, o):
        self.save_t.isActive() and self._store(); self.expT = work.Exporter(jobs, o, self); self.bar.setRange(0, len(jobs) * 100); self.bar.setValue(0); self.bar.show(); self.stopB.show(); self.expT.step.connect(lambda i, q, n: (self.bar.setValue(int((i + q) * 100)), self.say(T("Speichert ", "Saving ") + n))); self.expT.done.connect(self._saved); self.expT.finished.connect(lambda: setattr(self, "expT", None)); self.expT.start()

    def _saved(self, ok, bad):
        self.bar.hide(); self.stopB.hide(); self.last_saved = ok; self.say(T(f"Gespeichert: {ok[0] if len(ok) == 1 else str(len(ok)) + ' Fotos in ' + os.path.dirname(ok[0])}", f"Saved: {ok[0] if len(ok) == 1 else str(len(ok)) + ' photos in ' + os.path.dirname(ok[0])}") if ok else T("Nichts gespeichert.", "Nothing saved."))
        if bad: QMessageBox.warning(self, AB.NAME, T("Diese Fotos konnten nicht gespeichert werden:", "These photos could not be saved:") + "\n\n" + "\n".join(f"{os.path.basename(p)}: {e}" for p, e in bad[:15]))

    def plug_save(self):
        """Als Zusatzprogramm: Ergebnis in dieselbe Datei zurueckschreiben"""
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try: f = {"tiff": "tif", "jpeg": "jpg"}.get(io.ext(self.plugin), io.ext(self.plugin)); work.export_one(self.job(self.doc.path), dict(fmt=f if f in io.FORMATS else "tif", bits=16, quality=97, exif=True, makernote=True), 1, target=self.plugin); self.plugdone = True; self.close()
        except Exception as e: QMessageBox.warning(self, AB.NAME, str(e))
        finally: QApplication.restoreOverrideCursor()

    def result_img(self, side=None): R = PL.Renderer(self.doc.src.clone()); return work.qimg(K.to_u8(R.render(self.doc.p, side=side) if side else R.tiles(self.doc.p)))
    def clipimg(self): self.doc and (QGuiApplication.clipboard().setImage(self.result_img(3000)), self.say(T("Bild kopiert.", "Image copied.")))

    def print_(self):
        from PySide6.QtPrintSupport import QPrintDialog, QPrinter
        if not self.doc: return
        im = self.result_img(4500); pr = QPrinter(QPrinter.PrinterMode.HighResolution); from PySide6.QtGui import QPageLayout; pr.setPageOrientation(QPageLayout.Orientation.Landscape if im.width() > im.height() else QPageLayout.Orientation.Portrait)
        if QPrintDialog(pr, self).exec(): q = QPainter(pr); r = pr.pageRect(QPrinter.Unit.DevicePixel); z = im.size().scaled(r.size().toSize(), Qt.AspectRatioMode.KeepAspectRatio); q.drawImage(QRectF((r.width() - z.width()) / 2, (r.height() - z.height()) / 2, z.width(), z.height()), im); q.end()

    def sheet(self):
        ps = self.sel(); ps = ps if len(ps) > 1 else [self.fl.item(i).data(256) for i in range(self.fl.count()) if not self.fl.item(i).isHidden()]; d = DL.SheetDialog(self, len(ps))
        if not d.exec(): return
        f = FD.save_file(self, "", os.path.join(self.st.get("dir", ""), "Kontaktabzug.pdf"), "PDF (*.pdf)")
        if not f: return
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try: its = [(self.items[p].data(257) or QImage(p), os.path.basename(p)) for p in ps]; DL.sheet(f if f.lower().endswith(".pdf") else f + ".pdf", [x for x in its if not x[0].isNull()], d.c.value(), d.r.value(), d.t.text(), d.n.isChecked()); self.say(T("Kontaktabzug gespeichert: ", "Contact sheet saved: ") + f)
        finally: QApplication.restoreOverrideCursor()

    def metadlg(self):
        if not self.doc: return
        m = self.meta[self.doc.path]; d = DL.MetaDialog(self, m["iptc"], self.doc.info, self.card)
        if d.exec(): m["iptc"] = d.data(); self._write(self.doc.path)

    def metacopy(self):
        s = self.meta[self.doc.path]["iptc"]
        for p in self.sel(): self.meta[p]["iptc"] = dict(s); self._write(p)
        self.say(T(f"Metadaten auf {len(self.sel())} Fotos übertragen.", f"Metadata copied to {len(self.sel())} photos."))

    # Sonstiges
    def prefs(self):
        d = DL.SettingsDialog(self, self.st, self.ac)
        if d.exec():
            v, k = d.values(); old = {q: self.st.get(q) for q in ("lang", "theme", "font", "gpu")}; self.st.update(v); self.st["keys"] = k
            if v["gpu"] != old["gpu"]: from ..engine import ai; GPU.start(v["gpu"]); ai.want = v["gpu"]; ai._sel = None
            [self.ac[i].setShortcut(QKeySequence(s)) for i, s in k.items()]
            if (v["lang"], v["theme"], v["font"]) != (old["lang"] or "de", old["theme"] or "dark", old["font"] or 10):
                if v["lang"] != (old["lang"] or "de"): self.st.pop("spaces", None)
                self.st["reopen"] = [self.fl.item(i).data(256) for i in range(self.fl.count())]; self.restart = True; self.close()

    def help(self): QMessageBox.information(self, T("Kurzanleitung", "Quick guide"), T("1. Fotos öffnen oder ins Fenster ziehen. Das Motiv wird erkannt und das Foto automatisch verbessert.\n2. Links eine Arbeitsweise oder einen Look wählen.\n3. Rechts mit den Reglern verfeinern. Doppelklick auf einen Regler setzt ihn zurück, Umschalt + Ziehen arbeitet feiner.\n4. „Entwickeln“ oben regelt die Gesamtstärke.\n5. Speichern. Das Original bleibt immer unverändert.\n\nMausrad: zoomen   Doppelklick: 100 %   Taste \\ halten: Original zeigen\nY: Teilvergleich   L: Lupe   F: Fokusmaske   0–5: Sterne   P/X: Auswahl/Verwerfen", "1. Open photos or drop them here. The scene is detected and the photo enhanced automatically.\n2. Choose a workflow or look on the left.\n3. Refine with the sliders on the right. Double-click resets a slider, Shift + drag is finer.\n4. “Develop” at the top controls the overall strength.\n5. Save. The original is never changed.\n\nWheel: zoom   Double-click: 100%   Hold \\: show original\nY: split view   L: magnifier   F: focus mask   0–5: stars   P/X: pick/reject"))
    def say(self, t): self.msg.setText(t)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Backslash and not e.isAutoRepeat() and self.doc: self.cv.hold = True; self.render(); self.cv.update()
        elif e.key() == Qt.Key.Key_Space and not e.isAutoRepeat(): self.cv._space = True; self.cv.setCursor(Qt.CursorShape.OpenHandCursor)
        elif e.key() == Qt.Key.Key_Escape: self.ac["full"].setChecked(False) if self.ac["full"].isChecked() else self.mode("")
        elif e.key() == Qt.Key.Key_Delete and self.cv.mode == "spot": self._spdel()
        else: super().keyPressEvent(e)

    def keyReleaseEvent(self, e):
        if e.key() == Qt.Key.Key_Backslash and not e.isAutoRepeat(): self.cv.hold = False; self.cv.update()
        elif e.key() == Qt.Key.Key_Space and not e.isAutoRepeat(): self.cv._space = False; self.cv.unsetCursor()

    def dragEnterEvent(self, e): e.mimeData().hasUrls() and e.acceptProposedAction()
    def dropEvent(self, e): self.add([u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()])
    restart = False; plugdone = False

    def closeEvent(self, e):
        if self.expT:
            if QMessageBox.question(self, AB.NAME, T("Es wird noch gespeichert. Trotzdem beenden?", "Still saving. Quit anyway?")) != QMessageBox.StandardButton.Yes: self.restart = False; return e.ignore()
            self.expT.go = False; self.expT.wait(20000)
        self.save_t.isActive() and self._store()
        if self.lookT: self.lookT.go = False; self.lookT.wait(5000)
        if self.aiT: self.aiT.blockSignals(True); self.aiT.go = False; self.aiT.wait(30000)
        if self.loader: self.wanted = None; self.loader.wait(30000)
        self.full_t.stop(); self.look_t.stop(); self.rt.stop(); self.tt.stop(); self.st["geo"] = bytes(self.saveGeometry().toBase64()).decode(); self.st["split"] = bytes(self.sp.saveState().toBase64()).decode(); save_state(self.st); super().closeEvent(e)


from PySide6.QtCore import QThread
QThreadLow = QThread.Priority.LowPriority
CONF = os.path.join((os.environ.get("APPDATA") if sys.platform == "win32" else os.environ.get("XDG_CONFIG_HOME")) or os.path.expanduser("~/.config"), "illuminator", "einstellungen.json")


def load_state():
    try:
        with open(CONF, encoding="utf-8") as f: d = json.load(f); return d if isinstance(d, dict) else {}
    except (OSError, ValueError): return {}


def save_state(s):
    try:
        os.makedirs(os.path.dirname(CONF), exist_ok=True); t = CONF + ".neu"
        with open(t, "w", encoding="utf-8") as f: json.dump(s, f, ensure_ascii=False, indent=1)
        os.replace(t, CONF)
    except OSError: pass


def style(app, st):
    S.C.clear(); S.C.update(S.LIGHT if st.get("theme") == "light" else S.DARK); os.makedirs(DATA, exist_ok=True); ck = os.path.join(DATA, "haken.svg")
    with open(ck, "w") as f: f.write('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16"><path d="M3.5 8.5l3 3 6-7" fill="none" stroke="#16181b" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/></svg>')
    ar = {}
    for n, d in (("ab", "M4 6l4 4 4-4"), ("auf", "M4 10l4-4 4 4")):
        ar[n] = os.path.join(DATA, n + ".svg")
        with open(ar[n], "w") as f: f.write(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16"><path d="{d}" fill="none" stroke="{S.C["dim"]}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>')
    FD.theme(DATA); app.setStyle("Fusion"); from PySide6.QtGui import QPalette; pal = QPalette(); [pal.setColor(getattr(QPalette.ColorRole, r), QColor(S.C[c])) for r, c in (("Window", "bg"), ("WindowText", "text"), ("Base", "raised"), ("AlternateBase", "panel"), ("Text", "text"), ("Button", "raised"), ("ButtonText", "text"), ("Highlight", "acc"), ("ToolTipBase", "raised"), ("ToolTipText", "text"), ("PlaceholderText", "dim"))]; app.setPalette(pal); app.setStyleSheet(S.qss(st.get("font", 10)).replace("CHECK", ck.replace("\\", "/")).replace("ARROW_DOWN", ar["ab"].replace("\\", "/")).replace("ARROW_UP", ar["auf"].replace("\\", "/")))


def run(paths=(), plugin=None):
    st = load_state(); from PySide6.QtCore import QByteArray, QLibraryInfo, QLocale, QTranslator
    st.setdefault("lang", "de" if QLocale.system().language() == QLocale.Language.German else "en"); QApplication.setApplicationName(AB.NAME); QApplication.setApplicationVersion(AB.VERSION); QGuiApplication.setDesktopFileName(AB.ID); app = QApplication(sys.argv[:1]); ico = QPixmap(256, 256); ico.fill(Qt.GlobalColor.transparent); from PySide6.QtSvg import QSvgRenderer; q = QPainter(ico); QSvgRenderer(QByteArray(S.LOGO.encode())).render(q); q.end(); app.setWindowIcon(QIcon(ico)); GPU.start(st.get("gpu", "auto")); from ..engine import ai; ai.want = st.get("gpu", "auto"); paths = list(paths); tr = None
    while True:
        i18n.set_lang(st["lang"]); tr and app.removeTranslator(tr); tr = QTranslator()
        if st["lang"] == "de" and tr.load("qtbase_de", QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)): app.installTranslator(tr)
        style(app, st); w = Main(st); st.get("geo") and w.restoreGeometry(QByteArray.fromBase64(st["geo"].encode())); st.get("split") and w.sp.restoreState(QByteArray.fromBase64(st["split"].encode())); paths = paths or st.pop("reopen", []); st.pop("reopen", None)
        if plugin: w.plugin = plugin; w.goB.setText(T("Übernehmen", "Apply")); paths = [plugin]
        w.showMaximized(); paths and w.add(paths, True); app.exec(); paths = []
        if not w.restart: break
        w.deleteLater()
    save_state(st); GPU.stop(); return 0 if not plugin or w.plugdone else 1
