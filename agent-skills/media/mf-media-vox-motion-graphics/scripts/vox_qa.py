#!/usr/bin/env python3
"""Final-video QA gate. Run it on the exported file, however it was made.

  vox_qa.py FINAL.mp4 [--size 1080x1920] [--reference REF.mp4] [--sheet OUT.jpg] [--min-cuts 0.5] [--max-hold 2.5]

Measures and FAILS on:
  * format          --size (default 1080x1920, 9:16; "any" skips the check), 24-60 fps, audio present
  * dead frames     any stretch >= 0.27 s with ~zero frame-to-frame change (nothing moves)
  * long holds      shots held longer than --max-hold s without a cut (off unless set)
  * cut cadence     cuts per second >= --min-cuts (scene-change detection; off unless set)
  * motion energy   mean frame-to-frame change: too low = static, too high = noise/flicker
  * loudness        integrated LUFS between -16 and -9 (about -14 for voice-led pieces), true peak < -0.5 dBFS
  * silence         audio present on every second (the bed never drops out by accident)
--reference compares the same numbers with a reference video and prints the gap (pace, motion, loudness).
--sheet writes a review sheet: one frame per second with typical short-video UI zones shaded (top 12%, bottom 22%,
right 14%), so framing and caption placement can be checked by eye. Needs Python 3, numpy, Pillow, ffmpeg.
"""
import argparse, json, re, shutil, subprocess, sys
import numpy as np
from PIL import Image, ImageDraw

FF = shutil.which("ffmpeg") or "ffmpeg"; FP = shutil.which("ffprobe") or "ffprobe"


def probe(p):
    j = json.loads(subprocess.check_output([FP, "-v", "error", "-show_entries", "stream=codec_type,width,height,r_frame_rate:format=duration",
                                            "-of", "json", p]))
    v = next(s for s in j["streams"] if s["codec_type"] == "video"); a = any(s["codec_type"] == "audio" for s in j["streams"])
    n, d = v["r_frame_rate"].split("/")
    return int(v["width"]), int(v["height"]), float(n) / float(d), float(j["format"]["duration"]), a


def motion(p, fps):
    raw = subprocess.run([FF, "-v", "error", "-i", p, "-vf", f"fps={fps},scale=72:128,format=gray", "-f", "rawvideo", "-"],
                         capture_output=True, check=True).stdout
    fr = np.frombuffer(raw, np.uint8).reshape(-1, 128, 72).astype(np.float32)
    return np.abs(np.diff(fr, axis=0)).mean(axis=(1, 2))


def cuts(p):
    out = subprocess.run([FF, "-v", "info", "-i", p, "-vf", "select='gt(scene,0.32)',showinfo", "-f", "null", "-"],
                         capture_output=True, text=True).stderr
    return [float(m) for m in re.findall(r"pts_time:([\d.]+)", out)]


def loud(p):
    out = subprocess.run([FF, "-v", "info", "-i", p, "-af", "ebur128=peak=true", "-f", "null", "-"], capture_output=True, text=True).stderr
    I = re.findall(r"I:\s+(-?[\d.]+) LUFS", out); TP = re.findall(r"Peak:\s+(-?[\d.]+) dBFS", out)
    return (float(I[-1]) if I else None), (float(TP[-1]) if TP else None)


def silence(p, dur):
    out = subprocess.run([FF, "-v", "info", "-i", p, "-af", "silencedetect=n=-45dB:d=0.8", "-f", "null", "-"], capture_output=True, text=True).stderr
    return [(float(a), float(b)) for a, b in zip(re.findall(r"silence_start: ([\d.]+)", out), re.findall(r"silence_end: ([\d.]+)", out))]


def stats(p):
    W, H, fps, dur, has_a = probe(p); m = motion(p, 30)
    c = cuts(p); bounds = [0] + c + [dur]; holds = np.diff(bounds)
    I, TP = loud(p) if has_a else (None, None)
    dead = []; run = 0
    for i, v in enumerate(m):
        run = run + 1 if v < 0.12 else 0
        if run == 8:
            dead.append(round((i + 1) / 30, 2))
    return dict(W=W, H=H, fps=fps, dur=dur, audio=has_a, motion=float(m.mean()), motion_p10=float(np.percentile(m, 10)),
                cuts=len(c), cps=len(c) / dur, max_hold=float(holds.max()), dead=dead, I=I, TP=TP,
                silences=silence(p, dur) if has_a else [])


def sheet(p, out, dur):
    n = max(1, int(dur)); cols = min(8, n); rows = (n + cols - 1) // cols; tw, th = 180, 320
    im = Image.new("RGB", (cols * tw, rows * th), (16, 16, 20)); d = ImageDraw.Draw(im, "RGBA")
    for i in range(n):
        raw = subprocess.run([FF, "-v", "error", "-ss", str(i + 0.5), "-i", p, "-frames:v", "1", "-vf", f"scale={tw}:{th}", "-f", "rawvideo",
                              "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
        if len(raw) < tw * th * 3:
            continue
        x, y = (i % cols) * tw, (i // cols) * th
        im.paste(Image.frombytes("RGB", (tw, th), raw), (x, y))
        d.rectangle((x, y, x + tw, y + th * 0.12), fill=(255, 40, 40, 70))
        d.rectangle((x, y + th * 0.78, x + tw, y + th), fill=(255, 40, 40, 70))
        d.rectangle((x + tw * 0.86, y, x + tw, y + th), fill=(255, 40, 40, 50))
        d.text((x + 4, y + 4), f"{i + 0.5:.1f}s", fill=(255, 255, 255, 255))
    im.save(out)


def main():
    ap = argparse.ArgumentParser(description="Final-video QA gate."); ap.add_argument("video"); ap.add_argument("--reference"); ap.add_argument("--sheet")
    ap.add_argument("--size", default="1080x1920", help="expected WxH, or any")
    ap.add_argument("--min-cuts", type=float, default=0.0); ap.add_argument("--max-hold", type=float, default=0.0)
    a = ap.parse_args(); s = stats(a.video); fails = []
    if a.size != "any":
        ew, eh = (int(v) for v in a.size.lower().split("x"))
        if (s["W"], s["H"]) != (ew, eh): fails.append(f"format {s['W']}x{s['H']} (expected {a.size})")
    if not 23.9 <= s["fps"] <= 60: fails.append(f"fps {s['fps']:.2f} (expected 24-60)")
    if not s["audio"]: fails.append("no audio track")
    if s["dead"]: fails.append(f"dead frames (nothing moves for 0.27 s) ending at {s['dead'][:6]}")
    if a.max_hold and s["max_hold"] > a.max_hold: fails.append(f"a shot holds {s['max_hold']:.1f}s > {a.max_hold}s")
    if a.min_cuts and s["cps"] < a.min_cuts: fails.append(f"{s['cps']:.2f} cuts/s < {a.min_cuts}")
    if s["motion"] < 1.0: fails.append(f"motion energy {s['motion']:.2f} too low (static)")
    if s["motion"] > 18: fails.append(f"motion energy {s['motion']:.2f} very high (flicker/noise?)")
    if s["I"] is not None and not -16 <= s["I"] <= -9: fails.append(f"loudness {s['I']} LUFS outside -16..-9")
    if s["TP"] is not None and s["TP"] > -0.5: fails.append(f"true peak {s['TP']} dBFS > -0.5")
    long_sil = [x for x in s["silences"] if x[1] - x[0] > 1.2]
    if long_sil: fails.append(f"audio drops out: {long_sil[:4]}")
    print(f"{a.video}\n  {s['W']}x{s['H']} {s['fps']:.2f}fps {s['dur']:.1f}s audio={s['audio']}  motion {s['motion']:.2f} (p10 {s['motion_p10']:.2f})"
          f"  cuts {s['cuts']} ({s['cps']:.2f}/s, longest hold {s['max_hold']:.1f}s)  loudness {s['I']} LUFS tp {s['TP']}")
    if a.reference:
        r = stats(a.reference)
        print(f"  reference: motion {r['motion']:.2f}  cuts/s {r['cps']:.2f}  longest hold {r['max_hold']:.1f}s  loudness {r['I']}")
        print(f"  gap: motion x{s['motion'] / max(r['motion'], 1e-3):.2f}  pace x{s['cps'] / max(r['cps'], 1e-3):.2f}")
    if a.sheet:
        sheet(a.video, a.sheet, s["dur"]); print("  sheet:", a.sheet)
    for f in fails:
        print("  FAIL " + f)
    print("  QA " + ("PASSED" if not fails else "FAILED"))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
