#!/usr/bin/env python3
"""Export: burn captions, mix voice + SFX + music, normalise loudness, write the final MP4.

  export.py PICTURE.mp4 OUT.mp4 [--voice SPEAKER.mp4|VO.wav] [--fx fx.wav] [--music BED.wav --music-db -20]
            [--words WORDS.json | --text "the spoken line"] [--font FONT.ttf] [--max-words 3]
            [--caption-y 0.66] [--caption-size 0.075] [--no-upper] [--lufs -14]

  PICTURE   the finished picture (scene3d.py render, after finish.py / vox_sauce.py). Its own audio is ignored.
  --voice   the speaker's audio: the original clip or cutout.py's src.mp4 (its audio stream), or a voiceover file.
  --fx      the SFX track from sfx_spot.py. --music an optional bed at --music-db (it never replaces the voice).
  --words   word timings from any transcriber: a list of {"word","start","end"}, {"words":[...]}, or Whisper-style
            {"segments":[{"words":[...]}]}. Captions show up to --max-words words, break on punctuation and pauses.
  --text    no timings: the line is spread evenly over the voice length (rougher; prefer --words).
Captions are rendered with Pillow as transparent PNGs (works even when ffmpeg has no drawtext/subtitles filter),
placed inside the safe area (default top edge at 66% of the height, clear of the bottom 22% that app UI covers),
white with a dark outline, burned last so they stay sharp. Loudness is normalised to --lufs (about -14 for voice-led
pieces) with a -1.5 dBTP ceiling. Needs Python 3, Pillow, ffmpeg.
"""
import argparse, json, os, re, subprocess, sys, tempfile


def probe(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height,r_frame_rate:format=duration",
                          "-of", "json", path], capture_output=True, text=True, check=True).stdout
    j = json.loads(out); st = j["streams"][0]; n, d = st["r_frame_rate"].split("/")
    return int(st["width"]), int(st["height"]), float(n) / float(d), float(j["format"]["duration"])


def duration(path):
    return float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                                capture_output=True, text=True, check=True).stdout.strip())


def has_audio(path):
    return bool(subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=index", "-of", "csv=p=0", path],
                               capture_output=True, text=True).stdout.strip())


def load_words(path):
    j = json.load(open(path))
    if isinstance(j, dict) and "segments" in j: words = [w for s in j["segments"] for w in s.get("words", [])]
    elif isinstance(j, dict): words = j.get("words", [])
    else: words = j
    out = []
    for w in words:
        t = (w.get("word") or w.get("text") or "").strip()
        if t and w.get("start") is not None and w.get("end") is not None: out.append((t, float(w["start"]), float(w["end"])))
    if not out: raise SystemExit(f"no timed words in {path}")
    return out


def chunk(words, max_words):
    chunks, cur = [], []
    for i, (t, s, e) in enumerate(words):
        cur.append((t, s, e)); nxt = words[i + 1] if i + 1 < len(words) else None
        brk = len(cur) >= max_words or re.search(r"[.,!?;:]$", t) or (nxt and nxt[1] - e > 0.4) or nxt is None
        if brk: chunks.append([" ".join(w[0] for w in cur), cur[0][1], cur[-1][2]]); cur = []
    for a, b in zip(chunks, chunks[1:]):                             # close tiny gaps so captions do not flicker
        if b[1] - a[2] < 0.25: a[2] = b[1]
    return chunks


def even_chunks(text, total, max_words):
    ws = text.split(); groups = [" ".join(ws[i:i + max_words]) for i in range(0, len(ws), max_words)] or [""]
    step = total / len(groups); return [[g, i * step, (i + 1) * step] for i, g in enumerate(groups)]


def find_font(path, size):
    from PIL import ImageFont
    cands = [path, os.environ.get("VOX_CAPTION_FONT"), "Arial Black.ttf", "/System/Library/Fonts/Supplemental/Arial Black.ttf",
             "/System/Library/Fonts/Supplemental/Impact.ttf", "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
             "C:/Windows/Fonts/ariblk.ttf", "C:/Windows/Fonts/impact.ttf", "C:/Windows/Fonts/arialbd.ttf",
             "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "DejaVuSans-Bold.ttf"]
    for c in cands:
        if not c: continue
        try: return ImageFont.truetype(c, size)
        except Exception: pass
    if path: raise SystemExit(f"cannot load font {path}")
    print("warn: no bold system font found; using Pillow's default font. Pass --font for a real caption face.", file=sys.stderr)
    try: return ImageFont.load_default(size=size)
    except TypeError: return ImageFont.load_default()


def caption_png(text, W, H, a, out):
    from PIL import Image, ImageDraw
    size = int(W * a.caption_size); line = text if a.no_upper else text.upper()
    while True:
        font = find_font(a.font, size); img = Image.new("RGBA", (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(img)
        sw = max(2, int(size * 0.09)); box = d.textbbox((0, 0), line, font=font, stroke_width=sw)
        if box[2] - box[0] <= W * 0.86 or size <= 20: break
        size = int(size * 0.9)
    x = (W - (box[2] - box[0])) / 2 - box[0]; y = H * a.caption_y
    d.text((x, y), line, font=font, fill=(255, 255, 255, 255), stroke_width=sw, stroke_fill=(10, 10, 10, 255))
    img.save(out)


def main():
    ap = argparse.ArgumentParser(description="Captions + audio mix + loudness -> final MP4.")
    ap.add_argument("picture"); ap.add_argument("out")
    ap.add_argument("--voice"); ap.add_argument("--voice-offset", type=float, default=0, help="seconds to delay the voice")
    ap.add_argument("--fx"); ap.add_argument("--music"); ap.add_argument("--music-db", type=float, default=-20)
    ap.add_argument("--words"); ap.add_argument("--text"); ap.add_argument("--font"); ap.add_argument("--max-words", type=int, default=3)
    ap.add_argument("--caption-y", type=float, default=0.66, help="top of the caption as a fraction of the height")
    ap.add_argument("--caption-size", type=float, default=0.075, help="font size as a fraction of the width")
    ap.add_argument("--no-upper", action="store_true"); ap.add_argument("--lufs", type=float, default=-14)
    a = ap.parse_args()
    W, H, fps, dur = probe(a.picture)
    with tempfile.TemporaryDirectory() as tmp:
        inputs = ["-i", a.picture]; fc = []; vlast = "0:v"
        caps = []
        if a.words: caps = chunk(load_words(a.words), a.max_words)
        elif a.text: caps = even_chunks(a.text, duration(a.voice) if a.voice else dur, a.max_words)
        if caps:
            from PIL import Image
            blank = os.path.join(tmp, "blank.png"); Image.new("RGBA", (W, H), (0, 0, 0, 0)).save(blank)
            lines, t = ["ffconcat version 1.0"], 0.0
            for i, (text, s, e) in enumerate(caps):
                s, e = s + a.voice_offset, e + a.voice_offset
                if s > t + 1e-3: lines += [f"file '{blank}'", f"duration {s - t:.3f}"]
                png = os.path.join(tmp, f"cap_{i:04d}.png"); caption_png(text, W, H, a, png)
                lines += [f"file '{png}'", f"duration {max(0.05, e - max(s, t)):.3f}"]; t = max(e, t)
            lines += [f"file '{blank}'", f"duration {max(0.1, dur - t):.3f}", f"file '{blank}'"]
            lst = os.path.join(tmp, "captions.ffconcat"); open(lst, "w").write("\n".join(lines) + "\n")
            inputs += ["-f", "concat", "-safe", "0", "-i", lst]
            fc.append("[0:v][1:v]overlay=0:0:format=auto:eof_action=pass,format=yuv420p[v]"); vlast = "[v]"
        amix = []
        def add_audio(path, filt, label):
            nonlocal inputs
            inputs += ["-i", path]; k = sum(1 for x in inputs if x == "-i") - 1
            fc.append(f"[{k}:a]{filt}[{label}]"); amix.append(f"[{label}]")
        if a.voice:
            if not has_audio(a.voice): raise SystemExit(f"{a.voice} has no audio stream")
            add_audio(a.voice, f"adelay={int(a.voice_offset * 1000)}:all=1,aresample=48000" if a.voice_offset else "aresample=48000", "vo")
        if a.fx: add_audio(a.fx, "aresample=48000", "fx")
        if a.music: add_audio(a.music, f"volume={a.music_db}dB,aresample=48000", "mu")
        if amix:
            fc.append(f"{''.join(amix)}amix=inputs={len(amix)}:normalize=0:duration=longest,loudnorm=I={a.lufs}:TP=-1.5:LRA=11,"
                      "aresample=48000,aformat=channel_layouts=stereo[a]")
        else:
            print("warn: no voice, fx or music given; the export has no sound.", file=sys.stderr)
        cmd = ["ffmpeg", "-v", "error", "-y", *inputs]
        if fc: cmd += ["-filter_complex", ";".join(fc)]
        cmd += ["-map", vlast] + (["-map", "[a]", "-c:a", "aac", "-b:a", "192k"] if amix else ["-an"])
        cmd += ["-t", f"{dur:.3f}", "-c:v", "libx264", "-crf", "17", "-pix_fmt", "yuv420p", "-r", f"{fps:.6g}", "-movflags", "+faststart", a.out]
        subprocess.run(cmd, check=True)
    print(json.dumps({"out": a.out, "size": [W, H], "seconds": round(dur, 3), "captions": len(caps), "audio": [x.strip("[]") for x in amix]}))


if __name__ == "__main__":
    main()
