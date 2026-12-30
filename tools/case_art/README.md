# Case art

Draws the nine pictures of case 1 (roadmap task 11) into
`scenarios/nilan-folio/assets/images/`. SPOILERS: the scripts draw the clues.

```sh
node tools/case_art/make.js              # writes the WebP files
node tools/case_art/make.js --png /tmp/art   # also lossless previews
node tools/case_art/make.js --sheet      # also the reviewer's contact sheet
```

Needs Node and Playwright with its Chromium. It uses no network, photo, clip
art or generation service: every shape is code in this folder, seeded, and the
only fonts are the bundled OFL ones in `app/assets/fonts/` (Vazirmatn, Lalezar,
Gulzar). The drawings are this project's own work.

The files in the repository were made with Chromium 159.0.8154.112 on Linux.
Running again with the same Chromium gives the same bytes; another version or
platform may rasterise or encode differently, so look at the pictures again and
commit them together.

| File | Holds |
|---|---|
| `make.js` | Fonts, size limits, lettering checked against `locales/fa.json`, WebP output without metadata |
| `lib.js` | Noise, paper and wood surfaces, light from the right, text |
| `folio.js` | The before and after page |
| `scenes.js` | Empty frame, painting on the wall, tile, camera still |
| `papers.js` | Receipt, courier slip, note on the backing |

Rules for what each picture shows are in `docs/narrative/case-01-media.md`.

## The folio pair
`folio(true)` is `folio(false)` with the four rectangles in `FOLIO.regions`
copied from the older drawing, so before encoding no pixel differs outside them.
Lossy WebP then adds its own small differences elsewhere (measured: at most 40
of 255 on a channel, over 16 in under 0.2% of pixels). After changing the page,
check that each difference still lies well inside its rectangle: anything
outside is silently dropped.
