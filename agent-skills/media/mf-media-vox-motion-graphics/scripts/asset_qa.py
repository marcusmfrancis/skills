#!/usr/bin/env python3
"""Asset QA + shortlist sheet. Run every candidate image through this before it goes into a build.

  asset_qa.py IMG [IMG ...] [--target-w 600] [--cutout] [--allow-soft] [--sheet OUT.jpg]

Per image it measures, and FAILS on:
  * resolution     native pixels must cover the size it will be shown at x1.5 (no soft upscales)  --target-w
  * sharpness      Laplacian variance on the luminance (soft, mushy or heavily compressed images score low)
  * JPEG blocking  8x8 block-edge energy vs. in-block energy (re-saved or thumbnail-grade files)
  * watermark      bright/dark low-saturation strokes concentrated in a corner band (a heuristic, not proof)
  * cutout edge    (--cutout) alpha must exist and edges must be clean (no grey halo or leftover fringe)
and prints a ranked table. --sheet writes a contact sheet with each candidate's scores, so the pick is made by eye
from the shortlist that passed. Passing QA says nothing about rights: see references/sourcing.md.
Needs Python 3, numpy, Pillow.
"""
import argparse, os, sys
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont


def lap_var(g):
    k = np.array([[0, 1, 0], [1, -4, 1], [0, 1, 0]], np.float32)
    from numpy.lib.stride_tricks import sliding_window_view
    w = sliding_window_view(g, (3, 3))
    return float((w * k).sum(axis=(-1, -2)).var())


def blockiness(g):
    h, w = g.shape; h8, w8 = h - h % 8, w - w % 8; g = g[:h8, :w8]
    dx = np.abs(np.diff(g, axis=1)); edge = dx[:, 7::8].mean(); inner = np.delete(dx, np.s_[7::8], axis=1).mean()
    return float(edge / (inner + 1e-3))


def watermark_score(rgb):
    a = rgb.astype(np.float32) / 255; h, w = a.shape[:2]
    sat = a.max(2) - a.min(2); lum = a.mean(2)
    strokes = (sat < 0.08) & ((lum > 0.85) | (lum < 0.12))
    edges = np.abs(np.diff(lum, axis=1))[:, :] > 0.25
    e = np.zeros_like(strokes); e[:, 1:] = edges
    m = strokes & e
    bands = [m[: h // 6], m[-h // 6:], m[:, : w // 6], m[:, -w // 6:]]
    centre = m[h // 3: 2 * h // 3, w // 3: 2 * w // 3].mean() + 1e-4
    return float(max(b.mean() for b in bands) / centre) if m.mean() > 0.002 else 0.0


def halo(img):
    if img.mode != "RGBA":
        return None
    a = np.asarray(img.getchannel("A"), np.float32) / 255
    if a.min() > 0.99:
        return 99.0  # no transparency at all
    edge = (a > 0.05) & (a < 0.95)
    if edge.sum() < 50:
        return 0.0
    rgb = np.asarray(img.convert("RGB"), np.float32) / 255
    inner = rgb[a > 0.98].mean(axis=0) if (a > 0.98).any() else rgb.mean(axis=(0, 1))
    return float(np.abs(rgb[edge] - inner).mean() * edge.mean() * 100)


def main():
    ap = argparse.ArgumentParser(description="Gate candidate images: size, sharpness, JPEG damage, watermark, cutout halo."); ap.add_argument("imgs", nargs="+")
    ap.add_argument("--target-w", type=int, default=600, help="px width the asset will occupy on a 1080-wide frame")
    ap.add_argument("--cutout", action="store_true"); ap.add_argument("--sheet")
    ap.add_argument("--allow-soft", action="store_true", help="intentionally smooth plates (gradient skies, bokeh)")
    a = ap.parse_args(); rows = []
    for p in a.imgs:
        try:
            im = Image.open(p)
        except Exception as e:
            rows.append((p, None, [f"unreadable {e}"])); continue
        im.load(); fails = []
        W, H = im.size
        if W < a.target_w * 1.5:
            fails.append(f"too small: {W}px wide for {a.target_w}px on screen (needs {int(a.target_w*1.5)}+)")
        g = np.asarray(im.convert("L").resize((min(W, 1200), int(H * min(W, 1200) / W))), np.float32)
        sharp = lap_var(g); blk = blockiness(g)
        wm = watermark_score(np.asarray(im.convert("RGB").resize((min(W, 900), int(H * min(W, 900) / W)))))
        if sharp < 60 and not a.allow_soft: fails.append(f"soft (sharpness {sharp:.0f} < 60)")
        if blk > 1.6: fails.append(f"JPEG blocking {blk:.2f} > 1.6")
        if wm > 6: fails.append(f"possible watermark (score {wm:.1f})")
        hl = halo(im) if a.cutout else None
        if a.cutout:
            if hl is None or hl >= 99: fails.append("no alpha: not a cutout")
            elif hl > 1.2: fails.append(f"edge halo {hl:.2f} > 1.2 (re-matte)")
        score = min(10, sharp / 40) + (0 if blk > 1.6 else 2) + min(3, W / (a.target_w * 1.5))
        rows.append((p, dict(W=W, H=H, sharp=sharp, blk=blk, wm=wm, halo=hl, score=score), fails))
    rows.sort(key=lambda r: -(r[1]["score"] if r[1] else -1))
    bad = 0
    for p, m, f in rows:
        tag = "PASS" if not f else "FAIL"; bad += bool(f)
        info = f"{m['W']}x{m['H']} sharp {m['sharp']:.0f} jpeg {m['blk']:.2f} wm {m['wm']:.1f}" + (f" halo {m['halo']:.2f}" if m and m['halo'] is not None else "") if m else ""
        print(f"{tag} {os.path.basename(p)[:48]:48s} {info}" + ("" if not f else "  <- " + "; ".join(f)))
    if a.sheet:
        n = len(rows); cols = min(5, n); rws = (n + cols - 1) // cols; cw, ch = 300, 380
        sheet = Image.new("RGB", (cols * cw, rws * ch), (24, 22, 28)); d = ImageDraw.Draw(sheet)
        f = ImageFont.load_default()
        for cand in ("DejaVuSansMono.ttf", "/System/Library/Fonts/Menlo.ttc", "consola.ttf"):
            try: f = ImageFont.truetype(cand, 13); break
            except Exception: pass
        for i, (p, m, fl) in enumerate(rows):
            x, y = (i % cols) * cw, (i // cols) * ch
            try:
                t = Image.open(p).convert("RGBA"); t.thumbnail((cw - 20, ch - 90))
                bg = Image.new("RGBA", t.size, (90, 90, 96, 255)); bg.alpha_composite(t); sheet.paste(bg.convert("RGB"), (x + 10, y + 10))
            except Exception:
                pass
            d.text((x + 10, y + ch - 76), os.path.basename(p)[:36], font=f, fill=(230, 230, 236))
            d.text((x + 10, y + ch - 58), ("PASS" if not fl else "FAIL: " + fl[0])[:40], font=f, fill=(120, 230, 140) if not fl else (250, 110, 110))
            if m: d.text((x + 10, y + ch - 40), f"{m['W']}px  sharp {m['sharp']:.0f}  score {m['score']:.1f}", font=f, fill=(200, 200, 210))
        sheet.save(a.sheet); print(a.sheet)
    sys.exit(1 if bad == len(rows) else 0)


if __name__ == "__main__":
    main()
