# Pipeline: the ten steps

Each step lists what it takes in, the command and what it leaves behind. `S` stands for the installed skill's `scripts` folder, for example `S=~/.claude/skills/mf-media-vox-motion-graphics/scripts` or `S=~/.codex/skills/mf-media-vox-motion-graphics/scripts`. Use `python3` (or the Python that has the optional packages).

## Project folder

Keep everything for one reel in one folder. Never write into the source footage folder.

```
<reel>/
  beats.md          one row per spoken line: meaning, picture, layers, move, sound
  speaker/          cutout.py output (src.mp4, fg.mov, matte.mp4)
  refs/             reference images the user picked (originals, untouched)
  assets/           cut-out graphics + SOURCES.md (file, source URL, licence, why it was picked)
  layers/<shot>/    depth_layers.py output per picture
  paper/            paper and texture plates
  sound/            cues.json, fx.wav (sounds stay in the user's library; licences in SOUND_LICENSES.csv there)
  renders/          drafts and full renders
  final/            the export
```

## 1. Remove the speaker's background

In: the talking-head clip. Out: `speaker/fg.mov` (the speaker on transparency, still playing), `speaker/src.mp4` (trimmed, upright source with audio), `speaker/matte.mp4`, `speaker/preview.jpg`.

```sh
python3 $S/cutout.py video talk.mp4 speaker --size 1080x1920 --ss 12.0 --t 20
```

- `--backend auto` uses Apple Vision on a Mac with Xcode Command Line Tools. It falls back to rembg when Vision can't be compiled. `--backend rembg --model birefnet-portrait` holds more hair detail but runs slower.
- Look at `preview.jpg`. If the edge shows a fringe of the old background, raise `--choke` to 2. If the matte flickers, raise `--smooth` to 5.
- A cutout that ends at the frame edge (cut off at the waist, say) must stay framed so that edge never shows.

## 2. Search Pinterest for reference graphics

In: the beat list. Out: picked originals in `refs/`, one line each in `assets/SOURCES.md`.

Use a browser the user can see: Claude in Chrome, the Codex browser, a Playwright browser, or the user's own browser while you guide them. The method is in `references/sourcing.md`:

- Search the plain idea in one or two words, scroll deep, then branch by association.
- Collect 8 to 12 candidates per beat. Open each pin and take the largest version. Follow it to the source page when there is one.
- The user picks. Save only the picks. Write the source URL for each. Check the rights before anything is published.

This step has no script on purpose. Pinterest's terms don't allow automated collection, and the picking is a human judgement.

## 3. Pick and cut out graphics

In: `refs/`. Out: a shortlist sheet, then RGBA cutouts in `assets/`.

```sh
python3 $S/asset_qa.py refs/*.jpg --target-w 700 --sheet assets/shortlist.jpg      # removes small, soft, damaged, watermarked
python3 $S/cutout.py image refs/clock.jpg refs/hand.jpg --out assets --trim        # isnet-general-use by default
python3 $S/asset_qa.py assets/*.png --cutout                                       # fails grey halos and missing alpha
```

For a whole place (a street, a room) you don't need a cutout. Keep the full photo and go to step 4. Cut out single props that will float or land on their own.

## 4. Split each picture into depth layers

In: one full-frame photo per shot. Out: `layers/<shot>/` with `L0_far.png` … `L3_near.png`, `plate.png` (background with holes filled) and `layers.json`.

```sh
python3 $S/depth_layers.py refs/street.jpg layers/street --layers 4 --objects
python3 $S/depth_layers.py refs/street.jpg layers/street --layers 4 --depth my_depth.png   # bring your own depth map
```

- Check `preview.jpg`. `--objects` keeps a person or a sign in one layer instead of slicing it across two.
- `--hero x0,y0,x1,y1` lifts one region onto its own top layer.

## 5. Paper and texture layers, with particles between them

In: the layers, plus a paper scan (your own, or a CC0 texture). Out: paper plates, then `renders/<shot>.json`, a scene with the layers, particles, paper and the speaker on top.

```sh
python3 $S/paper_kit.py paper scans/paper.jpg paper/paper.png                 # highlights off-white, texture kept
python3 $S/paper_kit.py paper scans/paper.jpg paper/paper_mid.png --layer 1   # a slightly warmer sheet for depth
python3 $S/paper_kit.py plate paper/draft_paper.png --size 1080x1920          # placeholder only, when no scan yet
python3 $S/scene3d.py from-layers layers/street renders/street.json --size 1080x1920 \
        --speaker speaker/fg.mov --particles 160 --paper paper/paper.png --move pushpull
```

Then edit `renders/street.json`. Its format is in the `scene3d.py` docstring, and there is a full example in `templates/scene.example.json`:

- **Paper between layers:** add a card with `"blend": "multiply"` and `"opacity"` around 0.3, at a depth between two layers.
- **Particles:** each system's `"z": [near, far]` sets which layers it floats between. Keep `opacity` around 0.3–0.6 and `count` in the low hundreds. Several small systems at different depths read deeper than one big one.
- **Frame textures:** `post.textures` blends full-frame plates (paper, dust, scan lines) at low opacity. Starting values are in `references/craft.md`.
- **Arrivals:** give a layer `anim` keys so it rises in from below and lands with `"ease": "back"`. Nothing drops in from the top.

## 6. Motion blur

Set in the scene's `post`:

- `"motion_blur": "camera"` (default) blurs only while the camera moves fast (`mb_threshold`). Holds and slow drifts stay sharp. `"always"` blurs every frame, which suits fast type. `"off"` turns it off.
- `"shutter"` is the fraction of a frame the shutter stays open (0.5 is film-like; 1.0 smears more). `"subframes"` sets how many samples are blended (4 for drafts, 8–12 for smooth smears on big moves).
- `--draft` renders skip motion blur and grain, so judge the blur on a full render of the fast section only: `render ... --start 1.0 --end 2.5`.

## 7. Camera push and pull

`--move push | pull | pushpull | creep` writes starter keys. Then tune them:

- `"ease": "ramp"` on a key makes the segment ending there a fast eased move (slow, quick, slow). A missing ease or `"hold"` gives a slow creep, so the camera never fully stops.
- Moves of about 1.2–1.7 s read as smooth. Shorter ones read as a snap.
- Layers cut from one photo only hold together for small moves. Keep sideways travel under about 8% of the nearest layer's distance. For bigger flights, build the set from separate photos as separate cards.

```sh
python3 $S/scene3d.py render renders/street.json renders/street_draft.mp4 --draft   # fast check for holes and torn edges
python3 $S/scene3d.py render renders/street.json renders/street.mp4                 # full quality
```

## 8. A sound effect on each move

In: the scene and the user's sound library. Out: `sound/cues.json` and `sound/fx.wav`.

```sh
python3 $S/sfx_library.py index                                   # what each category holds (uses VOX_SFX_DIRS)
python3 $S/sfx_library.py cues renders/street.json --out sound/cues.json --arrivals
python3 $S/sfx_spot.py sound/cues.json 6.0 sound/fx.wav           # 6.0 = scene duration in seconds
```

- Each fast camera move gets one whoosh whose loudest point lands on the fastest frame. `--arrivals` adds a quiet impact where a layer lands. Cues are spaced at least 0.6 s apart, and the same recording never plays twice in a row.
- Edit `cues.json` by hand for anything else: `"reverb"` on pen and paper sounds, `"dur"` to trim a sound to the length of its visual, `"db"` for level.
- Missing a category? Search CC0 sounds and show the list first, then download only what the user approves:
  `python3 $S/freesound_fetch.py "whoosh" --category whoosh --out "$HOME/Sound Effects" --dry-run`

## 9. Captions

In: the voice and its words. Out: word timings, which step 10 burns into the picture.

```sh
whisper speaker/src.mp4 --model small --word_timestamps True --output_format json --output_dir sound
```

Any transcriber that gives word start and end times works. Check names and numbers in the transcript against the script before burning them in.

## 10. Export and check

In: the render, the voice, `fx.wav`, the word timings. Out: `final/<reel>.mp4` and a QA sheet.

```sh
python3 $S/finish.py renders/street.mp4 renders/street_fin.mp4 --overlay paper/dust.png --overlay-opacity 0.25
python3 $S/vox_sauce.py renders/street_fin.mp4 renders/street_sauce.mp4            # --no-posterize if it looks steppy on the speaker
python3 $S/export.py renders/street_sauce.mp4 final/street.mp4 --voice speaker/src.mp4 \
        --fx sound/fx.wav --words sound/src.json --font /path/to/HeavyFont.ttf --caption-y 0.66
python3 $S/vox_qa.py final/street.mp4 --sheet final/qa.jpg
```

- Order matters. Finishing passes run before captions, so captions stay sharp. Loudness is normalised last (about -14 LUFS for voice-led reels).
- Several shots: render each scene and join them with ffmpeg (or your editor). Pass the scenes to `sfx_library.py cues` in play order (it offsets each by the ones before), then export once over the joined picture.
- Watch the result with sound and check the QA sheet for captions over the face or in the UI zones. Then report sources, licences and spend.
