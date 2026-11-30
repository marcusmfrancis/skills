# Craft rules

Use these as starting points. The user's taste and the reference they bring win over any number here.

## Depth

- **Depth comes from distance plus a moving camera.** Stacked layers alone look like a pop-up card. Depth shows when near layers slide past far ones as the camera moves.
- **Layers from one photo:** keep them close (scene3d's defaults of 1000 to 1500) and keep the camera's moves small. Wide spacing tears a single photo apart at the edges.
- **Sets from several photos:** space them wide. With the subject at about 1000, try foreground pieces at 500–700, buildings at 2500 or more, hills at about 4500, clouds at about 6000 and the sky at about 9000. Use separate photos for each, so nothing tears.
- **Aim for many planes, not three.** A real place reads well with eight or more: sky, far clouds, near clouds, hills, far ground, the subject in pieces, near ground, a foreground edge. Haze belongs outdoors, between cloud layers. Never put it in a room.
- **Build big things in pieces.** Split a building into base, middle and top, or a person into body and arm. The pieces rise from the bottom one after another, a beat apart, and settle softly. Nothing drops in from the top of the frame.
- **Never show where a cutout ends.** If a person is cut off at the waist, frame tight enough that the edge stays out of shot, or hide it behind a foreground layer.
- **The speaker sits inside the depth.** Put things behind and beside them at different distances, not one flat colour behind.

## Camera

- **Ease in and out.** A move of 1.2 to 1.7 s reads as smooth. Half a second reads as a snap. In `scene3d.py`, `"ease": "ramp"` is the fast eased move and `"hold"` is the slow creep.
- **The camera never fully stops.** Under the big moves, keep a slow creep or sideways drift so the parallax stays alive.
- **Push in to what the line is about, then pull out to the next idea.** Compose the start frame and the end frame of every move as finished frames.
- **Cut on the curve.** When two shots join, end the first on its fastest moment and start the second at full speed in the same direction, then let it ease out. The eye reads one move.
- **Soft near, sharp subject.** Blur the nearest foreground (aperture around 2 in `scene3d.py`) and focus on the subject's depth.

## Motion blur

- Blur only fast camera moves. Holds, slow drifts and gentle arrivals stay sharp (`"motion_blur": "camera"`).
- When it's on, make it visible: a shutter of 0.5–1.0 and 8–12 subframes on big moves, so it smears instead of strobing.
- Judge blur on a full render of the fast section. Drafts skip it.

## Paper and texture

Blend texture into the picture at low opacity. A texture laid on top at full strength looks like a sticker. Starting values:

| Texture | Blend | Opacity |
|---|---|---|
| Paper or dust plate (light) | multiply | 25–35% |
| Dust on a dark plate | screen | 30–45% |
| Scan lines (one dark line every 4 px) | overlay | 8–12% |
| Fine dither | softlight | 5–8% |
| Grain | `post.grain` | about 1.0 |

- Order: picture, then vignette, then paper or dust, then scan lines, then dither, then grain. `scene3d.py` applies `post.textures` in this order.
- Give stacked paper layers slightly different tints (`paper_kit.py paper --layer 1, 2`) and different textures (`paper_kit.py texture --kind`), so the stack separates.
- Paper highlights should be warm off-white, never pure white.
- Prefer real scans or CC0 textures. `paper_kit.py plate` is a placeholder for drafts.

## Particles

- Particles show the air between layers. Keep them quiet: opacity around 0.3–0.6, a few hundred at most, slow drift (a few world pixels per second), a little wobble.
- Set each system's `z` range between the layers it should float among. A near system with bigger, softer dots plus a far system with tiny ones reads deeper than one field.
- Warm off-white dust suits paper worlds. `"blend": "add"` suits embers or light specks on dark scenes.

## Sound

- **One sound per gesture.** A word writing on gets one continuous sound, not a tick per letter. An object built from three pieces gets one impact, when the last piece lands.
- **Sync to the visual peak.** A whoosh's loudest moment lands on the fastest frame of the move (it starts early). An impact lands on the exact landing frame. A riser ends on the reveal.
- **Hierarchy.** The main beat of a scene (the big move, the reveal) gets the strongest sound. Small moves get a quiet one or none.
- **Leave space.** At most about one new sound every 0.6 s, and the same kind of sound not within 0.8 s of itself. Silence between hits is part of the design.
- **Never the same sound twice in a row.** Rotate files, or change the level and tone of the second one.
- **Under the voice.** Effects sit below the speech. They sit on top of a music bed when there is one, never instead of it.
- **Writing sounds** (pen, pencil, marker) sound richer with a little room reverb (`"reverb"` around 0.2–0.3 in the cue) and trimmed to the length of the stroke (`"dur"`).
- No whoosh on an underline, and typing sounds only under typed text.

## Captions and framing (9:16)

- App UI covers roughly the top 12%, the bottom 22% and the right 14% of a vertical frame. Keep faces, key graphics and captions in the middle area.
- Captions: up to three words at a time, all caps, heavy face, white with a dark outline, under the speaker's chin, never over the face. If the same words are already on screen as a graphic, drop the caption for that moment.
- One focal point per beat. The eye should land in well under half a second.
- Check every frame on the `vox_qa.py --sheet` contact sheet at phone size: is the subject recognisable and is the caption readable?
