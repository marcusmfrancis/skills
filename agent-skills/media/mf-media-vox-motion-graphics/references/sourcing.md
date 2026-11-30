# Finding pictures and sounds

## Search Pinterest (in a browser)

Pinterest is good for finding references because it groups images by association. Use it in a browser the user can see, and let the user make the picks.

1. **Search the plain idea in one or two words.** For a line about sweeteners, search `sweeteners`, then `artificial sweeteners`. Don't stack style words up front: `yellow sweetener packets pile vintage` usually finds nothing useful.
2. **Scroll deep, then branch by association.** Ask where people meet the thing, what sits next to it and what it feels like. Then search those words.
3. **Search for places as well as objects.** A whole street, room or skyline with clear foreground, middle and background splits into depth layers well (step 4).
4. **Collect 8 to 12 candidates per beat.** Open each pin and take the largest version of the image, not the small grid thumbnail. Follow the pin to its source page when there is one. The source often has a bigger file and the real owner.
5. **Let the user pick a first choice and a backup.** Save only those.

Don't scrape or bulk-download. Pinterest's terms don't allow automated collection, and picking is the point of this step.

## Shortlist, then pick

Run `asset_qa.py` on the candidates. It rejects files that are too small for their size on screen, soft, blocky from compression, or likely watermarked. Then judge the survivors by eye:

| Check | What wins |
|---|---|
| Light | Comes from the same side as the rest of the frame |
| Angle and lens | Matches the shot: eye level with eye level, top-down with top-down |
| Colour and era | Belongs to one world, or is neutral enough to grade |
| Silhouette | Clean and readable at phone size, nothing important cropped |
| Size | At least 1.5 × its size on screen |
| Separation | Easy to cut out (subject contrasts with its background) |
| Story | Shows exactly the thing the line means, from its most recognisable side |

## Rights

- Images found on Pinterest or in search results belong to their owners. Use them as references, for private drafts, or with permission.
- For anything published, use one of these: the user's own photos, licensed stock, public-domain images, CC0 images, images under a licence that fits the use (follow its attribution terms), or images the owner has allowed.
- Avoid real logos, brand packaging and recognisable people unless the user has the right to show them.
- Write one line per asset in `assets/SOURCES.md`: the file, the source URL, the licence or permission, and why it was picked.

## Generating a missing picture (optional, paid)

Generate only what can't be found, and only with the user's go-ahead.

- Use the user's own image or video provider and key. Read the key from an environment variable they name, and never print it or write it to a file.
- Before each paid call, state the model, the number of images or seconds, the settings and the estimated price, then wait for a yes. Never send test calls to a paid endpoint.
- When an existing element must appear (a product, a person, a place), attach its approved image as a reference. Tell the model to use that element exactly as shown and place it into the scene, matching light, shadow, perspective and grain. Don't ask the model to redraw it from a description.
- Keep the prompt and the settings next to the output, and list generated assets in `SOURCES.md` as generated.
- Models such as Nano Banana, Seedream, Seedance or Wan are examples only. Check the provider's current request fields and prices before the first call.

## Sounds

- **Your library first.** Point `VOX_SFX_DIRS` at your own folder. Files are sorted into categories by words in their names (`sfx_library.py index` shows the result). Rename a file to move it.
- **CC0 from Freesound.** `freesound_fetch.py` searches with your own API key, lists only Creative Commons 0 sounds, and downloads only after you drop `--dry-run`. Show the list to the user first. It saves the high-quality MP3 preview and records each file's author, licence and page in `SOUND_LICENSES.csv` beside the sounds.
- **No synthesized effects** unless the user asks for them. Shaping a real recording (trimming, fades, a little reverb in `sfx_spot.py`) is fine.
- Music beds follow the same rules: the user's own licensed tracks, or tracks whose licence allows the use.
