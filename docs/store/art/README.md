# Store art proposals

Proposals only. The app's launcher icon and label are unchanged; the owner chooses first.

| File | What it is |
|---|---|
| `icon-a-case-file.svg`, `-512.png` | **A: case file and lens.** A case folder under a magnifier that holds a chat bubble: the two things the player works with. |
| `icon-b-last-seen.svg`, `-512.png` | **B: last-seen lens.** A magnifier whose lens is a clock: "when were they last seen?" |
| `icon-comparison.png` | Both icons at 192, 96 and 48 px, circle and rounded-square masks, light and dark, with the name |
| `banner.svg`, `banner-1024x500.png` | Wide promotional banner (it uses the B lens). No character names or plot facts. |
| `render.js` | Makes the PNGs |

Banner line: «گوشی را باز کنید. هر پیام می‌تواند سرنخی باشد.» ("Open the phone. Any message can be a clue.")

## Adaptive icon
Each icon SVG has a `background` and a `foreground` group on a 1024 canvas standing for Android's 108 dp layer. The foreground stays inside the 66 dp safe circle. A launcher shows the central 72 dp, which is what the comparison sheet shows. The 512 px PNGs are square crops of the central 768 units, with no mask.

## Licence
The drawings are original vector art made for this project, at no cost. Colours come from `app/lib/ui/theme/tokens.dart`.

Text uses the app's bundled Lalezar and Vazirmatn, under the SIL Open Font License 1.1 (`app/assets/fonts/OFL-Lalezar.txt`, `OFL.txt`). The icons contain no text. `banner.svg` links to the font files by relative path and does not embed them.

## Render again
From the repository root, with Playwright and its Chromium installed:

    node docs/store/art/render.js
