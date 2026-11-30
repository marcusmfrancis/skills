---
name: mf-media-vox-motion-graphics
description: Build layered editorial motion graphics around a talking-head speaker. Cut the speaker out, find reference graphics, split them into depth layers, stack paper and texture with floating particles, move a 3D camera with motion blur, spot a sound effect on every move, burn captions and export. Use for Vox-style edits, collage explainer B-roll behind a speaker, parallax layers from one photo, paper-texture animation and layered short-form reels.
---

# Vox-style motion graphics

This skill turns one talking-head clip and a handful of pictures into a layered reel. The speaker stands in front of a paper-textured world. That world is built from real photos cut into depth layers. A camera pushes in and pulls back through those layers. Dust drifts between them, fast moves blur, and every move gets one sound.

The scripts need only Python 3 and ffmpeg for the core steps. Heavier tools (background removal models, a depth model) are optional, and each one is named where it is used. The skill works the same in Claude Code and Codex. The style follows editorial explainer videos in general. This project is not affiliated with Vox Media.

`PIPELINE.md` has the step-by-step commands. `references/craft.md` holds the look and sound rules, and `references/sourcing.md` covers finding pictures and rights.

## Ask first

Ask only what you don't already know, in one short batch. Offer a default for each:

- **Footage:** which clip is the speaker, and which part of it? What shape is the output? (Default: 9:16 at 1080 × 1920.)
- **Words:** is there a script or transcript with word timings? Captions need timings. If there are none, offer to make them with a local transcriber.
- **Pictures:** does the user have images already, or should you search for references? Will the video be published? Publishing changes which images are allowed.
- **Sound:** where is their sound-effects folder? If they have none, do they have a Freesound API key?
- **Spending:** may anything cost money (image or video generation)? The default is no.

## First run: check the tools

Check what's already installed before installing anything. Ask before installing packages or downloading model weights, and say roughly how big they are.

| Need | Check | Install if missing |
|---|---|---|
| Core | `python3 --version` (3.9+), `ffmpeg -version`, `ffprobe -version` | ffmpeg from your OS package manager; `python3 -m pip install numpy opencv-python pillow` |
| Speaker cutout on a Mac | `xcrun swiftc --version` | `xcode-select --install` (Apple Vision runs on-device, no model download) |
| Speaker cutout on any OS, and still cutouts | `python3 -c "import rembg"` | `python3 -m pip install "rembg[cpu]"` (or `rembg[gpu]`). Model weights download on first use, about 170 MB each. |
| Depth layers | `python3 -c "import transformers, torch"` | `python3 -m pip install torch transformers scikit-image`. The Depth Anything V2 Small model downloads on first use (roughly 100 MB). You can skip this by passing your own depth map with `--depth`. |
| Sound library | `echo $VOX_SFX_DIRS` | Point it at your own folder: `export VOX_SFX_DIRS="$HOME/Sound Effects"` |
| CC0 sounds (optional) | `echo ${FREESOUND_API_KEY:+set}` | Apply for your own key at https://freesound.org/apiv2/apply, then `export FREESOUND_API_KEY=...` |
| Word timings (optional) | `whisper --help` | `python3 -m pip install openai-whisper` (MIT). Any transcriber that writes word timings works. |

Never print key values or save them in project files. Read them from the environment only.

### Optional companion skills

These are not bundled, and this skill works without them. The installer for this library copies one skill folder. It has no dependency feature, so install a companion yourself if you want it:

| Skill | What it adds | Install | Licence |
|---|---|---|---|
| video-shotcraft ([Vincentwei1021/video-shotcraft](https://github.com/Vincentwei1021/video-shotcraft)) | A library of named camera moves and shot cards (Remotion), useful as a motion vocabulary | `npx skills add Vincentwei1021/video-shotcraft` | Apache-2.0 |
| HyperFrames ([heygen-com/hyperframes](https://github.com/heygen-com/hyperframes)) | HTML-to-video rendering for kinetic type, captions and overlays | `npx skills add heygen-com/hyperframes` | Apache-2.0 |
| Remotion skills ([remotion-dev/skills](https://github.com/remotion-dev/skills)) | Best practices for building the same scenes in React with Remotion | `npx skills add remotion-dev/skills` | No licence file found in the skills repo. Remotion itself uses the Remotion License: free for individuals and small companies, with a paid company licence for larger for-profit organisations. |

Check each repository before installing. These links and licences were checked on 2026-11-30.

## Rules that always apply

1. **No surprise spending.** Before any paid call (image generation, video generation, paid APIs), state the provider, model, count, settings and estimated price, then wait for a clear yes. Don't run "test" calls against paid endpoints. Use the user's own provider and key, read from an environment variable they name.
2. **Rights before publishing.** Pinterest and search results are references. They are not licensed assets. For anything published, use the user's own images, licensed stock, public-domain or CC0 images, or images you have permission to use. Record every asset's source in `assets/SOURCES.md`.
3. **Browse, don't scrape.** Search Pinterest in a browser the user can see: a browser tool, or the user's own browser while you guide them. Save only the images the user picks. Don't automate bulk downloads.
4. **Real sounds only.** Sound effects come from the user's library, or from CC0 downloads with the licence recorded. Don't synthesize sound effects unless the user asks for that.
5. **The speaker stays clear.** Nothing covers the speaker's face. Captions sit under the chin and out of the app UI zones.
6. **Keep originals.** Never overwrite source footage or images. Work inside one project folder (layout in `PIPELINE.md`).
7. **Draft before the full render.** Show a still sheet or a `--draft` render, get a yes, then do the long render.

## The pipeline

| # | Step | Tool |
|---|---|---|
| 1 | Remove the speaker's background | `scripts/cutout.py video` (Apple Vision on a Mac, rembg anywhere) |
| 2 | Search Pinterest for reference graphics | A browser; the search method is in `references/sourcing.md` |
| 3 | Pick and cut out graphics | `scripts/asset_qa.py` shortlist, `scripts/cutout.py image` |
| 4 | Split each picture into depth layers | `scripts/depth_layers.py` |
| 5 | Stack paper and texture layers with particles between them | `scripts/paper_kit.py`, `scripts/scene3d.py from-layers --particles --paper` |
| 6 | Motion blur | `scene3d.py` (`post.motion_blur`, `shutter`, `subframes`) |
| 7 | Camera push and pull | `scene3d.py from-layers --move push\|pull\|pushpull`, then `render` |
| 8 | A sound effect on each move | `scripts/sfx_library.py cues`, then `scripts/sfx_spot.py` (add sounds with `scripts/freesound_fetch.py`) |
| 9 | Captions | Word timings from a transcriber, then `scripts/export.py --words` |
| 10 | Export and check | `scripts/finish.py`, `scripts/vox_sauce.py`, `scripts/export.py`, `scripts/vox_qa.py` |

Every script prints its own help with `--help`. Run the scripts from wherever the skill is installed. For example: `python3 <skill>/scripts/scene3d.py --help`.

## Plan the beats before building

Write a short beat list in the project folder before you search or build. Make one row per spoken line: the line, what it means to an ordinary viewer, the picture that shows that meaning, its layers, the camera move and the one sound. Then:

- **Show the idea, not the words.** The speaker already says the line, so the picture shows what it means. Don't add on-screen words that repeat the speech.
- **Pick the parallel a viewer gets in under a second.** A plain, literal picture beats a clever one.
- **Plan pictures in short chains.** Each picture hands off to the next through a shared shape, a camera move or a direction of travel.

Get the user's yes on the beat list before spending time on assets.

## Verify and hand over

- Run `vox_qa.py` on the export. It checks size, frame rate, dead frames, motion, loudness and dropouts, and its sheet shows framing against app UI zones.
- Watch the export yourself, with sound, before calling it done. Passing checks is not creative approval. The user judges the look.
- Report what you made: the file path, the scripts and settings each step used, every asset's source and licence, every sound's source and licence, any money spent, and anything untested or skipped.

## Files

- `PIPELINE.md`: the ten steps with commands, inputs and outputs.
- `references/craft.md`: depth, camera, motion blur, texture, particles, sound spotting, captions, framing.
- `references/sourcing.md`: Pinterest search method, shortlisting, rights, optional generation.
- `templates/scene.example.json`: a complete scene with paper, particles, a landing layer and the speaker on top.
- `scripts/`: `cutout.py` + `person_matte.swift`, `asset_qa.py`, `depth_layers.py`, `paper_kit.py`, `scene3d.py`, `finish.py`, `vox_sauce.py`, `sfx_library.py`, `freesound_fetch.py`, `sfx_spot.py`, `export.py`, `vox_qa.py`.
- `THIRD-PARTY.md`: companion skills, Python packages and model weights, with their licences.
