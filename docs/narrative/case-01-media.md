# Case 01 media list (roadmap task 11)

SPOILERS. Ids, paths, kinds and alt keys are those of `scenarios/nilan-folio/case.json`. Text to letter is in Persian
and must match `locales/fa.json`; if one changes, change both.

## Budget
CI refuses an APK over 20,000,000 bytes. The largest is reported at 19.3 MB, so about 0.7 MB is left, and WebP and
Ogg barely shrink inside an APK. A full 1 MB of media would break the limit.

| Limit | Bytes |
|---|---|
| Target for all case 1 media | 500,000 |
| Hard ceiling | 600,000 |

The per-file limits below add up to 490,000. Check the APK size after adding the files.

## Rules for every asset
- Original work made by us: drawn as SVG or in code, then exported to WebP by a script kept in the repository. Flutter
  shows no SVG without another package.
- Lettering only with the bundled OFL fonts (Vazirmatn, Lalezar, Gulzar). Use a renderer that shapes Persian (a
  browser, or a Flutter canvas) and check every word and digit by eye.
- No photographs, no real person, brand, institution, place or existing manuscript copied; no clip art, AI generation
  services or paid tools.
- WebP, sRGB, no metadata. Pictures are shown about 200 dp high and open full screen to zoom: a clue must be
  visible at full screen on a 360 dp phone without more than 3x zoom.
- No conclusion drawn inside a picture: no arrows, circles, highlights or captions.

## Assets
| Id | Kind, size, limit | Purpose and alt key | Must be visible | Must not be visible | How |
|---|---|---|---|---|---|
| `img_empty_frame` | image, 960×720, 60 KB | `ev_empty_frame`, opening. `asset.img_empty_frame` | Wooden frame on a wall, from the front; glass and backing board whole; neat screws in the four front corners; the empty place of a 32×45 page | Cuts, scratches, broken glass, fingerprints, tools, any lettering | SVG |
| `img_tile` | image, 800×600, 50 KB | `ev_tile`, code clue of `pz_lock_code`. `asset.img_tile` | Blue tile over a door, lettered «عمارت فرهمند، بنا شده در سال ۱۲۹۷», digits large and unmistakable (۲ and ۹ must read clearly) | Any other number | SVG, Gulzar or Lalezar; prefer Lalezar for the digits |
| `img_camera_still` | image, 960×720, 50 KB | `ev_camera_still`, 21:58. `asset.img_camera_still` | Night, the museum door, a silhouette coming out with a flat case clearly larger than a 32×45 page; stamp «پنج‌شنبه ۲۶ آذر ۲۱:۵۸» | Face, hair, clothing or build that points to anyone; Sina; a lit window or street lamp (power is off; the camera's own faint light is enough) | SVG silhouette with noise added by script |
| `aud_laleh_voice` | audio, mono Ogg, at most 8 s, 30 KB | `ev_laleh_voice`, the alibi. `asset.aud_laleh_voice` | Not a picture. See the note below | Any television, street, generator or other background sound that confirms or breaks the alibi | See below |
| `img_receipt` | image, 600×900, 35 KB | `ev_kiumars_receipt`. `asset.img_receipt` | «کافهٔ کنار پل», «پنج‌شنبه ۲۶ آذر», «دو چای», «دو برش کیک», «ورود: ۲۱:۳۵», «تسویه: ۲۲:۳۰», «به نام: کیومرث فرهمند» | Prices, addresses, phone numbers, logos, the buyer's name | SVG |
| `img_photo_before` | image, 720×1012 (32:45), 90 KB | `ev_photo_before`, `pz_compare`. `asset.img_photo_before` | See "The two folio pictures" | The name «ماه‌نساء» | One layered drawing by script |
| `img_photo_after` | image, 720×1012, 90 KB | `ev_photo_after`, `pz_compare`. `asset.img_photo_after` | As above | As above, and any other sign of printing | Same drawing, other layers |
| `img_courier_slip` | image, 600×750, 30 KB | `ev_courier_slip`. `asset.img_courier_slip` | «برگهٔ تحویل با پیک», «تاریخ: ۱۴ آذر», «یک نسخه چاپ ژیکله روی کاغذ پنبه‌ای», «قطع ۳۲ در ۴۵ سانتی‌متر», «مشتری: ل. توکلی» | A thumbnail of what was printed, shop name, logo, address, full first name | SVG |
| `img_backing_note` | image, 900×675, 55 KB | `ev_backing_note`, optional. `asset.img_backing_note` | Corner of old brown board with a glue mark, faint Gulzar writing «گل و مرغ، کارِ ماه‌نساء», readable at full screen | A date, a seal, any proof of the family link (that is Laleh's own account) | SVG with a paper texture from code |

## The two folio pictures
Both come from one script and one set of shapes, so that nothing differs by accident. A page with an original bird and
flower design, gold in the corners, a blue border and a black signature «رقم: فرهمند» at the foot. Both are lit
from the right.

| Place (region) | Before | After |
|---|---|---|
| Middle (`rg_stain`) | Brown stain | Clean |
| Top edge (`rg_tear`) | Short tear, edges lifted, casting a shadow | Whole and flat, no shadow |
| Top corner (`rg_gold`) | Dull gold | Brighter gold. No relief or shine is drawn in either, so it is not a second answer |
| Blue border, lower left (`rg_border`) | Rice-grain hole: dark inside, one edge shadowed, the opposite edge lit | The same outline and dark tone, perfectly flat: no shadow, no lit edge |
| Foot (`rg_sign`) | Signature | Identical |

The hole is at least 24 px long at 720 px width. The pictures must agree with `ev.ev_photo_before.body` and
`ev.ev_photo_after.body`, which let a screen reader user solve the puzzle without them. The alt texts deliberately
name no detail, so that they do not point at the answer.

Test with someone who does not know the case: the answer must be found from the pictures alone, and from the two texts
alone.

## The voice message
The app has no audio player yet, and code cannot make a believable Persian voice. Recommended for the free version:
keep the asset `planned` and let the transcript carry the clue. A synthesised murmur would sound like a fault and adds
nothing; a device text-to-speech voice is not ours to redistribute without checking its licence.

## Where paid work would be better (needs the owner's approval)
| Asset | Paid option | What the free version loses |
|---|---|---|
| Folio pair | Illustrator trained in Persian painting | The page will look flat and geometric, not like a 200-year-old treasure; the player cares less about losing it |
| Laleh's voice | Voice actor, one line, with written rights | No tone of voice: the nerves in the lie cannot be heard |
| Camera still, empty frame, backing note | Illustrator | Less atmosphere; the clues still work |

Tile, receipt and slip lose little as code-drawn pictures.

## Adding the files
1. Put them under `scenarios/nilan-folio/assets/images/` and `assets/audio/`.
2. List each new folder in `scenarios/nilan-folio/pubspec.yaml`.
3. Set each produced asset to `"status": "final"` and bump the case version. A release build refuses `planned`, so the
   voice message needs a decision (record it, or remove the asset reference) before release.
4. Record the source script and fonts used, so the rights stay clear.
