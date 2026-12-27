# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Sascha Pape
"""Fotos laden und speichern, Farbprofile, Metadaten."""
import io, json, os, re, sys, tempfile
from xml.sax.saxutils import escape
import numpy as np
import cv2
import piexif
from PIL import Image, ImageFile, ImageOps
from PySide6.QtGui import QColorSpace, QImage
from . import kernel as K

Image.MAX_IMAGE_PIXELS = 600_000_000
RAW = set("3fr ari arw bay braw cap cr2 cr3 crw dcr dcs dng drf eip erf fff gpr iiq k25 kdc mdc mef mos mrw nef nrw obm orf pef ptx pxn r3d raf raw rw2 rwl rwz sr2 srf srw x3f".split())
STD = set("jpg jpeg jpe png tif tiff webp avif heic heif jxl bmp gif jp2 j2k ppm pgm pbm pnm psd tga ico pcx sgi dds hdr pic jxr wdp hdp xbm ras jfif mpo apng".split())
ALL = RAW | STD
FORMATS = {"jpg": "JPG", "tif": "TIF", "png": "PNG", "dng": "DNG (RAW, linear)", "webp": "WebP", "avif": "AVIF", "jxl": "JPEG XL"}
SPACES = {"srgb": ("sRGB", QColorSpace.NamedColorSpace.SRgb), "p3": ("Display P3", QColorSpace.NamedColorSpace.DisplayP3),
          "adobe": ("Adobe-RGB-kompatibel", QColorSpace.NamedColorSpace.AdobeRgb), "prophoto": ("ProPhoto-kompatibel", QColorSpace.NamedColorSpace.ProPhotoRgb)}


def imread(path, flags):
    """cv2.imread, das unter Windows auch Umlaute im Pfad vertraegt"""
    if sys.platform != "win32": return cv2.imread(path, flags)
    a = np.fromfile(path, np.uint8)
    return cv2.imdecode(a, flags) if a.size else None


def ext(p):
    return os.path.splitext(p)[1].lower().lstrip(".")


def is_photo(p):
    return ext(p) in ALL and not os.path.basename(p).startswith(".")


def _convert(rgb16, src, dst):
    """uint16-RGB zwischen Farbraeumen umrechnen (Qt, 16 Bit), streifenweise."""
    if not src.isValid() or src == dst:
        return rgb16
    h, w = rgb16.shape[:2]; out = np.empty_like(rgb16)
    for y in range(0, h, 512):
        s = rgb16[y:y + 512]; a = np.full((s.shape[0], w, 4), 65535, np.uint16); a[..., :3] = s
        q = QImage(a.data, w, s.shape[0], w * 8, QImage.Format.Format_RGBX64); q.setColorSpace(src)
        r = q.convertedToColorSpace(dst, QImage.Format.Format_RGBX64)
        if r.isNull():
            return rgb16
        out[y:y + 512] = np.frombuffer(r.constBits(), np.uint16).reshape(s.shape[0], r.bytesPerLine() // 2)[:, :w * 4].reshape(-1, w, 4)[..., :3]
    return out


def _srgb():
    return QColorSpace(QColorSpace.NamedColorSpace.SRgb)


def _to16(a):
    if a.dtype == np.uint8:
        return a.astype(np.uint16) * 257
    if a.dtype == np.uint16:
        return a
    if np.issubdtype(a.dtype, np.floating):
        return (np.clip(np.nan_to_num(a), 0, 1) * 65535 + .5).astype(np.uint16)
    if a.dtype == bool:
        return a.astype(np.uint16) * 65535
    return np.clip(a, 0, 65535).astype(np.uint16)


def _rgb(a):
    if a.ndim == 2:
        a = a[..., None]
    if a.shape[2] in (2, 4):  # Transparenz auf Weiss legen
        c, al = a[..., :-1].astype(np.uint32), a[..., -1:].astype(np.uint32)
        if al.min() < 65535:
            c = (c * al + 65535 * (65535 - al)) // 65535
        a = c.astype(np.uint16)
    if a.shape[2] == 1:
        a = np.repeat(a, 3, 2)
    return np.ascontiguousarray(a[..., :3])


def _orient(a, o):
    if o == 2: a = a[:, ::-1]
    elif o == 3: a = a[::-1, ::-1]
    elif o == 4: a = a[::-1]
    elif o == 5: a = a.transpose(1, 0, 2)
    elif o == 6: a = a.transpose(1, 0, 2)[:, ::-1]
    elif o == 7: a = a[::-1, ::-1].transpose(1, 0, 2)
    elif o == 8: a = a.transpose(1, 0, 2)[::-1]
    return np.ascontiguousarray(a)


def _pil(path):
    e = ext(path)
    if e in ("heic", "heif"):
        import pi_heif
        pi_heif.register_heif_opener()
    return Image.open(path)


def load(path):
    """-> (uint16 sRGB HxWx3, info)"""
    e = ext(path); info = {"exif": None, "xmp": None, "raw": e in RAW}
    if e in RAW:
        import rawpy
        try:
            with rawpy.imread(path) as r:
                a = r.postprocess(use_camera_wb=True, output_bps=16, gamma=(2.4, 12.92), no_auto_bright=False, auto_bright_thr=.002,
                                  highlight_mode=rawpy.HighlightMode.Blend, output_color=rawpy.ColorSpace.sRGB)
        except rawpy.LibRawError as err:
            raise ValueError(f"RAW nicht lesbar: {err}")
        info["exif"] = _raw_exif(path)
        return np.ascontiguousarray(a), info
    if e in ("jxl", "jxr", "wdp", "hdp"):
        import imagecodecs
        with open(path, "rb") as f: d = f.read()
        return _rgb(_to16(imagecodecs.jpegxl_decode(d) if e == "jxl" else imagecodecs.jpegxr_decode(d))), info
    if e in ("hdr", "pic"):   # HDR-Bilder mit sanfter Tonwertkurve in den darstellbaren Bereich holen
        d = imread(path, cv2.IMREAD_UNCHANGED)
        if d is None: raise ValueError("HDR nicht lesbar")
        d = d[..., ::-1].astype(np.float32); y = d @ np.float32([.2126, .7152, .0722]); d *= .18 / max(1e-6, float(np.exp(np.log(y + 1e-6).mean()))); d = d * (1 + d / 16) / (1 + d); return _rgb(_to16(np.where(d <= .0031308, d * 12.92, 1.055 * np.maximum(d, 1e-9) ** (1 / 2.4) - .055))), info
    if e in ("tif", "tiff"):
        import tifffile
        try:
            with tifffile.TiffFile(path) as t:
                pg = t.pages[0]
                if pg.photometric.name in ("RGB", "MINISBLACK", "MINISWHITE") and pg.dtype is not None and pg.dtype.itemsize > 1:
                    a = pg.asarray()
                    if a.ndim == 3 and a.shape[0] in (3, 4) and a.shape[2] > 4:
                        a = a.transpose(1, 2, 0)
                    if np.issubdtype(a.dtype, np.floating) and a.max() > 1.5:
                        a = a / a.max()
                    a = _rgb(_to16(a))
                    if pg.photometric.name == "MINISWHITE":
                        a = 65535 - a
                    o = pg.tags.get(274); icc = pg.tags.get(34675)
                    if icc:
                        a = _convert(a, QColorSpace.fromIccProfile(bytes(icc.value)), _srgb())
                    info["exif"] = _raw_exif(path)
                    return _orient(a, int(o.value) if o else 1), info
        except Exception:
            pass
    if e == "png":
        d = imread(path, cv2.IMREAD_UNCHANGED)
        if d is not None and d.dtype == np.uint16:
            if d.ndim == 3:
                d = cv2.cvtColor(d, cv2.COLOR_BGRA2RGBA if d.shape[2] == 4 else cv2.COLOR_BGR2RGB)
            a = _rgb(d)
            with Image.open(path) as im:
                icc = im.info.get("icc_profile"); info["exif"] = _exif_of(im)
            return (_convert(a, QColorSpace.fromIccProfile(icc), _srgb()) if icc else a), info
    with _pil(path) as im:
        icc = im.info.get("icc_profile"); info["exif"] = _exif_of(im); x = im.info.get("xmp")
        info["xmp"] = x if isinstance(x, (bytes, str)) else None
        if e not in ("heic", "heif"):
            im = ImageOps.exif_transpose(im)
        if im.mode == "CMYK":
            from PIL import ImageCms
            try:
                im = ImageCms.profileToProfile(im, ImageCms.ImageCmsProfile(io.BytesIO(icc)), ImageCms.createProfile("sRGB"), outputMode="RGB"); icc = None
            except Exception:
                im = im.convert("RGB"); icc = None
        elif im.mode in ("P", "PA", "LA") or "transparency" in im.info:
            im = im.convert("RGBA")
        elif im.mode not in ("RGB", "RGBA", "L", "I;16"):
            im = im.convert("RGB")
        a = _rgb(_to16(np.asarray(im)))
    if icc:
        cs = QColorSpace.fromIccProfile(icc)
        if cs.isValid() and cs.colorModel() == QColorSpace.ColorModel.Rgb:
            a = _convert(a, cs, _srgb())
    return a, info


def _exif_of(im):
    d = im.info.get("exif")
    if d:
        try:
            return piexif.load(d)
        except Exception:
            pass
    return None


def _raw_exif(path):
    try:
        x = piexif.load(path)
        x["1st"] = {}; x["thumbnail"] = None
        keep = {271, 272, 282, 283, 296, 306, 315, 33432, 270, 36867}
        x["0th"] = {k: v for k, v in x["0th"].items() if k in keep}
        return x
    except Exception:
        return None


def thumb(path, size=256):
    """Schnelles Vorschaubild -> uint8 RGB"""
    e = ext(path)
    if e in RAW:
        import rawpy
        try:
            with rawpy.imread(path) as r:
                try:
                    t = r.extract_thumb()
                    if t.format == rawpy.ThumbFormat.JPEG:
                        im = ImageOps.exif_transpose(Image.open(io.BytesIO(t.data))).convert("RGB")
                    else:
                        im = Image.fromarray(t.data)
                except Exception:
                    im = Image.fromarray(r.postprocess(half_size=True, use_camera_wb=True))
        except rawpy.LibRawError as err:
            raise ValueError(str(err))
    elif e in ("jxl", "jxr", "wdp", "hdp", "hdr", "pic", "tif", "tiff"):
        a, _ = load(path); im = Image.fromarray((a[::max(1, a.shape[0] // 600), ::max(1, a.shape[1] // 600)] >> 8).astype(np.uint8))
    else:
        im = _pil(path); im.draft("RGB", (size * 2, size * 2)) if e in ("jpg", "jpeg") else None
        im = (im if e in ("heic", "heif") else ImageOps.exif_transpose(im)).convert("RGB")
    im.thumbnail((size, size), Image.LANCZOS)
    return np.asarray(im).copy()


def exif_summary(info):
    x = info.get("exif") or {}; z, e = x.get("0th", {}), x.get("Exif", {}); r = {}

    def t(v):
        return v.decode("utf-8", "replace").strip("\0 ") if isinstance(v, bytes) else v

    def q(v):
        return v[0] / v[1] if isinstance(v, tuple) and len(v) == 2 and v[1] else None
    r["camera"] = " ".join(str(t(z.get(k, b""))) for k in (271, 272)).strip()
    r["lens"] = t(e.get(42036, b"")); iso = e.get(34855); r["iso"] = iso[0] if isinstance(iso, tuple) else iso
    ex = q(e.get(33434)); r["time"] = (f"1/{round(1 / ex)} s" if ex and ex < .4 else f"{ex:g} s") if ex else ""
    f = q(e.get(33437)); r["f"] = f"f/{f:.1f}" if f else ""; fl = q(e.get(37386)); r["focal"] = f"{fl:.0f} mm" if fl else ""
    r["date"] = t(e.get(36867) or z.get(306) or b""); r["gps"] = bool(x.get("GPS"))
    return r


IPTC = [("title", "Titel", "Title"), ("caption", "Beschreibung", "Description"), ("creator", "Fotograf", "Creator"), ("copyright", "Copyright", "Copyright"),
        ("keywords", "Stichwörter (mit Komma)", "Keywords (comma separated)"), ("city", "Ort", "City"), ("country", "Land", "Country")]


def make_xmp(m, rating=0):
    if not rating and not any(m.get(k) for k, *_ in IPTC) and not m.get("no_ai"):
        return None
    alt = lambda tag, v: f"<{tag}><rdf:Alt><rdf:li xml:lang='x-default'>{escape(v)}</rdf:li></rdf:Alt></{tag}>" if v else ""
    kw = [k.strip() for k in m.get("keywords", "").split(",") if k.strip()]
    return ("<?xpacket begin='\ufeff' id='W5M0MpCehiHzreSzNTczkc9d'?><x:xmpmeta xmlns:x='adobe:ns:meta/'><rdf:RDF xmlns:rdf='http://www.w3.org/1999/02/22-rdf-syntax-ns#'>"
            "<rdf:Description rdf:about='' xmlns:dc='http://purl.org/dc/elements/1.1/' xmlns:xmp='http://ns.adobe.com/xap/1.0/' xmlns:photoshop='http://ns.adobe.com/photoshop/1.0/' xmlns:plus='http://ns.useplus.org/ldf/xmp/1.0/'>"
            + (f"<xmp:Rating>{int(rating)}</xmp:Rating>" if rating else "") + alt("dc:title", m.get("title")) + alt("dc:description", m.get("caption")) + alt("dc:rights", m.get("copyright"))
            + (f"<dc:creator><rdf:Seq><rdf:li>{escape(m['creator'])}</rdf:li></rdf:Seq></dc:creator>" if m.get("creator") else "")
            + ("<dc:subject><rdf:Bag>" + "".join(f"<rdf:li>{escape(k)}</rdf:li>" for k in kw) + "</rdf:Bag></dc:subject>" if kw else "")
            + (f"<photoshop:City>{escape(m['city'])}</photoshop:City>" if m.get("city") else "") + (f"<photoshop:Country>{escape(m['country'])}</photoshop:Country>" if m.get("country") else "")
            + ("<plus:DataMining>http://ns.useplus.org/ldf/vocab/DMI-PROHIBITED-AIMLTRAINING</plus:DataMining>" if m.get("no_ai") else "")
            + "</rdf:Description></rdf:RDF></x:xmpmeta><?xpacket end='w'?>").encode("utf-8")


def build_exif(info, meta, opt, dpi, wh):
    """Metadaten fuer die Ausgabe; SafeShare-Schalter entfernen gezielt Angaben."""
    src = info.get("exif") if opt.get("exif", True) else None
    x = {"0th": {}, "Exif": {}, "GPS": {}, "1st": {}, "Interop": {}}
    if src:
        for k in ("0th", "Exif", "GPS", "Interop"):
            x[k] = dict(src.get(k) or {})
    if opt.get("strip_gps"):
        x["GPS"] = {}
    if opt.get("strip_camera"):
        x["0th"] = {k: v for k, v in x["0th"].items() if k in (270, 315, 33432)}
        x["Exif"] = {k: v for k, v in x["Exif"].items() if k in (36867,)}
    if opt.get("strip_person"):
        for k in (315, 270): x["0th"].pop(k, None)
        for k in (42032, 42033, 42037, 37510): x["Exif"].pop(k, None)
    if not opt.get("makernote"):
        x["Exif"].pop(37500, None)
    for t in (274, 330, 256, 257, 258, 259, 262, 273, 277, 278, 279, 284, 34675, 700): x["0th"].pop(t, None)
    x["0th"].update({274: 1, 305: b"Illuminator", 282: (int(dpi), 1), 283: (int(dpi), 1), 296: 2})
    x["Exif"][40962], x["Exif"][40963] = wh
    if not opt.get("strip_person") and meta.get("creator"): x["0th"][315] = meta["creator"].encode()
    if meta.get("copyright"): x["0th"][33432] = meta["copyright"].encode()
    if meta.get("caption") and not opt.get("strip_person"): x["0th"][270] = meta["caption"].encode()
    for _ in range(40):   # kaputte Kameraeintraege einzeln verwerfen statt abzubrechen
        try:
            return piexif.dump(x)
        except Exception as err:
            m = re.search(r"(\d+) in (\w+) IFD", str(err)); n = {"0th": "0th", "Exif": "Exif", "GPS": "GPS"}
            if m and m.group(2) in n and int(m.group(1)) in x[m.group(2)]:
                del x[m.group(2)][int(m.group(1))]
            else:
                break
    return piexif.dump({"0th": {274: 1, 305: b"Illuminator", 282: (int(dpi), 1), 283: (int(dpi), 1), 296: 2}})


def save(path, img, fmt, info, meta=None, opt=None):
    """img: float32 sRGB. Schreibt erst in eine Hilfsdatei, dann wird umbenannt."""
    meta, opt = dict(meta or {}), dict(opt or {}); bits = opt.get("bits", 8); q = int(opt.get("quality", 92)); dpi = opt.get("dpi", 300)
    if opt.get("strip_person"):
        for k in ("creator", "caption", "keywords"): meta.pop(k, None)
    if opt.get("strip_gps"):
        for k in ("city", "country"): meta.pop(k, None)
    space = opt.get("space", "srgb"); icc = bytes(QColorSpace(SPACES[space][1]).iccProfile().data())
    a = K.to_u16(img)
    if space != "srgb" and fmt not in ("dng", "jxl"):
        a = _convert(a, _srgb(), QColorSpace(SPACES[space][1]))
    a8 = None
    if fmt in ("jpg", "webp", "avif") or (bits == 8 and fmt in ("png", "tif", "jxl")):
        a8 = ((a.astype(np.uint32) * 255 + 32767) // 65535).astype(np.uint8)
    h, w = a.shape[:2]; ex = build_exif(info, meta, opt, dpi, (w, h)); xmp = make_xmp(meta, opt.get("rating", 0))
    d = os.path.dirname(os.path.abspath(path)); fd, tmp = tempfile.mkstemp(suffix="." + fmt, prefix=".illu", dir=d); os.close(fd)
    try:
        if fmt == "jpg":
            kw = {"xmp": xmp} if xmp else {}; ImageFile.MAXBLOCK = max(1 << 20, w * h * 4)   # detailreiche Bilder brauchen Platz
            Image.fromarray(a8).save(tmp, "JPEG", quality=q, subsampling=0 if q >= 90 else 2, optimize=True, icc_profile=icc, exif=ex, dpi=(dpi, dpi), **kw)
        elif fmt in ("webp", "avif"):
            kw = {"xmp": xmp} if xmp else {}
            Image.fromarray(a8).save(tmp, fmt.upper(), quality=q, icc_profile=icc, exif=ex, **kw)
        elif fmt == "png":
            if bits == 8:
                Image.fromarray(a8).save(tmp, "PNG", icc_profile=icc, exif=ex, dpi=(dpi, dpi))
            else:
                import imagecodecs, struct, zlib
                raw = imagecodecs.png_encode(a, level=5); ch = lambda t, b: struct.pack(">I", len(b)) + t + b + struct.pack(">I", zlib.crc32(t + b))
                e = ex[6:] if ex[:6] == b"Exif\0\0" else ex; ppm = round(dpi / .0254)
                extra = ch(b"iCCP", b"ICC\0\0" + zlib.compress(icc)) + ch(b"pHYs", struct.pack(">IIB", ppm, ppm, 1)) + ch(b"eXIf", e)
                raw = raw[:33] + extra + raw[33:]
                with open(tmp, "wb") as f: f.write(raw)
        elif fmt == "tif":
            import tifffile
            tags = [(34675, 7, len(icc), icc, True)]
            if xmp: tags.append((700, 1, len(xmp), xmp, True))
            if meta.get("copyright"): tags.append((33432, 2, 0, meta["copyright"].encode("ascii", "replace").decode(), True))
            if meta.get("creator"): tags.append((315, 2, 0, meta["creator"].encode("ascii", "replace").decode(), True))
            tifffile.imwrite(tmp, a if bits == 16 else a8, photometric="rgb", compression="zlib", predictor=True, resolution=(dpi, dpi), resolutionunit="INCH", software="Illuminator", metadata=None, extratags=tags)
        elif fmt == "jxl":
            import imagecodecs
            with open(tmp, "wb") as f: f.write(imagecodecs.jpegxl_encode(a if bits == 16 else a8, lossless=True) if q >= 100 else imagecodecs.jpegxl_encode(a if bits == 16 else a8, level=q))
        elif fmt == "dng":
            _dng(tmp, a, dpi)
        else:
            raise ValueError(fmt)
        os.chmod(tmp, 0o644); os.replace(tmp, path)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)


def _dng(tmp, a, dpi):
    import tifffile
    lin = np.arange(65536) / 65535.; lin = np.where(lin <= .04045, lin / 12.92, ((lin + .055) / 1.055) ** 2.4)
    d = (lin * 65535 + .5).astype(np.uint16)[a]
    M = [3.2404542, -1.5371385, -.4985314, -.9692660, 1.8760108, .0415560, .0556434, -.2040259, 1.0572252]
    sr = [v for m in M for v in (round(m * 10000), 10000)]
    nt = [9505, 10000, 1, 1, 10891, 10000]  # Weisspunkt D65 -> neutral in linearem sRGB = 1,1,1
    tags = [(50706, 1, 4, bytes([1, 4, 0, 0]), True), (50707, 1, 4, bytes([1, 1, 0, 0]), True), (50708, 2, 0, "Illuminator Linear", True),
            (50721, 10, 9, sr, True), (50778, 3, 1, 21, True), (50728, 5, 3, [1, 1, 1, 1, 1, 1], True), (50714, 3, 3, (0, 0, 0), True), (50717, 3, 3, (65535,) * 3, True),
            (271, 2, 0, "Illuminator", True), (272, 2, 0, "Linear", True), (274, 3, 1, 1, True)]
    tifffile.imwrite(tmp, d, photometric=34892, planarconfig="contig", resolution=(dpi, dpi), resolutionunit="INCH", software="Illuminator", metadata=None, extratags=tags)


def soft_proof(rgb8, profile, intent=0, gamut=False, bpc=True):
    from PIL import ImageCms
    s = ImageCms.createProfile("sRGB"); fl = ImageCms.Flags.SOFTPROOFING
    if bpc: fl |= ImageCms.Flags.BLACKPOINTCOMPENSATION
    if gamut: fl |= ImageCms.Flags.GAMUTCHECK
    t = ImageCms.buildProofTransform(s, s, ImageCms.getOpenProfile(profile), "RGB", "RGB", renderingIntent=intent, proofRenderingIntent=intent, flags=fl)
    return np.asarray(ImageCms.applyTransform(Image.fromarray(rgb8), t))
