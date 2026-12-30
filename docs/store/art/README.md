# Store art proposals

The owner chose **B** on 30 December 2026. A stays here for the record. The name and icon are applied to the app (`app/android/app/src/*/res/`).

| File | What it is |
|---|---|
| `icon-a-case-file.svg`, `-512.png` | **A: case file and lens.** A case folder under a magnifier that holds a chat bubble: the two things the player works with. |
| `icon-b-last-seen.svg`, `-512.png` | **B: last-seen lens.** A magnifier whose lens is a clock: "when were they last seen?" |
| `icon-comparison.png` | Both icons at 192, 96 and 48 px, circle and rounded-square masks, light and dark, with the name |
| `banner.svg`, `banner-1024x500.png` | Wide promotional banner (it uses the B lens). No character names or plot facts. |
| `render.js` | Makes the PNGs |
| `render_launcher.js` | Makes the app's launcher PNGs for Android 7.x (the vector layers are converted by hand: change both together) |
| `icon-applied.png` | What a launcher draws, taken from the built test APK |

Banner line: «گوشی را باز کنید. هر پیام می‌تواند سرنخی باشد.» ("Open the phone. Any message can be a clue.")

## Adaptive icon
Each icon SVG has a `background` and a `foreground` group on a 1024 canvas standing for Android's 108 dp layer. The foreground stays inside the 66 dp safe circle. A launcher shows the central 72 dp, which is what the comparison sheet shows. The 512 px PNGs are square crops of the central 768 units, with no mask.

## Licence
The drawings are original vector art made for this project, at no cost. Colours come from `app/lib/ui/theme/tokens.dart`.

Text uses the app's bundled Lalezar and Vazirmatn, under the SIL Open Font License 1.1 (`app/assets/fonts/OFL-Lalezar.txt`, `OFL.txt`). The icons contain no text. `banner.svg` links to the font files by relative path and does not embed them.

## Render again
From the repository root, with Playwright and its Chromium installed:

    node docs/store/art/render.js

## Screenshots (previews)

**These are previews, not the final store screenshots.** The final ones must be taken on a phone from the final store build. These are rendered by the app's own widgets in a test, at 360 x 640 dp and pixel ratio 3, with case 1 at the stopping points in [listing.fa.md](../listing.fa.md). There is no status or navigation bar, and fonts and shadows may differ slightly from a phone.

| Files in `screens/` | What they are |
|---|---|
| `plain-1` to `plain-5` | The screen alone, 1080 x 1920 |
| `store-1` to `store-5` | The table's caption above the framed screen, 1080 x 1920 |

All are reduced to 256 colours to stay under 500 KB. The order is the table's order. The size the store accepts is still to be read from its panel.

Make them again, from the repository root:

    cd app && flutter test --update-goldens test/store_screens.dart && cd ..
    node docs/store/art/compose_screens.js

The second step also needs Python with Pillow. The generator has no `_test` suffix, so `flutter test` alone does not run it.
