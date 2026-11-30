"""Place SFX cues from a JSON list into one stereo fx track (48 kHz WAV).

usage: sfx_spot.py cues.json length_seconds fx.wav

cues.json = {"cues": [{"file": "...", "t": 4.38, "align": "start|peak|end",
             "onset": true, "offset": 0.0, "dur": 0.48, "fin": 0.005, "fout": 0.04,
             "db": -21, "reverb": 0.28}, ...]}
- onset: skip the file's silent head; dur: trim to the visual's length;
  align peak: the loudest moment lands on t; align end: the sound ends on t.
- db: peak level of the cue in dBFS.
- reverb: wet amount of a short room (the recording convolved with a decaying-noise
  impulse). It processes the real recording; it never creates a sound.
Sound files come from your own library or CC0 downloads (sfx_library.py, freesound_fetch.py).
`sfx_library.py cues SCENE.json --out cues.json` writes one from a scene's camera moves.
"""
import json, subprocess, sys, wave
import numpy as np

SR = 48000

def load(path, ss=None, t=None, af=None):
    cmd = ["ffmpeg", "-v", "error"]
    if ss is not None:
        cmd += ["-ss", f"{ss:.4f}"]
    if t is not None:
        cmd += ["-t", f"{t:.4f}"]
    cmd += ["-i", path]
    if af:
        cmd += ["-af", af]
    cmd += ["-ac", "2", "-ar", str(SR), "-f", "f32le", "-"]
    raw = subprocess.run(cmd, capture_output=True, check=True).stdout
    return np.frombuffer(raw, dtype=np.float32).reshape(-1, 2).copy()

def edges(x, fin, fout):
    a, b = min(int(fin * SR), len(x)), min(int(fout * SR), len(x))
    if a: x[:a] *= (0.5 - 0.5 * np.cos(np.linspace(0, np.pi, a)))[:, None]
    if b: x[-b:] *= (0.5 + 0.5 * np.cos(np.linspace(0, np.pi, b)))[:, None]
    return x

def room(x, wet, rt=0.55, seed=7):
    """Short room reverb: decaying stereo noise impulse, low-passed, wet under dry."""
    rng = np.random.default_rng(seed)
    n = int(rt * SR)
    env = np.exp(-6.9 * np.arange(n) / n)            # -60 dB over rt
    out = np.zeros((len(x) + n, 2), np.float32)
    k = np.ones(24) / 24                               # gentle low-pass on the tail
    for ch in range(2):
        ir = np.convolve(rng.standard_normal(n) * env, k, mode="same")
        ir[: int(0.012 * SR)] = 0                      # 12 ms pre-delay
        ir /= np.sqrt((ir ** 2).sum()) + 1e-9
        tail = np.convolve(x[:, ch], ir)[: len(x) + n]
        out[: len(tail), ch] = tail
    dry = np.zeros_like(out); dry[: len(x)] = x
    tail_gain = wet * (np.abs(x).max() / (np.abs(out).max() + 1e-9))
    return dry + out * tail_gain

def place_cue(c):
    """Return (samples, start_index) for one cue."""
    s = load(c["file"])
    if c.get("onset"):
        mono = np.abs(s).mean(axis=1)
        i0 = int(np.argmax(mono > mono.max() * 0.06))
        s = s[max(0, i0 - int(0.004 * SR)):]
    if c.get("offset"):
        s = s[int(c["offset"] * SR):]
    if c.get("dur"):
        need = int(c["dur"] * SR)
        if len(s) < need:
            s = np.concatenate([s] * (need // len(s) + 1))
        s = s[:need]
    s = edges(s, c.get("fin", 0.002), c.get("fout", 0.025))
    if c.get("reverb"):
        s = room(s, c["reverb"])
        s = edges(s, 0, 0.05)
    s *= 10 ** (c["db"] / 20) / (np.abs(s).max() + 1e-9)
    t = int(c["t"] * SR)
    align = c.get("align", "start")
    if align == "peak":
        mono = np.abs(s).mean(axis=1)
        start = t - int(np.argmax(np.convolve(mono, np.ones(240) / 240, mode="same")))
    elif align == "end":
        start = t - len(s)
    else:
        start = t
    return s, start


def main():
    if len(sys.argv) != 4 or sys.argv[1] in ("-h", "--help"):
        print(__doc__); sys.exit(0 if len(sys.argv) > 1 and sys.argv[1] in ("-h", "--help") else 2)
    cues = json.load(open(sys.argv[1]))["cues"]
    n = int(float(sys.argv[2]) * SR)
    fx = np.zeros((n, 2), np.float32)
    for c in cues:
        s, start = place_cue(c)
        if start < 0:
            s = s[-start:]; start = 0
        end = min(n, start + len(s))
        if end > start:
            fx[start:end] += s[: end - start]
    with wave.open(sys.argv[3], "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes((np.clip(fx, -1, 1) * 32767).astype(np.int16).tobytes())
    print(f"{len(cues)} cues -> {sys.argv[3]}")

if __name__ == "__main__":
    main()
