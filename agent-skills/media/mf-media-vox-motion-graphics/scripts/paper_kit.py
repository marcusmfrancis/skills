#!/usr/bin/env python3
"""Paper kit: prepare paper and texture layers so stacked collage layers stop looking flat and digital.

  paper_kit.py paper    IN.png OUT.png [--tint "#d7d6ca"] [--layer 0]    tint a paper scan; highlights go off-white
  paper_kit.py texture  IN.png OUT.png --kind grain|halftone|soft|crumple [--seed 1]   one texture per layer
  paper_kit.py halftone IN.png OUT.png [--cell 7]                       colour halftone screen on its own
  paper_kit.py plate    OUT.png [--size 1080x1920] [--tint "#e9e3d6"] [--seed 1]   placeholder paper plate

paper     Push the paper's highlights slightly off-white toward the tint (warm cream, never pure white); shadows,
          fibres and ink are kept. With several paper layers, raise --layer (0, 1, 2...) so each is a touch warmer
          and darker and the stack separates in depth.
texture   Give each layer a DIFFERENT texture (grain on one, halftone on another, blur + noise on a third, crumple
          behind), so the stack does not share one uniform finish.
halftone  Screen at the final display size (scale first, then screen), or the dots come out coarse.
plate     A procedural off-white paper (mottling, fibres, grain) for drafts when no real scan is at hand. A real
          paper scan or a CC0 texture looks better; swap it in before the final render.
Needs Python 3, numpy, Pillow.
"""
import argparse, math
import numpy as np
from PIL import Image, ImageFilter

OFFWHITE = (215, 214, 202)


def hexrgb(h):
    h = h.lstrip("#"); return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def paper(img, tint=OFFWHITE, layer=0):
    """Cap the paper's highlights at the tint; each extra layer is a touch warmer/darker so stacked papers separate."""
    a = np.asarray(img.convert("RGBA"), np.float32)
    t = np.array(tint, np.float32) * (1 - 0.03 * layer) + np.array([3, 1, -3]) * layer
    lum = (a[..., :3].mean(2, keepdims=True) / 255)
    w = np.clip((lum - 0.45) / 0.55, 0, 1) ** 1.5                     # 0 in shadows/ink, 1 in the brightest paper
    target = a[..., :3] * (t / 255)                                    # multiply-tint keeps the texture
    a[..., :3] = a[..., :3] * (1 - w) + np.minimum(target, t) * w      # highlights capped at the off-white tint
    return Image.fromarray(a.clip(0, 255).astype(np.uint8), "RGBA")


def halftone(img, cell=7, angle_deg=(15, 75, 0)):
    """Colour halftone: one rotated dot screen per channel, dot area = channel darkness."""
    im = img.convert("RGBA"); W, H = im.size; a = np.asarray(im, np.float32) / 255
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32); out = np.ones((H, W, 3), np.float32)
    for c, ang in enumerate(angle_deg):
        th = math.radians(ang); u = (xx * math.cos(th) + yy * math.sin(th)) / cell; v = (-xx * math.sin(th) + yy * math.cos(th)) / cell
        du, dv = u - np.round(u), v - np.round(v); dist = np.sqrt(du ** 2 + dv ** 2)               # 0 at dot centre .. 0.707
        ink = 1 - a[..., c]
        r = np.sqrt(np.clip(ink, 0, 1) / math.pi) * 1.0
        out[..., c] = np.clip((dist - r) / 0.08 + 0.5, 0, 1)                                       # anti-aliased dot edge
    mix = 0.55
    rgb = a[..., :3] * (1 - mix) + out * mix
    res = np.dstack([rgb, a[..., 3:]])
    return Image.fromarray((res * 255).clip(0, 255).astype(np.uint8), "RGBA")


def texture(img, kind, seed=1):
    im = img.convert("RGBA"); W, H = im.size; rng = np.random.default_rng(seed); a = np.asarray(im, np.float32)
    if kind == "grain":
        g = rng.normal(0, 13, (H, W, 1)); a[..., :3] = a[..., :3] + g
    elif kind == "halftone":
        return halftone(im, cell=max(5, W // 160))
    elif kind == "soft":       # a little blur plus noise
        b = np.asarray(im.filter(ImageFilter.GaussianBlur(max(1.5, W / 700))), np.float32)
        a[..., :3] = b[..., :3] + rng.normal(0, 9, (H, W, 1))
    elif kind == "crumple":    # crumpled-paper shading multiplied in
        n = rng.normal(0, 1, (H // 24 + 2, W // 24 + 2)).astype(np.float32)
        sh = np.asarray(Image.fromarray(((n * 40) + 128).clip(0, 255).astype(np.uint8)).resize((W, H), Image.BICUBIC)
                        .filter(ImageFilter.FIND_EDGES).filter(ImageFilter.GaussianBlur(2)), np.float32)
        a[..., :3] = a[..., :3] * (1 - sh[..., None] / 255 * 0.35)
    else:
        raise SystemExit(f"unknown texture kind {kind}")
    return Image.fromarray(a.clip(0, 255).astype(np.uint8), "RGBA")


def plate(size, tint=(233, 227, 214), seed=1):
    """Procedural paper: low-frequency mottling, short fibres, fine grain. A stand-in for a real scan."""
    W, H = size; rng = np.random.default_rng(seed)
    def noise(scale, amp):
        n = rng.normal(0, 1, (max(2, H // scale), max(2, W // scale))).astype(np.float32)
        return np.asarray(Image.fromarray(n).resize((W, H), Image.BICUBIC), np.float32) * amp
    lum = noise(90, 6) + noise(24, 3) + rng.normal(0, 2.5, (H, W)).astype(np.float32)
    fib = np.zeros((H, W), np.float32)
    for _ in range(int(W * H / 2500)):                                  # short, faint fibres
        x, y = rng.uniform(0, W), rng.uniform(0, H); ang = rng.uniform(0, math.pi); ln = rng.uniform(4, 18)
        for s in np.linspace(0, ln, int(ln)):
            xi, yi = int(x + s * math.cos(ang)), int(y + s * math.sin(ang))
            if 0 <= xi < W and 0 <= yi < H: fib[yi, xi] -= rng.uniform(4, 10)
    fib8 = Image.fromarray((128 + fib).clip(0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(0.6))
    fib = np.asarray(fib8, np.float32) - 128
    rgb = np.array(tint, np.float32)[None, None, :] + (lum + fib)[..., None]
    return Image.fromarray(rgb.clip(0, 255).astype(np.uint8), "RGB")


def main():
    ap = argparse.ArgumentParser(description="Paper and texture layers for collage motion graphics.")
    ap.add_argument("op", choices=["paper", "texture", "halftone", "plate"])
    ap.add_argument("src", help="input image (for plate: the output path)"); ap.add_argument("out", nargs="?")
    ap.add_argument("--tint"); ap.add_argument("--layer", type=int, default=0)
    ap.add_argument("--kind", default="grain"); ap.add_argument("--cell", type=int, default=7); ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--size", default="1080x1920")
    a = ap.parse_args()
    if a.op == "plate":
        out = a.out or a.src
        plate(tuple(int(v) for v in a.size.split("x")), hexrgb(a.tint) if a.tint else (233, 227, 214), a.seed).save(out); print(out); return
    if not a.out: raise SystemExit("give IN and OUT paths")
    img = Image.open(a.src)
    if a.op == "paper": paper(img, hexrgb(a.tint) if a.tint else OFFWHITE, a.layer).save(a.out)
    elif a.op == "texture": texture(img, a.kind, a.seed).save(a.out)
    else: halftone(img, a.cell).save(a.out)
    print(a.out)


if __name__ == "__main__":
    main()
