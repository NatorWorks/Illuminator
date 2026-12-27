#!/bin/bash
# Baut Programmordner, .deb, .rpm und AppImage. Aufruf: packaging/build.sh [Pfad zur AppImage-Laufzeit]
set -e; cd "$(dirname "$0")/.."; ROOT=$PWD; V=$(python -c "from illuminator.__about__ import VERSION;print(VERSION)"); ID=de.saschapape.Illuminator; B=$ROOT/build; rm -rf $B dist; mkdir -p $B dist
sh illuminator/engine/build.sh
cat > $B/start.py <<P
import sys
from illuminator.__main__ import main
sys.exit(main())
P
python -m PyInstaller --noconfirm --clean --log-level ERROR --name illuminator --distpath $B/app --workpath $B/w --specpath $B --paths $ROOT --add-data "$ROOT/illuminator/data:illuminator/data" --add-binary "$ROOT/illuminator/engine/libkernel.so:illuminator/engine" --collect-submodules illuminator \
 --hidden-import ncnn --hidden-import imagecodecs._jpegxl --hidden-import imagecodecs._jpegxr --hidden-import imagecodecs._png --hidden-import imagecodecs._shared --hidden-import imagecodecs._imcd --hidden-import imagecodecs._zlib --hidden-import imagecodecs._zstd --hidden-import imagecodecs._lzma --hidden-import imagecodecs._webp \
 --exclude-module scipy --exclude-module skimage --exclude-module sklearn --exclude-module onnx --exclude-module onnxruntime --exclude-module networkx --exclude-module tkinter --exclude-module matplotlib --exclude-module IPython $B/start.py
A=$B/app/illuminator/_internal; cd $A
# Bibliotheken des Bausystems gehoeren nicht ins Paket (zu neue GLIBC); das Zielsystem bringt sie mit
rm -f PySide6/Qt/plugins/platformthemes/libqgtk3.so; rm -rf PySide6/Qt/plugins/platforms/libq{eglfs,linuxfb,vnc,vkkhrdisplay,minimal,minimalegl}.so PySide6/Qt/plugins/{egldeviceintegrations,generic}
python - <<'P'
import os,glob,subprocess
keep=('libpython','libpyside','libshiboken')
for f in glob.glob('lib*.so*'):
    if not f.startswith(keep): os.remove(f)
P
cp $ROOT/packaging/x11libs/*.so* PySide6/Qt/lib/; chmod 755 PySide6/Qt/lib/*.so*; for f in PySide6/Qt/lib/libx*.so*; do patchelf --set-rpath '$ORIGIN' $f; done
# nur benoetigte Bilddecoder behalten
find imagecodecs -name '*.so' | grep -vE '/_(jpegxl|jpegxr|png|shared|imcd|zlib|lzw|jpeg8|zstd|lzma|webp)\.' | xargs -r rm -f
rm -rf PySide6/Qt/qml PySide6/QtNetwork* PySide6/QtQml* PySide6/QtQuick* PySide6/Qt/plugins/{sqldrivers,qmltooling,networkinformation,tls,multimedia,egldeviceintegrations} PySide6/Qt/lib/libQt6{Qml,Quick,QmlModels,QmlMeta,QmlWorkerScript,Sql,Test,Designer,Help}* 2>/dev/null || true
find PySide6/Qt/translations -name '*.qm' ! -name 'qtbase_de.qm' ! -name 'qtbase_en.qm' -delete 2>/dev/null || true
python - <<'P'
import os,subprocess,glob
# Bibliotheken entfernen, die nach dem Aufraeumen niemand mehr braucht
root=os.getcwd(); L=[os.path.join(d,f) for d,_,fs in os.walk(root) for f in fs if '.so' in f and not os.path.islink(os.path.join(d,f))]; need={}
for f in L: need[f]=[x.split('[')[1].split(']')[0] for x in subprocess.run(['readelf','-d',f],capture_output=True,text=True).stdout.split('\n') if 'NEEDED' in x]
for _ in range(6):
    used={os.path.basename(n) for f,v in need.items() for n in v}
    dead=[f for f in need if ('imagecodecs.libs' in f or 'PySide6/Qt/lib' in f and 'libQt6' in f) and os.path.basename(f) not in used]
    if not dead: break
    for f in dead: os.remove(f); need.pop(f)
for d,_,fs in os.walk(root):
    for f in fs:
        p=os.path.join(d,f)
        if os.path.islink(p) and not os.path.exists(p): os.remove(p)
P
cd $ROOT; mkdir -p $B/icons; QT_QPA_PLATFORM=offscreen python - "$B/icons" <<'P'
import sys; from PySide6.QtGui import QGuiApplication,QImage,QPainter; from PySide6.QtSvg import QSvgRenderer; from illuminator.ui.style import LOGO; a=QGuiApplication([]); open(sys.argv[1]+'/icon.svg','w').write(LOGO)
for s in (32,48,64,128,256,512): i=QImage(s,s,QImage.Format.Format_ARGB32); i.fill(0); q=QPainter(i); QSvgRenderer(LOGO.encode()).render(q); q.end(); i.save(f'{sys.argv[1]}/{s}.png')
P
T=$B/tree; mkdir -p $T/opt $T/usr/bin $T/usr/share/{applications,metainfo,doc/illuminator}; cp -a $B/app/illuminator $T/opt/illuminator; printf '#!/bin/sh\nexec /opt/illuminator/illuminator "$@"\n' > $T/usr/bin/illuminator; chmod 755 $T/usr/bin/illuminator
for s in 32 48 64 128 256 512; do install -Dm644 $B/icons/$s.png $T/usr/share/icons/hicolor/${s}x$s/apps/$ID.png; done; install -Dm644 $B/icons/icon.svg $T/usr/share/icons/hicolor/scalable/apps/$ID.svg
install -m644 packaging/$ID.desktop $T/usr/share/applications/; install -m644 packaging/$ID.metainfo.xml $T/usr/share/metainfo/; install -m644 AENDERUNGEN.txt LIESMICH.txt LICENSE packaging/LIZENZEN.txt $T/usr/share/doc/illuminator/; cp -r packaging/lizenztexte $T/usr/share/doc/illuminator/
find $T -type d -exec chmod 755 {} +; find $T/opt -type f -name '*.so*' -exec chmod 755 {} +; find $T/opt -type f ! -name '*.so*' ! -name illuminator -exec chmod 644 {} +; chmod 755 $T/opt/illuminator/illuminator
# Pruefung: nichts darf eine neuere GLIBC als 2.34 oder GLIBCXX als 3.4.30 verlangen
python - $T <<'P'
import os,re,subprocess,sys
bad=[]; have=set(); need=set()
for d,_,fs in os.walk(sys.argv[1]+'/opt'):
    for f in fs:
        p=os.path.join(d,f)
        if os.path.islink(p): have.add(f); continue
        with open(p,'rb') as h:
            if h.read(4)!=b'\x7fELF': continue
        have.add(f); o=subprocess.run(['objdump','-p',p],capture_output=True,text=True).stdout; need|=set(re.findall(r'NEEDED\s+(\S+)',o))
        for n,lim in (('GLIBC',(2,34)),('GLIBCXX',(3,4,30))):
            for v in re.findall(n+r'_([\d.]+)',o):
                if tuple(map(int,v.split('.')))>lim: bad.append((f,n+v))
print('Vom System benoetigt:',' '.join(sorted(need-have)))
if bad: sys.exit('Zu neu: '+str(bad))
P
SZ=$(du -sk $T | cut -f1)
# --- Debian, Ubuntu, Mint
D=$B/deb; cp -a $T $D; mkdir -p $D/DEBIAN; mv $D/usr/share/doc/illuminator/LIZENZEN.txt $D/usr/share/doc/illuminator/copyright
cat > $D/DEBIAN/control <<C
Package: illuminator
Version: $V
Section: graphics
Priority: optional
Architecture: amd64
Installed-Size: $SZ
Maintainer: Sascha Pape <illuminator@localhost>
Depends: libc6 (>= 2.34), libstdc++6, libegl1, libgl1, libfontconfig1, libfreetype6, libdbus-1-3, libxkbcommon0, libx11-6, libx11-xcb1, libxcb1, libxcb-randr0, libxcb-render0, libxcb-shape0, libxcb-shm0, libxcb-sync1, libxcb-xfixes0, libxcb-glx0, libwayland-client0, libwayland-cursor0, libwayland-egl1, libbrotli1, libzstd1, libglib2.0-0 | libglib2.0-0t64
Description: Fotobearbeitung mit Motiverkennung
 Illuminator erkennt Motiv, Gesichter und Himmel und verbessert Fotos mit
 einem Klick oder von Hand. Liest JPG, TIF, PNG, HEIC, AVIF, JPEG XL und die
 RAW-Formate der bekannten Kamerahersteller. Alles laeuft auf dem Rechner.
C
cat > $D/DEBIAN/postinst <<'C'
#!/bin/sh
set -e
if command -v update-desktop-database >/dev/null 2>&1; then update-desktop-database -q /usr/share/applications || true; fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then gtk-update-icon-cache -qtf /usr/share/icons/hicolor || true; fi
exit 0
C
sed -i '1r packaging/schreibtisch.sh' $D/DEBIAN/postinst  # Symbol auf dem Schreibtisch
cp $D/DEBIAN/postinst $D/DEBIAN/postrm; chmod 755 $D/DEBIAN/post*; (cd $D && find opt usr -type f -print0 | xargs -0 md5sum > DEBIAN/md5sums); dpkg-deb --root-owner-group -Zxz -z6 -b $D dist/illuminator_${V}_amd64.deb >/dev/null
# --- Fedora
R=$B/rpm; mkdir -p $R/{SPECS,RPMS,BUILD,BUILDROOT}; cat > $R/SPECS/i.spec <<C
Name: illuminator
Version: $V
Release: 1
Summary: Fotobearbeitung mit Motiverkennung
License: GPL-3.0-or-later AND LGPL-3.0-only AND LGPL-2.1-or-later AND Apache-2.0 AND BSD-3-Clause AND MIT
BuildArch: x86_64
AutoReqProv: no
Requires: glibc >= 2.34, libstdc++, libglvnd-egl, libglvnd-glx, fontconfig, freetype, dbus-libs, libxkbcommon, libX11, libX11-xcb, libxcb, libwayland-client, libwayland-cursor, libwayland-egl, libbrotli, libzstd, glib2
%global __os_install_post %{nil}
%global debug_package %{nil}
%global _build_id_links none
%global _binary_payload w19.zstdio
%description
Illuminator erkennt Motiv, Gesichter und Himmel und verbessert Fotos mit einem
Klick oder von Hand. Liest JPG, TIF, PNG, HEIC, AVIF, JPEG XL und die
RAW-Formate der bekannten Kamerahersteller. Alles laeuft auf dem Rechner.
%install
cp -a $T/. %{buildroot}/
%files
%defattr(-,root,root,-)
/opt/illuminator
/usr/bin/illuminator
/usr/share/applications/$ID.desktop
/usr/share/metainfo/$ID.metainfo.xml
/usr/share/icons/hicolor/*/apps/$ID.*
/usr/share/doc/illuminator
C
{ echo %post; cat packaging/schreibtisch.sh; echo %postun; cat packaging/schreibtisch.sh; } >> $R/SPECS/i.spec
rpmbuild --quiet --define "_topdir $R" -bb $R/SPECS/i.spec; cp $R/RPMS/x86_64/*.rpm dist/illuminator-$V-1.x86_64.rpm
# --- AppImage
if [ -f "$1" ]; then P=$B/AppDir; mkdir -p $P/usr/share; cp -a $B/app/illuminator $P/usr/illuminator; cp -a $T/usr/share/{metainfo,applications,icons,doc} $P/usr/share/; cp packaging/$ID.desktop $B/icons/256.png $P/; mv $P/256.png $P/$ID.png; ln -s $ID.png $P/.DirIcon
printf '#!/bin/sh\nHERE="$(dirname "$(readlink -f "$0")")"\nexec "$HERE/usr/illuminator/illuminator" "$@"\n' > $P/AppRun; chmod 755 $P/AppRun; mksquashfs $P $B/s.sq -root-owned -noappend -comp zstd -Xcompression-level 19 -quiet -no-progress; cat "$1" $B/s.sq > dist/Illuminator-$V-x86_64.AppImage; chmod 755 dist/*.AppImage; fi
ls -la dist
