# Third-party notices

The prose and scripts in this folder are covered by the MIT licence in `LICENSE`. Nothing listed below is bundled here. Each item is installed separately by the user and keeps its own licence. Licences were checked on 2026-11-30. Re-check them before relying on them.

## Optional companion skills

| Project | Licence | Notes |
|---|---|---|
| [Vincentwei1021/video-shotcraft](https://github.com/Vincentwei1021/video-shotcraft) | Apache-2.0 | Named camera moves and shot cards (Remotion) |
| [heygen-com/hyperframes](https://github.com/heygen-com/hyperframes) | Apache-2.0 | HTML-to-video rendering |
| [remotion-dev/skills](https://github.com/remotion-dev/skills) | No licence file found | Remotion itself uses the [Remotion License](https://github.com/remotion-dev/remotion/blob/main/LICENSE.md): free for individuals and small companies, with a company licence required for larger for-profit organisations |

## Runtime tools and Python packages

| Package | Used by | Licence |
|---|---|---|
| FFmpeg | every video and audio step | LGPL-2.1+ or GPL, depending on how your build was configured |
| NumPy | most scripts | BSD-3-Clause |
| opencv-python | cutout, depth, scene, QA | MIT wrapper around OpenCV (Apache-2.0) |
| Pillow | cutout, paper kit, captions, QA | MIT-CMU (HPND) |
| [rembg](https://github.com/danielgatis/rembg) | `cutout.py` (rembg backend, stills) | MIT |
| scikit-image | `depth_layers.py --objects` | BSD-3-Clause |
| PyTorch + [transformers](https://github.com/huggingface/transformers) | `depth_layers.py` depth model | BSD-style (PyTorch), Apache-2.0 (transformers) |
| [openai-whisper](https://github.com/openai/whisper) | word timings for captions (optional, any transcriber works) | MIT |
| Apple Vision (macOS) | `person_matte.swift` | Part of macOS; no separate download |

## Model weights (downloaded on first use)

| Model | Used by | Licence |
|---|---|---|
| [Depth Anything V2 Small](https://huggingface.co/depth-anything/Depth-Anything-V2-Small-hf) | `depth_layers.py` | Apache-2.0. The Base and Large variants are CC-BY-NC-4.0 and are not used. |
| u2net_human_seg ([U-2-Net](https://github.com/xuebinqin/U-2-Net)) | `cutout.py video --backend rembg` default | Apache-2.0 |
| isnet-general-use ([DIS](https://github.com/xuebinqin/DIS)) | `cutout.py image` default | Apache-2.0 |
| birefnet-portrait / birefnet-general ([BiRefNet](https://github.com/ZhengPeng7/BiRefNet)) | optional `--model` choices | MIT |
| bria-rmbg (rembg's own default) | not used by default | The BRIA licence requires a paid agreement for commercial use, so `cutout.py` always names a model |

## Services

- [Freesound API](https://freesound.org/docs/api/): `freesound_fetch.py` uses the user's own API key and downloads only Creative Commons 0 sounds. Follow Freesound's API terms. Each downloaded file's author and licence is recorded in `SOUND_LICENSES.csv`.
- Image or video generation providers are the user's choice and run under the user's own account and terms.

## Trademarks and inspiration

"Vox" names a well-known editorial video style. Vox is a trademark of Vox Media, and this project is not affiliated with or endorsed by Vox Media. The scripts were written for this skill. Where an effect follows a technique shown in public motion-design tutorials, only the idea was used. The "expo" and "back" easing curves in `scene3d.py` are the standard formulas from Robert Penner's easing equations (originally published under a BSD licence), written out as one-line expressions.
