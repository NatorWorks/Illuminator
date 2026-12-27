# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Sascha Pape
"""Grafikkarte ueber OpenGL 3.3 und EGL - ohne Fenster, daher gleich unter X11 und Wayland.
Laeuft mit den normalen Treibern fuer Intel (Iris Xe, Arc, UHD, HD), AMD/ATI Radeon (ab HD 2000) und Nvidia (nouveau und Hersteller).
Je Aufgabe wird gemessen, ob Karte oder Prozessor schneller ist. Jeder Fehler fuehrt still zurueck zum Prozessor."""
import ctypes as ct, glob, json, os, platform, queue, subprocess, sys, threading, time
import numpy as np

I, U, V, F = ct.c_int, ct.c_uint, ct.c_void_p, ct.c_float
COMMON = """#version 330 core
uniform sampler2D img; uniform sampler2D msk; uniform int hasM; out vec4 O;
vec3 s2l(vec3 c){return mix(c/12.92,pow((max(c,0.)+.055)/1.055,vec3(2.4)),step(.04045,c));}
vec3 l2s(vec3 c){return mix(c*12.92,1.055*pow(max(c,1e-9),vec3(1./2.4))-.055,step(.0031308,c));}
float Y(vec3 c){return dot(c,vec3(.2126,.7152,.0722));}
vec3 fit(vec3 q,float y){y=clamp(y,0.,1.);float mx=max(q.r,max(q.g,q.b)),mn=min(q.r,min(q.g,q.b)),k=1.;if(mx>1.)k=(1.-y)/(mx-y+1e-6);if(mn<0.)k=min(k,y/(y-mn+1e-6));return k<1.?clamp(y+(q-y)*max(k,0.),0.,1.):q;}
ivec2 P(){return ivec2(gl_FragCoord.xy);} float M(){return hasM==1?texelFetch(msk,P(),0).r:1.;}
"""
SH = {"lin_gain": """uniform vec3 g;uniform int soft;void main(){vec3 q=texelFetch(img,P(),0).rgb;vec3 o=l2s(s2l(q)*g);if(soft==1)o=fit(o,Y(o));O=vec4(q+(o-q)*M(),1);}""",
      "hue": """uniform sampler2D tab;uniform int hasT;uniform float vib,sat,nd;
float cb(float x){return sign(x)*pow(abs(x),1./3.);}
void main(){vec3 q=texelFetch(img,P(),0).rgb;float w=M();if(w<=.002){O=vec4(q,1);return;}vec3 r=s2l(clamp(q,0.,1.));
float l=cb(.4122214708*r.r+.5363325363*r.g+.0514459929*r.b),m=cb(.2119034982*r.r+.6806995451*r.g+.1073969566*r.b),s=cb(.0883024619*r.r+.2817188376*r.g+.6299787005*r.b);
float L=.2104542553*l+.7936177850*m-.0040720468*s,A=1.9779984951*l-2.4285922050*m+.4505937099*s,B=.0259040371*l+.7827717662*m-.8086757660*s;
float C=length(vec2(A,B)),C0=C,h=C>1e-9?degrees(atan(B,A)):0.;if(h<0.)h+=360.;float dh=0.,dl=0.,sm=1.;
if(hasT==1){int k=min(int(h),359);float f=h-float(k);vec3 t=mix(texelFetch(tab,ivec2(k,0),0).rgb,texelFetch(tab,ivec2(k+1,0),0).rgb,f);float cw=clamp(C*14.,0.,1.);dh=t.r*cw;sm=t.g;dl=t.b*cw;}
float v=vib;if(v!=0.){float d=1.-clamp(C/.26,0.,1.);d*=d;float sk=clamp(1.-abs(h-52.)/26.,0.,1.);v*=d*(1.-.55*sk)*clamp(C*60.,0.,1.)*1.5;}
C*=sm*(1.+v)*(1.+sat);if(nd>0.){float t0=max(.06,.20-.06*nd);if(C>t0){float r2=.05+.03/(nd+.2);C=t0+r2*(1.-exp(-(C-t0)/r2));}}C=max(C,0.);
float a=cos(dh),b=sin(dh),z=C0>1e-6?C/C0:0.;float A2=(A*a-B*b)*z,B2=(A*b+B*a)*z;L=clamp(L+dl,0.,1.);
l=L+.3963377774*A2+.2158037573*B2;m=L-.1055613458*A2-.0638541728*B2;s=L-.0894841775*A2-1.2914855480*B2;l=l*l*l;m=m*m*m;s=s*s*s;
vec3 o=l2s(vec3(4.0767416621*l-3.3077115913*m+.2309699292*s,-1.2684380046*l+2.6097574011*m-.3413193965*s,-.0041960863*l-.7034186147*m+1.7076147010*s));o=fit(o,Y(o));O=vec4(q+(o-q)*w,1);}""",
      "wheels": """uniform vec3 c0,c1,c2,c3;uniform vec4 lm;uniform float bal;void main(){vec3 q=texelFetch(img,P(),0).rgb;float y=Y(q),t=clamp(y+bal*.25,0.,1.),s=(1.-t)*(1.-t),h=t*t,m=2.*t*(1.-t)*1.35,e=.25+3.*y*(1.-y);
vec3 o=q+(c0*s+c1*m+c2*h+c3)*e+(lm.x*s+lm.y*m+lm.z*h+lm.w)*e;o=fit(o,Y(o));O=vec4(q+(o-q)*M(),1);}""",
      "lut3d": """uniform sampler3D cube;uniform float N,amt;void main(){vec3 q=texelFetch(img,P(),0).rgb;vec3 p=clamp(q,0.,1.)*(N-1.);ivec3 i=ivec3(min(floor(p),vec3(N-2.)));vec3 f=p-vec3(i);
vec3 s=f.r>f.g?(f.g>f.b?vec3(0,1,2):f.r>f.b?vec3(0,2,1):vec3(2,0,1)):(f.b>f.g?vec3(2,1,0):f.b>f.r?vec3(1,2,0):vec3(1,0,2));
ivec3 e[3]=ivec3[3](ivec3(1,0,0),ivec3(0,1,0),ivec3(0,0,1));int a=int(s.x),b=int(s.y),c=int(s.z);vec3 o=(1.-f[a])*texelFetch(cube,i,0).rgb+(f[a]-f[b])*texelFetch(cube,i+e[a],0).rgb+(f[b]-f[c])*texelFetch(cube,i+e[a]+e[b],0).rgb+f[c]*texelFetch(cube,i+1,0).rgb;O=vec4(q+(o-q)*amt,1);}"""}
VS = "#version 330 core\nvoid main(){vec2 p=vec2((gl_VertexID<<1)&2,gl_VertexID&2);gl_Position=vec4(p*2.-1.,0,1);}"


class Gpu:
    def __init__(self): self.q = queue.Queue(); self.name = ""; self.ok = False; self.use = {}; self.speed = {}; self.names = []; self.th = None; self.want = "auto"; self.err = ""

    def start(self, want="auto", direct=False):
        """want: auto, off oder Kartenname"""
        self.stop(); self.want = want; self.err = ""
        if want == "off" or os.environ.get("ILLUMINATOR_GPU") == "off": self.err = "ausgeschaltet"; return
        if not direct and not self._safe(want): self.err = "Grafiktreiber hat den Test nicht bestanden"; return
        ev = threading.Event(); self.q = queue.Queue(); self.th = threading.Thread(target=self._run, args=(ev, self.q), daemon=True); self.th.start(); ev.wait(12)

    def _safe(self, want):
        """Erster Test je Treiber in eigenem Prozess: stuerzt der Treiber ab, laeuft das Programm trotzdem weiter"""
        d = os.path.join((os.environ.get("LOCALAPPDATA") if sys.platform == "win32" else os.environ.get("XDG_CACHE_HOME")) or os.path.expanduser("~/.cache"), "illuminator"); f = os.path.join(d, "gpu-test.json"); key = [want, sys.argv[0], platform.release()]
        for p in sorted(glob.glob("/sys/class/drm/card*/device/device")) + ["/sys/module/nvidia/version"]:
            try: key.append(open(p).read().strip())
            except OSError: pass
        for p in glob.glob("/usr/lib*/**/libEGL*.so*", recursive=True)[:12]: key.append(int(os.path.getmtime(p)))
        if sys.platform == "win32":     # aendert sich mit jedem neuen Treiber
            try: key.append(int(os.path.getmtime(os.path.join(os.environ.get("SystemRoot", "C:/Windows"), "System32/DriverStore/FileRepository"))))
            except OSError: pass
        key = json.dumps(key)
        try:
            with open(f) as h: r = json.load(h)
            if r.get("key") == key: return bool(r.get("ok"))
        except (OSError, ValueError, AttributeError): pass
        cmd = [sys.executable] if getattr(sys, "frozen", False) else [sys.executable, "-m", "illuminator"]; env = dict(os.environ)
        if not getattr(sys, "frozen", False): env["PYTHONPATH"] = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        try: ok = subprocess.run(cmd + ["--gpu-test", want], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=25, env=env).returncode == 0
        except (OSError, subprocess.SubprocessError): ok = False
        try:
            os.makedirs(d, exist_ok=True)
            with open(f, "w") as h: json.dump({"key": key, "ok": ok}, h)
        except OSError: pass
        return ok

    def stop(self):
        self.ok = False; self.use = {}
        if self.th and self.th.is_alive(): self.q.put(None); self.th.join(3)
        self.th = None; self.name = ""

    # --- eigener Faden mit EGL-Kontext
    def _run(self, ev, q):
        try: self._init(); self.ok = True; self._bench()
        except Exception as e: self.err = str(e); self.ok = False
        ev.set()
        if not self.ok: return
        while True:
            j = q.get()
            if j is None: break
            fn, box, done = j
            try: box.append(fn())
            except Exception as e: self.ok = False; self.err = str(e); box.append(None)
            done.set()

    def _init(self):
        if sys.platform == "win32":     # WGL ueber ein unsichtbares Fenster; die Karte waehlt Windows
            import glcontext
            self.ctx = c = glcontext.default_backend()(mode="standalone", glversion=330); c.__enter__()
            gs = ct.CFUNCTYPE(ct.c_char_p, U)(c.load_opengl_function("glGetString")); self.name = (gs(0x1F01) or b"?").decode(errors="replace"); self.names = [self.name]
            self.soft = any(s in self.name.lower() for s in ("llvmpipe", "softpipe", "swrast", "software", "gdi generic", "basic render"))
            if self.soft and self.want == "auto" and not os.environ.get("ILLUMINATOR_GPU") == "force": raise RuntimeError("Nur Software-OpenGL vorhanden")
            self._setup(c.load_opengl_function); return
        E = ct.CDLL("libEGL.so.1"); E.eglGetProcAddress.restype = V; E.eglGetProcAddress.argtypes = [ct.c_char_p]
        def ef(n, r, *a): p = E.eglGetProcAddress(n.encode()) or ct.cast(getattr(E, n), V).value; return ct.CFUNCTYPE(r, *a)(p)
        init = ef("eglInitialize", I, V, V, V); bind = ef("eglBindAPI", I, I); choose = ef("eglChooseConfig", I, V, V, V, I, V); mk = ef("eglCreateContext", V, V, V, V, V); cur = ef("eglMakeCurrent", I, V, V, V, V); term = ef("eglTerminate", I, V); kill = ef("eglDestroyContext", I, V, V); dps = []
        try:
            qd = ef("eglQueryDevicesEXT", I, I, V, V); gp = ef("eglGetPlatformDisplayEXT", V, I, V, V); dev = (V * 16)(); n = I()
            if qd(16, dev, ct.byref(n)): dps = [gp(0x313F, dev[i], None) for i in range(n.value)]
        except Exception: pass
        try: dps.append(ef("eglGetPlatformDisplayEXT", V, I, V, V)(0x31DD, None, None))   # surfaceless
        except Exception: pass
        dps.append(ef("eglGetDisplay", V, V)(None)); cand = []; self.names = []
        for d in dps:
            if not d or not init(d, None, None): continue
            bind(0x30A2); cfg = V(); n = I(); att = (I * 5)(0x3040, 8, 0x3033, 0, 0x3038); choose(d, att, ct.byref(cfg), 1, ct.byref(n)); ca = (I * 7)(0x3098, 3, 0x30FB, 3, 0x30FD, 1, 0x3038); c = mk(d, cfg if n.value else None, None, ca)
            if not c or not cur(d, None, None, c): continue
            gs = ct.CFUNCTYPE(ct.c_char_p, U)(E.eglGetProcAddress(b"glGetString")); nm = (gs(0x1F01) or b"?").decode(errors="replace"); cur(d, None, None, None)
            if nm in self.names: kill(d, c); continue
            soft = any(s in nm.lower() for s in ("llvmpipe", "softpipe", "swrast", "software")); lo = nm.lower(); self.names.append(nm); rank = 0 if soft else 4 if any(s in lo for s in ("nvidia", "geforce", "rtx", "gtx", "quadro")) else 3 if any(s in lo for s in ("arc", "radeon rx", "radeon pro")) else 2 if "radeon" in lo or "amd" in lo or "ati" in lo else 1; cand.append((rank, nm, d, c, soft))
        if not cand: raise RuntimeError("Kein OpenGL 3.3 gefunden")
        pick = [x for x in cand if x[1] == self.want] or sorted(cand, key=lambda x: -x[0]); _, self.name, d, c, self.soft = pick[0]
        if self.soft and self.want == "auto" and not os.environ.get("ILLUMINATOR_GPU") == "force": raise RuntimeError("Nur Software-OpenGL vorhanden")
        self.ctx = (d, c); cur(d, None, None, c); self._setup(lambda n: E.eglGetProcAddress(n.encode()))

    def _setup(self, addr):
        G = {}
        for n, r, *a in (("glCreateShader", U, U), ("glShaderSource", None, U, I, V, V), ("glCompileShader", None, U), ("glGetShaderiv", None, U, U, V), ("glGetShaderInfoLog", None, U, I, V, V), ("glCreateProgram", U), ("glAttachShader", None, U, U), ("glLinkProgram", None, U), ("glGetProgramiv", None, U, U, V), ("glUseProgram", None, U), ("glGetUniformLocation", I, U, ct.c_char_p),
                         ("glUniform1i", None, I, I), ("glUniform1f", None, I, F), ("glUniform3f", None, I, F, F, F), ("glUniform4f", None, I, F, F, F, F), ("glGenTextures", None, I, V), ("glBindTexture", None, U, U), ("glActiveTexture", None, U), ("glTexImage2D", None, U, I, I, I, I, I, U, U, V), ("glTexSubImage2D", None, U, I, I, I, I, I, U, U, V), ("glTexImage3D", None, U, I, I, I, I, I, I, U, U, V), ("glTexParameteri", None, U, U, I), ("glPixelStorei", None, U, I),
                         ("glGenFramebuffers", None, I, V), ("glBindFramebuffer", None, U, U), ("glFramebufferTexture2D", None, U, U, U, U, I), ("glCheckFramebufferStatus", U, U), ("glViewport", None, I, I, I, I), ("glGenVertexArrays", None, I, V), ("glBindVertexArray", None, U), ("glDrawArrays", None, U, I, I), ("glReadPixels", None, I, I, I, I, U, U, V), ("glGetError", U), ("glGetIntegerv", None, U, V), ("glDisable", None, U)):
            p = addr(n)
            if not p: raise RuntimeError(n)
            G[n[2:]] = ct.CFUNCTYPE(r, *a)(p)
        self.G = G; G["PixelStorei"](0xCF5, 1); G["PixelStorei"](0xD05, 1); G["Disable"](0xBE2); G["Disable"](0xBD0); m = I(); G["GetIntegerv"](0x0D33, ct.byref(m)); self.maxs = min(8192, m.value)
        t = (U * 6)(); G["GenTextures"](6, t); self.tx = list(t); self.sz = [None] * 6; v = U(); G["GenVertexArrays"](1, ct.byref(v)); G["BindVertexArray"](v.value); f = U(); G["GenFramebuffers"](1, ct.byref(f)); G["BindFramebuffer"](0x8D40, f.value); self.pr = {k: self._prog(s) for k, s in SH.items()}

    def _prog(self, src):
        G = self.G; p = G["CreateProgram"]()
        for t, s in ((0x8B31, VS), (0x8B30, COMMON + src)):
            h = G["CreateShader"](t); b = ct.c_char_p(s.encode()); G["ShaderSource"](h, 1, ct.byref(b), None); G["CompileShader"](h); ok = I(); G["GetShaderiv"](h, 0x8B81, ct.byref(ok))
            if not ok.value: lg = ct.create_string_buffer(2000); G["GetShaderInfoLog"](h, 2000, None, lg); raise RuntimeError(lg.value.decode(errors="replace"))
            G["AttachShader"](p, h)
        G["LinkProgram"](p); ok = I(); G["GetProgramiv"](p, 0x8B82, ct.byref(ok))
        if not ok.value: raise RuntimeError("Shader nicht verknuepfbar")
        return p

    def _tex(self, i, a, ch, unit):
        G = self.G; h, w = a.shape[:2]; G["ActiveTexture"](0x84C0 + unit); T = 0x0DE1; G["BindTexture"](T, self.tx[i]); fm, inn = (0x1907, 0x8815) if ch == 3 else (0x1903, 0x822E)
        if self.sz[i] != (h, w, ch):
            G["TexImage2D"](T, 0, inn, w, h, 0, fm, 0x1406, a.ctypes.data); [G["TexParameteri"](T, k, x) for k, x in ((0x2801, 0x2600), (0x2800, 0x2600), (0x2802, 0x812F), (0x2803, 0x812F))]; self.sz[i] = (h, w, ch)
        else: G["TexSubImage2D"](T, 0, 0, 0, w, h, fm, 0x1406, a.ctypes.data)

    def _exec(self, name, p, u, mask=None, tab=None, cube=None):
        G = self.G; h, w = p.shape[:2]; pr = self.pr[name]; G["UseProgram"](pr); L = lambda n: G["GetUniformLocation"](pr, n.encode()); self._tex(0, p, 3, 0); G["Uniform1i"](L("img"), 0); G["Uniform1i"](L("msk"), 1); G["Uniform1i"](L("hasM"), int(mask is not None))
        if mask is not None: self._tex(1, mask, 1, 1)
        if name == "hue":
            G["Uniform1i"](L("tab"), 2); G["Uniform1i"](L("hasT"), int(tab is not None))
            if tab is not None: self._tex(2, tab.reshape(1, -1, 3), 3, 2)
        if cube is not None:
            G["ActiveTexture"](0x84C3); G["BindTexture"](0x806F, self.tx[3]); n = cube.shape[0]; G["TexImage3D"](0x806F, 0, 0x8815, n, n, n, 0, 0x1907, 0x1406, cube.ctypes.data); [G["TexParameteri"](0x806F, k, 0x2600) for k in (0x2801, 0x2800)]; G["Uniform1i"](L("cube"), 3)
        for k, v in u.items():
            if isinstance(v, int): G["Uniform1i"](L(k), v)
            elif isinstance(v, float): G["Uniform1f"](L(k), v)
            else: G[f"Uniform{len(v)}f"](L(k), *[float(x) for x in v])
        G["ActiveTexture"](0x84C4)
        if self.sz[4] != (h, w): G["BindTexture"](0x0DE1, self.tx[4]); G["TexImage2D"](0x0DE1, 0, 0x8814, w, h, 0, 0x1908, 0x1406, None); [G["TexParameteri"](0x0DE1, k, 0x2600) for k in (0x2801, 0x2800)]; G["FramebufferTexture2D"](0x8D40, 0x8CE0, 0x0DE1, self.tx[4], 0); self.sz[4] = (h, w)
        if G["CheckFramebufferStatus"](0x8D40) != 0x8CD5: raise RuntimeError("Framebuffer")
        G["Viewport"](0, 0, w, h); G["DrawArrays"](4, 0, 3); out = np.empty_like(p); G["ReadPixels"](0, 0, w, h, 0x1907, 0x1406, out.ctypes.data); e = G["GetError"]()
        if e: raise RuntimeError(f"OpenGL-Fehler {e}")
        return out

    def _bench(self):
        """Prueft Genauigkeit und Tempo je Aufgabe gegen den Prozessor"""
        from . import kernel as K
        r = np.random.default_rng(0); a = r.random((900, 1200, 3), np.float32); m = r.random((900, 1200), np.float32); t = np.stack([np.sin(np.arange(361) / 57.3) * .2, 1 + np.cos(np.arange(361) / 57.3) * .3, np.sin(np.arange(361) / 30) * .05], -1).astype(np.float32); g = np.linspace(0, 1, 17, dtype=np.float32); b_, g_, r_ = np.meshgrid(g, g, g, indexing="ij"); cu = np.stack([r_ ** 1.2, g_ ** .8, b_], -1).astype(np.float32)
        t[-1] = t[0]; tests = {"lin_gain": (lambda p: K.lin_gain(p, 1.3, .9, 1.1, m), dict(u=dict(g=(1.3, .9, 1.1), soft=1), mask=m)), "hue": (lambda p: K.hue(p, t, .3, .1, .5, m), dict(u=dict(vib=.3, sat=.1, nd=.5), tab=t, mask=m)),
                 "wheels": (lambda p: K.wheels(p, [.1, -.05, 0, 0, .05, -.05, .05, 0, -.1, .01, 0, 0], [.1, 0, -.1, .02], .2, m), dict(u=dict(c0=(.1, -.05, 0.), c1=(0., .05, -.05), c2=(.05, 0., -.1), c3=(.01, 0., 0.), lm=(.1, 0., -.1, .02), bal=.2), mask=m)), "lut3d": (lambda p: K.lut3d(p, cu, .8), dict(u=dict(N=17., amt=.8), cube=cu))}
        self.use = {}; self.speed = {}; self.dev = {}
        for n, (cpu, kw) in tests.items():
            self._exec(n, a, **kw); tg = min(self._t(lambda: self._exec(n, a, **kw)) for _ in range(3)); x = a.copy(); cpu(x); tc = min(self._t(lambda: cpu(a.copy())) for _ in range(3)); d = np.abs(self._exec(n, a, **kw) - x); self.dev[n] = float(np.quantile(d, .9999)); good = self.dev[n] < .003 and np.isfinite(d).all(); self.speed[n] = (tc, tg); self.use[n] = bool(good and (tg < tc * .92 or os.environ.get("ILLUMINATOR_GPU") == "force"))

    @staticmethod
    def _t(f): t = time.perf_counter(); f(); return time.perf_counter() - t

    def run(self, name, p, **kw):
        """Rechnet in p; False = bitte Prozessor nehmen"""
        if not self.ok or not self.use.get(name) or p.ndim != 3 or p.shape[0] * p.shape[1] < 250000 or max(p.shape[:2]) > self.maxs: return False
        for k in ("mask", "tab", "cube"):
            if kw.get(k) is not None: kw[k] = np.ascontiguousarray(kw[k], np.float32)
        box, done = [], threading.Event(); self.q.put((lambda: self._exec(name, p, **kw), box, done))
        if not done.wait(8): self.ok = False; self.err = "Karte antwortet nicht"; return False
        if box[0] is None: return False
        np.copyto(p, box[0]); return True


GPU = Gpu()
