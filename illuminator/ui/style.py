# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Sascha Pape
"""Farben, Symbole, Stylesheet"""
from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

DARK = dict(bg="#17191d", panel="#1f2227", raised="#2a2e35", line="#343941", text="#e8e6e1", dim="#98a0ab", acc="#f2a93b", acc2="#4fb3bf", canvas="#111316")
LIGHT = dict(bg="#e9e8e4", panel="#f6f5f2", raised="#ffffff", line="#cfccc4", text="#23262b", dim="#666d77", acc="#c47a0a", acc2="#1c8390", canvas="#cfcdc8")
C = dict(DARK)

_I = {
    "cup": "M4 10h13v5a5 5 0 0 1-5 5H9a5 5 0 0 1-5-5zM17 11h1.5a2.5 2.5 0 0 1 0 5H17M8 3.5c-1 1.2 1 2 0 3.5M12.5 3.5c-1 1.2 1 2 0 3.5",
    "open": "M3 7h6l2 2h10v10H3z", "folder": "M3 6h6l2 2h10v11H3zM3 11h18", "save": "M12 3v11M7.5 10 12 14.5 16.5 10M4 17v4h16v-4", "undo": "M8 5 4 9l4 4M4 9h10a5 5 0 0 1 0 10h-4", "redo": "M16 5l4 4-4 4M20 9H10a5 5 0 0 0 0 10h4",
    "compare": "M12 3v18M4 6h5v12H4zM15 6h5v12h-5z", "eye": "M2 12s4-6.5 10-6.5S22 12 22 12s-4 6.5-10 6.5S2 12 2 12zM12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6", "eyeoff": "M2 12s4-6.5 10-6.5S22 12 22 12s-4 6.5-10 6.5S2 12 2 12zM4 20 20 4",
    "reset": "M5 12a7 7 0 1 0 2.5-5.4M7 3v4h4", "auto": "M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8zM19 16l.8 2.2L22 19l-2.2.8L19 22l-.8-2.2L16 19l2.2-.8z", "crop": "M7 2v15h15M2 7h15v15", "spot": "M12 4a8 8 0 1 0 0 16 8 8 0 0 0 0-16M12 9v6M9 12h6",
    "grid": "M4 4h7v7H4zM13 4h7v7h-7zM4 13h7v7H4zM13 13h7v7h-7z", "fit": "M4 9V4h5M15 4h5v5M20 15v5h-5M9 20H4v-5", "one": "M6 8l2.5-2v12M16 8l2.5-2v12M12.5 10v.1M12.5 15v.1", "loupe": "M10.5 4a6.5 6.5 0 1 0 0 13 6.5 6.5 0 0 0 0-13M15.5 15.5 21 21", "pick": "M14 4l6 6-2 2-1-1-8 8H5v-4l8-8-1-1z",
    "info": "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18M12 11v6M12 7.5v.1", "gear": "M12 8.5a3.5 3.5 0 1 0 0 7 3.5 3.5 0 0 0 0-7M12 2v3M12 19v3M2 12h3M19 12h3M5 5l2 2M17 17l2 2M19 5l-2 2M7 17l-2 2", "copy": "M8 8h12v12H8zM16 8V4H4v12h4", "paste": "M6 5h12v16H6zM9 3h6v4H9zM9 12h6M9 16h6",
    "print": "M7 8V3h10v5M4 8h16v8h-3M7 16H4M7 13h10v8H7z", "plus": "M12 5v14M5 12h14", "trash": "M4 7h16M9 7V4h6v3M6 7l1 14h10l1-14M10 11v6M14 11v6", "face": "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18M9 10v.1M15 10v.1M8.5 14.5a4.5 4.5 0 0 0 7 0", "brush": "M20 3l-9 9M11 12c-3 0-4 2-4 4 0 2-2 3-4 3 2 2 9 3 11-2 .6-2-1-5-3-5z",
    "level": "M3 12h18M7 9v6M17 9v6M12 10.5a1.5 1.5 0 1 0 0 3 1.5 1.5 0 0 0 0-3", "more": "M5 12v.1M12 12v.1M19 12v.1", "target": "M12 5a7 7 0 1 0 0 14 7 7 0 0 0 0-14M12 2v6M12 16v6M2 12h6M16 12h6", "mask": "M12 4a8 8 0 1 0 0 16zM12 4a8 8 0 0 1 0 16", "sliders": "M4 7h9M17 7h3M15 5v4M4 12h3M11 12h9M9 10v4M4 17h10M18 17h2M16 15v4", "sheet": "M4 3h16v18H4zM4 9h16M4 15h16M12 3v18",
}


def svg_pix(name, color, size=22, dpr=2.0):
    return pix(_I[name], color, size, "3" if name == "more" else "1.7", dpr)


def pix(path, color, size=22, w="1.7", dpr=2.0):
    s = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><path d="{path}" fill="none" stroke="{color}" stroke-width="{w}" stroke-linecap="round" stroke-linejoin="round"/></svg>'
    p = QPixmap(int(size * dpr), int(size * dpr)); p.fill(Qt.GlobalColor.transparent); q = QPainter(p); QSvgRenderer(QByteArray(s.encode())).render(q, QRectF(0, 0, size * dpr, size * dpr)); q.end(); p.setDevicePixelRatio(dpr); return p


def icon(name):
    i = QIcon(svg_pix(name, C["text"])); i.addPixmap(svg_pix(name, C["dim"] + "" if False else C["line"]), QIcon.Mode.Disabled); i.addPixmap(svg_pix(name, C["acc"]), QIcon.Mode.Normal, QIcon.State.On); return i


LOGO = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256"><defs><linearGradient id="a" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#22405c"/><stop offset=".55" stop-color="#d9794a"/><stop offset="1" stop-color="#f6c45c"/></linearGradient><linearGradient id="b" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#fff3cf"/><stop offset="1" stop-color="#ffc64a"/></linearGradient></defs>
<rect x="12" y="12" width="232" height="232" rx="52" fill="url(#a)"/><g stroke="#ffe7ad" stroke-width="9" stroke-linecap="round"><path d="M128 44v20M75 66l13 15M181 66l-13 15M50 116h20M186 116h20"/></g><circle cx="128" cy="126" r="40" fill="url(#b)"/>
<path d="M12 190 74 128l34 36 30-32 106 72v-12a52 52 0 0 1-52 52H64a52 52 0 0 1-52-52z" fill="#16222e"/><path d="M74 128l34 36-12 14-24-20-20 18-14-12z" fill="#e9eef2" opacity=".92"/></svg>"""


def qss(fs):
    c = C
    return f"""
* {{ font-size:{fs}pt; color:{c['text']}; }}
QMainWindow,QDialog,QWidget#root {{ background:{c['bg']}; }}
QWidget#panel,QScrollArea#panel,QScrollArea#panel>QWidget>QWidget {{ background:{c['panel']}; }}
QToolTip {{ background:{c['raised']}; color:{c['text']}; border:1px solid {c['line']}; padding:5px; }}
QMenu {{ background:{c['raised']}; border:1px solid {c['line']}; padding:4px; }} QMenu::item {{ padding:6px 26px 6px 14px; border-radius:4px; }} QMenu::item:selected {{ background:{c['acc']}; color:#16181b; }} QMenu::separator {{ height:1px; background:{c['line']}; margin:4px 8px; }}
QMenuBar {{ background:{c['bg']}; }} QWidget#appname, QWidget#appname QLabel {{ background:transparent; font-weight:600; }} QMenuBar::item {{ padding:5px 10px; background:transparent; }} QMenuBar::item:selected {{ background:{c['raised']}; border-radius:4px; }}
QPushButton {{ background:{c['raised']}; border:1px solid {c['line']}; border-radius:6px; padding:6px 12px; }} QPushButton:hover {{ border-color:{c['acc']}; }} QPushButton:checked {{ background:{c['acc']}; color:#16181b; border-color:{c['acc']}; }} QPushButton:disabled {{ color:{c['dim']}; border-color:{c['raised']}; }}
QPushButton#go {{ background:{c['acc']}; color:#16181b; font-weight:600; border:none; padding:7px 16px; }}
QToolButton {{ background:transparent; border:none; border-radius:6px; padding:5px; }} QToolButton:hover {{ background:{c['raised']}; }} QToolButton:checked {{ background:{c['raised']}; }} QToolButton:focus,QPushButton:focus {{ border:1px solid {c['acc2']}; }}
QComboBox,QSpinBox,QDoubleSpinBox,QLineEdit,QTextEdit,QKeySequenceEdit QLineEdit {{ background:{c['raised']}; border:1px solid {c['line']}; border-radius:5px; padding:4px 7px; selection-background-color:{c['acc']}; selection-color:#16181b; }} QComboBox:focus,QLineEdit:focus,QDoubleSpinBox:focus,QSpinBox:focus {{ border-color:{c['acc2']}; }}
QComboBox QAbstractItemView {{ background:{c['raised']}; border:1px solid {c['line']}; selection-background-color:{c['acc']}; selection-color:#16181b; }} QComboBox::drop-down {{ border:none; width:22px; }} QComboBox::down-arrow {{ image:url("ARROW_DOWN"); width:14px; height:14px; }}
QSpinBox::up-button,QDoubleSpinBox::up-button {{ border:none; width:18px; subcontrol-position:top right; }} QSpinBox::down-button,QDoubleSpinBox::down-button {{ border:none; width:18px; subcontrol-position:bottom right; }} QSpinBox::up-arrow,QDoubleSpinBox::up-arrow {{ image:url("ARROW_UP"); width:11px; height:11px; }} QSpinBox::down-arrow,QDoubleSpinBox::down-arrow {{ image:url("ARROW_DOWN"); width:11px; height:11px; }}
QDoubleSpinBox#val {{ background:transparent; border:1px solid transparent; padding:1px 2px; color:{c['dim']}; }} QDoubleSpinBox#val:hover,QDoubleSpinBox#val:focus {{ background:{c['raised']}; border-color:{c['line']}; color:{c['text']}; }}
QListWidget {{ background:{c['bg']}; border:none; outline:none; }} QListWidget::item {{ border-radius:6px; padding:3px; color:{c['dim']}; }} QListWidget::item:selected {{ background:{c['raised']}; border:2px solid {c['acc']}; color:{c['text']}; }} QListWidget::item:hover {{ background:{c['raised']}; }}
QTabWidget::pane {{ border:none; }} QTabBar::tab {{ background:transparent; color:{c['dim']}; padding:8px 12px; border-bottom:2px solid transparent; }} QTabBar::tab:selected {{ color:{c['text']}; border-bottom-color:{c['acc']}; }}
QScrollBar:vertical {{ background:transparent; width:10px; }} QScrollBar:horizontal {{ background:transparent; height:10px; }} QScrollBar::handle {{ background:{c['line']}; border-radius:4px; min-height:30px; min-width:30px; margin:1px; }} QScrollBar::add-line,QScrollBar::sub-line,QScrollBar::add-page,QScrollBar::sub-page {{ background:none; border:none; width:0; height:0; }}
QLabel#dim,QCheckBox#dim {{ color:{c['dim']}; }} QLabel#h {{ font-weight:600; }} QLabel#scene {{ color:{c['acc']}; font-weight:600; }}
QCheckBox::indicator,QListWidget::indicator {{ width:16px; height:16px; border:1px solid {c['dim']}; border-radius:4px; background:{c['raised']}; }} QCheckBox::indicator:checked,QListWidget::indicator:checked {{ background:{c['acc']}; border-color:{c['acc']}; image:url("CHECK"); }}
QProgressBar {{ background:{c['raised']}; border:none; border-radius:4px; height:8px; text-align:center; color:transparent; }} QProgressBar::chunk {{ background:{c['acc']}; border-radius:4px; }}
QSplitter::handle {{ background:{c['line']}; }} QGroupBox {{ border:1px solid {c['line']}; border-radius:8px; margin-top:10px; padding-top:10px; }} QGroupBox::title {{ subcontrol-origin:margin; left:10px; color:{c['dim']}; }} QStatusBar {{ background:{c['bg']}; color:{c['dim']}; }}
"""
