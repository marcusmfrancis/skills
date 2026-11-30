#!/usr/bin/env python3
"""Finishing pass: makes cutout, collage or generated footage feel photographed instead of pasted or plastic.

  finish.py IN.mp4 OUT.mp4 [--strength 1.0] [--overlay TEXTURE.(png|jpg|mp4)] [--overlay-opacity 0.35] [--no-grain]

  1. Wobble: two smooth, slowly evolving noise maps drive ffmpeg `displace`, so edges breathe slightly like
     heat haze. strength 1.0 = about 3 px at 1080 wide.
  2. Uneven blur: a soft copy is mixed back through a third noise map, so focus varies across the frame.
  3. Overlay (optional): a real texture (dust, paper, light leak) screened on top at low opacity.
  4. Grain: fine temporal grain.
Audio is copied untouched. Needs ffmpeg on PATH.
"""
import argparse, os, subprocess


def probe(f):
    out = subprocess.check_output(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                                   "stream=width,height,r_frame_rate", "-of", "csv=p=0", f]).decode().strip().split(",")
    w, h = int(out[0]), int(out[1])
    n, d = out[2].split("/")
    dur = float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                         "-of", "csv=p=0", f]).decode().strip())
    return w, h, float(n) / float(d), dur


def main():
    ap = argparse.ArgumentParser(description="Wobble, uneven blur, texture overlay and grain.")
    ap.add_argument("src"); ap.add_argument("out")
    ap.add_argument("--strength", type=float, default=1.0)
    ap.add_argument("--overlay"); ap.add_argument("--overlay-opacity", type=float, default=0.35)
    ap.add_argument("--no-grain", action="store_true")
    a = ap.parse_args()
    w, h, fps, dur = probe(a.src)
    amp = max(1.0, 3.0 * a.strength * w / 1080)      # wobble in px
    lw, lh = max(16, w // 8), max(16, h // 8)          # low-res map size, scaled up = smooth noise
    # smooth evolving "fractal" maps from layered sines; 128 = no displacement
    def nmap(ph, a_):
        return (f"128+{a_:.2f}*(0.6*sin(X/{lw/5:.2f}+T*1.1+{ph})*cos(Y/{lh/6:.2f}-T*0.8)"
                f"+0.4*sin((X+Y)/{(lw+lh)/9:.2f}+T*1.9+{ph*2}))")
    def src_map(expr, label):
        return (f"color=c=gray:s={lw}x{lh}:r={fps}:d={dur:.3f},format=gray,geq=lum='{expr}',"
                f"scale={w}:{h}:flags=bicubic,setsar=1[{label}]")
    fc = [
        src_map(nmap(0.0, amp), "xm"),
        src_map(nmap(1.7, amp), "ym"),
        src_map(f"clip(110+{70*min(a.strength,1.5):.1f}*sin(X/{lw/3:.2f}+T*0.6)*cos(Y/{lh/4:.2f}+T*0.45),0,255)", "bm"),
        "[0:v]setsar=1,format=yuv420p[v0]",
        "[v0][xm][ym]displace=edge=smear[d]",
        "[d]split[s1][s2]",
        f"[s2]gblur=sigma={1.6*a.strength:.2f}[bl]",
        "[s1][bl][bm]maskedmerge[mm]",
    ]
    last = "mm"
    inputs = ["-i", a.src]
    if a.overlay:
        if a.overlay.lower().endswith((".mp4", ".mov", ".webm")):
            inputs += ["-stream_loop", "-1", "-i", a.overlay]
        else:
            inputs += ["-loop", "1", "-i", a.overlay]
        fc.append(f"[1:v]scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},setsar=1,format=yuv420p[ov]")
        fc.append(f"[{last}][ov]blend=all_mode=screen:all_opacity={a.overlay_opacity}:shortest=1[ob]")
        last = "ob"
    if not a.no_grain:
        fc.append(f"[{last}]noise=alls={int(7*max(a.strength,0.5))}:allf=t[gr]")
        last = "gr"
    cmd = ["ffmpeg", "-v", "error", "-y", *inputs, "-filter_complex", ";".join(fc), "-map", f"[{last}]",
           "-map", "0:a?", "-c:v", "libx264", "-crf", "17", "-pix_fmt", "yuv420p", "-c:a", "copy", "-shortest",
           "-movflags", "+faststart", a.out]
    subprocess.check_call(cmd)
    print(a.out)


if __name__ == "__main__":
    main()
