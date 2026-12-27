# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Sascha Pape
"""KI-Entrauschung: kleines Faltungsnetz (Aufbau FFDNet), fuer Kamerarauschen nachtrainiert.
Rechnet ueber ncnn: per Vulkan auf Karten von Intel, AMD und Nvidia, sonst auf allen Prozessorkernen."""
import glob, json, math, os, platform, subprocess, sys, threading, time
import numpy as np
import cv2

D = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data")
POWER = {"soft": .7, "std": 1., "strong": 1.5}
PAD = 24
_net = {}; _lock = threading.Lock(); _sel = None; info = "Prozessor"; want = "auto"


def _load(gpu):
    """gpu: -1 Prozessor, sonst Nummer der Vulkan-Karte"""
    if gpu not in _net:
        import ncnn
        n = ncnn.Net(); n.opt.use_vulkan_compute = gpu >= 0; n.opt.num_threads = max(1, (os.cpu_count() or 2)); n.opt.use_fp16_arithmetic = False
        if gpu >= 0: n.set_vulkan_device(gpu)
        if n.load_param(os.path.join(D, "denoise.param")) or n.load_model(os.path.join(D, "denoise.bin")): raise RuntimeError("Entrauschungsmodell nicht lesbar")
        _net[gpu] = n
    return _net[gpu]


def _tile(net, a, s):
    """a: float32 HxWx3 mit geraden Kanten"""
    import ncnn
    h, w = a.shape[:2]; x = np.empty((13, h // 2, w // 2), np.float32)
    for c in range(3):
        for i in range(4): x[c * 4 + i] = a[i // 2::2, i % 2::2, c]
    x[12] = s; ex = net.create_extractor(); ex.input("in", ncnn.Mat(x).clone()); r, o = ex.extract("out")
    if r: raise RuntimeError("Berechnung fehlgeschlagen")
    o = np.array(o); b = np.empty_like(a)
    for c in range(3):
        for i in range(4): b[i // 2::2, i % 2::2, c] = o[c * 4 + i]
    return b


def cards():
    """Echte Vulkan-Karten: [(Nummer, Name)], schnelle zuerst"""
    try:
        import ncnn
        r = []
        for i in range(ncnn.get_gpu_count()):
            g = ncnn.get_gpu_info(i); t = g.type()
            if t != 3 or os.environ.get("ILLUMINATOR_GPU") == "force": r.append(({0: 0, 1: 1, 2: 2}.get(t, 3), i, g.device_name()))
        return [(i, n) for _, i, n in sorted(r)]
    except Exception: return []


def self_test():
    """Eigener Prozess: Karten gegen den Prozessor pruefen (Genauigkeit und Tempo), Ergebnis als JSON"""
    rng = np.random.default_rng(0); a = cv2.GaussianBlur(rng.random((512, 512, 3), np.float32), (0, 0), 3) * .6 + .2 + rng.normal(0, .06, (512, 512, 3)).astype(np.float32); a = np.clip(a, 0, 1)

    def t(n): _tile(n, a, .06); q = time.perf_counter(); o = _tile(n, a, .06); o = _tile(n, a, .06); return (time.perf_counter() - q) / 2, o
    tc, oc = t(_load(-1)); best = (tc, -1, "Prozessor"); L = []
    for i, n in cards():
        print(json.dumps(dict(gpu=best[1], name=best[2], cpu=tc, time=best[0])), flush=True)   # Zwischenstand, falls ein Treiber abstuerzt
        try: tg, og = t(_load(i))
        except Exception: continue
        L.append((n, tg, float(np.abs(og - oc).max())))
        if np.isfinite(og).all() and np.abs(og - oc).max() < .01 and (tg < best[0] * .9 or os.environ.get("ILLUMINATOR_GPU") == "force"): best = (tg, i, n)
    print(json.dumps(dict(gpu=best[1], name=best[2], cpu=tc, time=best[0], all=L)), flush=True)


def choose():
    """Schnellstes Rechenwerk; einmal je Treiberstand gemessen"""
    global _sel, info
    if _sel is not None: return _sel
    if want == "off" or os.environ.get("ILLUMINATOR_GPU") == "off": _sel = -1; info = "Prozessor"; return _sel
    d = os.path.join((os.environ.get("LOCALAPPDATA") if sys.platform == "win32" else os.environ.get("XDG_CACHE_HOME")) or os.path.expanduser("~/.cache"), "illuminator"); f = os.path.join(d, "ki-test.json"); key = [sys.argv[0], platform.release(), os.environ.get("ILLUMINATOR_GPU", "")] + [int(os.path.getmtime(p)) for p in sorted(glob.glob("/usr/share/vulkan/icd.d/*") + glob.glob("/etc/vulkan/icd.d/*") + [x for x in (os.path.join(os.environ.get("SystemRoot", "C:/Windows"), "System32/DriverStore/FileRepository"),) if os.path.exists(x)] + [os.path.join(D, "denoise.bin")])]
    r = None
    try:
        with open(f) as h: r = json.load(h)
        r = r if r.get("key") == key else None
    except (OSError, ValueError, AttributeError): r = None
    if r is None:
        fr = getattr(sys, "frozen", False); env = dict(os.environ)
        if not fr: env["PYTHONPATH"] = os.path.dirname(os.path.dirname(D))
        out = b""
        try: out = subprocess.run([sys.executable] + ([] if fr else ["-m", "illuminator"]) + ["--ki-test"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=120, env=env).stdout
        except subprocess.TimeoutExpired as e: out = e.stdout or b""
        except OSError: pass
        r = dict(gpu=-1, name="Prozessor")
        for ln in out.decode("utf-8", "replace").splitlines():
            try: r = json.loads(ln)
            except ValueError: pass
        r["key"] = key
        try:
            os.makedirs(d, exist_ok=True)
            with open(f, "w") as h: json.dump(r, h)
        except OSError: pass
    _sel = int(r.get("gpu", -1)); info = r.get("name", "Prozessor") + (f" ({.262 / r['time']:.1f} Megapixel/s)" if r.get("time") else ""); return _sel


KN = np.float32([[1, -2, 1], [-2, 4, -2], [1, -2, 1]]) / 6


def noise_level(u16):
    """Rauschen aus ruhigen Bildstellen in voller Aufloesung (0..1)"""
    H, W = u16.shape[:2]; r = []
    for fy in np.linspace(.06, .94, 7):
        for fx in np.linspace(.06, .94, 7):
            y, x = int(fy * H), int(fx * W); t = u16[max(0, y - 48):y + 48, max(0, x - 48):x + 48]
            if min(t.shape[:2]) < 32: continue
            t = t.astype(np.float32) / 65535; m = t.mean()
            if .02 < m < .97: r.append(np.mean([np.median(np.abs(cv2.filter2D(t[..., i], -1, KN))) / .6745 for i in range(3)]))
    return float(np.quantile(r, .35)) if r else 0.


def denoise(u16, power="std", progress=None, tile=512):
    """uint16-RGB in voller Aufloesung -> entrauscht (uint16) oder None bei Abbruch"""
    s = noise_level(u16) * POWER[power]; H, W = u16.shape[:2]
    if s < .0012: s = .0012
    s = min(.3, s); g = choose(); out = np.empty_like(u16); n = math.ceil(H / tile) * math.ceil(W / tile); k = 0
    for y in range(0, H, tile):
        for x in range(0, W, tile):
            h, w = min(tile, H - y), min(tile, W - x); ys = np.arange(y - PAD, y + h + (h & 1) + PAD); xs = np.arange(x - PAD, x + w + (w & 1) + PAD)
            ref = lambda i, m: np.zeros_like(i) if m == 1 else (m - 1) - np.abs((m - 1) - np.abs(i) % (2 * m - 2))
            a = u16[ref(ys, H)][:, ref(xs, W)].astype(np.float32) / 65535
            with _lock:
                try: b = _tile(_load(g), a, s)
                except Exception:
                    if g < 0: raise
                    g = globals()["_sel"] = -1; globals()["info"] = "Prozessor"; b = _tile(_load(-1), a, s)
            out[y:y + h, x:x + w] = (np.clip(b[PAD:PAD + h, PAD:PAD + w], 0, 1) * 65535 + .5).astype(np.uint16); k += 1
            if progress and progress(k / n) is False: return None
    return out
