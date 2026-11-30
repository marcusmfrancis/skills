#!/usr/bin/env python3
"""scene3d: a 3D card stage. Flat layers sit at real depths and one perspective camera moves through them (dolly,
truck, crane, pan, tilt, roll). Parallax, depth of field, haze and motion blur come from the geometry instead of
faked 2D scaling. Particles can float between the layers, a screen-locked card (the speaker cutout) can sit on top,
and paper/texture plates are blended over the frame at low opacity. Needs Python 3, numpy, opencv-python, ffmpeg.

  scene3d.py from-layers LAYERDIR SCENE.json [--size 1080x1920] [--near 1000] [--far 1500] [--fov 38] [--dur 6]
                         [--move push|pull|pushpull|creep] [--speaker fg.mov] [--particles 160] [--paper paper.jpg]
                         [--insert FILE:z[:start]]
      Build a scene from depth_layers.py output (layers.json). Each layer is pushed back to its depth and scaled so
      the reference camera (origin, looking down +Z) sees the original image exactly; any camera move then shows true
      parallax. --move writes a starter camera move. --speaker adds a screen-locked video card on top (an alpha
      .mov from cutout.py). --particles adds a dust field between the nearest and farthest layer. --paper blends a
      paper texture over the frame. --insert slots another card (type, prop, diagram) at nearness z (0 far .. 1 near).
  scene3d.py render SCENE.json OUT.mp4 [--start s --end s] [--draft]

SCENE.json (units are "world pixels"; +X right, +Y down, +Z into the scene; colours are [B,G,R] like OpenCV)
{ "size":[1080,1920], "fps":24, "duration":6, "fov":38,
  "camera":[ {"t":0,"pos":[0,0,0],"look":[0,0,1500],"roll":0,"ease":"hold"},   # ease applies to the segment ENDING
             {"t":2.0,"pos":[40,0,380],"look":[20,0,1500],"ease":"ramp"} ],     # at this key: "ramp" = expo in-out,
                                                                                 # "hold"/missing = slow linear creep
  "focus": {"z":1100,"aperture":2.0},      # aperture 0 = everything sharp; may be a key list [{t,z,aperture}]
  "fog":   {"color":[40,30,24],"density":0.00006},
  "cards":[ {"file":"L0_far.png","pos":[0,0,1500],"width":2200,"yaw":0,"pitch":0,"tess":1,
             "opacity":1,"blend":"normal|add|multiply|screen","anim":[{"t":0.5,"pos":[..],"opacity":0,"ease":"out"}],
             "flicker":{"hz":9,"depth":0.6}},
            {"file":"fg.mov","screen":true} ],          # screen card: drawn on top, ignores the camera
  "particles":[ {"count":160,"z":[1050,1450],"size":[1.2,3.5],"color":[214,228,236],"opacity":0.55,
                 "drift":[4,-10,0],"wobble":6,"spread":1.3,"blur":0.6,"blend":"normal|add","seed":1} ],
  "post": {"bloom":0.3,"halftone":0,"grain":1.0,"vignette":0.34,"lift":14,"warm":0.05,"weave":1.0,
           "textures":[{"file":"paper.jpg","blend":"multiply|screen|overlay|softlight","opacity":0.3}],
           "motion_blur":"camera|always|off","mb_threshold":60,"shutter":0.5,"subframes":4} }

Cards can be video (.mp4/.mov; ProRes 4444 alpha is kept): "start" = scene time the clip starts, "t0" = source
offset, "speed", "freeze" = source time to hold on. Per card: "crop":[x,y,w,h] fractions, "halftone" (+"halftone_cell")
= dots on that card only, "sat", "tint":[b,g,r], "edge": px soft print border. anim keys interpolate pos, opacity,
scale, yaw, pitch, rot with "ease": out (default) | io | expo | back | lin. A flip = yaw 0 -> 90 on the front card,
then -90 -> 0 on the back card. Screen cards: "screen": true (cover the frame) or [x, y, width] in output pixels;
they take opacity/scale keys from anim and sit above everything, so nothing ever covers the speaker.

Depth budget: layers cut from ONE photo only hold together for small view changes. Keep far/near near 1.5 and the
camera's sideways offset under about 8% of the near distance. For big moves, build the set from separate cards
(a floor plane: pitch 90, tess 8; walls: yaw 90; props as their own upright cards). Draft first (--draft = half
size, no blur or grain) and check a few frames for holes or torn edges before the full render.
"""
import argparse, json, math, os, subprocess, sys
import numpy as np, cv2

def e_io_expo(u):
    if u <= 0: return 0.
    if u >= 1: return 1.
    return 2**(20*u-10)/2 if u < .5 else (2-2**(-20*u+10))/2
def lerp(a, b, v): return a+(b-a)*v

VIDEO_EXT = (".mp4", ".mov", ".m4v", ".webm", ".mkv")

def ease(name, u):
    u = max(0., min(1., u))
    if name == "lin": return u
    if name == "io": return 4*u**3 if u < .5 else 1-(-2*u+2)**3/2
    if name == "expo": return e_io_expo(u)
    if name == "back": c = 1.70158; return 1+(c+1)*(u-1)**3+c*(u-1)**2        # overshoot: slaps and landings
    return 1-(1-u)**3                                                       # "out" (default)

def probe_duration(path):
    try:
        out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                             capture_output=True, text=True, check=True).stdout.strip()
        return float(out)
    except Exception:
        return None

class VideoSrc:
    """Sequential ffmpeg reader (keeps ProRes 4444 alpha). Seeks only when asked to go backwards or far ahead."""
    def __init__(self, path, fps, loop=False):
        self.path, self.fps, self.loop = path, fps, loop
        o = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height:format=duration",
                            "-of", "json", path], capture_output=True, text=True, check=True).stdout
        j = json.loads(o); st = j["streams"][0]; self.w, self.h = int(st["width"]), int(st["height"])
        self.n = max(1, int(float(j["format"]["duration"])*fps+.5)); self.proc = None; self.next = 0; self.last = None; self.last_idx = -1
    def _open(self, idx):
        if self.proc: self.proc.kill()
        self.proc = subprocess.Popen(["ffmpeg", "-v", "error", "-ss", f"{idx/self.fps:.4f}", "-i", self.path, "-vf", f"fps={self.fps}",
                                      "-f", "rawvideo", "-pix_fmt", "bgra", "-"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL); self.next = idx
    def frame(self, idx):
        idx = idx % self.n if self.loop else max(0, min(idx, self.n-1))
        if idx == self.last_idx: return self.last
        if self.proc is None or idx < self.next or idx > self.next+90: self._open(idx)
        sz = self.w*self.h*4
        while self.next <= idx:
            buf = self.proc.stdout.read(sz)
            if len(buf) < sz: self.n = max(1, self.next); break                 # end of clip: hold the last frame
            self.last = np.frombuffer(buf, np.uint8).reshape(self.h, self.w, 4); self.last_idx = self.next; self.next += 1
        if self.last is None: raise RuntimeError(f"no frames from {self.path}")
        return self.last

_dots = {}
def halftone_tex(img, amt, cell):
    """45-degree dot screen on a card's own pixels (dots sit on the footage and scale with it; type stays clean)."""
    h, w = img.shape[:2]
    if (h, w, cell) not in _dots:
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        u = (xx+yy)/cell*math.pi/1.414; v = (xx-yy)/cell*math.pi/1.414; _dots[(h, w, cell)] = (np.cos(u)*np.cos(v)+1)/2
    dots = _dots[(h, w, cell)]
    rgb = img[..., :3].astype(np.float32); lum = rgb.mean(2)/255
    scr = np.clip((lum*1.25+.1-dots*.55)*3.2, 0, 1)[..., None]
    out = img.copy(); out[..., :3] = np.clip(rgb*(1-amt)+rgb*(.35+.65*scr)*amt, 0, 255).astype(np.uint8); return out

def blend_px(base, top, mode):
    """Blend modes on float 0..255 arrays (top may be broadcast)."""
    if mode == "multiply": return base*top/255
    if mode == "screen": return 255-(255-base)*(255-top)/255
    if mode == "overlay": return np.where(base < 128, 2*base*top/255, 255-2*(255-base)*(255-top)/255)
    if mode == "softlight":
        a, b = base/255, top/255
        return ((1-2*b)*a*a+2*b*a)*255
    if mode == "add": return base+top
    return top

class Card:
    def __init__(self, d, base, fps=24):
        self.d = d; self.fps = fps; path = d["file"] if os.path.isabs(d["file"]) else os.path.join(base, d["file"]); self.src = None; self.cur = None
        if path.lower().endswith(VIDEO_EXT):
            self.src = VideoSrc(path, fps); img = self.src.frame(0)
        else:
            img = cv2.imread(path, cv2.IMREAD_UNCHANGED)
            if img is None: raise FileNotFoundError(d["file"])
        img = self.prep(img); self.h, self.w = img.shape[:2]; self.pyr = self.pyramid(img)
    def prep(self, img):
        if img.ndim == 2: img = cv2.cvtColor(img, cv2.COLOR_GRAY2BGRA)
        if img.shape[2] == 3: img = np.dstack([img, np.full(img.shape[:2], 255, np.uint8)])
        d = self.d; cr = d.get("crop")
        if cr:                                                              # [x,y,w,h] fractions: slice one strip/region out
            H_, W_ = img.shape[:2]; x0, y0 = int(cr[0]*W_), int(cr[1]*H_); img = img[y0:y0+max(2, int(cr[3]*H_)), x0:x0+max(2, int(cr[2]*W_))]
        if "sat" in d:
            g = img[..., :3].astype(np.float32).mean(2, keepdims=True); img = img.copy()
            img[..., :3] = np.clip(g+(img[..., :3]-g)*d["sat"], 0, 255).astype(np.uint8)
        if d.get("tint"):
            img = img.copy(); img[..., :3] = np.clip(img[..., :3].astype(np.float32)*np.array(d["tint"], np.float32)/255, 0, 255).astype(np.uint8)
        if d.get("halftone"): img = halftone_tex(img, d["halftone"], d.get("halftone_cell", 6.0))
        if d.get("edge"):                                                   # soft paper edge on the alpha (feathered print border)
            img = img.copy(); e = int(d["edge"]); a_ = np.zeros(img.shape[:2], np.float32); a_[e:-e, e:-e] = 1
            img[..., 3] = (img[..., 3]*cv2.GaussianBlur(a_, (0, 0), e/2)).astype(np.uint8)
        return img
    def pyramid(self, img):
        pyr = [img]
        for _ in range(3): pyr.append(cv2.resize(pyr[-1], None, fx=.5, fy=.5, interpolation=cv2.INTER_AREA))
        return pyr
    def tex(self, t):
        if self.src is None: return self.pyr
        d = self.d; lt = (t-d.get("start", 0))*d.get("speed", 1)+d.get("t0", 0); idx = max(0, int(lt*self.fps+.5))
        if d.get("freeze") is not None and lt >= d["freeze"]: idx = int(d["freeze"]*self.fps)
        if idx != self.cur:
            img = self.prep(self.src.frame(idx))
            if img.shape[:2] != (self.h, self.w): img = cv2.resize(img, (self.w, self.h))
            self.pyr = self.pyramid(img); self.cur = idx
        return self.pyr
    KEYS = ("opacity", "scale", "yaw", "pitch", "rot")
    def state(self, t):
        d = self.d; st = {"pos": np.array(d.get("pos", [0, 0, 0]), float), "opacity": float(d.get("opacity", 1)), "scale": float(d.get("scale", 1)),
                          "yaw": float(d.get("yaw", 0)), "pitch": float(d.get("pitch", 0)), "rot": float(d.get("rot", 0))}
        an = d.get("anim")
        if an:
            prev = {"t": -1e9, **{k: (list(v) if k == "pos" else v) for k, v in st.items()}}; base = prev
            for k in sorted(an, key=lambda k: k["t"]):
                k = {**prev, **k}
                if t >= k["t"]: prev = k; continue
                u = (t-prev["t"])/max(1e-6, k["t"]-prev["t"]) if prev is not base else 0.
                v = ease(k.get("ease", "out"), u)
                st["pos"] = lerp(np.array(prev["pos"], float), np.array(k["pos"], float), v)
                for kk in self.KEYS: st[kk] = lerp(float(prev[kk]), float(k[kk]), v)
                break
            else:
                st["pos"] = np.array(prev["pos"], float)
                for kk in self.KEYS: st[kk] = float(prev[kk])
        fl = d.get("flicker")
        if fl: st["opacity"] *= 1-fl.get("depth", .5)*(0.5+0.5*math.sin(t*fl.get("hz", 8)*2*math.pi+sum(map(ord, d["file"])) % 7) > .5)
        return st
    def corners(self, t):
        st = self.state(t); d = self.d
        hw = d["width"]*st["scale"]/2; hh = hw*self.h/self.w
        yaw, pit, rot = math.radians(st["yaw"]), math.radians(st["pitch"]), math.radians(st["rot"])
        Ry = np.array([[math.cos(yaw), 0, math.sin(yaw)], [0, 1, 0], [-math.sin(yaw), 0, math.cos(yaw)]])
        Rx = np.array([[1, 0, 0], [0, math.cos(pit), -math.sin(pit)], [0, math.sin(pit), math.cos(pit)]])
        Rz = np.array([[math.cos(rot), -math.sin(rot), 0], [math.sin(rot), math.cos(rot), 0], [0, 0, 1]])
        R = Ry @ Rx @ Rz
        loc = np.array([[-hw, -hh, 0], [hw, -hh, 0], [hw, hh, 0], [-hw, hh, 0]], float)
        return (R @ loc.T).T + st["pos"], st["opacity"]

class Particles:
    """A field of soft dots (dust, paper flecks, embers) living in world space between the cards."""
    def __init__(self, d, idx, W, H, fov):
        self.d = d; rng = np.random.default_rng(d.get("seed", idx+1)); n = int(d.get("count", 120))
        z0, z1 = d.get("z", [1000, 1500]); f = W/(2*math.tan(math.radians(fov)/2)); sp = d.get("spread", 1.3)
        self.zlo, self.zhi = float(min(z0, z1)), float(max(z0, z1))
        self.z0 = rng.uniform(self.zlo, self.zhi, n)
        self.hw = self.z0*W/(2*f)*sp; self.hh = self.z0*H/(2*f)*sp
        self.x0 = rng.uniform(-1, 1, n)*self.hw; self.y0 = rng.uniform(-1, 1, n)*self.hh
        lo, hi = d.get("size", [1.2, 3.5]); self.size = rng.uniform(lo, hi, n)
        self.ph = rng.uniform(0, 2*math.pi, (3, n)); self.hz = rng.uniform(.08, .35, (3, n))
        self.drift = np.array(d.get("drift", [4, -10, 0]), float); self.wob = float(d.get("wobble", 6))
        self.col = np.array(d.get("color", [214, 228, 236]), np.float32); self.op = float(d.get("opacity", .55))
        self.blend = d.get("blend", "normal"); self.blur = float(d.get("blur", .6))
    def world(self, t):
        x = self.x0+self.drift[0]*t+self.wob*np.sin(2*math.pi*self.hz[0]*t+self.ph[0])
        y = self.y0+self.drift[1]*t+self.wob*np.sin(2*math.pi*self.hz[1]*t+self.ph[1])
        x = (x+self.hw) % (2*self.hw)-self.hw; y = (y+self.hh) % (2*self.hh)-self.hh       # wrap inside the box
        z = self.zlo+(self.z0-self.zlo+self.drift[2]*t) % max(1e-6, self.zhi-self.zlo)
        a = self.op*(.7+.3*np.sin(2*math.pi*self.hz[2]*t+self.ph[2]))                     # gentle twinkle
        return np.stack([x, y, z], 1), a

def draw_dots(fr, xs, ys, rs, als, col, blend, sigma):
    if len(xs) == 0: return
    H, W = fr.shape[:2]; pad = 4+3*sigma
    x0, x1 = int(max(0, (xs-rs).min()-pad)), int(min(W, (xs+rs).max()+pad)); y0, y1 = int(max(0, (ys-rs).min()-pad)), int(min(H, (ys+rs).max()+pad))
    if x1 <= x0 or y1 <= y0: return
    buf = np.zeros((y1-y0, x1-x0), np.uint8)
    for x, y, r, a in zip(xs, ys, rs, als):
        if r < .8: a *= (r/.8)**2; r = .8                                       # sub-pixel dots fade instead of vanishing
        cv2.circle(buf, (int(round((x-x0)*16)), int(round((y-y0)*16))), max(1, int(r*16)), int(max(0, min(1, a))*255), -1, cv2.LINE_AA, 4)
    m = buf.astype(np.float32)/255
    if sigma > .3: m = cv2.GaussianBlur(m, (0, 0), sigma)
    m = m[..., None]; reg = fr[y0:y1, x0:x1]
    fr[y0:y1, x0:x1] = reg+col*m if blend == "add" else reg*(1-m)+col*m

def cam_at(keys, t):
    ks = sorted(keys, key=lambda k: k["t"])
    if t <= ks[0]["t"]: a = b = ks[0]; v = 0
    elif t >= ks[-1]["t"]: a = b = ks[-1]; v = 0
    else:
        for i in range(len(ks)-1):
            if ks[i]["t"] <= t < ks[i+1]["t"]:
                a, b = ks[i], ks[i+1]; u = (t-a["t"])/(b["t"]-a["t"]); v = e_io_expo(u) if b.get("ease") == "ramp" else u; break
    pos = lerp(np.array(a["pos"], float), np.array(b["pos"], float), v); look = lerp(np.array(a["look"], float), np.array(b["look"], float), v)
    roll = lerp(a.get("roll", 0), b.get("roll", 0), v); fov = lerp(a.get("fov", 0) or 0, b.get("fov", 0) or 0, v)
    return pos, look, roll, fov

def view_matrix(pos, look, roll):
    f = look-pos; f = f/np.linalg.norm(f); up = np.array([0, -1., 0])
    r = np.cross(f, up); r = r/np.linalg.norm(r); u = np.cross(r, f)       # r = +X on screen, u = up
    cr, sr = math.cos(math.radians(roll)), math.sin(math.radians(roll))
    r2 = r*cr+u*sr; u2 = -r*sr+u*cr
    return np.stack([r2, -u2, f])                                          # rows: screen-x, screen-y(down), depth

def focus_at(fo, t):
    """focus is {z, aperture} or a list of keys [{t, z, aperture}] (a rack focus)."""
    if isinstance(fo, dict): return fo
    ks = sorted(fo, key=lambda k: k["t"])
    if t <= ks[0]["t"]: return ks[0]
    for a_, b_ in zip(ks, ks[1:]):
        if t < b_["t"]:
            v = ease(b_.get("ease", "io"), (t-a_["t"])/max(1e-6, b_["t"]-a_["t"]))
            return {"z": lerp(a_["z"], b_["z"], v), "aperture": lerp(a_.get("aperture", 0), b_.get("aperture", 0), v)}
    return ks[-1]

def render_frame(sc, cards, systems, t, W, H, draft=False):
    pos, look, roll, fovk = cam_at(sc["camera"], t); fov = fovk or sc.get("fov", 38)
    f = W/(2*math.tan(math.radians(fov)/2)); R = view_matrix(pos, look, roll)
    focus = focus_at(sc.get("focus", {}), t); ap = focus.get("aperture", 0.0)
    fz = max(20., abs(focus.get("z", 1500)-pos[2]))                      # focus plane is a world depth; convert to distance from the camera
    fog = sc.get("fog"); fr = np.zeros((H, W, 3), np.float32)
    def defocus(zc): return ap*f*abs(1/zc-1/fz) if (ap > 0 and not draft) else 0.
    def fogged(col, zc):
        if not fog: return col
        fg = 1-math.exp(-fog.get("density", .0001)*zc); return col*(1-fg)+np.array(fog.get("color", [30, 30, 30]), np.float32)*fg
    # particles: project once per frame, then draw each slab just before the card in front of it
    dots = []
    for ps in systems:
        P, a = ps.world(t); Pc = (R @ (P-pos).T).T; zc = Pc[:, 2]; ok = zc > 8
        sx = f*Pc[:, 0]/np.maximum(zc, 1e-3)+W/2; sy = f*Pc[:, 1]/np.maximum(zc, 1e-3)+H/2; r = np.minimum(ps.size*f/np.maximum(zc, 1e-3), 40)
        ok &= (sx > -50) & (sx < W+50) & (sy > -50) & (sy < H+50)
        dots.append([ps, sx, sy, r, a, zc, ok])
    def draw_slab(zmin):
        for d in dots:
            ps, sx, sy, r, a, zc, ok = d; sel = ok & (zc >= zmin)
            if not sel.any(): continue
            zm = float(zc[sel].mean())
            draw_dots(fr, sx[sel], sy[sel], r[sel], a[sel], fogged(ps.col, zm), ps.blend, ps.blur+min(defocus(zm), 12))
            d[6] = ok & ~sel
    items = []
    for c in cards:
        if c.d.get("screen"): continue
        P, op = c.corners(t)
        if op <= .003: continue
        Pc = (R @ (P-pos).T).T; items.append((Pc[:, 2].mean(), c, P, op))
    for depth, c, P, op in sorted(items, key=lambda x: -x[0]):
        draw_slab(depth)
        n = int(c.d.get("tess", 1)); pyr = c.tex(t)
        if n <= 1 and (R @ (P-pos).T).T[:, 2].min() < 8: n = 6                 # card crosses the camera plane: tessellate
        for iy in range(n):
            for ix in range(n):
                u0, u1, v0, v1 = ix/n, (ix+1)/n, iy/n, (iy+1)/n
                def bil(u, v): return (P[0]*(1-u)+P[1]*u)*(1-v)+(P[3]*(1-u)+P[2]*u)*v
                Q = np.array([bil(u0, v0), bil(u1, v0), bil(u1, v1), bil(u0, v1)]); Qc = (R @ (Q-pos).T).T
                if Qc[:, 2].min() < 8: continue
                dst = np.float32([[f*q[0]/q[2]+W/2, f*q[1]/q[2]+H/2] for q in Qc])
                if dst[:, 0].max() < 0 or dst[:, 0].min() > W or dst[:, 1].max() < 0 or dst[:, 1].min() > H: continue
                if abs(cv2.contourArea(dst)) < 4: continue                     # edge-on (mid-flip): nothing to draw
                span = np.linalg.norm(dst[1]-dst[0])/max(1, (u1-u0)*c.w); lv = 0
                while lv < len(pyr)-1 and span < .5: span *= 2; lv += 1
                img = pyr[lv]; k = 2.**lv
                src = np.float32([[u0*c.w/k, v0*c.h/k], [u1*c.w/k, v0*c.h/k], [u1*c.w/k, v1*c.h/k], [u0*c.w/k, v1*c.h/k]])
                M = cv2.getPerspectiveTransform(src, dst)
                x0, x1 = int(max(0, dst[:, 0].min()-24)), int(min(W, dst[:, 0].max()+24)); y0, y1 = int(max(0, dst[:, 1].min()-24)), int(min(H, dst[:, 1].max()+24))
                if x1 <= x0 or y1 <= y0: continue
                T = np.array([[1, 0, -x0], [0, 1, -y0], [0, 0, 1.]]) @ M
                wp = cv2.warpPerspective(img, T, (x1-x0, y1-y0), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0, 0)).astype(np.float32)
                zc = float(Qc[:, 2].mean()); sig = defocus(zc)
                if sig > .6:
                    wp[..., :3] *= wp[..., 3:4]/255; wp = cv2.GaussianBlur(wp, (0, 0), min(sig, 40)); a_ = np.maximum(wp[..., 3:4], 1e-3); wp[..., :3] = wp[..., :3]/(a_/255)
                a = wp[..., 3:4]/255*op; col = fogged(wp[..., :3], zc)
                reg = fr[y0:y1, x0:x1]; mode = c.d.get("blend", "normal")
                fr[y0:y1, x0:x1] = reg+col*a if mode == "add" else reg*(1-a)+(blend_px(reg, col, mode) if mode in ("multiply", "screen") else col)*a
    draw_slab(8)                                                            # particles nearer than every card
    return fr

def draw_screen(fr, cards, t, W, H):
    """Screen-locked cards (e.g. the speaker cutout): drawn after the world, unaffected by camera, fog or focus."""
    for c in cards:
        sc = c.d.get("screen")
        if not sc or t < c.d.get("start", 0) or (c.d.get("end") is not None and t > c.d["end"]): continue
        st = c.state(t); op = st["opacity"]
        if op <= .003: continue
        pyr = c.tex(t)
        if sc is True: s = max(W/c.w, H/c.h)*st["scale"]; w, h = c.w*s, c.h*s; x, y = (W-w)/2, (H-h)/2
        else: x, y, w = (float(v) for v in sc[:3]); w *= st["scale"]; h = w*c.h/c.w
        lv = 0
        while lv < len(pyr)-1 and w < c.w/2**(lv+1): lv += 1
        img = pyr[lv]; ih, iw = img.shape[:2]
        x0, x1, y0, y1 = int(max(0, x)), int(min(W, math.ceil(x+w))), int(max(0, y)), int(min(H, math.ceil(y+h)))
        if x1 <= x0 or y1 <= y0: continue
        M = np.float32([[w/iw, 0, x-x0], [0, h/ih, y-y0]])
        wp = cv2.warpAffine(img, M, (x1-x0, y1-y0), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0, 0)).astype(np.float32)
        a = wp[..., 3:4]/255*op; reg = fr[y0:y1, x0:x1]; fr[y0:y1, x0:x1] = reg*(1-a)+wp[..., :3]*a
    return fr

class Texture:
    def __init__(self, d, base, W, H, fps):
        path = d["file"] if os.path.isabs(d["file"]) else os.path.join(base, d["file"]); self.d = d; self.W, self.H = W, H; self.src = None
        if path.lower().endswith(VIDEO_EXT): self.src = VideoSrc(path, fps, loop=True); self.fps = fps
        else:
            img = cv2.imread(path, cv2.IMREAD_COLOR)
            if img is None: raise FileNotFoundError(d["file"])
            self.img = self.fit(img)
    def fit(self, img):
        s = max(self.W/img.shape[1], self.H/img.shape[0]); img = cv2.resize(img, (math.ceil(img.shape[1]*s), math.ceil(img.shape[0]*s)), interpolation=cv2.INTER_AREA)
        y0, x0 = (img.shape[0]-self.H)//2, (img.shape[1]-self.W)//2; return img[y0:y0+self.H, x0:x0+self.W, :3].astype(np.float32)
    def at(self, n): return self.img if self.src is None else self.fit(self.src.frame(n)[..., :3])

_vig = {}
def post(fr, n, P, rng, W, H, textures=()):
    f = fr
    b = P.get("bloom", .3)
    if b > 0:
        sm = cv2.resize(f, (W//4, H//4)); hl = np.clip(sm-185, 0, None); hl = cv2.GaussianBlur(hl, (0, 0), 9)+cv2.GaussianBlur(hl, (0, 0), 24)*.6
        f = f+cv2.resize(hl, (W, H))*b*np.array([.55, .8, 1.0])
    ht = P.get("halftone", 0)
    if ht > 0:                                                              # 45-degree dot screen, stronger in the mids
        cell = P.get("halftone_cell", 7.0); yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
        u = (xx+yy)/cell*math.pi/1.414; v = (xx-yy)/cell*math.pi/1.414; dots = (np.cos(u)*np.cos(v)+1)/2
        lum = f.mean(2)/255; scr = np.clip((lum*1.25+.1-dots*.55)*3.2, 0, 1)
        f = f*(1-ht)+(f*(.35+.65*scr[..., None]))*ht
    f = P.get("lift", 14)+f*((252-P.get("lift", 14))/255); w = P.get("warm", .05); f = f*np.array([1-w, 1.0, 1+w])
    if (W, H) not in _vig:
        yy, xx = np.mgrid[0:H, 0:W]; r = np.sqrt(((xx-W/2)/(W/2))**2+((yy-H/2)/(H/2))**2); _vig[(W, H)] = np.clip(1-P.get("vignette", .34)*np.clip(r-.4, 0, None)**1.5, 0, 1)[..., None].astype(np.float32)
    f = f*_vig[(W, H)]
    for tx in textures:                                                     # paper / dust / scan plates: blended, low opacity
        op = float(tx.d.get("opacity", .3)); f = np.clip(f, 0, 255)
        f = f*(1-op)+blend_px(f, tx.at(n), tx.d.get("blend", "multiply"))*op
    wv = P.get("weave", 1.0)
    if wv > 0:
        dx, dy = (math.sin(n*.37)*1.3+rng.uniform(-.5, .5))*wv, (math.cos(n*.23)*1.7+rng.uniform(-.5, .5))*wv
        f = cv2.warpAffine(f, np.float32([[1.006, 0, dx-3], [0, 1.006, dy-4]]), (W, H), borderMode=cv2.BORDER_REFLECT)
    g = P.get("grain", 1.0)
    if g > 0:
        g1 = cv2.resize(rng.standard_normal((H//3, W//3)).astype(np.float32), (W, H), interpolation=cv2.INTER_CUBIC); g2 = rng.standard_normal((H, W)).astype(np.float32)
        f = f+(g1*12+g2*6)[..., None]*g
    return np.clip(f, 0, 255).astype(np.uint8)

def cam_speed(sc, t):
    a = cam_at(sc["camera"], max(0, t-1/96)); b = cam_at(sc["camera"], t+1/96)
    return float(np.linalg.norm(b[0]-a[0])+np.linalg.norm(b[1]-a[1])*.5)*48

def render(a):
    sc = json.load(open(a.scene)); base = os.path.dirname(os.path.abspath(a.scene)) if not sc.get("base") else sc["base"]
    W, H = sc["size"]; fps = sc.get("fps", 24); dur = sc["duration"]; P = sc.get("post", {})
    if a.draft: W, H = W//4*2, H//4*2; sc["size"] = [W, H]
    cards = [Card(c, base, fps) for c in sc["cards"]]; rng = np.random.default_rng(7)
    systems = [Particles(d, i, W, H, sc.get("fov", 38)) for i, d in enumerate(sc.get("particles", []))]
    textures = [Texture(d, base, W, H, fps) for d in P.get("textures", [])]
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", str(fps), "-i", "-",
                          "-c:v", "libx264", "-b:v", "9M" if not a.draft else "2M", "-pix_fmt", "yuv420p", a.out], stdin=subprocess.PIPE)
    n0, n1 = int((a.start or 0)*fps), int((a.end or dur)*fps); sub = int(P.get("subframes", 4)); sh = P.get("shutter", .5)
    mb, thr = P.get("motion_blur", "camera"), float(P.get("mb_threshold", 60))
    for n in range(n0, n1):
        t = n/fps
        blur_on = not a.draft and (mb == "always" or (mb == "camera" and cam_speed(sc, t) > thr))   # default: blur only on fast camera moves
        k = sub if blur_on else 1; acc = None
        for j in range(k):
            fr = render_frame(sc, cards, systems, t+(j/k-.5)*sh/fps if k > 1 else t, W, H, a.draft); acc = fr if acc is None else acc+fr
        fr = draw_screen(acc/k, cards, t, W, H)
        p.stdin.write(post(fr, n, P if not a.draft else {**P, "grain": 0, "weave": 0}, rng, W, H, textures).tobytes())
        if n % fps == 0: print(f"{t:.1f}s", flush=True)
    p.stdin.close(); p.wait(); print(json.dumps({"out": a.out, "frames": n1-n0}))

def camera_move(kind, dur, hero_d, far):
    """Starter camera keys. The reference camera (pos 0) frames the original image exactly; positive Z pushes in."""
    look = [0, 0, far]; push, side = hero_d*.38, hero_d*.06
    def key(t, z, x=0., ease="hold"): return {"t": round(t, 2), "pos": [round(x, 1), 0, round(z, 1)], "look": [round(x*.5, 1), 0, far], "ease": ease}
    if kind == "pull":
        return [key(0, push, side), key(dur*.3, push*.92, side*.95), key(dur*.45, hero_d*.03, 0, "ramp"), key(dur, 0, 0)]
    if kind == "pushpull":
        return [key(0, 0), key(dur*.2, hero_d*.02), key(dur*.35, push, side, "ramp"), key(dur*.62, push*1.06, side*1.05),
                key(dur*.78, hero_d*.03, 0, "ramp"), key(dur, 0, 0)]
    if kind == "creep":
        return [key(0, 0), key(dur, hero_d*.08, side*.5)]
    return [{"t": 0, "pos": [0, 0, 0], "look": look, "ease": "hold"}, key(dur*.3, hero_d*.04), key(dur*.42, push, side, "ramp"), key(dur, push*1.12, side*1.2)]

def from_layers(a):
    lj = json.load(open(os.path.join(a.layers, "layers.json"))); iw, ih = lj["size"]
    W, H = (int(v) for v in a.size.split("x")); f = W/(2*math.tan(math.radians(a.fov)/2))
    px_w = iw*max(W/iw, H/ih)                                              # image covers the frame at the reference camera
    cards = []
    for L in lj["layers"]:
        z = float(L.get("z", 0)); D = a.far-(max(-.15, min(1.2, z)))*(a.far-a.near)
        cards.append({"file": L["file"], "pos": [0, 0, round(D, 1)], "width": round(px_w*D/f, 1), "z_norm": z})
    for spec in a.insert or []:                                           # FILE:z[:start] -> a card at that nearness
        parts = spec.split(":"); z = float(parts[1]); D = a.far-(max(-.15, min(1.2, z)))*(a.far-a.near)
        cards.append({"file": os.path.abspath(parts[0]), "pos": [0, 0, round(D, 1)], "width": round(W*D/f, 1), "z_norm": z,
                      **({"start": float(parts[2])} if len(parts) > 2 else {})})
    cards.sort(key=lambda c: -c["pos"][2])
    hero_d = min(c["pos"][2] for c in cards); far_d = max(c["pos"][2] for c in cards)
    dur = a.dur or lj.get("duration") or (probe_duration(a.speaker) if a.speaker else None) or 6.0
    if a.speaker: cards.append({"file": os.path.abspath(a.speaker), "screen": True, "start": 0})
    scene = {"size": [W, H], "fps": lj.get("fps", 24), "duration": round(dur, 3), "fov": a.fov, "base": os.path.abspath(a.layers),
             "camera": camera_move(a.move, dur, hero_d, a.far),
             "focus": {"z": hero_d, "aperture": 2.0}, "fog": {"color": [34, 28, 24], "density": 0.00006}, "cards": cards,
             "post": {"bloom": .3, "halftone": 0, "grain": 1.0, "vignette": .34, "lift": 14, "warm": .05, "weave": 1.0,
                      "motion_blur": "camera", "mb_threshold": 60, "shutter": .5, "subframes": 4}}
    if a.particles:
        scene["particles"] = [{"count": a.particles, "z": [round(hero_d*.92, 1), round(far_d*1.02, 1)], "size": [1.2, 3.5],
                               "color": [214, 228, 236], "opacity": .55, "drift": [4, -10, 0], "wobble": 6, "spread": 1.3, "blur": .6, "seed": 1}]
    if a.paper:
        scene["post"]["textures"] = [{"file": os.path.abspath(a.paper), "blend": "multiply", "opacity": .3}]
    json.dump(scene, open(a.scene, "w"), indent=1)
    print(f"{len(cards)} cards, depths {a.near}..{a.far}, move {a.move}, {dur:.2f}s -> {a.scene}")

def main():
    ap = argparse.ArgumentParser(description="3D card stage: depth layers + camera + particles + texture finish.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("render", help="render SCENE.json to an mp4"); r.add_argument("scene"); r.add_argument("out")
    r.add_argument("--start", type=float); r.add_argument("--end", type=float); r.add_argument("--draft", action="store_true", help="half size, no motion blur or grain")
    fl = sub.add_parser("from-layers", help="write SCENE.json from a depth_layers.py folder"); fl.add_argument("layers"); fl.add_argument("scene")
    fl.add_argument("--size", default="1080x1920"); fl.add_argument("--near", type=float, default=1000); fl.add_argument("--far", type=float, default=1500)
    fl.add_argument("--fov", type=float, default=38); fl.add_argument("--dur", type=float, default=None, help="seconds (default: speaker clip length, else 6)")
    fl.add_argument("--move", default="push", choices=["push", "pull", "pushpull", "creep"])
    fl.add_argument("--speaker", help="alpha video (e.g. cutout.py fg.mov) locked on top of the scene")
    fl.add_argument("--particles", type=int, default=0, help="number of dust particles between the layers (0 = none)")
    fl.add_argument("--paper", help="paper/texture image blended over the frame (multiply, 30%%)")
    fl.add_argument("--insert", action="append", help="FILE:z[:start] add a card (e.g. a words .mov) at nearness z, between layers")
    a = ap.parse_args(); (render if a.cmd == "render" else from_layers)(a)

if __name__ == "__main__":
    main()
