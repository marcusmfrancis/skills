#!/usr/bin/env python3
"""Background removal for the speaker (video) and for graphics (stills).

  cutout.py video IN.mp4 OUTDIR [--backend auto|vision|rembg] [--model u2net_human_seg] [--ss 0 --t 0]
                  [--size WxH] [--fps N] [--smooth 3] [--choke 1] [--feather 1.2] [--work 768]
  cutout.py image IN.jpg [IN2 ...] --out DIR [--model isnet-general-use] [--trim] [--choke 1]

video   Cuts the person out of talking-head footage. Writes OUTDIR/:
          src.mp4     the normalised source (rotation applied, trimmed, optional size/fps), audio kept
          matte.mp4   the refined matte (white = person)
          fg.mov      the person on transparency, ProRes 4444 with alpha (drop it into scene3d.py --speaker)
          preview.jpg one frame of the cutout over a checkerboard
        Backends: "vision" = Apple Vision person segmentation (macOS 12+ with swiftc; compiles person_matte.swift
        once into a cache folder). "rembg" = rembg on every frame (any OS; pip install "rembg[cpu]", or rembg[gpu]).
        "auto" picks vision on a Mac with swiftc, otherwise rembg. The matte is smoothed over --smooth frames,
        choked by --choke px and feathered by --feather px to hide edge fringe.
image   Cuts the subject out of each still with rembg and writes DIR/<name>.png (RGBA). --trim crops to the subject.

Model weights carry their own licences, separate from rembg's MIT licence. The defaults here are permissive
(u2net_human_seg and isnet-general-use: Apache-2.0; birefnet-portrait / birefnet-general: MIT). rembg's own default
(bria-rmbg) needs a paid agreement for commercial use, so this script always names a model. Weights download on
first use. Needs Python 3 and ffmpeg; numpy + opencv-python for previews and the rembg path.
"""
import argparse, json, os, shutil, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))


def run(cmd, **kw):
    return subprocess.run(cmd, check=True, **kw)


def probe(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height,r_frame_rate",
                          "-of", "json", path], capture_output=True, text=True, check=True).stdout
    st = json.loads(out)["streams"][0]; n, d = st["r_frame_rate"].split("/")
    return int(st["width"]), int(st["height"]), float(n) / float(d)


def has_audio(path):
    return bool(subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=index", "-of", "csv=p=0", path],
                               capture_output=True, text=True).stdout.strip())


def cache_dir():
    base = os.environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache")
    d = os.path.join(base, "vox-motion-graphics"); os.makedirs(d, exist_ok=True); return d


def vision_binary():
    swift = os.path.join(HERE, "person_matte.swift"); exe = os.path.join(cache_dir(), "person_matte")
    if not os.path.exists(exe) or os.path.getmtime(exe) < os.path.getmtime(swift):
        print("compiling person_matte.swift (once)", flush=True)
        for cc in (["xcrun", "swiftc"], ["swiftc"]):                 # Xcode / Command Line Tools first, then PATH
            if not shutil.which(cc[0]): continue
            if subprocess.run(cc + ["-O", swift, "-o", exe]).returncode == 0: return exe
        raise RuntimeError("could not compile person_matte.swift (install Xcode Command Line Tools: xcode-select --install)")
    return exe


def normalise(a, out):
    vf = []
    if a.size:
        W, H = (int(v) for v in a.size.lower().split("x"))
        vf.append(f"scale={W}:{H}:force_original_aspect_ratio=increase:flags=lanczos,crop={W}:{H}")
    else:
        vf.append("scale=trunc(iw/2)*2:trunc(ih/2)*2")              # x264 needs even sizes
    if a.fps: vf.append(f"fps={a.fps}")
    vf.append("setsar=1")
    cmd = ["ffmpeg", "-v", "error", "-y"] + (["-ss", str(a.ss)] if a.ss else []) + ["-i", a.input] + (["-t", str(a.t)] if a.t else [])
    cmd += ["-vf", ",".join(vf), "-c:v", "libx264", "-crf", "12", "-preset", "medium", "-pix_fmt", "yuv420p"]
    cmd += (["-c:a", "aac", "-b:a", "256k"] if has_audio(a.input) else ["-an"]) + ["-movflags", "+faststart", out]
    run(cmd)


def matte_vision(src, raw, W, H, fps):
    exe = vision_binary()
    p1 = subprocess.Popen([exe, src], stdout=subprocess.PIPE)
    p2 = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "gray", "-s", f"{W}x{H}", "-r", f"{fps:.6g}", "-i", "-",
                           "-c:v", "libx264", "-crf", "6", "-pix_fmt", "yuv420p", raw], stdin=p1.stdout)
    p1.stdout.close(); p2.wait(); p1.wait()
    if p1.returncode or p2.returncode: raise SystemExit("vision matte failed")


def matte_rembg(src, raw, W, H, fps, model, work):
    try:
        import numpy as np, cv2
        from rembg import new_session, remove
        from PIL import Image
    except ImportError:
        raise SystemExit('rembg backend needs: pip install "rembg[cpu]" opencv-python numpy pillow')
    sess = new_session(model); s = min(1.0, work / max(W, H))
    dec = subprocess.Popen(["ffmpeg", "-v", "error", "-i", src, "-f", "rawvideo", "-pix_fmt", "bgr24", "-"], stdout=subprocess.PIPE)
    enc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "gray", "-s", f"{W}x{H}", "-r", f"{fps:.6g}", "-i", "-",
                            "-c:v", "libx264", "-crf", "6", "-pix_fmt", "yuv420p", raw], stdin=subprocess.PIPE)
    n = 0; size = W * H * 3
    while True:
        buf = dec.stdout.read(size)
        if len(buf) < size: break
        f = np.frombuffer(buf, np.uint8).reshape(H, W, 3)
        small = cv2.resize(f, (max(2, int(W * s)), max(2, int(H * s))), interpolation=cv2.INTER_AREA)
        m = remove(Image.fromarray(cv2.cvtColor(small, cv2.COLOR_BGR2RGB)), session=sess, only_mask=True)
        m = cv2.resize(np.asarray(m, np.uint8), (W, H), interpolation=cv2.INTER_CUBIC)
        enc.stdin.write(m.tobytes()); n += 1
        if n % 30 == 0: print(f"  matte {n} frames", flush=True)
    enc.stdin.close(); enc.wait(); dec.wait()
    if n == 0: raise SystemExit("no frames decoded")


def refine_and_merge(src, raw, outdir, a):
    ref = ["format=gray"]
    if a.smooth > 1: ref.append(f"tmix=frames={a.smooth}")
    ref += ["erosion"] * max(0, a.choke)
    if a.feather > 0: ref.append(f"gblur=sigma={a.feather}")
    fc = f"[1:v]{','.join(ref)},split[m1][m2];[0:v]format=rgba[s];[s][m1]alphamerge,format=yuva444p10le[fg]"
    run(["ffmpeg", "-v", "error", "-y", "-i", src, "-i", raw, "-filter_complex", fc,
         "-map", "[fg]", "-c:v", "prores_ks", "-profile:v", "4444", "-pix_fmt", "yuva444p10le", os.path.join(outdir, "fg.mov"),
         "-map", "[m2]", "-c:v", "libx264", "-crf", "10", "-pix_fmt", "yuv420p", os.path.join(outdir, "matte.mp4")])


def preview(fg, out, W, H):
    try:
        import numpy as np, cv2
    except ImportError:
        return None
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", fg, "-vf", "select=eq(n\\,0)", "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "bgra", "-"],
                         capture_output=True).stdout
    if len(raw) < W * H * 4: return None
    f = np.frombuffer(raw[:W * H * 4], np.uint8).reshape(H, W, 4).astype(np.float32)
    chk = (((np.indices((H, W)).sum(0) // 24) % 2) * 60 + 140).astype(np.float32)[..., None].repeat(3, 2)
    al = f[..., 3:4] / 255; comp = f[..., :3] * al + chk * (1 - al)
    s = 540 / max(W, H); cv2.imwrite(out, cv2.resize(comp.astype(np.uint8), (int(W * s), int(H * s))), [cv2.IMWRITE_JPEG_QUALITY, 88])
    return out


def video(a):
    os.makedirs(a.outdir, exist_ok=True); src = os.path.join(a.outdir, "src.mp4")
    print("normalising source", flush=True); normalise(a, src); W, H, fps = probe(src)
    backend = a.backend
    if backend == "auto": backend = "vision" if (sys.platform == "darwin" and (shutil.which("xcrun") or shutil.which("swiftc"))) else "rembg"
    with tempfile.TemporaryDirectory() as tmp:
        raw = os.path.join(tmp, "matte_raw.mp4")
        print(f"matting with {backend} ({W}x{H} @ {fps:.3g} fps)", flush=True)
        if backend == "vision":
            try: matte_vision(src, raw, W, H, fps)
            except (RuntimeError, SystemExit) as e:
                if a.backend != "auto": raise
                print(f"vision unavailable ({e}); falling back to rembg", flush=True); backend = "rembg"
        if backend == "rembg": matte_rembg(src, raw, W, H, fps, a.model, a.work)
        refine_and_merge(src, raw, a.outdir, a)
    pv = preview(os.path.join(a.outdir, "fg.mov"), os.path.join(a.outdir, "preview.jpg"), W, H)
    print(json.dumps({"backend": backend, "src": src, "fg": os.path.join(a.outdir, "fg.mov"), "matte": os.path.join(a.outdir, "matte.mp4"),
                      "preview": pv, "size": [W, H], "fps": round(fps, 3)}))


def image(a):
    try:
        import numpy as np, cv2
        from rembg import new_session, remove
        from PIL import Image
    except ImportError:
        raise SystemExit('image cutouts need: pip install "rembg[cpu]" opencv-python numpy pillow')
    os.makedirs(a.out, exist_ok=True); sess = new_session(a.model); done = []
    for p in a.inputs:
        im = Image.open(p).convert("RGB"); rgba = np.asarray(remove(im, session=sess)).copy()
        al = rgba[..., 3]
        if a.choke > 0:                                              # pull the edge in a touch and soften it: no grey halo
            al = cv2.erode(al, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * a.choke + 1, 2 * a.choke + 1)))
            al = cv2.GaussianBlur(al, (0, 0), 0.8)
        rgba[..., 3] = al
        if a.trim and (al > 8).any():
            ys, xs = np.nonzero(al > 8); pad = 8
            rgba = rgba[max(0, ys.min() - pad):ys.max() + pad + 1, max(0, xs.min() - pad):xs.max() + pad + 1]
        out = os.path.join(a.out, os.path.splitext(os.path.basename(p))[0] + ".png")
        Image.fromarray(rgba, "RGBA").save(out); done.append(out); print(out, flush=True)
    print(json.dumps({"model": a.model, "outputs": done}))


def main():
    ap = argparse.ArgumentParser(description="Cut the speaker out of video, or subjects out of stills.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    v = sub.add_parser("video", help="person matte for talking-head footage -> fg.mov (alpha)")
    v.add_argument("input"); v.add_argument("outdir")
    v.add_argument("--backend", default="auto", choices=["auto", "vision", "rembg"])
    v.add_argument("--model", default="u2net_human_seg", help="rembg model for the rembg backend (birefnet-portrait for hair detail)")
    v.add_argument("--ss", type=float, default=0); v.add_argument("--t", type=float, default=0)
    v.add_argument("--size", help="WxH output size (cover + crop), e.g. 1080x1920"); v.add_argument("--fps", type=float)
    v.add_argument("--smooth", type=int, default=3, help="temporal smoothing in frames (1 = off)")
    v.add_argument("--choke", type=int, default=1, help="px to erode the matte edge"); v.add_argument("--feather", type=float, default=1.2)
    v.add_argument("--work", type=int, default=768, help="rembg working size (long side, px)")
    i = sub.add_parser("image", help="cut subjects out of stills -> RGBA PNGs")
    i.add_argument("inputs", nargs="+"); i.add_argument("--out", required=True)
    i.add_argument("--model", default="isnet-general-use", help="rembg model (u2net_human_seg / birefnet-portrait for people)")
    i.add_argument("--trim", action="store_true"); i.add_argument("--choke", type=int, default=1)
    a = ap.parse_args(); video(a) if a.cmd == "video" else image(a)


if __name__ == "__main__":
    main()
