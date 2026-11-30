#!/usr/bin/env python3
"""Find CC0 (public domain) sound effects on Freesound with YOUR API key and save them into your SFX library.

  freesound_fetch.py "QUERY" --category whoosh --out LIBRARY_DIR [--count 5] [--max-dur 4] [--dry-run]

  - Key: set FREESOUND_API_KEY in your environment (apply at https://freesound.org/apiv2/apply). It is sent as an
    Authorization header, never in the URL, and never printed.
  - Only sounds whose licence is Creative Commons 0 are listed or downloaded; each result's licence URL is
    checked again before saving.
  - --dry-run lists the matches (id, name, author, length, licence, page) without downloading anything. Show that
    list to the user and download only what they approve.
  - Downloads the high-quality MP3 preview (about 128 kbps; the original file needs OAuth2, which this script does not
    do). Files are named "<category>_<id>_<name>.mp3" so sfx_library.py files them under the right category.
  - Appends one row per file to LIBRARY_DIR/SOUND_LICENSES.csv: file, Freesound id, name, author, licence URL,
    page URL, date. Keep that file with the sounds.
Needs Python 3 only (standard library).
"""
import argparse, csv, datetime, json, os, re, sys, urllib.parse, urllib.request

API = "https://freesound.org/apiv2/search/"
CC0 = "publicdomain/zero"


def get(url, key=None, raw=False):
    headers = {"User-Agent": "vox-motion-graphics-skill/1.0"}
    if key and urllib.parse.urlparse(url).hostname == "freesound.org": headers["Authorization"] = f"Token {key}"   # key goes to the API host only
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=30) as r:
        data = r.read()
    return data if raw else json.loads(data)


def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:40] or "sound"


def main():
    ap = argparse.ArgumentParser(description="Search Freesound for CC0 sounds and save them with a licence record.")
    ap.add_argument("query"); ap.add_argument("--category", required=True, help="library category word, e.g. whoosh, air, impact, snap, riser, paper, pen")
    ap.add_argument("--out", required=True, help="your SFX library folder"); ap.add_argument("--count", type=int, default=5)
    ap.add_argument("--max-dur", type=float, default=4.0, help="longest sound to accept, seconds"); ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    key = os.environ.get("FREESOUND_API_KEY")
    if not key: raise SystemExit("Set FREESOUND_API_KEY (your own key from https://freesound.org/apiv2/apply).")
    params = {"query": a.query, "filter": f'license:"Creative Commons 0" duration:[0 TO {a.max_dur}]',
              "fields": "id,name,username,license,url,previews,duration", "page_size": str(min(50, max(a.count * 3, a.count))),
              "sort": "rating_desc"}
    res = get(API + "?" + urllib.parse.urlencode(params), key).get("results", [])
    res = [r for r in res if CC0 in (r.get("license") or "")][: a.count]
    if not res: raise SystemExit("No CC0 matches. Try a broader one- or two-word query.")
    for r in res:
        print(f"{r['id']:>8}  {r['duration']:5.2f}s  {r['name'][:44]:44s}  by {r['username']:<18} {r['license']}  {r['url']}")
    if a.dry_run: return
    os.makedirs(a.out, exist_ok=True); man = os.path.join(a.out, "SOUND_LICENSES.csv"); new = not os.path.exists(man)
    with open(man, "a", newline="") as fh:
        w = csv.writer(fh)
        if new: w.writerow(["file", "freesound_id", "name", "author", "license", "page", "downloaded"])
        for r in res:
            url = (r.get("previews") or {}).get("preview-hq-mp3")
            if not url: print(f"skip {r['id']}: no preview"); continue
            name = f"{slug(a.category)}_{r['id']}_{slug(r['name'])}.mp3"; path = os.path.join(a.out, name)
            if os.path.exists(path): print(f"have {name}"); continue
            with open(path, "wb") as out: out.write(get(url, raw=True))      # previews are public files; no key sent
            w.writerow([name, r["id"], r["name"], r["username"], r["license"], r["url"], datetime.date.today().isoformat()])
            print(f"saved {path}")
    print(f"licences recorded in {man}")


if __name__ == "__main__":
    main()
