# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Sascha Pape
"""Dateifenster und eigene Symbole: unabhaengig vom Symbolsatz des Desktops, dadurch im dunklen und hellen Design lesbar"""
import os
from PySide6.QtCore import QDir, QStandardPaths, QStorageInfo, Qt, QUrl
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QFileDialog, QSplitter, QToolButton, QTreeView
from . import style as S

# Strichsymbole (Textfarbe)
_L = {
    "go-previous": "M14.5 5.5 8 12l6.5 6.5", "go-next": "M9.5 5.5 16 12l-6.5 6.5", "go-up": "M12 19V5.5M6 11.5l6-6 6 6", "go-down": "M12 5v13.5M6 12.5l6 6 6-6",
    "folder-new": "M20.5 11V8h-9l-2-2h-6v13h9M17.5 14v7M14 17.5h7", "view-list-icons": S._I["grid"], "view-list-details": "M4 6h.1M4 12h.1M4 18h.1M8.5 6H20M8.5 12H20M8.5 18H20",
    "dialog-ok": "M5 12.5l4.5 4.5L19 7", "dialog-cancel": "M6 6l12 12M18 6 6 18", "view-refresh": S._I["reset"], "document-open": S._I["open"], "document-save": S._I["save"],
    "edit-undo": S._I["undo"], "edit-redo": S._I["redo"], "edit-copy": S._I["copy"], "edit-paste": S._I["paste"], "edit-delete": S._I["trash"], "edit-cut": "M7 15.5a2.5 2.5 0 1 0 0 5 2.5 2.5 0 0 0 0-5M17 15.5a2.5 2.5 0 1 0 0 5 2.5 2.5 0 0 0 0-5M8.5 16 17 4M15.500 16 7 4",
    "edit-select-all": "M4 7V4h3M17 4h3v3M20 17v3h-3M7 20H4v-3M8 8h8v8H8z", "edit-find": S._I["loupe"], "help-contents": "M9 9a3 3 0 1 1 4.500 2.600c-1 .6-1.500 1.200-1.500 2.400M12 17.500v.1", "document-properties": S._I["info"],
    "computer": "M3 5h18v11H3zM9 20h6M12 16v4", "drive-harddisk": "M4 6h16v12H4zM4 13.500h16M16.500 16v.1", "drive-removable-media": "M8 3h8v5H8zM6 8h12v13H6zM12 13v4", "media-optical": S._I["target"], "media-floppy": S._I["save"], "user-trash": S._I["trash"], "user-desktop": "M3 5h18v11H3zM9 20h6M12 16v4", "folder-remote": S._I["folder"],
    "text-x-generic": "M6 3h8l4 4v14H6zM14 3v4h4M9 12h6M9 16h6", "image-x-generic": "M3.500 5h17v14h-17zM3.500 16l5-5 4 4 3-3 5 5M15.500 8.500v.1", "video-x-generic": "M3 6h12v12H3zM15 10l6-3v10l-6-3z", "audio-x-generic": "M9 17V5l10-2v12M9 17a2.500 2.500 0 1 1-5 0 2.500 2.500 0 0 1 5 0M19 15a2.500 2.500 0 1 1-5 0 2.500 2.500 0 0 1 5 0", "package-x-generic": "M4 7h16v13H4zM4 7l2-3h12l2 3M12 7v5",
}
_ALIAS = {"dialog-close": "dialog-cancel", "window-close": "dialog-cancel", "dialog-ok-apply": "dialog-ok", "dialog-apply": "dialog-ok", "dialog-yes": "dialog-ok", "dialog-no": "dialog-cancel", "edit-clear": "dialog-cancel", "edit-clear-all": "dialog-cancel", "process-stop": "dialog-cancel", "document-save-all": "document-save", "document-new": "text-x-generic", "unknown": "text-x-generic", "application-x-generic": "text-x-generic", "application-octet-stream": "text-x-generic", "view-list-tree": "view-list-details", "media-floppy-symbolic": "media-floppy", "system-help": "help-contents", "help-browser": "help-contents", "network-server": "computer", "drive-optical": "media-optical", "go-first": "go-previous", "go-last": "go-next"}
_F = '<path d="M2.500 5.500h6.500l2 2h10.500v12h-19z" fill="{a}" stroke="{a}" stroke-width="1.500" stroke-linejoin="round"/><path d="M2.500 10.500h19" stroke="{k}" stroke-opacity=".35" stroke-width="1.300"/>'
_M = {"dialog-information": ("acc2", "M12 10.500v6M12 7.300v.1"), "dialog-question": ("acc2", "M9.400 9.300a2.700 2.700 0 1 1 4 2.400c-1 .5-1.400 1.100-1.400 2.100M12 17v.1"), "dialog-warning": ("acc", "M12 7v6M12 16.700v.1"), "dialog-error": ("#d9534f", "M8.500 8.500l7 7M15.500 8.500l-7 7")}


def theme(base):
    """Schreibt den Symbolsatz in den Farben des Designs und schaltet Qt darauf um"""
    c = S.C; name = "illuminator-" + c["bg"][1:]; d = os.path.join(base, "symbole", name, "scalable"); os.makedirs(d, exist_ok=True)
    def put(n, body):
        with open(os.path.join(d, n + ".svg"), "w") as f: f.write(f'<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24">{body}</svg>')
    line = lambda p, col, w="1.700": f'<path d="{p}" fill="none" stroke="{col}" stroke-width="{w}" stroke-linecap="round" stroke-linejoin="round"/>'
    for n, p in _L.items(): put(n, line(p, c["text"], "2" if n.startswith(("go-", "dialog-", "view-list-d")) else "1.700"))
    for n, o in _ALIAS.items(): put(n, line(_L[o], c["text"], "2"))
    for n in ("folder", "folder-open", "inode-directory", "user-home"): put(n, _F.format(a=c["acc"], k="#16181b") + (line("M8.500 17v-3l3.500-2.500 3.500 2.500v3z", "#16181b", "1.400") if n == "user-home" else ""))
    for n, (col, p) in _M.items(): put(n, f'<circle cx="12" cy="12" r="10" fill="{c.get(col, col)}"/>' + line(p, "#fff" if n == "dialog-error" else "#16181b", "2.200"))
    with open(os.path.join(base, "symbole", name, "index.theme"), "w") as f: f.write("[Icon Theme]\nName=Illuminator\nComment=Illuminator\nDirectories=scalable\n\n[scalable]\nSize=24\nMinSize=8\nMaxSize=512\nType=Scalable\n")
    QIcon.setThemeSearchPaths([os.path.join(base, "symbole")]); QIcon.setFallbackSearchPaths([]); QIcon.setFallbackThemeName(name); QIcon.setThemeName(name)


def places():
    L = QStandardPaths.StandardLocation; r = [QUrl("file:"), QUrl.fromLocalFile(QDir.homePath())]
    for q in (L.PicturesLocation, L.DownloadLocation, L.DocumentsLocation, L.DesktopLocation): r.append(QUrl.fromLocalFile(QStandardPaths.writableLocation(q)))
    for v in QStorageInfo.mountedVolumes():
        if v.isValid() and v.isReady() and v.rootPath().startswith(("/run/media/", "/media/", "/mnt/")): r.append(QUrl.fromLocalFile(v.rootPath()))
    o = []; [o.append(u) for u in r if u not in o and (u == r[0] or os.path.isdir(u.toLocalFile()))]; return o


def dialog(parent, title, start, flt, mode):
    d = QFileDialog(parent, title); M = QFileDialog.FileMode; d.setOption(QFileDialog.Option.DontUseNativeDialog); d.setOption(QFileDialog.Option.HideNameFilterDetails)
    d.setFileMode({"dir": M.Directory, "one": M.ExistingFile, "many": M.ExistingFiles, "save": M.AnyFile}[mode])
    if mode == "dir": d.setOption(QFileDialog.Option.ShowDirsOnly, False); d.setNameFilter(S_T("Alle Dateien (*)", "All files (*)"))
    elif flt: d.setNameFilters(flt.split(";;"))
    if mode == "save": d.setAcceptMode(QFileDialog.AcceptMode.AcceptSave)
    if start:
        if os.path.isdir(start): d.setDirectory(start)
        else:
            os.path.isdir(os.path.dirname(start)) and d.setDirectory(os.path.dirname(start)); d.selectFile(os.path.basename(start))
    d.setViewMode(QFileDialog.ViewMode.Detail); d.setSidebarUrls(places()); d.resize(980, 620); s = d.findChild(QSplitter); s and s.setSizes([210, 770])
    for n, k in (("backButton", "go-previous"), ("forwardButton", "go-next"), ("toParentButton", "go-up"), ("newFolderButton", "folder-new"), ("listModeButton", "view-list-icons"), ("detailModeButton", "view-list-details")):
        b = d.findChild(QToolButton, n)
        if b: i = QIcon(S.pix(_L[k], S.C["text"], 20, "2")); i.addPixmap(S.pix(_L[k], S.C["line"], 20, "2"), QIcon.Mode.Disabled); b.setIcon(i)
    t = d.findChild(QTreeView, "treeView")
    if t: [t.header().resizeSection(i, w) for i, w in enumerate((370, 95, 130, 150))]
    return d


def _run(*a): d = dialog(*a); r = d.selectedFiles() if d.exec() else []; f = d.selectedNameFilter(); d.deleteLater(); return r, f


def open_dir(parent, title="", start=""): return (_run(parent, title or S_T("Ordner wählen", "Choose folder"), start, "", "dir")[0] or [""])[0]
def open_file(parent, title="", start="", flt=""): return (_run(parent, title or S_T("Datei wählen", "Choose file"), start, flt, "one")[0] or [""])[0]
def open_files(parent, title="", start="", flt=""): return _run(parent, title, start, flt, "many")[0]


def save_file(parent, title="", start="", flt=""): return (_run(parent, title or S_T("Speichern unter", "Save as"), start, flt, "save")[0] or [""])[0]


def S_T(de, en):
    from ..i18n import T; return T(de, en)
