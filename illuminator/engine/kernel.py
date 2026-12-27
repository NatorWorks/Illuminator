# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Sascha Pape
"""Anbindung der C-Routinen, zeilenweise auf mehrere Kerne verteilt."""
import ctypes, os, sys
from concurrent.futures import ThreadPoolExecutor
import numpy as np
from .gpu import GPU

if sys.platform == "win32":     # zwei Fassungen: fuer Prozessoren mit AVX2 und fuer alle anderen
    _lib = ctypes.CDLL(os.path.join(os.path.dirname(os.path.abspath(__file__)), "kernel-v3.dll" if ctypes.windll.kernel32.IsProcessorFeaturePresent(40) else "kernel.dll"))
else: _lib = ctypes.CDLL(os.path.join(os.path.dirname(__file__), "libkernel.so"))
_N = max(1, os.cpu_count() or 1)
_pool = ThreadPoolExecutor(_N)
F = ctypes.c_float


def _p(a, off=0):
    return None if a is None else ctypes.c_void_p(a.ctypes.data + off * a.itemsize)


def C(a, dtype=np.float32):
    return np.ascontiguousarray(a, dtype=dtype)


def _run(fn, n, chunk=65536):
    if n <= chunk * 2:
        fn(0, n)
        return
    step = max(chunk, -(-n // (_N * 4)))
    list(_pool.map(lambda s: fn(s, min(step, n - s)), range(0, n, step)))


def u16_to_f(s):
    s = C(s, np.uint16); d = np.empty(s.shape, np.float32)
    _run(lambda o, m: _lib.k_u16_to_f(_p(s, o), _p(d, o), ctypes.c_ssize_t(m)), s.size)
    return d


def to_u8(s):
    s = C(s); d = np.empty(s.shape, np.uint8)
    _run(lambda o, m: _lib.k_f_to_u8(_p(s, o), _p(d, o), ctypes.c_ssize_t(m)), s.size)
    return d


def to_u16(s):
    s = C(s); d = np.empty(s.shape, np.uint16)
    _run(lambda o, m: _lib.k_f_to_u16(_p(s, o), _p(d, o), ctypes.c_ssize_t(m)), s.size)
    return d


def luma(p):
    p = C(p); d = np.empty(p.shape[:2], np.float32)
    _run(lambda o, m: _lib.k_luma(_p(p, 3 * o), _p(d, o), ctypes.c_ssize_t(m)), d.size)
    return d


def _px(p):
    assert p.flags.c_contiguous and p.dtype == np.float32 and p.shape[-1] == 3
    return p.size // 3


def lin_gain(p, r, g, b, mask=None, soft=True):
    if GPU.run('lin_gain', p, u=dict(g=(r, g, b), soft=int(soft)), mask=mask): return p
    mask = None if mask is None else C(mask)
    _run(lambda o, m: _lib.k_lin_gain(_p(p, 3 * o), ctypes.c_ssize_t(m), F(r), F(g), F(b), _p(mask, o), int(soft)), _px(p))
    return p


def lut1(s, t):
    s = C(s); t = C(t); d = np.empty(s.shape, np.float32)
    _run(lambda o, m: _lib.k_lut1(_p(s, o), _p(d, o), ctypes.c_ssize_t(m), _p(t)), s.size)
    return d


def lut3(p, r, g, b):
    r, g, b = C(r), C(g), C(b)
    _run(lambda o, m: _lib.k_lut3(_p(p, 3 * o), ctypes.c_ssize_t(m), _p(r), _p(g), _p(b)), _px(p))
    return p


def relight(p, L, L2, sat=1.0):
    L, L2 = C(L), C(L2)
    _run(lambda o, m: _lib.k_relight(_p(p, 3 * o), _p(L, o), _p(L2, o), ctypes.c_ssize_t(m), F(sat)), _px(p))
    return p


def mix(a, b, mask=None, k=1.0):
    b = C(b); mask = None if mask is None else C(mask)
    _run(lambda o, m: _lib.k_mix(_p(a, 3 * o), _p(b, 3 * o), _p(mask, o), ctypes.c_ssize_t(m), F(k)), _px(a))
    return a


def lab(p):
    p = C(p); d = np.empty(p.shape, np.float32)
    _run(lambda o, m: _lib.k_lab(_p(p, 3 * o), _p(d, 3 * o), ctypes.c_ssize_t(m)), _px(p))
    return d


def unlab(p):
    p = C(p); d = np.empty(p.shape, np.float32)
    _run(lambda o, m: _lib.k_unlab(_p(p, 3 * o), _p(d, 3 * o), ctypes.c_ssize_t(m)), _px(p))
    return d


def hue(p, table=None, vib=0., sat=0., nd=0., mask=None):
    table = None if table is None else C(table); mask = None if mask is None else C(mask)
    if GPU.run('hue', p, u=dict(vib=float(vib), sat=float(sat), nd=float(nd)), tab=table, mask=mask): return p
    _run(lambda o, m: _lib.k_hue(_p(p, 3 * o), ctypes.c_ssize_t(m), _p(mask, o), _p(table), F(vib), F(sat), F(nd)), _px(p))
    return p


def skin(p):
    p = C(p); d = np.empty(p.shape[:2], np.float32)
    _run(lambda o, m: _lib.k_skin(_p(p, 3 * o), _p(d, o), ctypes.c_ssize_t(m)), d.size)
    return d


def lut3d(p, t, amt=1.0):
    t = C(t); N = t.shape[0]
    if GPU.run('lut3d', p, u=dict(N=float(N), amt=float(amt)), cube=t): return p
    _run(lambda o, m: _lib.k_lut3d(_p(p, 3 * o), ctypes.c_ssize_t(m), _p(t), N, F(amt)), _px(p))
    return p


def wheels(p, col, lum, bal=0., mask=None):
    col, lum = C(col), C(lum); mask = None if mask is None else C(mask)
    if GPU.run('wheels', p, u=dict(c0=tuple(col[:3]), c1=tuple(col[3:6]), c2=tuple(col[6:9]), c3=tuple(col[9:]), lm=tuple(lum), bal=float(bal)), mask=mask): return p
    _run(lambda o, m: _lib.k_wheels(_p(p, 3 * o), ctypes.c_ssize_t(m), _p(mask, o), _p(col), _p(lum), F(bal)), _px(p))
    return p


def grain(p, g, amt, tone, mode):
    g = C(g)
    _run(lambda o, m: _lib.k_grain(_p(p, 3 * o), ctypes.c_ssize_t(m), _p(g, 3 * o), F(amt), F(tone), int(mode)), _px(p))
    return p


def shrink(acc, hi, lo, ty, tc, keep):
    _run(lambda o, m: _lib.k_shrink(_p(acc, 3 * o), _p(hi, 3 * o), _p(lo, 3 * o), ctypes.c_ssize_t(m), F(ty), F(tc), F(keep)), _px(acc))


def ycc(p, inv=False):
    p = C(p); d = np.empty(p.shape, np.float32)
    _run(lambda o, m: _lib.k_ycc(_p(p, 3 * o), _p(d, 3 * o), ctypes.c_ssize_t(m), int(inv)), _px(p))
    return d


def dehaze(p, t, A):
    t, A = C(t), C(A)
    _run(lambda o, m: _lib.k_dehaze(_p(p, 3 * o), ctypes.c_ssize_t(m), _p(t, o), _p(A)), _px(p))
    return p
