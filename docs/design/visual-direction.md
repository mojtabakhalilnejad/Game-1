# Visual direction

**Working title: «آخرین بازدید»** ("last seen"). It is the line every messenger shows under a name, and the detective's first question. A web search on 2026-12-29 found no detective game with this name; that is not a trademark or store check, which must happen before branding is final.

**Idea: one lamp during a blackout.** Dark petrol surfaces, one warm light where the player should look, and manuscript colours for evidence.

| Role | Value |
|---|---|
| Ground | `#0B171C` ink |
| Attention, primary action | `#F2B65C` lamp amber |
| Links, facts | `#7FD0C4` turquoise |
| Confirmation, borders | `#2F4E8C` lapis |
| Documents only | `#E4D5B2` paper |
| Titles | Lalezar |
| Interface | Vazirmatn |
| Manuscript lettering | Gulzar |

Realism comes from believable documents, light and sound, not from photos of real people. Final art style for characters is open: illustrated portraits are recommended, because they are consistent across cases and avoid real likenesses.

## Screens
| Home | Chat | Evidence |
|---|---|---|
| ![Home](screens/1-home.png) | ![Chat](screens/2-chat.png) | ![Evidence](screens/3-evidence.png) |

| Timeline | People | Contradiction | Solved |
|---|---|---|---|
| ![Timeline](screens/4-board.png) | ![People](screens/board-people.png) | ![Puzzle](screens/5-puzzle.png) | ![Solved](screens/puzzle-win.png) |

The clickable version is a private design canvas the Product Owner can share. Its source is in `prototype-source/`; those files need the canvas runtime and do not open on their own.

## Known gaps in the prototype
- Chat text is a shortened version of the script, and some times differ from it.
- Screens do not share progress, and the voice message has no sound.
- Not tried on a real phone, with a screen reader, or at 130% text size.
- The notebook, evidence and puzzle screens leave empty space that the real layouts should use.
- Buttons are at least 44 px; the app target is 48 dp.
- Spelling standard: «هٔ» after silent he, as in «خانهٔ قدیمی». The script follows it; the prototype still shows «ه‌ی» in places and is not being rebuilt.
- The app must show clues and the player's own conclusions differently, so a suspicion never looks like a proven fact.
- Phase 1 tests must cover mixed RTL numbers and times, a screen reader and 130% text.
