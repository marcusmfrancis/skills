#!/usr/bin/env python3
"""Sauce: one last adjustment pass over the whole picture that makes simple motion graphics feel handmade:
chromatic aberration -> stepped time (12 fps look) -> small exposure lift -> film grain.

  vox_sauce.py IN.mp4 OUT.mp4 [--fps 12] [--ca 2] [--exposure 0.05] [--grain 6] [--no-posterize]

  --ca        chromatic aberration in px at 1080 wide: red shifted one way, blue the other (keep it subtle: 1-3)
  --fps       stepped-time rate; motion steps at this rate while the file keeps its native fps
  --exposure  small lift in stops
  --grain     film grain strength
Audio is copied. For live-action footage (the speaker) use --no-posterize: stepped time reads as stutter on real
motion. Run it before captions, so captions stay sharp. Needs ffmpeg on PATH.
"""
import argparse, os, subprocess


def main():
    ap = argparse.ArgumentParser(description="Chromatic aberration, stepped time, exposure and grain.")
    ap.add_argument("src"); ap.add_argument("out")
    ap.add_argument("--fps", type=float, default=12); ap.add_argument("--ca", type=float, default=2)
    ap.add_argument("--exposure", type=float, default=0.05); ap.add_argument("--grain", type=int, default=6)
    ap.add_argument("--no-posterize", action="store_true")
    a = ap.parse_args()
    w, fr = subprocess.check_output(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                                     "stream=width,r_frame_rate", "-of", "csv=p=0", a.src]).decode().strip().split(",")
    w = int(w); num, den = fr.split("/"); native = float(num) / float(den)
    s = max(1, round(a.ca * w / 1080))
    chain = []
    if not a.no_posterize and a.fps < native:
        chain.append(f"fps={a.fps},fps={native:.6g}")          # stepped time: step at 12, keep native timing
    chain.append(f"rgbashift=rh=-{s}:bh={s}:edge=smear")        # chromatic aberration (red left, blue right)
    if a.exposure:
        chain += ["format=gbrpf32le", f"exposure=exposure={a.exposure}"]
    chain.append("format=yuv420p")
    if a.grain:
        chain.append(f"noise=alls={a.grain}:allf=t")
    subprocess.check_call(["ffmpeg", "-v", "error", "-y", "-i", a.src, "-vf", ",".join(chain), "-map", "0:v", "-map", "0:a?",
                           "-c:v", "libx264", "-crf", "17", "-pix_fmt", "yuv420p", "-c:a", "copy", "-movflags", "+faststart", a.out])
    print(a.out)


if __name__ == "__main__":
    main()
