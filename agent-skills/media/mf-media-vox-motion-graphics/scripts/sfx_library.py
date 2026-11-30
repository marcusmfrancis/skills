#!/usr/bin/env python3
"""Your SFX library: index it by category and spot sounds on a scene's camera moves.

  sfx_library.py index [--library DIR ...]
  sfx_library.py cues SCENE.json [SCENE2.json ...] --out CUES.json [--library DIR ...] [--arrivals] [--db -18]

Library folders come from --library (repeatable) or the VOX_SFX_DIRS environment variable (folders separated by
":" on macOS/Linux, ";" on Windows). Nothing is generated or synthesised: every cue points at a real recording you
own or downloaded under a licence that allows your use (see freesound_fetch.py for CC0 sounds).

Files are sorted into categories by words in their file names; a name that starts with a category word
("impact_door-slam.wav") always goes there. Rename a file to move it:
  whoosh   slide-ins, small moves        whoosh, swish, swoosh, whip
  air      big camera pushes and pulls    air, airy, wind whoosh
  impact   landings, reveals              impact, punch, thud, hit, boom, drop
  snap     a piece locking in             snap, click, stamp, shutter
  riser    build-ups into a reveal        riser, rise
  paper    paper handling                 paper, page, tear, card, crumple
  pen      pen / pencil / marker strokes  pencil, pen, marker, scribble, signature
  type     typing under typed text        typing, keyboard, typewriter

cues: reads SCENE.json (scene3d.py; several scenes are laid end to end in the order given, matching an edit that
plays them back to back) and places one sound per camera move: every "ramp" segment gets a whoosh (an
"air" whoosh for moves of 0.9 s or longer) whose loudest moment lands at the fastest point of the move. --arrivals also adds a
quiet impact where a card lands with an overshoot ("ease": "back"). Spotting rules: one sound per gesture, at least
--min-gap seconds between new sounds, the same category never within 0.8 s, and files rotate so the same recording
never plays twice in a row. Then render the track:  sfx_spot.py CUES.json <duration> fx.wav
Needs Python 3 only.
"""
import argparse, json, os, re, sys

AUDIO = (".wav", ".mp3", ".aif", ".aiff", ".m4a", ".flac", ".ogg")
RULES = [  # (category, word starts): first match wins, so specific words come first
    ("type", ["typing", "type", "keyboard"]),
    ("pen", ["pencil", "pen", "marker", "scribble", "signature", "signing"]),
    ("riser", ["riser", "rise", "rising"]),
    ("air", ["air", "wind whoosh"]),
    ("whoosh", ["whoosh", "swish", "swoosh", "whip"]),
    ("snap", ["snap", "click", "stamp", "shutter"]),
    ("impact", ["impact", "punch", "thud", "hit", "boom", "drop"]),
    ("paper", ["paper", "page", "tear", "card", "crumple"]),
]


def category(name):
    text = " ".join(re.findall(r"[a-z]+", name.lower()))          # "Whoosh-Low_Air01.wav" -> "whoosh low air wav"
    first = text.split(" ")[0] if text else ""
    if first in {c for c, _ in RULES}: return first                # "<category>_..." names (freesound_fetch.py) win
    return next((c for c, kws in RULES if any(re.search(r"\b" + re.escape(k), text) for k in kws)), None)


def roots(cli):
    dirs = list(cli or []) or [d for d in os.environ.get("VOX_SFX_DIRS", "").split(os.pathsep) if d]
    dirs = [os.path.expanduser(d) for d in dirs]
    if not dirs:
        raise SystemExit("No SFX library set. Pass --library DIR or set VOX_SFX_DIRS to your sound folder(s).")
    missing = [d for d in dirs if not os.path.isdir(d)]
    if missing: raise SystemExit(f"Not a folder: {', '.join(missing)}")
    return dirs


def build_index(dirs):
    idx = {}
    for r in dirs:
        for base, _, files in os.walk(r):
            for f in sorted(files):
                if not f.lower().endswith(AUDIO) or f.startswith("."): continue
                cat = category(os.path.splitext(f)[0])
                if cat: idx.setdefault(cat, []).append(os.path.join(base, f))
    return idx


def cmd_index(a):
    idx = build_index(roots(a.library))
    for c, _ in RULES:
        v = idx.get(c, [])
        print(f"{c:7s} {len(v):3d}  " + ", ".join(os.path.basename(p) for p in v[:6]) + (" ..." if len(v) > 6 else ""))
    missing = [c for c, _ in RULES if c not in idx]
    print("missing categories:", ", ".join(missing) if missing else "none")


def cmd_cues(a):
    idx = build_index(roots(a.library)); events = []; off = 0.0
    for path in a.scene:
        sc = json.load(open(path)); name = os.path.basename(path)
        keys = sorted(sc["camera"], key=lambda k: k["t"])
        for k0, k1 in zip(keys, keys[1:]):
            if k1.get("ease") != "ramp": continue
            dur = k1["t"] - k0["t"]
            cat = "air" if dur >= 0.9 else "whoosh"                # long, slow moves get the bigger, airier whoosh
            events.append({"t": round(off + (k0["t"] + k1["t"]) / 2, 3), "cat": cat, "why": f"{name} camera move {k0['t']}-{k1['t']}s", "rank": 0})
        if a.arrivals:
            for c in sc.get("cards", []):
                for k in c.get("anim", []):
                    if k.get("ease") == "back":
                        events.append({"t": round(off + k["t"], 3), "cat": "impact", "why": f"{name} {os.path.basename(c['file'])} lands", "rank": 1})
        off += float(sc["duration"])
    swap = {"air": "whoosh", "whoosh": "air", "impact": "snap", "snap": "impact"}   # use the neighbour when one is empty
    for e in events:
        if e["cat"] not in idx and swap.get(e["cat"]) in idx: e["cat"] = swap[e["cat"]]
    need = sorted({e["cat"] for e in events} - set(idx))
    if need:
        raise SystemExit(f"Your library has no files for: {', '.join(need)}. Add or rename files, or fetch CC0 sounds with "
                         f"freesound_fetch.py \"<query>\" --category <name> --out <library folder>.")
    events.sort(key=lambda e: (e["t"], e["rank"])); kept, last_any, last_cat, turn = [], -9.0, {}, {}
    for e in events:                                                   # density cap + category spacing; camera moves win ties
        if e["t"] - last_any < a.min_gap or e["t"] - last_cat.get(e["cat"], -9) < 0.8: continue
        kept.append(e); last_any = e["t"]; last_cat[e["cat"]] = e["t"]
    cues, prev_file = [], None
    for e in kept:
        files = idx[e["cat"]]; i = turn.get(e["cat"], 0); f = files[i % len(files)]
        if f == prev_file and len(files) > 1: i += 1; f = files[i % len(files)]
        turn[e["cat"]] = i + 1; prev_file = f
        db = a.db if e["cat"] in ("whoosh", "air") else a.db - 6
        cue = {"file": f, "t": e["t"], "align": "peak" if e["cat"] in ("whoosh", "air") else "start", "onset": True,
               "db": db, "fout": 0.08 if e["cat"] in ("whoosh", "air") else 0.04, "why": e["why"]}
        if e["cat"] == "impact": cue["dur"] = 0.8
        cues.append(cue)
    json.dump({"length": round(off, 3), "cues": cues}, open(a.out, "w"), indent=1)
    single = sorted({e["cat"] for e in kept if len(idx[e["cat"]]) == 1 and sum(x["cat"] == e["cat"] for x in kept) > 1})
    if single: print(f"tip: only one file for {', '.join(single)}; add another so repeated moves do not sound identical")
    print(f"{len(cues)} cues from {len(events)} moves -> {a.out}\nnext: sfx_spot.py {a.out} {round(off, 3)} fx.wav")


def main():
    ap = argparse.ArgumentParser(description="Index your SFX library and spot sounds on scene moves.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    i = sub.add_parser("index", help="list what each category holds"); i.add_argument("--library", action="append")
    c = sub.add_parser("cues", help="write cues.json from scenes' camera moves"); c.add_argument("scene", nargs="+"); c.add_argument("--out", required=True)
    c.add_argument("--library", action="append"); c.add_argument("--arrivals", action="store_true", help="also spot card landings")
    c.add_argument("--db", type=float, default=-18, help="peak level of move whooshes in dBFS (impacts sit 6 dB lower)")
    c.add_argument("--min-gap", type=float, default=0.6, help="minimum seconds between new sounds")
    a = ap.parse_args(); cmd_index(a) if a.cmd == "index" else cmd_cues(a)


if __name__ == "__main__":
    main()
