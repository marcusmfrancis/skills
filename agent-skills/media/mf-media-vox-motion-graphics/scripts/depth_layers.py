#!/usr/bin/env python3
"""Depth layers: turn ONE full-frame image into 3-6 depth layers plus a clean background plate.

  depth_layers.py IMAGE OUTDIR [--layers 4] [--objects] [--scale 400] [--hero x0,y0,x1,y1] [--depth DEPTH.png]
                  [--work 1536] [--feather 3]

  1. Depth map: Depth Anything V2 Small through Hugging Face transformers (CPU, CUDA or Apple MPS; the model,
     Apache-2.0, downloads on first use). Or pass --depth with your own greyscale map (white = near) from any tool.
  2. Split into N bands by depth quantiles (band 0 = farthest). Bands overlap by --feather px so edges never crack.
     --objects (best for rooms, shelves, crowds): segment the image into regions first (Felzenszwalb on colour +
     depth, needs scikit-image) and give each WHOLE region to one band by its median depth, so a person, product or
     sign is never sliced across two layers. --scale sets region size (bigger = fewer, larger regions).
  3. Optional --hero box: that region becomes its own layer on top of its band.
  4. Background plate: the farthest band with everything nearer removed and inpainted, so layers can slide apart
     without showing holes.
Writes OUTDIR/L0_far.png ... L{N-1}_near.png (+ hero.png), plate.png, depth.png, preview.jpg and layers.json:
  {"size":[w,h], "layers":[{"file":..., "z":0..1, "depth_range":[lo,hi]}...]}
z is normalised nearness (near layers move most). Feed the folder to `scene3d.py from-layers`.
"""
import argparse, json, os, warnings
import numpy as np, cv2
from PIL import Image

def depth_map(img_rgb, work):
    try:
        import torch
        from transformers import pipeline
    except ImportError:
        raise SystemExit("depth model needs: pip install torch transformers  (or pass --depth with your own depth map)")
    dev = "cuda" if torch.cuda.is_available() else ("mps" if torch.backends.mps.is_available() else "cpu")
    pipe = pipeline("depth-estimation", model="depth-anything/Depth-Anything-V2-Small-hf", device=dev)
    h, w = img_rgb.shape[:2]; s = work / max(h, w)
    small = Image.fromarray(cv2.resize(img_rgb, (int(w * s), int(h * s)), interpolation=cv2.INTER_AREA))
    r = pipe(small); pd = r.get("predicted_depth")
    d = np.array(pd.squeeze().float().cpu(), dtype=np.float32) if pd is not None else np.array(r["depth"], dtype=np.float32)
    d = cv2.resize(d, (w, h), interpolation=cv2.INTER_CUBIC)
    d = (d - d.min()) / (d.max() - d.min() + 1e-6)
    return d

def main():
    ap = argparse.ArgumentParser(description="Split one image into depth layers + a clean plate.")
    ap.add_argument("image"); ap.add_argument("outdir")
    ap.add_argument("--layers", type=int, default=4); ap.add_argument("--hero", default=None)
    ap.add_argument("--work", type=int, default=1536); ap.add_argument("--feather", type=float, default=3.0)
    ap.add_argument("--objects", action="store_true"); ap.add_argument("--scale", type=float, default=400)
    ap.add_argument("--depth", help="use this greyscale depth map (white = near) instead of running the model")
    a = ap.parse_args(); os.makedirs(a.outdir, exist_ok=True)
    bgr = cv2.imread(a.image)
    if bgr is None: raise SystemExit(f"cannot read {a.image}")
    rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB); h, w = bgr.shape[:2]
    if a.depth:
        dm = cv2.imread(a.depth, cv2.IMREAD_GRAYSCALE)
        if dm is None: raise SystemExit(f"cannot read {a.depth}")
        d = cv2.resize(dm, (w, h), interpolation=cv2.INTER_CUBIC).astype(np.float32); d = (d - d.min()) / (d.max() - d.min() + 1e-6)
    else:
        d = depth_map(rgb, a.work)
    cv2.imwrite(os.path.join(a.outdir, "depth.png"), (d * 255).astype(np.uint8))
    n = max(3, min(6, a.layers))
    qs = np.quantile(d, np.linspace(0, 1, n + 1)); qs[0], qs[-1] = -1, 2
    if a.objects:
        try:
            from skimage.segmentation import felzenszwalb
        except ImportError:
            raise SystemExit("--objects needs: pip install scikit-image")
        sw = 900 / max(h, w); sm = cv2.resize(rgb, (int(w * sw), int(h * sw)), interpolation=cv2.INTER_AREA).astype(np.float32) / 255
        ds = cv2.resize(d, (sm.shape[1], sm.shape[0]))
        feat = np.dstack([sm, ds * 1.6])                       # depth weighted in, so object edges follow depth edges
        with warnings.catch_warnings():                          # 4 channels (RGB + depth) is intended here
            warnings.simplefilter("ignore", RuntimeWarning)
            seg = felzenszwalb(feat, scale=a.scale, sigma=0.8, min_size=int(sm.shape[0] * sm.shape[1] * 0.0015), channel_axis=-1)
        med = np.zeros(seg.max() + 1, np.float32)
        for r in range(seg.max() + 1):
            sel = ds[seg == r]; med[r] = np.median(sel) if sel.size else 0
        dq = med[seg]                                            # per-object depth, flat within each object
        d_obj = cv2.resize(dq, (w, h), interpolation=cv2.INTER_NEAREST)
        qs = np.quantile(med[seg].ravel(), np.linspace(0, 1, n + 1)); qs[0], qs[-1] = -1, 2
        d_split = d_obj
    else:
        d_split = d
    layers = []; masks = []
    for i in range(n):
        m = ((d_split >= qs[i]) & (d_split < qs[i + 1])).astype(np.float32) if i < n - 1 else (d_split >= qs[i]).astype(np.float32)
        m = cv2.GaussianBlur(cv2.dilate(m, np.ones((3, 3), np.uint8)), (0, 0), a.feather)
        masks.append(m)
    if a.hero:
        x0, y0, x1, y1 = [int(v) for v in a.hero.split(",")]
        hm = np.zeros((h, w), np.float32); hm[y0:y1, x0:x1] = 1
        # hero = the near-ish content inside the box (above the box's median depth)
        med = np.median(d[y0:y1, x0:x1]); hm *= (d >= med - .05).astype(np.float32)
        hm = cv2.GaussianBlur(hm, (0, 0), a.feather)
        masks = [m * (1 - hm) for m in masks]
    # clean background plate: remove everything nearer than the far band, inpaint at 1/4 res
    near = (d_split >= qs[1]).astype(np.uint8) * 255
    if a.hero: near = np.maximum(near, (hm > .2).astype(np.uint8) * 255)
    s = 4; sm = cv2.resize(bgr, (w // s, h // s), interpolation=cv2.INTER_AREA); mk = cv2.resize(near, (w // s, h // s), interpolation=cv2.INTER_NEAREST)
    plate = cv2.inpaint(sm, cv2.dilate(mk, np.ones((7, 7), np.uint8)), 9, cv2.INPAINT_TELEA)
    plate = cv2.resize(cv2.GaussianBlur(plate, (0, 0), 2), (w, h), interpolation=cv2.INTER_CUBIC)
    cv2.imwrite(os.path.join(a.outdir, "plate.png"), plate)
    names = []
    for i, m in enumerate(masks):
        tag = "far" if i == 0 else ("near" if i == n - 1 else f"mid{i}")
        f = f"L{i}_{tag}.png"; rgba = np.dstack([bgr, np.clip(m * 255, 0, 255).astype(np.uint8)])
        if i == 0:
            # farthest layer is opaque: its own pixels over the clean plate, so nothing nearer is duplicated behind
            mm = np.clip(m, 0, 1)[..., None]; rgba = np.dstack([(bgr * mm + plate * (1 - mm)).astype(np.uint8), np.full((h, w), 255, np.uint8)])
        cv2.imwrite(os.path.join(a.outdir, f), rgba)
        lo, hi = float(max(qs[i], 0)), float(min(qs[i + 1], 1))
        layers.append({"file": f, "z": round(i / (n - 1), 3), "depth_range": [round(lo, 3), round(hi, 3)]}); names.append(f)
    if a.hero:
        cv2.imwrite(os.path.join(a.outdir, "hero.png"), np.dstack([bgr, np.clip(hm * 255, 0, 255).astype(np.uint8)]))
        layers.append({"file": "hero.png", "z": 1.0, "hero_box": [x0, y0, x1, y1]})
    layers.insert(0, {"file": "plate.png", "z": -0.1, "role": "clean background plate (holes filled)"})
    json.dump({"size": [w, h], "source": os.path.abspath(a.image), "layers": layers}, open(os.path.join(a.outdir, "layers.json"), "w"), indent=1)
    # preview strip
    th = 360; tiles = [cv2.resize(cv2.applyColorMap((d * 255).astype(np.uint8), cv2.COLORMAP_INFERNO), (int(w * th / h), th))]
    for m in masks: tiles.append(cv2.resize((m * 255).astype(np.uint8), (int(w * th / h), th))[..., None].repeat(3, 2))
    cv2.imwrite(os.path.join(a.outdir, "preview.jpg"), np.hstack(tiles))
    print(f"{n} depth layers{' + hero' if a.hero else ''} -> {a.outdir}")

if __name__ == "__main__":
    main()
