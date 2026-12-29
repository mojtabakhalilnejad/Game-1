# Case 01 bible: برگ نیلان (The Nilan Folio)

SPOILERS. Status: concept for Product Owner approval. Package: `scenarios/nilan-folio/`.

## Premise
In the fictional city of Nilan, the Farahmand family runs a small house-museum. Its only famous piece is a
200-year-old illuminated page (a "moraqqa" album folio) painted by an ancestor. On Thursday 26 Azar, during a
scheduled 40-minute power cut, the page disappears from its frame. An insurance expert was due on Saturday morning.
Taraneh Farahmand hires the player, an independent document examiner, and shares files over a messenger.

## The truth
Nothing valuable was stolen on Thursday. Laleh Tavakkoli, the freelance restorer, kept the original after
restoring it and returned a printed facsimile nine days earlier (Tuesday 17 Azar). When she heard that an expert would
examine the page, she had to make the *copy* disappear, so she staged a theft in the blackout.
Motive: the folio is signed by the Farahmand ancestor, but Laleh found under the old backing the name of the real
painter, Mahnesa, a woman from her own family line (جدّه). Taraneh's uncle brushed her off when she raised it. She did wrong for a
reason the player can understand.

How the print was made: Laleh restored the original first (stain, tear, gold) and, as her restoration report says,
did not fill the wormhole. She then scanned the restored page and had it printed, so the unfilled hole came out in
the print as a flat dark mark. The player learns the report's line after `pz_compare` (`r_13`) and how the print was
made on every route to `end_truth` (`e_t2`).

## Characters
| id | Name | Role | Secret |
|---|---|---|---|
| player | شما | Independent document examiner | none |
| taraneh | ترانه فرهمند | Client, 34, runs the house-museum | Told only one person the expert was coming: Laleh, by phone on Monday 23 Azar |
| kiumars | کیومرث فرهمند | Uncle, 61, wants to sell the house | Was meeting a buyer that night and hides it (red herring) |
| sina | سینا مرادی | Evening caretaker, 26, art student | Left his post for 25 minutes to buy a phone charger/power bank; ashamed (red herring) |
| laleh | لاله توکلی | Freelance restorer, 38, lives on Senobar Street | Made the swap and the staged theft |
| norouzi | آقای نوروزی | Stationery shop owner opposite, 58, talkative | His camera runs on a battery backup |

## Clock of the night (Thursday 26 Azar)
- 21:40 power cut starts in zone 3 (museum on Chenar Alley AND Senobar Street, where Laleh lives; her home has no backup power and goes fully dark, modem included)
- 21:46 Sina leaves
- 21:52 battery-powered lock opens with the shared staff code; someone with a large flat portfolio case (about A2; the page is 32×45 cm) enters (Norouzi's camera, face not visible)
- 21:58 the same person leaves with the case
- 22:05 Laleh sends Taraneh a voice message: "I'm at home watching the end of the series on TV, all good?"
- 22:11 Sina returns
- 22:20 power returns

## Evidence
1. `ev_empty_frame` photo: empty frame, clean cut-free backing, screws put back neatly (a professional's hand)
2. `ev_outage_notice` SMS: zone 3 outage 21:40 to 22:20, streets listed include Chenar and Senobar
3. `ev_lock_log` lock log, opened by a code puzzle
4. `ev_camera_still` still from Norouzi's camera, 21:58, flat portfolio case (the text also lists 21:46, 21:52 and 22:11)
5. `ev_laleh_voice` voice message 22:05, text only: a transcript, with no sound file
6. `ev_photo_before` photo before restoration (5 Azar): small wormhole through the blue border, lower left
7. `ev_photo_after` photo after restoration (17 Azar): the wormhole is *printed*: the same shape, flat, no shadow. Other differences are normal restoration. A flat dark mark alone could also be a filled hole; the restoration report (`r_13`, "the wormhole was not filled") rules that out. Both texts describe the same five places in the same order and draw no conclusion; the player compares them
8. `ev_kiumars_receipt` café receipt 21:35 to 22:30 for two people, plus the café owner's forwarded message that he never left the table; the café is about 20 minutes on foot from Chenar Alley, each way
9. `ev_courier_slip` print-shop slip: giclée print on cotton paper, 32×45 cm, 14 Azar, customer L. Tavakkoli
10. `ev_backing_note` the painter's name on the old backing (motive), optional: only found if the player is respectful to Laleh
11. `ev_tile` photo of the tile over the door, with the year the house was built (the code clue)

## Puzzles
1. `pz_lock_code` (code): the lock log is protected by a code. Taraneh says the code is "the year the house was built"; the tile photo in the text says ۱۲۹۷. Solution 1297, Persian or Latin digits.
2. `pz_timeline` (order): order five events of the night.
3. `pz_alibi` (contradiction): Laleh's "watching TV at home" against the outage notice. Taraneh says beforehand
   (`h_t5b`, on the mandatory path) that Laleh's home has no backup power. The result is only "her story does not
   fit"; it does not show where she was or what she did.
4. `pz_compare` (image_compare): the wormhole region.
5. `pz_accusation` (accusation): who / what was taken on Thursday (original or copy) / which evidence proves the swap.

## What each clue proves, and what it does not
| Clue | Shows | Does not show |
|---|---|---|
| Empty frame | Opened and closed neatly, nothing cut | Who did it, or whether the page was original |
| Outage notice + `h_t5b` | Laleh's TV story cannot be true as told | Where she was, or that she took anything |
| Lock log | Entry with the shared staff code at 21:52, exit at 21:58 | Which code holder |
| Camera still | A large flat case came in at 21:52 and left at 21:58; Sina was outside then | Who carried it, what was in it, or whether Sina knew them |
| Café receipt + owner's message | Kiumars stayed at the café 21:35 to 22:30 (rests on the owner's word) | Whether he shared the code |
| Before/after photos | The wormhole is flat on 17 Azar: a print, or a filled hole | Which of the two; who made it, or where the original is |
| Restoration report line (`r_13`) | Laleh recorded that she did not fill the hole, so the flat mark is not her repair | That the report is complete or honest; who made a print |
| Print slip | L. Tavakkoli received a same-size giclée on 14 Azar | What image was printed |
| Backing note | A name under the old backing (motive) | Any act; the family link is Laleh's own account |
| Laleh, chapter 5 (`a_03b`) | She admits the TV story was false | Where she was, or what she took |

The case against Laleh rests on the photos with her restoration report, the print slip, the staff code she held and the days the page spent with her, taken together,
never on the broken alibi alone.

## Endings
- `end_truth` full: culprit, copy and proof all correct. The original comes home, and if the backing note was found the painter's name goes on the label.
- `end_partial` partial: culprit correct but not the swap. Laleh is caught; the family frames a copy and the original stays missing.
- `end_wrong` wrong: another culprit. The uncle or caretaker is blamed; Laleh stops answering. Final beat: her status line «آخرین بازدید: خیلی وقت پیش».

## Player journey (15 to 20 minutes)
1. Hook (2 min): Taraneh's message, incoming call, empty frame.
2. Questions (5 min): free-order hub with Taraneh, Sina, Norouzi, Kiumars; lock log.
3. Pattern (4 min): outage notice, timeline, everyone has a hole in their story.
4. Turn (4 min): Laleh's alibi breaks; then the photos show the stolen page was a copy.
5. Resolution (3 min): talk to Laleh, accuse, ending.

## Media
Planned files, their contents and budgets: [case-01-media.md](case-01-media.md).

## Spoiler rule for titles
Chapter and ending titles are shown before or without the clue they refer to, so none names the shadow, the copy or the painter.

## Tone rules
Natural spoken Tehran-style Persian in chat, written with half-spaces. No violence, no police procedure, no real
institutions, brands or cities. Chat bubbles under 160 characters. Suitable for a 12+ audience.
